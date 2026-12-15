#!/usr/bin/env bash
# Generates the bundled copies of wingman's four dependency skills, so GitHub
# Copilot, Codex and Cursor (none installs plugin dependencies) get the full
# skill set from one wingman install:
#
#   plugins/wingman/copilot-skills/  for Copilot and Codex. The Claude and Codex
#                                    catalogs list plugins/wingman. The script
#                                    also points the Codex manifest's "skills"
#                                    field here.
#   cursor-plugins/wingman/skills/   for the Cursor-only wingman plugin. Only the
#                                    Cursor catalog lists cursor-plugins/wingman.
#
# It also writes cursor-plugins/hawkscan/skills/, the skills of plugins/hawkscan for the
# Cursor-only hawkscan plugin (only the Cursor catalog lists cursor-plugins/hawkscan), so
# every skill copy of a Cursor-only plugin comes from this script, after the version stamp.
#
# Last, it runs scripts/generate-opencode-plugins.py, which writes opencode-plugins/ (each
# package.json and its skill copies), so this one command regenerates every generated copy of a
# skill.
#
# One run writes the same bytes to both wingman copies, so they cannot drift apart;
# scripts/generate-cursor-adapter.py --check and scripts/test-wingman-skills.sh
# fail when they differ. The marketplace bundle (scripts/export-marketplace.py)
# keeps one copy, copilot-skills/, for all three platforms.
#
# Claude Code resolves wingman's "dependencies" field instead and never reads
# either copy. The Claude-listed copy is deliberately NOT named skills/ - Claude
# Code always scans skills/, which would load every skill twice.
#
# Run AFTER scripts/bump-version.sh so copied frontmatter carries the new version.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

DEST="plugins/wingman/copilot-skills"
CURSOR_DEST="cursor-plugins/wingman/skills"

# source_path|generated_dir_name  (generated name = marketplace plugin name)
MAPPINGS=(
  "plugins/hawkscan/skills/hawkscan|hawkscan"
  "plugins/api/skills/api|stackhawk-api"
  "plugins/stackhawk-data-seed/skills/stackhawk-data-seed|stackhawk-data-seed"
  "plugins/optimize/skills/optimize|stackhawk-optimize"
)

# Validate all sources exist BEFORE destroying anything — a missing source
# must not leave the bundle half-deleted with no README.md.
for entry in "${MAPPINGS[@]}"; do
  src="${entry%%|*}"
  if [ ! -f "${src}/SKILL.md" ]; then
    echo "ERROR: source not found: ${src}/SKILL.md" >&2
    exit 1
  fi
done

# Full rebuild so files deleted from source do not linger.
rm -rf "$DEST"
mkdir -p "$DEST"

for entry in "${MAPPINGS[@]}"; do
  src="${entry%%|*}"
  name="${entry##*|}"
  # -L dereferences symlinks: this repo reaches skills through symlinks, and the
  # marketplace extracts only the plugins/wingman subdir, so links would dangle.
  cp -RL "$src" "${DEST}/${name}"

  # Namespace the skill name in the BUNDLED COPY ONLY, so Copilot users see
  # `stackhawk-api` / `stackhawk-optimize` instead of the generic `api` /
  # `optimize`. The source skills keep their current names, so Claude Code,
  # Codex, Cursor, Gemini, and OpenCode are untouched — renaming those is
  # breaking and ships separately.
  #
  # Note: a per-plugin Copilot install (`copilot plugin install
  # stackhawk-api@stackhawk`) reads the SOURCE skill, so it still shows the
  # generic name. Only the wingman bundle is namespaced here.
  src_name="$(grep -m1 '^name:' "${DEST}/${name}/SKILL.md" | sed 's/^name: *//')"
  if [ "$src_name" != "$name" ]; then
    # Rewrite only the first `name:` line (frontmatter); skill bodies contain
    # YAML examples with their own name: keys that must not be touched.
    perl -0pi -e "s/^name: .*$/name: ${name}/m" "${DEST}/${name}/SKILL.md"
    rewritten="$(grep -m1 '^name:' "${DEST}/${name}/SKILL.md" | sed 's/^name: *//')"
    if [ "$rewritten" != "$name" ]; then
      echo "ERROR: failed to rewrite name in ${DEST}/${name}/SKILL.md" >&2
      exit 1
    fi
    echo "Generated: ${DEST}/${name} (name: ${src_name} -> ${name})"
  else
    echo "Generated: ${DEST}/${name}"
  fi
done

cat > "${DEST}/README.md" << 'EOF'
# GENERATED — do not edit

Produced by `scripts/generate-wingman-skills.sh`. Edit the source skills under
`plugins/*/skills/*/` and regenerate.

These are bundled copies of wingman's four dependency skills, present so GitHub
Copilot, Codex and Cursor get the full set from one wingman install. None of
them installs plugin dependencies. The Copilot and Codex manifests of this
plugin point their `skills` field here. In the stackhawk/agent-skills source,
the Cursor-only wingman plugin carries an identical copy in its own `skills/`;
the marketplace bundle gives Cursor this folder instead.
Claude Code resolves wingman's `dependencies` field and ignores this directory.

This directory is intentionally NOT named `skills/`: Claude Code always scans a
plugin's `skills/` directory, which would load every skill twice.
EOF

# Codex ignores the "dependencies" field, so without this key wingman loads no
# skills in Codex. Write JSON the same way bump-version.sh does, so the two
# scripts never fight over formatting.
CODEX_MANIFEST="plugins/wingman/.codex-plugin/plugin.json"
python3 - "$CODEX_MANIFEST" << 'PY'
import json
import sys

path = sys.argv[1]
with open(path) as f:
    data = json.load(f)
data["skills"] = "./copilot-skills/"
with open(path, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
PY
echo "Updated: ${CODEX_MANIFEST} (skills: ./copilot-skills/)"

# The Cursor-only wingman plugin gets the same skill folders, byte for byte. The
# rest of cursor-plugins/wingman/ comes from scripts/generate-cursor-adapter.py.
rm -rf "$CURSOR_DEST"
mkdir -p "$CURSOR_DEST"
for entry in "${MAPPINGS[@]}"; do
  name="${entry##*|}"
  cp -R "${DEST}/${name}" "${CURSOR_DEST}/${name}"
done
echo "Generated: ${CURSOR_DEST} (copies of ${DEST})"

# The Cursor-only hawkscan plugin gets the skills of plugins/hawkscan, byte for byte. The rest
# of cursor-plugins/hawkscan/ comes from scripts/generate-cursor-adapter.py.
HAWKSCAN_SKILLS="plugins/hawkscan/skills"
HAWKSCAN_CURSOR_DEST="cursor-plugins/hawkscan/skills"
rm -rf "$HAWKSCAN_CURSOR_DEST"
mkdir -p "$HAWKSCAN_CURSOR_DEST"
for src in "${HAWKSCAN_SKILLS}"/*/; do
  cp -RL "${src%/}" "${HAWKSCAN_CURSOR_DEST}/$(basename "$src")"
done
echo "Generated: ${HAWKSCAN_CURSOR_DEST} (copies of ${HAWKSCAN_SKILLS})"

# The OpenCode plugins carry copies of the skills too, so a skill edit must regenerate them.
python3 scripts/generate-opencode-plugins.py

echo "Done. Generated ${#MAPPINGS[@]} skill(s) into ${DEST} and ${CURSOR_DEST}, ${HAWKSCAN_CURSOR_DEST}, and opencode-plugins/"
