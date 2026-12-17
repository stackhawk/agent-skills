#!/usr/bin/env python3
"""Load each generated OpenCode plugin in a real OpenCode server and check what it registers.

For each package of the --packages folder alone, and for the wingman bundle next to hawkscan, this
script makes a scratch git project, copies the packages into its .opencode/plugins/, starts
`opencode serve` there with scratch HOME and XDG folders, and polls the server until:

  - every package's plugin (stackhawk-<name>) is active, and
  - the skills that come from those packages are exactly the skills the packages carry
    (skills/<id>/), each listed once.

With --spec NAME=SPEC (repeatable), it installs instead, as a user does: `opencode plugin add
SPEC` for each, into the scratch config, then starts the server in an empty scratch project and
checks the same, plus that `opencode plugin list` shows each plugin at a commit and `opencode
plugin check` reports it current. The expected skills of NAME come from --packages.

No model and no credential are needed. The plugin list of a location loads lazily, so the
first answers can be empty: the script polls. OpenCode 2.x still reads skills from the
account's own ~/.claude/skills and ~/.agents/skills (it resolves the home from the OS); only
skills from the scratch project count here, so run it on a clean runner to be sure no copy
there shadows one.

Usage:
  opencode-plugin-smoke.py --opencode PATH --packages DIR [--timeout SECONDS] [NAME ...]
  opencode-plugin-smoke.py --opencode PATH --packages DIR --spec NAME=SPEC [--spec NAME=SPEC ...]
"""
import argparse
import collections
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

BUNDLE_CASE = ("wingman", "hawkscan")


def plugin_id(name):
    return name if name.startswith("stackhawk-") else f"stackhawk-{name}"


def package_skills(packages, name):
    skills = os.path.join(packages, name, "skills")
    return sorted(d for d in os.listdir(skills) if os.path.isfile(os.path.join(skills, d, "SKILL.md")))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def isolated_env(scratch):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENCODE_", "XDG_"))}
    for key, sub in (("HOME", "home"), ("USERPROFILE", "home"), ("XDG_CONFIG_HOME", "config"),
                     ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache"), ("XDG_STATE_HOME", "state")):
        env[key] = os.path.join(scratch, sub)
        os.makedirs(env[key], exist_ok=True)
    env["OPENCODE_DISABLE_AUTOUPDATE"] = "1"
    return env


def api(opencode, operation, url, env, project):
    proc = subprocess.run([opencode, "api", operation, "--server", url], cwd=project, env=env,
                          capture_output=True, text=True, timeout=60, check=False)
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        return None
    return data.get("data", data) if isinstance(data, dict) else data


def wait_for_password(server, deadline):
    """Reads the server's stdout until it prints its password."""
    while time.time() < deadline:
        line = server.stdout.readline()
        if not line:
            if server.poll() is not None:
                return None
            continue
        if line.startswith("server password "):
            return line.split(" ", 2)[2].strip()
    return None


def cli(opencode, args, env, project):
    return subprocess.run([opencode, *args], cwd=project, env=env, capture_output=True, text=True,
                          timeout=300, check=False)


def install(opencode, specs, env, project):
    """Errors of `opencode plugin add` for each spec."""
    errors = []
    for spec in specs:
        proc = cli(opencode, ["plugin", "add", spec], env, project)
        if proc.returncode != 0:
            errors.append(f"opencode plugin add {spec} failed: {(proc.stdout + proc.stderr).strip()[-400:]}")
    return errors


def installed_errors(opencode, plugins, url, env, project):
    """Each plugin of a git spec is listed at a commit and is current."""
    errors = []
    listed = cli(opencode, ["plugin", "list", "--server", url], env, project).stdout
    checked = cli(opencode, ["plugin", "check", "--server", url], env, project).stdout
    for plugin in sorted(plugins):
        if not re.search(rf"^\s*{re.escape(plugin)}\s+[0-9a-f]{{7,40}}\b", listed, re.MULTILINE):
            errors.append(f"opencode plugin list shows no commit for {plugin}:\n{listed.strip()}")
        if not re.search(rf"^\s*{re.escape(plugin)}\b.*\(current\)", checked, re.MULTILINE):
            errors.append(f"opencode plugin check does not report {plugin} current:\n{checked.strip()}")
    return errors


def check_case(opencode, packages, names, timeout, specs=()):
    """Errors of one case: the packages in names loaded together, copied into the project, or
    installed from specs."""
    errors = []
    label = " + ".join(names)
    expected_plugins = {plugin_id(name) for name in names}
    expected_skills = {skill for name in names for skill in package_skills(packages, name)}
    with tempfile.TemporaryDirectory(prefix="opencode-smoke-") as scratch:
        project = os.path.join(scratch, "project")
        plugins_dir = os.path.join(project, ".opencode", "plugins")
        env = isolated_env(scratch)
        if specs:
            os.makedirs(project)
            plugins_dir = scratch
        else:
            for name in names:
                shutil.copytree(os.path.join(packages, name), os.path.join(plugins_dir, name))
        subprocess.run(["git", "init", "-q", project], check=True)
        if specs:
            errors = install(opencode, specs, env, project)
            if errors:
                return errors
        port = free_port()
        url = f"http://127.0.0.1:{port}"
        server = subprocess.Popen([opencode, "serve", "--hostname", "127.0.0.1", "--port", str(port)],
                                  cwd=project, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True)
        try:
            deadline = time.time() + timeout
            password = wait_for_password(server, deadline)
            if password is None:
                return [f"{label}: the server did not start"]
            env["OPENCODE_PASSWORD"] = password
            states, skills = {}, []
            while time.time() < deadline:
                listed = api(opencode, "plugin.list", url, env, project) or []
                states = {p.get("id"): (p.get("state") or {}).get("status") for p in listed if isinstance(p, dict)}
                if all(states.get(p) == "active" for p in expected_plugins):
                    skills = api(opencode, "skill.list", url, env, project) or []
                    if expected_skills <= {s.get("id") for s in skills if isinstance(s, dict)}:
                        break
                time.sleep(2)
            for plugin in sorted(expected_plugins):
                if states.get(plugin) != "active":
                    errors.append(f"{label}: plugin {plugin} is {states.get(plugin) or 'not listed'}, expected active")
            ours = [s for s in skills if isinstance(s, dict)
                    and os.path.realpath(str(s.get("path", ""))).startswith(os.path.realpath(plugins_dir) + os.sep)]
            counts = collections.Counter(s.get("id") for s in skills if isinstance(s, dict)
                                         and s.get("id") in expected_skills)
            found = {s.get("id") for s in ours}
            if found != expected_skills:
                errors.append(f"{label}: the packages registered the skills {sorted(found)}, expected {sorted(expected_skills)}")
            for skill, count in sorted(counts.items()):
                if count != 1:
                    errors.append(f"{label}: skill {skill} is listed {count} times")
            for skill in ours:
                if skill.get("name") != skill.get("id") or not skill.get("description"):
                    errors.append(f"{label}: skill {skill.get('id')} has name {skill.get('name')!r} and "
                                  f"description {str(skill.get('description'))[:40]!r}")
            if specs:
                errors += [f"{label}: {e}" for e in installed_errors(opencode, expected_plugins, url, env, project)]
        finally:
            server.terminate()
            try:
                server.wait(timeout=20)
            except subprocess.TimeoutExpired:
                server.kill()
            subprocess.run([opencode, "service", "stop"], cwd=project, env=env, capture_output=True,
                           timeout=60, check=False)
    return errors


def main():
    parser = argparse.ArgumentParser(description="Load the generated OpenCode plugins in OpenCode.")
    parser.add_argument("--opencode", required=True, help="the opencode binary (2.x)")
    parser.add_argument("--packages", required=True,
                        help="folder of the generated packages, one folder per plugin "
                             "(scripts/generate-opencode-plugins.py --dest)")
    parser.add_argument("--timeout", type=int, default=120, help="seconds to wait for each case")
    parser.add_argument("--spec", action="append", default=[], metavar="NAME=SPEC",
                        help="install the package NAME with `opencode plugin add SPEC` (repeatable; one case)")
    parser.add_argument("names", nargs="*", help="packages to load alone (default: every package)")
    args = parser.parse_args()
    packages = os.path.abspath(args.packages)
    if args.spec and args.names:
        parser.error("give either --spec or package names")
    if args.spec:
        pairs = [spec.split("=", 1) for spec in args.spec]
        if any(len(pair) != 2 or not all(pair) for pair in pairs):
            parser.error("--spec takes NAME=SPEC")
        cases = [(tuple(name for name, _ in pairs), tuple(spec for _, spec in pairs))]
    else:
        names = args.names or sorted(os.listdir(packages))
        cases = [((name,), ()) for name in names]
        if not args.names:
            cases.append((BUNDLE_CASE, ()))
    errors = []
    for case, specs in cases:
        found = check_case(args.opencode, packages, case, args.timeout, specs)
        print(f"{'FAIL' if found else 'OK'}: {' + '.join(case)}{' (installed)' if specs else ''}")
        errors += found
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
