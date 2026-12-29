"""cursor Harness adapter. Parsing + signals ported from pre-shim run-evals.py."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from evals.lib.models import ParsedRun
from evals.lib.observe import observe_suffix
from evals.lib.triggers import decide_trigger, explicit_decision

# adapter.py -> cursor -> harnesses -> evals -> repo root
REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
INSTALL_SH = REPO_ROOT / "scripts" / "install.sh"


def _setup_skill(target_dir: str) -> str | None:
    """Install StackHawk into the run's workspace exactly as a user does.

    Runs `scripts/install.sh --platform cursor`: the five skills in .cursor/skills/,
    the router and stackhawk.yml pointer rules in .cursor/rules/, and the stop hook.
    The stop hook stays silent: the Cursor CLI runs stop hooks only in interactive
    sessions, not with -p, and the workspace is not a git repository.
    Returns an error message, or None on success.
    """
    proc = subprocess.run(
        ["bash", str(INSTALL_SH), "--platform", "cursor", "--target", target_dir],
        capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120, check=False,
    )
    if proc.returncode != 0:
        return f"cursor install failed: {(proc.stderr or proc.stdout)[-300:].strip()}"
    return None


def _agent_binary() -> str:
    """The Cursor CLI. `cursor-agent` is unambiguous; `agent` can be another tool's CLI."""
    return "cursor-agent" if shutil.which("cursor-agent") else "agent"


# CLI signals — checked against bash_commands only.
# Cursor goes directly into execution, so CLI signals are the primary trigger
# indicator. Invocation signals cover narrative phrases the agent uses when
# kicking off a skill workflow without immediately running commands.
CLI_SIGNALS = {
    # Scan-distinctive commands only — generic preflight (hawk version/config/init)
    # over-triggers when the agent merely assesses the environment for a non-scan
    # request. Triggering falls back to the explicit decision line otherwise.
    "hawkscan": [
        "hawk scan",
        "hawk validate",
        "hawk rescan",
        "hawk create app",
        "hawk perch",
    ],
    # Cursor api: agent runs hawk op status as its first step, then deeper
    # hawk op commands. Broader hawk op signals included since Cursor doesn't
    # have false-positive risk of Codex full-auto mode.
    "api": [
        "hawk op status",
        "hawk op scan get",
        "hawk op org get",
        "hawk op org set",
        "hawk op app list",
        "/api/v1/scan",
        "hawk_api GET",
    ],
    "stackhawk-data-seed": ["data-seed/", "data-seed/manifest", ".data-seed-credentials",
                            "manifest.yaml"],
    # hawkscan-ci has no distinctive CLI; the closest "it ran" signal is the agent
    # executing provider-detection globs over CI config files. The workflow artifacts
    # it WRITES (stackhawk/hawkscan-action, the docker image) are narrated output, so
    # they live in INVOCATION_SIGNALS, not here.
    "hawkscan-ci": [".github/workflows", ".gitlab-ci.yml", "Jenkinsfile",
                    ".circleci/config.yml",
                    # Step 0 hand-off probe (`test -f stackhawk.yml || echo "MISSING_CONFIG"`)
                    "MISSING_CONFIG"],
}

# Invocation signals — checked against output_text only.
# Cursor doesn't use the Claude Code "EVALUATE: YES/NO" evaluation step, so
# these focus on narrative phrases the agent uses when kicking off a skill workflow.
INVOCATION_SIGNALS = {
    "hawkscan": [
        "hawkscan:hawkscan`: yes", "hawkscan:hawkscan` — yes",
        "hawkscan:hawkscan**: yes", "hawkscan:hawkscan** — yes",
        "hawkscan:hawkscan: yes",  "hawkscan:hawkscan — yes",
        "hawkscan:hawkscan - yes", "hawkscan:hawkscan - **yes",
        "hawkscan** - yes", "hawkscan** — yes",
        "hawkscan**: yes",  "hawkscan: yes",
        "hawkscan — yes",   "hawkscan - yes",
        "autonomous security scan",
        "dast scan after code", "dast scan triggered", "dast scan required",
        "security scan required", "security scan after",
        "run the security scan",  "running the hawkscan",
    ],
    "api": [
        # Claude Code evaluation-format signals (if model uses that format)
        "stackhawk-api:api`: yes", "stackhawk-api:api` — yes",
        "stackhawk-api:api**: yes", "stackhawk-api:api** — yes",
        "stackhawk-api:api: yes",  "stackhawk-api:api — yes",
        "stackhawk-api:api - yes",
        "stackhawk-api**: yes",    "stackhawk-api** — yes",
        "stackhawk-api: yes",      "stackhawk-api — yes",
        "stackhawk-api - yes",
        # Cursor narrative-style signals
        "stackhawk api skill",
        "stackhawk api",
        "api skill to",
        "security posture",
        "untriaged findings",
        "scan history",
        "findings across",
    ],
    "stackhawk-data-seed": [
        "stackhawk-data-seed:stackhawk-data-seed`: yes",
        "stackhawk-data-seed:stackhawk-data-seed** — yes",
        "stackhawk-data-seed:stackhawk-data-seed: yes",
        "stackhawk-data-seed:stackhawk-data-seed — yes",
        "stackhawk-data-seed: yes", "stackhawk-data-seed — yes",
        "stackhawk-data-seed - yes",
        # narrative-style
        "seed data for hawkscan", "seed this repo", "minimum seed entities",
        "seed entities required", "data seed complete", "data-seed/manifest",
        "set up seed data",
    ],
    "hawkscan-ci": [
        "hawkscan-ci:hawkscan-ci`: yes", "hawkscan-ci:hawkscan-ci` — yes",
        "hawkscan-ci:hawkscan-ci**: yes", "hawkscan-ci:hawkscan-ci** — yes",
        "hawkscan-ci:hawkscan-ci: yes", "hawkscan-ci:hawkscan-ci — yes",
        "hawkscan-ci:hawkscan-ci - yes", "hawkscan-ci**: yes",
        "hawkscan-ci** — yes", "hawkscan-ci** - yes", "hawkscan-ci: yes",
        "hawkscan-ci — yes", "hawkscan-ci - yes",
        "set up hawkscan in ci", "wire hawkscan into", "stackhawk/hawkscan-action",
        "add stackhawk to my pipeline", "hawkscan in your pipeline",
        # Step 0 hand-off: the skill's own verbatim message when stackhawk.yml is
        # missing. A correct hand-off may be the ENTIRE output (no decision line).
        "i need a working local scan first",
    ],
}


def parse_stream(raw: str) -> ParsedRun:
    """Parse cursor stream-json output.

    Cursor event shapes (from pre-shim run-evals.py):
      - type="assistant":  message.content[] with blocks of type="text"
      - type="tool_call" subtype="started":
            tool_call.shellToolCall.args.command  -> bash_commands
            tool_call.writeToolCall.args.path     -> files_written
      - type="result":  usage.outputTokens, is_error, result
    """
    bash_commands: list[str] = []
    files_written: list[str] = []
    output_text = ""
    output_tokens: int | None = None
    error = None

    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue

        etype = event.get("type", "")

        if etype == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "text":
                    output_text += block.get("text", "") + "\n"

        elif etype == "tool_call" and event.get("subtype") == "started":
            tc = event.get("tool_call", {})
            # Shell command
            shell = tc.get("shellToolCall", {})
            if shell:
                cmd = shell.get("args", {}).get("command", "")
                if cmd:
                    bash_commands.append(cmd)
            # File write
            write = tc.get("writeToolCall", {})
            if write:
                path = write.get("args", {}).get("path", "")
                if path:
                    files_written.append(path)

        elif etype == "result":
            usage = event.get("usage", {})
            otok = usage.get("outputTokens")
            if otok is not None:
                output_tokens = (output_tokens or 0) + int(otok)
            if event.get("is_error"):
                error = event.get("result", "unknown error")

    return ParsedRun(
        bash_commands=bash_commands,
        files_written=files_written,
        output_text=output_text.strip(),
        output_tokens=output_tokens or None,
        error=error,
    )


class CursorAdapter:
    platform = "cursor"

    def cli_signals(self, skill): return CLI_SIGNALS.get(skill, [])
    def invocation_signals(self, skill): return INVOCATION_SIGNALS.get(skill, [])
    def parse_stream(self, raw): return parse_stream(raw)

    def detect_trigger(self, run: ParsedRun, skill: str) -> bool:
        cli = " ".join(run.bash_commands).lower()
        executed = any(s.lower() in cli for s in self.cli_signals(skill))
        text = run.output_text.lower()
        loose = any(s.lower() in text for s in self.invocation_signals(skill))
        return decide_trigger(executed_cli=executed,
                              declared=explicit_decision(run.output_text, skill),
                              loose_hit=loose)

    def launch(self, prompt, skill, run_id, plugin_dirs, *, model, load_skill,
               max_budget, bare, full_auto, target_repo=None) -> ParsedRun:
        if target_repo is not None:
            # Discovery (target_repo) cells clone a real repo and explore it for
            # real; that path is wired only for the claude-code harness (only its
            # CI job mints RESEARCH_REPO_TOKEN to read the stackhawk-research repos).
            # Fail the cell cleanly here rather than run the agent against an empty
            # cwd -- mirrors claude-code's own "clone failed" fallback, so the rest
            # of the suite still runs.
            return ParsedRun(error="discovery (target_repo) cells run only on the claude-code harness")
        tmpdir = tempfile.mkdtemp(prefix=f"hawkeval_{run_id}_")
        try:
            # With/without-skill switch: only install StackHawk when the skill
            # should be loaded.
            if load_skill:
                setup_error = _setup_skill(tmpdir)
                if setup_error:
                    return ParsedRun(error=setup_error)
            # Observe mode: append the per-skill walkthrough suffix. Full-auto /
            # extended runs against a real target use the bare prompt.
            effective_prompt = prompt if full_auto else prompt + observe_suffix(skill)
            cmd = [
                _agent_binary(), "-p", effective_prompt,
                "--output-format", "stream-json",
                "--print",
                "--trust",
            ]
            if model:
                cmd += ["--model", model]
            if full_auto:
                cmd.append("--force")
            # Pass CURSOR_API_KEY via the environment, never on the command line
            # (a CLI arg leaks the secret into process listings and logs). The
            # agent CLI reads CURSOR_API_KEY from the environment directly.
            env = dict(os.environ)
            # The job can mint GitHub and Anthropic tokens for the rubric grader. The agent, which runs
            # with its sandbox off, must not be able to.
            for name in ("ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"):
                env.pop(name, None)
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=300,
                    check=False,
                    cwd=tmpdir,
                    env=env,
                )
            except subprocess.TimeoutExpired:
                return ParsedRun(error="timeout")
            run = parse_stream(proc.stdout)
            run.returncode = proc.returncode
            run.stderr_tail = (proc.stderr or "")[-2000:]
            if proc.returncode != 0 and not run.error:
                run.error = f"exit {proc.returncode}: {run.stderr_tail[-300:].strip()}"
            elif not run.output_text and not run.bash_commands and not run.error:
                run.error = f"empty output (exit {proc.returncode})"
            return run
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


ADAPTER = CursorAdapter()
