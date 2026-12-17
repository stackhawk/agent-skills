"""The OpenCode plugins: packages generated per catalog plugin, never committed.

OpenCode 2.x installs a plugin from a git subfolder of the marketplace and drops a symlink that
leaves it, so each package is self-contained: its server entry, its TUI entry where there is
one, the plugin library and copies of its skills. `scripts/generate-opencode-plugins.py --dest
DIR` writes them from opencode-src/ and plugins/*/skills/; the marketplace export publishes them.
"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COPIED = (".claude-plugin", "plugins", "opencode-src", "scripts/generate-opencode-plugins.py")
WINGMAN_SKILLS = ["hawkscan", "stackhawk-api", "stackhawk-data-seed", "stackhawk-optimize"]


def catalog_names():
    with open(os.path.join(REPO_ROOT, ".claude-plugin", "marketplace.json")) as f:
        return [p["name"] for p in json.load(f)["plugins"]]


def frontmatter_field(text, key):
    match = re.match(r"---\n(.*?)\n---", text, re.DOTALL)
    found = re.search(rf"^{key}:[ \t]*(.*)$", match.group(1), re.MULTILINE)
    return found.group(1).strip()


def run(root, dest, *args):
    return subprocess.run([sys.executable, os.path.join(root, "scripts", "generate-opencode-plugins.py"),
                           "--root", str(root), "--dest", str(dest), *args], capture_output=True, text=True, check=False)


def copy_sources(target):
    for rel in COPIED:
        source, path = os.path.join(REPO_ROOT, rel), target / rel
        if os.path.isdir(source):
            shutil.copytree(source, path, symlinks=True,
                            ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, path)
    return target


@pytest.fixture
def tree(tmp_path):
    """A copy of what the generator reads."""
    return copy_sources(tmp_path / "repo")


@pytest.fixture(scope="module")
def packages(tmp_path_factory):
    """The packages of this checkout."""
    dest = tmp_path_factory.mktemp("packages") / "opencode"
    proc = run(REPO_ROOT, dest)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return dest


def test_no_generated_package_is_committed():
    tracked = subprocess.run(["git", "-C", REPO_ROOT, "ls-files", "opencode-plugins"], capture_output=True,
                             text=True, check=True).stdout
    assert tracked == ""


def test_one_package_per_catalog_plugin(packages):
    assert sorted(os.listdir(packages)) == sorted(catalog_names())


@pytest.mark.parametrize("name", catalog_names())
def test_each_package_is_self_contained(packages, name):
    folder = packages / name
    with open(folder / "package.json") as f:
        package = json.load(f)
    assert package["name"] == f"@stackhawk/opencode-{name}"
    assert package["type"] == "module"
    assert "dependencies" not in package and "peerDependencies" not in package
    for target in package["exports"].values():
        assert os.path.isfile(folder / target.removeprefix("./"))
    assert {"lib", "skills"} <= set(package["files"])
    for dirpath, dirnames, filenames in os.walk(folder):
        for entry in dirnames + filenames:
            assert not os.path.islink(os.path.join(dirpath, entry))
    for entry in ("server.ts", "tui.ts"):
        if os.path.isfile(folder / entry):
            assert "../" not in (folder / entry).read_text()


@pytest.mark.parametrize("name", catalog_names())
def test_each_readme_gives_the_marketplace_install_command(packages, name):
    readme = (packages / name / "README.md").read_text()
    assert f'opencode plugin add "github:stackhawk/agent-skills-marketplace#main::path:opencode/{name}"' in readme
    assert "not published" not in readme


def test_skills_are_named_by_catalog_name_and_carry_the_tree_version(packages):
    expected = {name: [name] for name in catalog_names() if name != "wingman"}
    expected["wingman"] = WINGMAN_SKILLS
    for name, skills in expected.items():
        skills_dir = packages / name / "skills"
        assert sorted(os.listdir(skills_dir)) == sorted(skills)
        for skill in skills:
            text = (skills_dir / skill / "SKILL.md").read_text()
            assert frontmatter_field(text, "name") == skill
            assert frontmatter_field(text, "version") == "0.0.0-dev"


def test_only_the_hawkscan_packages_have_a_tui_part(packages):
    for name in catalog_names():
        with open(packages / name / "package.json") as f:
            exports = json.load(f)["exports"]
        assert ("./tui" in exports) == (name in ("hawkscan", "wingman")), name


def test_a_destination_with_files_is_refused(tmp_path):
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "x").write_text("x\n")
    proc = run(REPO_ROOT, tmp_path / "taken")
    assert proc.returncode == 1 and "is not empty" in proc.stderr


def test_a_source_change_reaches_every_package(tree, tmp_path):
    lib = tree / "opencode-src" / "lib" / "claims.ts"
    lib.write_text(lib.read_text() + "// changed\n")
    proc = run(tree, tmp_path / "out")
    assert proc.returncode == 0, proc.stderr
    for name in catalog_names():
        assert (tmp_path / "out" / name / "lib" / "claims.ts").read_text() == lib.read_text(), name


def test_a_symlink_in_a_source_is_an_error(tree, tmp_path):
    os.symlink("../skills", tree / "opencode-src" / "lib" / "linked")
    proc = run(tree, tmp_path / "out")
    assert proc.returncode == 1
    assert "a symlink" in proc.stderr


def test_a_catalog_plugin_without_an_entry_is_an_error(tree, tmp_path):
    os.remove(tree / "opencode-src" / "plugins" / "stackhawk-api.ts")
    proc = run(tree, tmp_path / "out")
    assert proc.returncode == 1
    assert "opencode-src/plugins/stackhawk-api.ts: missing" in proc.stderr


def test_an_entry_may_import_only_from_lib(tree, tmp_path):
    entry = tree / "opencode-src" / "plugins" / "hawkscan.ts"
    entry.write_text(entry.read_text() + 'import "../test/helpers.ts"\n')
    proc = run(tree, tmp_path / "out")
    assert proc.returncode == 1
    assert "imports from ../ outside ../lib/" in proc.stderr


def test_a_stamped_version_reaches_the_package_and_its_skills(tree, tmp_path):
    for skill in (tree / "plugins").glob("*/skills/*/SKILL.md"):
        skill.write_text(skill.read_text().replace("version: 0.0.0-dev", "version: 9.9.9", 1))
    proc = run(tree, tmp_path / "out")
    assert proc.returncode == 0, proc.stderr
    with open(tmp_path / "out" / "stackhawk-api" / "package.json") as f:
        assert json.load(f)["version"] == "9.9.9"
    copied = (tmp_path / "out" / "stackhawk-api" / "skills" / "stackhawk-api" / "SKILL.md").read_text()
    assert frontmatter_field(copied, "version") == "9.9.9"


def test_mixed_skill_versions_in_a_bundle_are_an_error(tree, tmp_path):
    skill = tree / "plugins" / "api" / "skills" / "api" / "SKILL.md"
    skill.write_text(skill.read_text().replace("version: 0.0.0-dev", "version: 9.9.9", 1))
    proc = run(tree, tmp_path / "out")
    assert proc.returncode == 1
    assert "wingman: its skills carry versions" in proc.stderr
