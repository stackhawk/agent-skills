#!/usr/bin/env python3
"""Generate the OpenCode plugins from the canonical skills and opencode-src/.

OpenCode 2.x installs a plugin from a git subfolder:

  opencode plugin add 'github:stackhawk/agent-skills-marketplace#main::path:opencode/<name>'

and drops any symlink that leaves that subfolder. So each plugin is a self-contained package
folder with copies of its skills. This script writes one per plugin of
.claude-plugin/marketplace.json, named by its catalog name:

  opencode-plugins/<name>/package.json   the package: its name, the version of its skills,
                                         exports ("." the server part, "./tui" the TUI part
                                         where there is one) and files; no dependencies,
                                         because OpenCode provides @opencode/plugin
  opencode-plugins/<name>/server.ts      opencode-src/plugins/<name>.ts
  opencode-plugins/<name>/tui.ts         opencode-src/tui/<name>.ts, when there is one
  opencode-plugins/<name>/lib/           opencode-src/lib/
  opencode-plugins/<name>/skills/<id>/   a copy of each skill folder: its own for a plugin, the
                                         skills of its dependencies for an umbrella (wingman).
                                         <id> is the catalog name of the plugin that owns the
                                         skill, and the copy's frontmatter name is <id> too, as
                                         in the marketplace skills/ (the source skills of
                                         stackhawk-api and stackhawk-optimize are named api
                                         and optimize)
  opencode-plugins/<name>/README.md

The hand-written sources are opencode-src/lib/, opencode-src/plugins/ and opencode-src/tui/
(their tests and dev tooling stay in opencode-src/). Every catalog plugin needs its entry in
opencode-src/plugins/<name>.ts. An entry imports from ../lib/ only; the copy imports ./lib/.

The package version is the version of its skills, so a release stamp (scripts/bump-version.sh,
which also stamps each package.json) followed by this script gives the release version
everywhere. --check fails on a missing, changed (CRLF line endings included), stale or wrongly
executable file and on a symlink under opencode-plugins/; a write removes stale files.
.gitattributes keeps these files LF in every checkout.

Usage:
  generate-opencode-plugins.py [--check] [--root DIR]
"""
import argparse
import json
import os
import re
import stat
import subprocess
import sys

OUTPUT_ROOT = "opencode-plugins"
SOURCE_ROOT = "opencode-src"
LIB_SOURCE = f"{SOURCE_ROOT}/lib"
ENTRY_SOURCE = f"{SOURCE_ROOT}/plugins"
TUI_SOURCE = f"{SOURCE_ROOT}/tui"
PACKAGE_SCOPE = "@stackhawk"
SKILLS = "skills"
ENTRY_IMPORT = re.compile(r"""(\bfrom\s+|\bimport\s*\(\s*|\bimport\s+)(["'])\.\./""")
LIB_IMPORT_PREFIX = "../lib/"

README = """\
# GENERATED - do not edit

The StackHawk `{name}` plugin for OpenCode 2.x: {what}.

It is not published to the marketplace yet; that ships in a later change. To try it (OpenCode
2.x; check with `opencode --version`), copy this folder into a project's `.opencode/plugins/`.
Remove StackHawk skill copies in `.opencode/skills/` and `.agents/skills/` first, so they do
not shadow the plugin's:

```bash
mkdir -p .opencode/plugins
cp -R agent-skills/opencode-plugins/{name} .opencode/plugins/
```

`scripts/generate-opencode-plugins.py` writes this folder from `opencode-src/` and the skills
under `plugins/`. Edit those and run the script.
"""


def dump_json(data):
    """Same format as bump-version.sh, so a stamp never fights the generator."""
    return json.dumps(data, indent=2) + "\n"


def is_executable(full):
    return bool(os.stat(full).st_mode & stat.S_IXUSR)


def git_tracks_modes(root):
    """False when git ignores the executable bit for this root (core.fileMode=false)."""
    try:
        result = subprocess.run(["git", "-C", root, "config", "--bool", "core.fileMode"],
                                capture_output=True, text=True, check=False)
    except OSError:
        return True
    return result.stdout.strip() != "false"


def frontmatter_field(text, key):
    match = re.match(r"---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    if not match:
        return None
    found = re.search(rf"^{re.escape(key)}:[ \t]*(.*)$", match.group(1), re.MULTILINE)
    return found.group(1).strip().strip("'\"") if found else None


def rename_skill(text, name):
    """The SKILL.md text with its frontmatter name set to name."""
    match = re.match(r"---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    if not match:
        return None
    head, count = re.subn(r"^name:[ \t]*.*$", f"name: {name}", match.group(1), count=1, flags=re.MULTILINE)
    if count != 1:
        return None
    return text[:match.start(1)] + head + text[match.end(1):]


class Tree:
    """Reads sources under one root and collects the files to write."""

    def __init__(self, root):
        self.root = root
        self.outputs = {}  # relative path -> (content bytes, executable)
        self.errors = []
        self.modes_tracked = git_tracks_modes(root)

    def path(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def rel(self, full):
        return os.path.relpath(full, self.root).replace(os.sep, "/")

    def read(self, rel):
        with open(self.path(rel), encoding="utf-8") as f:
            return f.read()

    def json(self, rel):
        with open(self.path(rel), encoding="utf-8") as f:
            return json.load(f)

    def put(self, rel, content, executable=False):
        data = content.encode("utf-8") if isinstance(content, str) else content
        self.outputs[rel] = (data, executable)


def files_under(tree, rel_dir):
    """relative path inside rel_dir -> (bytes, executable) for each regular file. A symlink
    is an error: an OpenCode git-subfolder install drops it."""
    found = {}
    base = tree.path(rel_dir)
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames.sort()
        for name in sorted(dirnames + filenames):
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                tree.errors.append(f"{tree.rel(full)}: a symlink; an OpenCode package holds regular files only")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            if not os.path.islink(full):
                with open(full, "rb") as f:
                    found[os.path.relpath(full, base).replace(os.sep, "/")] = (f.read(), is_executable(full))
    return found


# ─── What each package carries ───

def catalog_plugins(tree):
    """catalog name -> (source folder, manifest), in catalog order."""
    plugins = {}
    for entry in tree.json(".claude-plugin/marketplace.json")["plugins"]:
        folder = entry["source"].removeprefix("./").rstrip("/")
        manifest_rel = f"{folder}/.claude-plugin/plugin.json"
        if not os.path.isfile(tree.path(manifest_rel)):
            tree.errors.append(f"{manifest_rel}: missing (the Claude catalog lists {entry['name']})")
            continue
        plugins[entry["name"]] = (folder, tree.json(manifest_rel))
    return plugins


def own_skill(tree, name, folder):
    """The one skill folder of a plugin without dependencies."""
    skills_dir = tree.path(f"{folder}/{SKILLS}")
    found = sorted(d for d in os.listdir(skills_dir) if os.path.isfile(os.path.join(skills_dir, d, "SKILL.md"))) \
        if os.path.isdir(skills_dir) else []
    if len(found) != 1:
        tree.errors.append(f"{folder}/{SKILLS}: {name} must carry exactly one skill, found {found}")
        return None
    return f"{folder}/{SKILLS}/{found[0]}"


def package_skills(tree, plugins, name):
    """skill id -> source skill folder for the package of one catalog plugin."""
    folder, manifest = plugins[name]
    dependencies = manifest.get("dependencies") or []
    if not dependencies:
        source = own_skill(tree, name, folder)
        return {name: source} if source else {}
    skills = {}
    for dependency in dependencies:
        if dependency not in plugins:
            tree.errors.append(f"{folder}/.claude-plugin/plugin.json: dependency {dependency} is not in the catalog")
            continue
        dep_folder, dep_manifest = plugins[dependency]
        if dep_manifest.get("dependencies"):
            tree.errors.append(f"{name}: dependency {dependency} is an umbrella too; nesting is not supported")
            continue
        source = own_skill(tree, dependency, dep_folder)
        if source:
            skills[dependency] = source
    return skills


def description(tree, folder, manifest):
    """The platform-neutral description: the Codex manifest's, else the Claude one."""
    codex_rel = f"{folder}/.codex-plugin/plugin.json"
    codex = tree.json(codex_rel) if os.path.isfile(tree.path(codex_rel)) else {}
    return codex.get("description") or manifest.get("description", "")


def entry_source(tree, rel):
    """An entry with its ../lib/ imports made ./lib/; any other parent import is an error."""
    text = tree.read(rel)
    for match in ENTRY_IMPORT.finditer(text):
        if not text.startswith(LIB_IMPORT_PREFIX, match.end() - 3):
            tree.errors.append(f"{rel}: imports from ../ outside ../lib/; a package carries only lib/")
    return ENTRY_IMPORT.sub(lambda m: f"{m.group(1)}{m.group(2)}./", text)


def add_skill(tree, target, skill_id, source):
    files = files_under(tree, source)
    if "SKILL.md" not in files:
        tree.errors.append(f"{source}: no SKILL.md")
        return None
    text = files["SKILL.md"][0].decode("utf-8")
    renamed = rename_skill(text, skill_id)
    if renamed is None:
        tree.errors.append(f"{source}/SKILL.md: no frontmatter name")
        return None
    for rel, (data, executable) in files.items():
        if rel == "SKILL.md":
            data = renamed.encode("utf-8")
        tree.put(f"{target}/{SKILLS}/{skill_id}/{rel}", data, executable)
    return frontmatter_field(text, "version")


def package_json(name, folder, manifest, version, desc, has_tui):
    exports = {".": "./server.ts"}
    files = ["server.ts"]
    if has_tui:
        exports["./tui"] = "./tui.ts"
        files.append("tui.ts")
    files += ["lib", SKILLS, "README.md"]
    data = {
        "name": f"{PACKAGE_SCOPE}/opencode-{name}",
        "version": version,
        "description": desc,
        "private": True,
        "type": "module",
        "license": manifest.get("license", "MIT"),
        "homepage": manifest.get("homepage", "https://docs.stackhawk.com"),
        "repository": manifest.get("repository", "https://github.com/stackhawk/agent-skills"),
        "keywords": ["opencode", "opencode-plugin"] + [k for k in manifest.get("keywords", []) if k != "opencode"],
        "exports": exports,
        "files": files,
    }
    return dump_json(data)


def generate(tree):
    plugins = catalog_plugins(tree)
    lib = files_under(tree, LIB_SOURCE)
    if not lib:
        tree.errors.append(f"{LIB_SOURCE}: no files")
    for name, (folder, manifest) in plugins.items():
        target = f"{OUTPUT_ROOT}/{name}"
        entry_rel = f"{ENTRY_SOURCE}/{name}.ts"
        if not os.path.isfile(tree.path(entry_rel)):
            tree.errors.append(f"{entry_rel}: missing; every catalog plugin needs an OpenCode entry ({name})")
            continue
        tree.put(f"{target}/server.ts", entry_source(tree, entry_rel))
        tui_rel = f"{TUI_SOURCE}/{name}.ts"
        has_tui = os.path.isfile(tree.path(tui_rel))
        if has_tui:
            tree.put(f"{target}/tui.ts", entry_source(tree, tui_rel))
        for rel, (data, executable) in lib.items():
            tree.put(f"{target}/lib/{rel}", data, executable)
        skills = package_skills(tree, plugins, name)
        if not skills:
            tree.errors.append(f"{name}: no skills to package")
            continue
        versions = {skill_id: add_skill(tree, target, skill_id, source) for skill_id, source in skills.items()}
        found = set(versions.values())
        if len(found) != 1 or None in found:
            tree.errors.append(f"{name}: its skills carry versions {versions}; expected one version")
            continue
        version = found.pop()
        what = (f"the {', '.join(skills)} skills" if len(skills) > 1 else f"the {next(iter(skills))} skill") + \
            (", with the hawkscan autonomy hooks" if "hawkscan" in skills else "")
        tree.put(f"{target}/package.json",
                 package_json(name, folder, manifest, version, description(tree, folder, manifest), has_tui))
        tree.put(f"{target}/README.md", README.format(name=name, what=what))
    for source_dir in (ENTRY_SOURCE, TUI_SOURCE):
        for entry in sorted(os.listdir(tree.path(source_dir))) if os.path.isdir(tree.path(source_dir)) else []:
            if entry.endswith(".ts") and entry[:-3] not in plugins:
                tree.errors.append(f"{source_dir}/{entry}: names no plugin of .claude-plugin/marketplace.json")


# ─── Write or check ───

def stale_files(tree):
    found = files_under(tree, OUTPUT_ROOT) if os.path.isdir(tree.path(OUTPUT_ROOT)) else {}
    return [f"{OUTPUT_ROOT}/{rel}" for rel in sorted(found) if f"{OUTPUT_ROOT}/{rel}" not in tree.outputs]


def drift(tree):
    changed = []
    for rel, (data, executable) in sorted(tree.outputs.items()):
        full = tree.path(rel)
        if os.path.islink(full) or not os.path.isfile(full):
            changed.append(f"{rel} ({'a symlink' if os.path.islink(full) else 'missing'})")
            continue
        with open(full, "rb") as f:
            current = f.read()
        if current != data:
            crlf = current.replace(b"\r\n", b"\n") == data
            changed.append(f"{rel} ({'CRLF line endings' if crlf else 'content'})")
            continue
        if tree.modes_tracked and executable != is_executable(full):
            changed.append(f"{rel} ({'not executable' if executable else 'executable'})")
    changed += [f"{rel} (stale)" for rel in stale_files(tree)]
    return changed


def remove_empty_folders(tree, rel_dir):
    for dirpath, _, _ in sorted(os.walk(tree.path(rel_dir)), key=lambda item: -len(item[0])):
        if not os.path.islink(dirpath) and not os.listdir(dirpath):
            os.rmdir(dirpath)


def write(tree):
    for rel in stale_files(tree):
        os.remove(tree.path(rel))
        print(f"Removed: {rel}")
    for rel, (data, executable) in sorted(tree.outputs.items()):
        full = tree.path(rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        current = None
        if os.path.isfile(full) and not os.path.islink(full):
            with open(full, "rb") as f:
                current = f.read()
        if current != data:
            if os.path.islink(full):
                os.remove(full)
            with open(full, "wb") as f:
                f.write(data)
            print(f"Generated: {rel}")
        os.chmod(full, 0o755 if executable else 0o644)
    remove_empty_folders(tree, OUTPUT_ROOT)


def main():
    parser = argparse.ArgumentParser(description="Generate the OpenCode plugin packages.")
    parser.add_argument("--check", action="store_true", help="fail if a generated file is out of date; write nothing")
    parser.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        help="repository root (default: this checkout)")
    args = parser.parse_args()
    tree = Tree(os.path.abspath(args.root))
    generate(tree)
    if os.path.isdir(tree.path(OUTPUT_ROOT)):
        files_under(tree, OUTPUT_ROOT)  # a symlink anywhere under opencode-plugins/ is an error
    if tree.errors:
        for error in dict.fromkeys(tree.errors):
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if args.check:
        changed = drift(tree)
        if changed:
            print("ERROR: the OpenCode plugins are out of date. Run 'python3 scripts/generate-opencode-plugins.py'.")
            for rel in changed:
                print(f"  {rel}")
            return 1
        print(f"OK: {len(tree.outputs)} OpenCode plugin files are up to date.")
        return 0
    write(tree)
    print(f"Done. {len(tree.outputs)} OpenCode plugin files are up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
