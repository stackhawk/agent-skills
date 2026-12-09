#!/usr/bin/env python3
"""Check a marketplace tree before it is published.

The release runs this on the payload that scripts/export-marketplace.py writes and on the
synced stackhawk/agent-skills-marketplace checkout, before the push. CI runs it on this
repository (--no-installers). It fails when:

  - an install makes Cursor load more than one always-applied (router) rule, more than one
    stop hook that acts, or one rule file or skill twice. It counts each plugin of the Cursor
    catalog installed alone, and each Claude Code install (a plugin with its dependencies, and
    every plugin together) that Cursor imports. The Cursor app and the Cursor CLI import
    Claude Code plugins. Cursor 3.9.16 reads .cursor-plugin/plugin.json and else
    .claude-plugin/plugin.json; a Claude Code install is counted with each manifest, so the
    check does not depend on that order. A component path that a manifest names replaces the
    default folder (rules/, hooks/hooks.json, skills/); without one, the default counts;
  - a hook that a Claude-listed folder registers in Cursor acts when Cursor runs it (prints,
    writes a file or exits with an error; scripts/cursor-hook-probe.py runs it with the
    environment Cursor gives it). Cursor maps the Claude events (Stop to stop, SessionStart to sessionStart, ...), so
    such a hook would add a second scan reminder or context block to the native install;
  - a Claude Code install that Cursor imports, next to one native Cursor install (one Cursor
    catalog plugin, or a project install), loads more than one router rule or more than one
    stop hook that acts, or, when the native install carries the hawkscan skill, not exactly
    the router rule and the stop hook of the native install. The skills of the two load side
    by side (Cursor lists both); the check does not count that;
  - a Cursor install that carries the hawkscan skill lacks its router rule or its stop hook,
    or a Cursor install loads no skill;
  - a Claude-listed folder carries a Cursor rule (rules/ or any .mdc) or a Cursor hook
    (hooks/cursor/), or a Cursor manifest that names rules or hooks; a folder that the Claude
    catalog lists and the Cursor catalog does not carries a .cursor-plugin/ either;
  - a file of the Cursor distribution is missing: the Cursor catalog, a plugin's Cursor
    manifest or a path it names, a hook script, the installers or the legacy rule list;
  - the Claude Code packaging is broken: a manifest name differs from its catalog name, a
    dependency is not in the catalog, an umbrella plugin carries skills/ (Claude Code would
    load its skills twice), a component plugin has no skill, or a Claude hook names a script
    that is missing or not executable;
  - an OpenCode plugin is broken (opencode/<name>/ in the export and the marketplace,
    opencode-plugins/<name>/ in this repository): a plugin of the Claude catalog has none, or a
    folder names no plugin; its package.json names an export file that is missing, or its files
    leave out an export, lib/ or skills/; it carries a symlink (a git-subfolder install drops
    it); its skills are not the plugin's own (one skill named by its catalog name, or for an
    umbrella the skills of its dependencies), or a copy's frontmatter name is not its folder;
  - with --version, a Cursor manifest, an OpenCode package.json or a SKILL.md carries another
    version;
  - with --run-installers, install.sh (and install.ps1 when pwsh is installed) cannot make a
    Cursor project install from the tree: every skill, both rules, the stop hook and one
    hooks.json stop entry.

The Claude plugins are the entries of .claude-plugin/marketplace.json; a tree without that
catalog (the export) lists them as the plugins/*/ folders. A project install is modeled from
the files the installers copy (the rules and the stop hook of cursor-plugins/hawkscan/), and a
user-level install (--target ~) from the stop hook alone, because Cursor has no file-based user
rules.

What the counts assume about Cursor, from its documentation, the code of its 3.9.16 app and
live runs of its 2026.11.13 CLI, not from a live run of every case:
  - a component path that a manifest names replaces the default folder of that component;
  - any alwaysApply value that is not clearly false (false, no, off, 0) makes a router rule.
It does not count two native Cursor installs together (two Cursor catalog plugins that carry
the router, a Cursor catalog plugin and a project install, or a user-level install and either of
them): each pair loads the stop hook twice, and the router twice when both carry it. The README
documents only the user-level install and tells users to remove an older project install or
Cursor plugin first.

Usage:
  check-marketplace-layout.py [--version X.Y.Z] [--no-installers] [--run-installers] ROOT
"""
import argparse
import collections
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROUTER_SKILL = "hawkscan"
RULE_SUFFIXES = (".mdc", ".md", ".markdown")
INSTALLER_DIR = "install"
INSTALLER_FILES = ("install.sh", "install.ps1", "cursor-legacy-rules.txt")
CURSOR_MANIFEST = ".cursor-plugin/plugin.json"
CLAUDE_MANIFEST = ".claude-plugin/plugin.json"
# What Cursor reads from a plugin folder beyond its skills.
CURSOR_PARTS = (".cursor-plugin", "rules", "hooks/cursor")
# Cursor rules and hooks: no Claude-listed folder carries them.
CURSOR_RULES_AND_HOOKS = ("rules", "hooks/cursor")
# The Cursor-only hawkscan plugin: the installers copy its rules and stop hook into a project.
CURSOR_HAWKSCAN = "cursor-plugins/hawkscan"
CURSOR_HAWKSCAN_RULES = f"{CURSOR_HAWKSCAN}/rules"
CURSOR_HAWKSCAN_HOOKS = f"{CURSOR_HAWKSCAN}/hooks/cursor"
PROJECT_INSTALL = "project install"
USER_INSTALL = "user-level install"
# Claude hook events and the Cursor events they run as (Cursor 3.9.16, claude-code-types.ts).
CLAUDE_EVENTS = {
    "PreToolUse": "preToolUse", "PostToolUse": "postToolUse", "UserPromptSubmit": "beforeSubmitPrompt",
    "Stop": "stop", "SubagentStop": "subagentStop", "SessionStart": "sessionStart",
    "SessionEnd": "sessionEnd", "PreCompact": "preCompact",
}
CURSOR_ROOT_VAR = "${CURSOR_PLUGIN_ROOT}"
CLAUDE_ROOT_VAR = "${CLAUDE_PLUGIN_ROOT}"
FALSE_VALUES = {"false", "no", "off", "0", ""}
INSTALLED_RULES = ("stackhawk.mdc", "stackhawk-config.mdc")
# The OpenCode plugins: opencode/<name> in the export and the marketplace, opencode-plugins/<name>
# in this repository.
OPENCODE_ROOTS = ("opencode", "opencode-plugins")
OPENCODE_PACKAGE = "package.json"
INSTALLED_HOOK = "hooks/stackhawk-stop.sh"


def load_measure_module():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "measure-cursor-context.py")
    spec = importlib.util.spec_from_file_location("measure_cursor_context", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_probe_module():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cursor-hook-probe.py")
    spec = importlib.util.spec_from_file_location("cursor_hook_probe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MEASURE = load_measure_module()
PROBE = load_probe_module()

Rule = collections.namedtuple("Rule", "path always")
Hook = collections.namedtuple("Hook", "path event command")
Skill = collections.namedtuple("Skill", "name path")
Loaded = collections.namedtuple("Loaded", "folder manifest rules hooks skills")


class Layout:
    """One tree under check: reads its files and collects errors, each reported once."""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.errors = []
        self._loaded = {}
        self._probed = {}

    def error(self, message):
        if message not in self.errors:
            self.errors.append(message)

    def full(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def rel(self, full):
        return os.path.relpath(full, self.root).replace(os.sep, "/")

    def read_json(self, rel):
        try:
            with open(self.full(rel), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            self.error(f"missing {rel}")
        except (OSError, ValueError) as problem:
            self.error(f"{rel}: not valid JSON ({problem})")
        return None

    def frontmatter(self, full):
        with open(full, encoding="utf-8") as f:
            fields, _ = MEASURE.parse_frontmatter(f.read())
        return fields


def folder_of(source):
    """The folder a catalog source names, relative to the root; None if it leaves the root."""
    path = source.get("path") if isinstance(source, dict) else source
    if not isinstance(path, str):
        return None
    path = path.removeprefix("./").rstrip("/")
    if not path or path.startswith("/") or ".." in path.split("/"):
        return None
    return path


def component_paths(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    return None


def is_executable(full):
    return os.path.isfile(full) and os.access(full, os.X_OK)


def always_applied(value):
    """True unless alwaysApply is absent or clearly false. The frontmatter parser reads only a
    bare `true` as true; `True`, `"true"` or `true # comment` are true for a YAML reader, and a
    second router must not pass because of how it is spelled."""
    if value is None or value is False:
        return False
    if value is True:
        return True
    return str(value).split(" #")[0].strip().strip("'\"").strip().lower() not in FALSE_VALUES


# ─── How Cursor loads one plugin folder ───

def component_files(layout, folder, manifest_rel, manifest, key, default):
    """Files of one component: the paths the manifest names, else the default folder or file."""
    if key not in manifest:
        full = layout.full(f"{folder}/{default}")
        return [full] if os.path.exists(full) else []
    paths = component_paths(manifest[key])
    if paths is None:
        layout.error(f"{folder}/{manifest_rel}: {key} must be a path or a list of paths")
        return []
    found = []
    for path in paths:
        sub = folder_of(path)
        full = layout.full(f"{folder}/{sub}") if sub else None
        if not full or not os.path.exists(full):
            layout.error(f"{folder}/{manifest_rel}: {key} path {path} does not exist")
        else:
            found.append(full)
    return found


def rule_files(paths):
    files = []
    for path in paths:
        if os.path.isdir(path):
            for dirpath, _, names in sorted(os.walk(path)):
                files += [os.path.join(dirpath, n) for n in sorted(names) if n.endswith(RULE_SUFFIXES)]
        else:
            files.append(path)
    return files


def hooks_in(layout, hook_files):
    """Every hook of the hooks files, with the Cursor event it runs on: the Cursor format
    ({"hooks": {"stop": [{"command": ...}]}}) and the Claude format ({"hooks": {"Stop":
    [{"hooks": [{"command": ...}]}]}}), whose events Cursor maps to its own."""
    hooks = []
    for full in hook_files:
        data = layout.read_json(layout.rel(full)) if os.path.isfile(full) else None
        events = data.get("hooks", {}) if isinstance(data, dict) else {}
        for key, items in events.items() if isinstance(events, dict) else []:
            for item in items if isinstance(items, list) else []:
                if not isinstance(item, dict):
                    continue
                if key in CLAUDE_EVENTS:
                    for hook in item.get("hooks", []) if isinstance(item.get("hooks"), list) else []:
                        if isinstance(hook, dict):
                            hooks.append(Hook(layout.rel(full), CLAUDE_EVENTS[key], str(hook.get("command", ""))))
                else:
                    hooks.append(Hook(layout.rel(full), key, str(item.get("command", ""))))
    return hooks


def stop_hooks(plugin):
    return [hook for hook in plugin.hooks if hook.event == "stop"]


def skills_in(layout, paths):
    skills = []
    for path in paths:
        if not os.path.isdir(path):
            continue
        for name in sorted(os.listdir(path)):
            skill_md = os.path.join(path, name, "SKILL.md")
            if os.path.isfile(skill_md):
                skills.append(Skill(layout.frontmatter(skill_md).get("name") or name, layout.rel(skill_md)))
    return skills


def load_plugin(layout, folder, prefer_cursor):
    """The rules, stop hooks and skills Cursor takes from a folder. With prefer_cursor, Cursor
    reads the Cursor manifest when there is one, as its CLI does; otherwise the Claude one."""
    key = (folder, prefer_cursor)
    if key not in layout._loaded:
        manifest_rel = CURSOR_MANIFEST
        if not (prefer_cursor and os.path.isfile(layout.full(f"{folder}/{CURSOR_MANIFEST}"))):
            manifest_rel = CLAUDE_MANIFEST
        manifest = layout.read_json(f"{folder}/{manifest_rel}") or {}
        rules = [Rule(layout.rel(f), always_applied(layout.frontmatter(f).get("alwaysApply")))
                 for f in rule_files(component_files(layout, folder, manifest_rel, manifest, "rules", "rules"))]
        hooks = hooks_in(layout, component_files(layout, folder, manifest_rel, manifest, "hooks", "hooks/hooks.json"))
        skills = skills_in(layout, component_files(layout, folder, manifest_rel, manifest, "skills", "skills"))
        layout._loaded[key] = Loaded(folder, manifest_rel, rules, hooks, skills)
    return layout._loaded[key]


def probe(layout, plugin, hook, faithful_only=False):
    """The Result of running the hook as Cursor runs it (scripts/cursor-hook-probe.py): in every
    variant, or with faithful_only in the Cursor run alone. A hook that cannot run at all counts
    as acting and failing, and is an error."""
    key = (plugin.folder, hook, faithful_only)
    if key not in layout._probed:
        try:
            layout._probed[key] = PROBE.probe(layout.full(plugin.folder), hook.event, hook.command, faithful_only)
        except (OSError, subprocess.SubprocessError) as problem:
            layout.error(f"{hook.path}: cannot run its {hook.event} hook as Cursor runs it ({problem}); "
                         "the check needs /bin/sh and git")
            layout._probed[key] = PROBE.Result(True, None, "", [], "cannot run")
    return layout._probed[key]


def hook_acts(layout, plugin, hook):
    """True when the hook prints, writes a file or fails in any run of the probe."""
    return probe(layout, plugin, hook).acts


def check_native_stop_hooks(layout, label, plugin):
    """The stop hook of a native Cursor install works when Cursor runs it after a code change:
    it exits 0 and asks for the scan with a followup_message. A failing hook counts as acting,
    so without this check a broken stop hook would pass as the one stop hook of the install."""
    for hook in stop_hooks(plugin):
        result = probe(layout, plugin, hook, faithful_only=True)
        if result.exit != 0 or PROBE.followup_message(result) is None:
            detail = (result.stdout[:80] or f"exit {result.exit}").replace("\n", " ")
            layout.error(f"{label}: the stop hook {hook.path} does not work when Cursor runs it ({detail}); "
                         "after a code change it must exit 0 with a followup_message")


def acting_stop_hooks(layout, plugins):
    return [hook.path for p in plugins for hook in stop_hooks(p) if hook_acts(layout, p, hook)]


def check_scenario(layout, label, plugins, count_skills=True):
    """Errors for one install: at most one router rule and one stop hook that acts, nothing
    loaded twice. Returns the routers, the acting stop hooks and the skill names."""
    routers = [r.path for p in plugins for r in p.rules if r.always]
    hooks = acting_stop_hooks(layout, plugins)
    if len(routers) > 1:
        layout.error(f"{label}: {len(routers)} router rules ({', '.join(routers)}); "
                     "Cursor must load at most one always-applied rule")
    if len(hooks) > 1:
        layout.error(f"{label}: {len(hooks)} stop hooks act ({', '.join(hooks)}); at most one may")
    rule_names = collections.Counter(os.path.basename(r.path) for p in plugins for r in p.rules)
    skill_names = collections.Counter(s.name for p in plugins for s in p.skills)
    for kind, counts in (("rule", rule_names), ("skill", skill_names if count_skills else {})):
        for name, count in sorted(counts.items()):
            if count > 1:
                layout.error(f"{label}: {kind} {name} loads {count} times")
    return routers, hooks, set(skill_names)


# ─── The Cursor catalog ───

def check_plugin_hook_commands(layout, plugin):
    for hook in stop_hooks(plugin):
        command = hook.command.strip()
        script = command.split('"')[1] if command.startswith('"') else command.split(" ")[0]
        if not script.startswith(CURSOR_ROOT_VAR + "/"):
            layout.error(f"{hook.path}: stop command {command} does not start with {CURSOR_ROOT_VAR}; "
                         "Cursor runs plugin stop hooks from the workspace root")
            continue
        target = f"{plugin.folder}/{script[len(CURSOR_ROOT_VAR) + 1:]}"
        if not is_executable(layout.full(target)):
            layout.error(f"{hook.path}: stop command names {target}, which is missing or not executable")


def check_cursor_catalog(layout, claude_names):
    """Checks each Cursor catalog install; returns (name, folder) of each plugin it lists."""
    catalog = layout.read_json(".cursor-plugin/marketplace.json")
    if not isinstance(catalog, dict) or not isinstance(catalog.get("plugins"), list):
        if catalog is not None:
            layout.error(".cursor-plugin/marketplace.json: no plugins list")
        return []
    folders = []
    for entry in catalog["plugins"]:
        name, folder = entry.get("name"), folder_of(entry.get("source"))
        if folder is None:
            layout.error(f".cursor-plugin/marketplace.json: {name} has a source outside the tree")
            continue
        folders.append((name, folder))
        if not os.path.isfile(layout.full(f"{folder}/{CURSOR_MANIFEST}")):
            layout.error(f"missing {folder}/{CURSOR_MANIFEST} (Cursor catalog entry {name})")
            continue
        check_cursor_install(layout, name, folder)
    names = {entry.get("name") for entry in catalog["plugins"]}
    if claude_names is not None and names != set(claude_names):
        layout.error(f".cursor-plugin/marketplace.json lists {sorted(names)}; the Claude plugins are {sorted(claude_names)}")
    return folders


def check_cursor_install(layout, name, folder):
    plugin = load_plugin(layout, folder, prefer_cursor=True)
    manifest = layout.read_json(f"{folder}/{CURSOR_MANIFEST}") or {}
    if manifest.get("name") != name:
        layout.error(f"{folder}/{CURSOR_MANIFEST}: name {manifest.get('name')!r} differs from catalog name {name!r}")
    label = f"Cursor install of {name} ({folder})"
    routers, hooks, skills = check_scenario(layout, label, [plugin])
    if not skills:
        layout.error(f"{label}: loads no skill")
    if ROUTER_SKILL in skills and (len(routers) != 1 or len(hooks) != 1):
        layout.error(f"{label}: carries the {ROUTER_SKILL} skill with {len(routers)} router rules and "
                     f"{len(hooks)} stop hooks that act; expected exactly one of each")
    check_plugin_hook_commands(layout, plugin)
    check_native_stop_hooks(layout, label, plugin)


# ─── The Claude plugins ───

def claude_plugins(layout):
    """name -> folder for every plugin Claude Code installs from this tree."""
    catalog_rel = ".claude-plugin/marketplace.json"
    if os.path.isfile(layout.full(catalog_rel)):
        catalog = layout.read_json(catalog_rel) or {}
        plugins = {}
        for entry in catalog.get("plugins", []):
            folder = folder_of(entry.get("source"))
            if folder is None:
                layout.error(f"{catalog_rel}: {entry.get('name')} has a source outside the tree")
            else:
                plugins[entry.get("name")] = folder
        return plugins
    plugins = {}
    base = layout.full("plugins")
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        if os.path.isfile(os.path.join(base, name, *CLAUDE_MANIFEST.split("/"))):
            manifest = layout.read_json(f"plugins/{name}/{CLAUDE_MANIFEST}") or {}
            plugins[manifest.get("name", name)] = f"plugins/{name}"
    return plugins


def check_claude_hook_scripts(layout, folder):
    rel = f"{folder}/hooks/hooks.json"
    if not os.path.isfile(layout.full(rel)):
        return
    data = layout.read_json(rel) or {}
    for groups in (data.get("hooks") or {}).values():
        for group in groups if isinstance(groups, list) else []:
            for item in group.get("hooks", []) if isinstance(group, dict) else []:
                check_claude_command(layout, rel, folder, str(item.get("command", "")))


def check_claude_command(layout, rel, folder, command):
    parts = command.replace('"', " ").split()
    if not parts or not parts[0].startswith(CLAUDE_ROOT_VAR + "/"):
        return
    script = f"{folder}/{parts[0][len(CLAUDE_ROOT_VAR) + 1:]}"
    targets = [script]
    if os.path.basename(script) == "run-hook.cmd" and len(parts) > 1:
        targets.append(f"{os.path.dirname(script)}/{parts[1]}")
    for target in targets:
        if not is_executable(layout.full(target)):
            layout.error(f"{rel}: a Claude hook runs {target}, which is missing or not executable")


def check_claude_plugin(layout, name, folder, plugins):
    manifest = layout.read_json(f"{folder}/{CLAUDE_MANIFEST}") or {}
    if manifest.get("name") != name:
        layout.error(f"{folder}/{CLAUDE_MANIFEST}: name {manifest.get('name')!r} differs from catalog name {name!r}")
    dependencies = manifest.get("dependencies") or []
    for dependency in dependencies:
        if dependency not in plugins:
            layout.error(f"{folder}/{CLAUDE_MANIFEST}: dependency {dependency} is not a Claude plugin in this tree")
    if dependencies and os.path.exists(layout.full(f"{folder}/skills")):
        layout.error(f"{folder}: an umbrella plugin carries skills/; Claude Code would load its dependencies' skills twice")
    if not dependencies and not skills_in(layout, [layout.full(f"{folder}/skills")]):
        layout.error(f"{folder}: a Claude plugin without dependencies has no skills/*/SKILL.md")
    check_claude_hook_scripts(layout, folder)
    return dependencies


def closure(name, dependencies):
    seen, stack = [], [name]
    while stack:
        current = stack.pop()
        if current in seen or current not in dependencies:
            continue
        seen.append(current)
        stack.extend(reversed(dependencies[current]))
    return seen


def cursor_files_in(layout, folder, parts):
    found = [part for part in parts if os.path.lexists(layout.full(f"{folder}/{part}"))]
    for dirpath, _, names in sorted(os.walk(layout.full(folder))):
        found += [layout.rel(os.path.join(dirpath, n)).removeprefix(f"{folder}/")
                  for n in sorted(names) if n.endswith(".mdc")]
    return list(dict.fromkeys(found))


def check_claude_listed_folders(layout, plugins, cursor_folders):
    """A folder that the Claude catalog lists carries no Cursor rule and no Cursor hook, and a
    Cursor manifest there names neither. The Cursor app and the Cursor CLI import Claude Code
    plugins, so such a file would load next to the native Cursor install, even when no
    manifest names it. A folder that only the Claude catalog lists (the Claude hawkscan and
    wingman) carries no Cursor manifest either: their Cursor files live in the folder that
    the Cursor catalog lists."""
    for name, folder in sorted(plugins.items(), key=lambda item: item[1]):
        parts = CURSOR_RULES_AND_HOOKS if folder in cursor_folders else CURSOR_PARTS
        for part in cursor_files_in(layout, folder, parts):
            layout.error(f"{folder}/{part}: the Claude catalog lists {folder} ({name}), so it must carry no "
                         "Cursor rule or hook" + ("" if folder in cursor_folders else " and no Cursor manifest") +
                         "; Cursor imports Claude Code plugins and would load it")
        manifest_rel = f"{folder}/{CURSOR_MANIFEST}"
        if folder in cursor_folders and os.path.isfile(layout.full(manifest_rel)):
            manifest = layout.read_json(manifest_rel) or {}
            for key in ("rules", "hooks"):
                if key in manifest:
                    layout.error(f"{manifest_rel}: names {key}; the Claude catalog lists {folder} ({name}), "
                                 "so its Cursor manifest names no rules and no hooks")


def check_imported_hooks(layout, plugin, label):
    """Every hook that a Claude-listed folder registers in Cursor does nothing there."""
    for hook in plugin.hooks:
        result = probe(layout, plugin, hook)
        if result.acts:
            detail = (result.stdout[:80] or ", ".join(result.written)[:80] or f"exit {result.exit}").replace("\n", " ")
            layout.error(f"{label}: {hook.path} registers a {hook.event} hook that acts when Cursor runs it "
                         f"({result.variant}: {detail}); a Claude Code hook must do nothing in Cursor "
                         "(plugins/hawkscan/hooks/skip-under-cursor)")


def claude_installs(layout, plugins):
    """(name, member folders) of each Claude Code install: a plugin with its dependencies, and
    every plugin together."""
    dependencies = {name: check_claude_plugin(layout, name, folder, plugins) for name, folder in plugins.items()}
    installs = [(name, closure(name, dependencies)) for name in plugins]
    if len(plugins) > 1:
        installs.append(("every plugin", list(plugins)))
    return installs


READINGS = ((True, f"{CURSOR_MANIFEST} when present"), (False, CLAUDE_MANIFEST))


def check_claude_imports(layout, plugins, installs):
    for prefer_cursor, reads in READINGS:
        for name, members in installs:
            label = f"Claude Code install of {name} imported into Cursor (Cursor reads {reads})"
            loaded = [load_plugin(layout, plugins[m], prefer_cursor) for m in members]
            check_scenario(layout, label, loaded)
            for plugin in loaded:
                check_imported_hooks(layout, plugin, label)


def project_install(layout):
    """What a project install from this tree loads: the rules of cursor-plugins/hawkscan and
    the stop entry of its project hooks.json, whose script is that folder's stop.sh. None
    when the tree has no Cursor-only hawkscan (an error of the Cursor catalog check)."""
    rules_dir = layout.full(CURSOR_HAWKSCAN_RULES)
    hooks_rel = f"{CURSOR_HAWKSCAN_HOOKS}/hooks.json"
    if not os.path.isdir(rules_dir) or not os.path.isfile(layout.full(hooks_rel)):
        return None
    rules = [Rule(f"{PROJECT_INSTALL}: .cursor/rules/{os.path.basename(f)}",
                  always_applied(layout.frontmatter(f).get("alwaysApply"))) for f in rule_files([rules_dir])]
    entries = [hook for hook in hooks_in(layout, [layout.full(hooks_rel)]) if hook.event == "stop"]
    stop_script = f'"{CURSOR_ROOT_VAR}/hooks/cursor/stop.sh"'  # the installers copy it into .cursor/hooks/
    hooks = [Hook(f"{PROJECT_INSTALL}: .cursor/hooks.json", "stop", stop_script) for _ in entries]
    return Loaded(CURSOR_HAWKSCAN, PROJECT_INSTALL, rules, hooks, [Skill(ROUTER_SKILL, PROJECT_INSTALL)])


def user_install(layout):
    """What a user-level install (--target ~) from this tree loads in every project: no rule,
    because Cursor has no file-based user rules, and the stop entry that the installers merge
    into ~/.cursor/hooks.json, whose script is the stop.sh of cursor-plugins/hawkscan. None when
    the tree has no Cursor-only hawkscan."""
    project = project_install(layout)
    if project is None:
        return None
    hooks = [hook._replace(path=f"{USER_INSTALL}: ~/.cursor/hooks.json") for hook in project.hooks]
    return Loaded(CURSOR_HAWKSCAN, USER_INSTALL, [], hooks, [Skill(ROUTER_SKILL, USER_INSTALL)])


def check_combined(layout, plugins, installs, cursor_entries):
    """A Claude Code install that Cursor imports, next to one native Cursor install, loads only
    what the native install loads: no second router rule and no second stop hook that acts.
    The skills of both load; the check does not count them."""
    natives = [(f"Cursor catalog install of {name} ({folder})", load_plugin(layout, folder, prefer_cursor=True))
               for name, folder in cursor_entries if os.path.isfile(layout.full(f"{folder}/{CURSOR_MANIFEST}"))]
    for label, native in ((PROJECT_INSTALL, project_install(layout)), (USER_INSTALL, user_install(layout))):
        if native is not None:
            natives.append((label, native))
    for prefer_cursor, reads in READINGS:
        for name, members in installs:
            imported = [load_plugin(layout, plugins[m], prefer_cursor) for m in members]
            for native_label, native in natives:
                label = f"Claude Code install of {name} (Cursor reads {reads}) + {native_label}"
                routers, hooks, _ = check_scenario(layout, label, imported + [native], count_skills=False)
                native_routers = [r.path for r in native.rules if r.always]
                native_hooks = acting_stop_hooks(layout, [native])
                if ROUTER_SKILL in {s.name for s in native.skills} and \
                        (routers, hooks) != (native_routers, native_hooks):
                    layout.error(f"{label}: loads the router rules {routers} and the acting stop hooks {hooks}; "
                                 f"expected only those of the native install: {native_routers} and {native_hooks}")


# ─── The OpenCode plugins ───

def opencode_root(layout):
    """The folder of the OpenCode plugins in this tree, or None."""
    for root in OPENCODE_ROOTS:
        if os.path.isdir(layout.full(root)):
            return root
    return None


def expected_opencode_skills(layout, plugins):
    """catalog name -> the skill IDs its OpenCode plugin carries: the plugin's own, named by its
    catalog name, or for an umbrella the IDs of its dependencies."""
    expected = {}
    for name, folder in plugins.items():
        manifest = layout.read_json(f"{folder}/{CLAUDE_MANIFEST}") or {}
        expected[name] = sorted(manifest.get("dependencies") or [name])
    return expected


def check_opencode(layout, plugins, required):
    """Each plugin of the Claude catalog has a self-contained OpenCode package. Returns the
    package folders."""
    root = opencode_root(layout)
    if root is None:
        if required:
            layout.error(f"missing {OPENCODE_ROOTS[0]}/: the OpenCode plugins")
        return []
    found = sorted(n for n in os.listdir(layout.full(root)) if os.path.isdir(layout.full(f"{root}/{n}")))
    for name in sorted(set(plugins) - set(found)):
        layout.error(f"missing {root}/{name}: the OpenCode plugin of {name}")
    for name in sorted(set(found) - set(plugins)):
        layout.error(f"{root}/{name}: an OpenCode plugin that names no Claude plugin")
    expected = expected_opencode_skills(layout, plugins)
    folders = []
    for name in sorted(set(found) & set(plugins)):
        folder = f"{root}/{name}"
        folders.append(folder)
        check_opencode_package(layout, folder, expected[name])
    return folders


def check_opencode_package(layout, folder, skills):
    for dirpath, dirnames, filenames in os.walk(layout.full(folder)):
        for entry in sorted(dirnames + filenames):
            if os.path.islink(os.path.join(dirpath, entry)):
                layout.error(f"{layout.rel(os.path.join(dirpath, entry))}: a symlink; an OpenCode git-subfolder "
                             "install drops it")
    package = layout.read_json(f"{folder}/{OPENCODE_PACKAGE}")
    if not isinstance(package, dict):
        return
    exports = package.get("exports")
    files = package.get("files")
    if not isinstance(exports, dict) or not isinstance(exports.get("."), str):
        layout.error(f"{folder}/{OPENCODE_PACKAGE}: exports has no \".\" entry (the server part)")
        exports = {}
    if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
        layout.error(f"{folder}/{OPENCODE_PACKAGE}: files must be a list of paths")
        files = []
    listed = {f.removeprefix("./").rstrip("/") for f in files}
    for key, target in sorted(exports.items()):
        rel = str(target).removeprefix("./")
        if not os.path.isfile(layout.full(f"{folder}/{rel}")):
            layout.error(f"{folder}/{OPENCODE_PACKAGE}: export {key} names {target}, which is missing")
        if rel.split("/")[0] not in listed:
            layout.error(f"{folder}/{OPENCODE_PACKAGE}: files leave out the export {target}")
    for part in ("lib", "skills"):
        if part not in listed:
            layout.error(f"{folder}/{OPENCODE_PACKAGE}: files leave out {part}/")
    carried = skills_in(layout, [layout.full(f"{folder}/skills")])
    ids = sorted(os.path.basename(os.path.dirname(skill.path)) for skill in carried)
    if ids != skills:
        layout.error(f"{folder}: carries the skills {ids}, expected {skills}")
    for skill in carried:
        skill_id = os.path.basename(os.path.dirname(skill.path))
        if skill.name != skill_id:
            layout.error(f"{skill.path}: frontmatter name {skill.name!r}, expected its folder name {skill_id!r}")


# ─── Installers and versions ───

def check_installers(layout):
    for name in INSTALLER_FILES:
        rel = f"{INSTALLER_DIR}/{name}"
        full = layout.full(rel)
        if not os.path.isfile(full):
            layout.error(f"missing {rel}")
        elif name.endswith(".sh") and not is_executable(full):
            layout.error(f"{rel}: not executable")
    legacy = layout.full(f"{INSTALLER_DIR}/cursor-legacy-rules.txt")
    if os.path.isfile(legacy):
        with open(legacy, encoding="utf-8") as f:
            if not [line for line in f if line.strip() and not line.startswith("#")]:
                layout.error(f"{INSTALLER_DIR}/cursor-legacy-rules.txt: lists no rule")


def installer_commands(layout):
    """(installer, command without its target folder) for each installer in the tree; install.ps1
    only when pwsh is installed."""
    sh, ps1 = layout.full(f"{INSTALLER_DIR}/install.sh"), layout.full(f"{INSTALLER_DIR}/install.ps1")
    commands = []
    if os.path.isfile(sh):
        commands.append(("install.sh", ["bash", sh, "--platform", "cursor", "--target"]))
    if os.path.isfile(ps1) and shutil.which("pwsh"):
        commands.append(("install.ps1", ["pwsh", "-NoProfile", "-NonInteractive", "-File", ps1,
                                         "-Platform", "cursor", "-Target"]))
    return commands


def same_file(a, b):
    with open(a, "rb") as f, open(b, "rb") as g:
        return f.read() == g.read()


def plugin_skill_folders(layout):
    folders = {}
    for plugin in sorted(os.listdir(layout.full("plugins"))) if os.path.isdir(layout.full("plugins")) else []:
        skills = layout.full(f"plugins/{plugin}/skills")
        for name in sorted(os.listdir(skills)) if os.path.isdir(skills) else []:
            folders.setdefault(name, []).append(os.path.join(skills, name))
    return folders


def tree_files(root):
    found = {}
    for dirpath, _, names in os.walk(root):
        for name in names:
            full = os.path.join(dirpath, name)
            with open(full, "rb") as f:
                found[os.path.relpath(full, root)] = f.read()
    return found


def check_installed(layout, label, dot_cursor):
    """What a Cursor project install from this tree must hold."""
    rules = layout.full(CURSOR_HAWKSCAN_RULES)
    for name in INSTALLED_RULES:
        installed = os.path.join(dot_cursor, "rules", name)
        if not os.path.isfile(installed) or not same_file(installed, os.path.join(rules, name)):
            layout.error(f"{label}: the install has no rules/{name} from {CURSOR_HAWKSCAN_RULES}/")
    hook = os.path.join(dot_cursor, *INSTALLED_HOOK.split("/"))
    if not is_executable(hook) or not same_file(hook, layout.full(f"{CURSOR_HAWKSCAN_HOOKS}/stop.sh")):
        layout.error(f"{label}: the install has no executable {INSTALLED_HOOK} from {CURSOR_HAWKSCAN_HOOKS}/")
    try:
        with open(os.path.join(dot_cursor, "hooks.json"), encoding="utf-8") as f:
            stops = json.load(f)["hooks"]["stop"]
    except (OSError, ValueError, KeyError, TypeError):
        stops = []
    if len(stops) != 1:
        layout.error(f"{label}: the install's hooks.json has {len(stops)} stop entries, expected one")
    installed = sorted(os.listdir(os.path.join(dot_cursor, "skills"))) if os.path.isdir(os.path.join(dot_cursor, "skills")) else []
    if not installed:
        layout.error(f"{label}: the install has no skill")
    sources = plugin_skill_folders(layout)
    for name in installed:
        files = tree_files(os.path.join(dot_cursor, "skills", name))
        if not any(tree_files(source) == files for source in sources.get(name, [])):
            layout.error(f"{label}: the installed skill {name} is not a copy of plugins/*/skills/{name}")


def check_installers_run(layout):
    """Runs each installer into a scratch project with a scratch HOME and checks the result."""
    for name, command in installer_commands(layout):
        label = f"{INSTALLER_DIR}/{name}"
        with tempfile.TemporaryDirectory(prefix="check-install-") as scratch:
            home, project = os.path.join(scratch, "home"), os.path.join(scratch, "project")
            os.makedirs(home)
            os.makedirs(project)
            env = {k: v for k, v in os.environ.items() if not k.startswith("CURSOR_")}
            env["HOME"] = home
            proc = subprocess.run(command + [project], env=env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=300, check=False)
            if proc.returncode != 0:
                output = " ".join((proc.stderr or proc.stdout).split())
                layout.error(f"{label}: a Cursor project install from this tree failed: {output}")
            else:
                check_installed(layout, label, os.path.join(project, ".cursor"))


def check_versions(layout, version, folders):
    for folder in sorted(set(folders)):
        for manifest_rel in (f"{folder}/{CURSOR_MANIFEST}", f"{folder}/{OPENCODE_PACKAGE}"):
            if os.path.isfile(layout.full(manifest_rel)):
                found = (layout.read_json(manifest_rel) or {}).get("version")
                if found != version:
                    layout.error(f"{manifest_rel}: version {found!r}, expected {version}")
        for dirpath, _, names in sorted(os.walk(layout.full(folder))):
            if "SKILL.md" in names:
                full = os.path.join(dirpath, "SKILL.md")
                found = layout.frontmatter(full).get("version")
                if found != version:
                    layout.error(f"{layout.rel(full)}: version {found!r}, expected {version}")


def check(root, version=None, require_installers=True, run_installers=False):
    """Every error found in the tree at root; an empty list means it may be published."""
    layout = Layout(root)
    plugins = claude_plugins(layout)
    if not plugins:
        layout.error("no Claude plugins: neither .claude-plugin/marketplace.json nor plugins/*/.claude-plugin/plugin.json")
    cursor_entries = check_cursor_catalog(layout, plugins or None)
    cursor_folders = [folder for _, folder in cursor_entries]
    check_claude_listed_folders(layout, plugins, set(cursor_folders))
    installs = claude_installs(layout, plugins)
    check_claude_imports(layout, plugins, installs)
    check_combined(layout, plugins, installs, cursor_entries)
    for label, native in ((PROJECT_INSTALL, project_install(layout)), (USER_INSTALL, user_install(layout))):
        if native is not None:
            check_native_stop_hooks(layout, label, native)
    opencode_folders = check_opencode(layout, plugins, required=require_installers)
    if require_installers:
        check_installers(layout)
    if run_installers:
        check_installers_run(layout)
    if version is not None:
        check_versions(layout, version, cursor_folders + list(plugins.values()) + opencode_folders)
    return layout.errors


def main():
    parser = argparse.ArgumentParser(description="Check a marketplace tree before it is published.")
    parser.add_argument("root", help="the export or the marketplace checkout")
    parser.add_argument("--version", help="the release version every Cursor manifest and SKILL.md must carry")
    parser.add_argument("--no-installers", action="store_true", help="do not require install/ (a source checkout)")
    parser.add_argument("--run-installers", action="store_true",
                        help="also run install/install.sh (and install.ps1 with pwsh) into a scratch project")
    args = parser.parse_args()
    if not os.path.isdir(args.root):
        print(f"ERROR: {args.root} is not a directory", file=sys.stderr)
        return 1
    errors = check(args.root, version=args.version, require_installers=not args.no_installers,
                   run_installers=args.run_installers)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"FAILED: {len(errors)} problem(s) in {args.root}", file=sys.stderr)
        return 1
    print(f"OK: {args.root}: at most one router rule and one acting stop hook in each checked install "
          "(a Claude Code install next to one native Cursor install too), no Claude Code hook acts in "
          "Cursor, and every Cursor distribution file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
