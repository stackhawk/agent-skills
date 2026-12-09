// The OpenCode hooks say what the Claude Code hooks say, word for word but for one name: each
// Claude hook in plugins/hawkscan/hooks runs as Claude Code runs it (a payload on stdin, JSON on
// stdout), and its emitted text is compared, so an edit to one side fails here until the other
// side follows. Claude Code names the skill hawkscan:hawkscan (plugin:skill); OpenCode registers
// it as plain hawkscan, so the OpenCode text says that, and only that differs.
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { chmodSync, writeFileSync } from "node:fs"
import { delimiter, join } from "node:path"
import { describe, it } from "node:test"
import { sessionContext } from "../lib/hawkscan/context.ts"
import { postCommitInstruction } from "../lib/hawkscan/post-commit.ts"
import { stopReminder } from "../lib/hawkscan/stop-check.ts"
import { commitFile, git, makeRepo, REPO_ROOT, tempDir } from "./helpers.ts"

/** The Claude text as OpenCode says it: the namespaced skill name becomes the plain ID. */
function forOpenCode(claudeText: string): string {
  assert.ok(claudeText.includes("hawkscan:hawkscan"), "the Claude text names the hawkscan skill")
  return claudeText.replaceAll("hawkscan:hawkscan", "hawkscan")
}

function runHook(hook: string, cwd: string, payload: unknown, extra: NodeJS.ProcessEnv = {}): Record<string, any> {
  const env: NodeJS.ProcessEnv = { ...process.env, HOME: tempDir(), ...extra }
  for (const name of ["CURSOR_VERSION", "CURSOR_PROJECT_DIR", "HAWK_API_KEY"]) if (!(name in extra)) delete env[name]
  const out = execFileSync("bash", [join(REPO_ROOT, "plugins", "hawkscan", "hooks", hook)], {
    cwd,
    env,
    input: JSON.stringify(payload),
    encoding: "utf8",
  })
  return JSON.parse(out)
}

describe("parity with the Claude Code hooks", () => {
  it("session context", () => {
    const bin = tempDir()
    writeFileSync(join(bin, "hawk"), "#!/bin/sh\n")
    chmodSync(join(bin, "hawk"), 0o755)
    const output = runHook("session-start", tempDir(), { session_id: "s", source: "startup" }, {
      PATH: `${bin}${delimiter}${process.env.PATH}`,
      HAWK_API_KEY: "key",
    })
    assert.equal(forOpenCode(output.hookSpecificOutput.additionalContext), sessionContext({ hawkRuntime: "true (CLI)", hasApiKey: true }))
  })

  it("post-commit instruction", () => {
    const repo = makeRepo()
    const sha = commitFile(repo, "app.py", "add app")
    const shortSha = git(repo, "rev-parse", "--short", sha)
    const output = runHook("post-commit-scan", repo, {
      tool_name: "Bash",
      tool_input: { command: "git commit -m 'add app'" },
      tool_response: {},
    })
    assert.equal(forOpenCode(output.hookSpecificOutput.additionalContext), postCommitInstruction({ sha, shortSha, dir: repo }))
  })

  it("stop reminder", () => {
    const repo = makeRepo()
    commitFile(repo, "app.py", "add app")
    commitFile(repo, "lib.ts", "add lib")
    const output = runHook("stop", repo, { session_id: "s", stop_hook_active: false })
    assert.equal(output.stopReason, `<hawkscan-reminder>${stopReminder(2)}</hawkscan-reminder>`)
  })
})
