"""The OpenCode plugins: generated packages in opencode-plugins/, one per catalog plugin.

OpenCode 2.x installs a plugin from a git subfolder of the marketplace and drops a symlink that
leaves it, so each package is self-contained: its server entry, its TUI entry where there is
one, the plugin library and copies of its skills. `scripts/generate-opencode-plugins.py` writes
them from opencode-src/ and plugins/*/skills/; --check fails when a committed file differs.
"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GENERATOR = os.path.join(REPO_ROOT, "scripts", "generate-opencode-plugins.py")
OUTPUT = "opencode-plugins"
COPIED = (".claude-plugin", "plugins", "opencode-src", OUTPUT, "scripts/generate-opencode-plugins.py")
WINGMAN_SKILLS = ["hawkscan", "stackhawk-api", "stackhawk-data-seed", "stackhawk-optimize"]


def catalog_names():
    with open(os.path.join(REPO_ROOT, ".claude-plugin", "marketplace.json")) as f:
        return [p["name"] for p in json.load(f)["plugins"]]


def frontmatter_field(text, key):
    match = re.match(r"---\n(.*?)\n---", text, re.DOTALL)
    found = re.search(rf"^{key}:[ \t]*(.*)$", match.group(1), re.MULTILINE)
    return found.group(1).strip()


def run(root, *args):
    return subprocess.run([sys.executable, os.path.join(root, "scripts", "generate-opencode-plugins.py"),
                           "--root", str(root), *args], capture_output=True, text=True, check=False)


@pytest.fixture
def tree(tmp_path):
    """A copy of what the generator reads and writes."""
    for rel in COPIED:
        source, target = os.path.join(REPO_ROOT, rel), tmp_path / rel
        if os.path.isdir(source):
            shutil.copytree(source, target, symlinks=True,
                            ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    return tmp_path


def test_the_committed_packages_are_up_to_date():
    proc = subprocess.run([sys.executable, GENERATOR, "--check"], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_one_package_per_catalog_plugin():
    assert sorted(os.listdir(os.path.join(REPO_ROOT, OUTPUT))) == sorted(catalog_names())


@pytest.mark.parametrize("name", catalog_names())
def test_each_package_is_self_contained(name):
    folder = os.path.join(REPO_ROOT, OUTPUT, name)
    with open(os.path.join(folder, "package.json")) as f:
        package = json.load(f)
    assert package["name"] == f"@stackhawk/opencode-{name}"
    assert package["type"] == "module"
    assert "dependencies" not in package and "peerDependencies" not in package
    for target in package["exports"].values():
        assert os.path.isfile(os.path.join(folder, target.removeprefix("./")))
    assert {"lib", "skills"} <= set(package["files"])
    for dirpath, dirnames, filenames in os.walk(folder):
        for entry in dirnames + filenames:
            assert not os.path.islink(os.path.join(dirpath, entry))
    for entry in ("server.ts", "tui.ts"):
        if os.path.isfile(os.path.join(folder, entry)):
            with open(os.path.join(folder, entry)) as f:
                assert "../" not in f.read()


def test_skills_are_named_by_catalog_name_and_carry_the_tree_version():
    expected = {name: [name] for name in catalog_names() if name != "wingman"}
    expected["wingman"] = WINGMAN_SKILLS
    for name, skills in expected.items():
        skills_dir = os.path.join(REPO_ROOT, OUTPUT, name, "skills")
        assert sorted(os.listdir(skills_dir)) == sorted(skills)
        for skill in skills:
            with open(os.path.join(skills_dir, skill, "SKILL.md")) as f:
                text = f.read()
            assert frontmatter_field(text, "name") == skill
            assert frontmatter_field(text, "version") == "0.0.0-dev"


def test_only_the_hawkscan_packages_have_a_tui_part():
    for name in catalog_names():
        with open(os.path.join(REPO_ROOT, OUTPUT, name, "package.json")) as f:
            exports = json.load(f)["exports"]
        assert ("./tui" in exports) == (name in ("hawkscan", "wingman")), name


def test_a_hand_edit_fails_the_check_and_a_write_restores_it(tree):
    target = tree / OUTPUT / "hawkscan" / "lib" / "skills.ts"
    target.write_text(target.read_text() + "// edited\n")
    proc = run(tree, "--check")
    assert proc.returncode == 1
    assert "opencode-plugins/hawkscan/lib/skills.ts (content)" in proc.stdout
    assert run(tree).returncode == 0
    assert run(tree, "--check").returncode == 0


def test_a_stale_file_fails_the_check_and_a_write_removes_it(tree):
    (tree / OUTPUT / "wingman" / "extra.txt").write_text("x\n")
    proc = run(tree, "--check")
    assert proc.returncode == 1 and "opencode-plugins/wingman/extra.txt (stale)" in proc.stdout
    assert run(tree).returncode == 0
    assert not (tree / OUTPUT / "wingman" / "extra.txt").exists()


def test_a_source_change_reaches_every_package(tree):
    lib = tree / "opencode-src" / "lib" / "claims.ts"
    lib.write_text(lib.read_text() + "// changed\n")
    proc = run(tree, "--check")
    assert proc.returncode == 1
    for name in catalog_names():
        assert f"opencode-plugins/{name}/lib/claims.ts (content)" in proc.stdout


def test_a_symlink_in_a_package_is_an_error(tree):
    os.symlink("../skills", tree / OUTPUT / "hawkscan" / "lib" / "linked")
    proc = run(tree, "--check")
    assert proc.returncode == 1
    assert "a symlink" in proc.stderr


def test_a_catalog_plugin_without_an_entry_is_an_error(tree):
    os.remove(tree / "opencode-src" / "plugins" / "stackhawk-api.ts")
    proc = run(tree, "--check")
    assert proc.returncode == 1
    assert "opencode-src/plugins/stackhawk-api.ts: missing" in proc.stderr


def test_an_entry_may_import_only_from_lib(tree):
    entry = tree / "opencode-src" / "plugins" / "hawkscan.ts"
    entry.write_text(entry.read_text() + 'import "../test/helpers.ts"\n')
    proc = run(tree, "--check")
    assert proc.returncode == 1
    assert "imports from ../ outside ../lib/" in proc.stderr


def test_a_stamped_version_reaches_the_package_and_its_skills(tree):
    for skill in (tree / "plugins").glob("*/skills/*/SKILL.md"):
        skill.write_text(skill.read_text().replace("version: 0.0.0-dev", "version: 9.9.9", 1))
    proc = run(tree)
    assert proc.returncode == 0, proc.stderr
    with open(tree / OUTPUT / "stackhawk-api" / "package.json") as f:
        assert json.load(f)["version"] == "9.9.9"
    copied = (tree / OUTPUT / "stackhawk-api" / "skills" / "stackhawk-api" / "SKILL.md").read_text()
    assert frontmatter_field(copied, "version") == "9.9.9"


def test_mixed_skill_versions_in_a_bundle_are_an_error(tree):
    skill = tree / "plugins" / "api" / "skills" / "api" / "SKILL.md"
    skill.write_text(skill.read_text().replace("version: 0.0.0-dev", "version: 9.9.9", 1))
    proc = run(tree)
    assert proc.returncode == 1
    assert "wingman: its skills carry versions" in proc.stderr
