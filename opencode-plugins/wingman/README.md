# GENERATED - do not edit

The StackHawk `wingman` plugin for OpenCode 2.x: the hawkscan, stackhawk-api, stackhawk-data-seed, stackhawk-optimize skills, with the hawkscan autonomy hooks.

It is not published to the marketplace yet; that ships in a later change. To try it (OpenCode
2.x; check with `opencode --version`), copy this folder into a project's `.opencode/plugins/`.
Remove StackHawk skill copies in `.opencode/skills/` and `.agents/skills/` first, so they do
not shadow the plugin's:

```bash
mkdir -p .opencode/plugins
cp -R agent-skills/opencode-plugins/wingman .opencode/plugins/
```

`scripts/generate-opencode-plugins.py` writes this folder from `opencode-src/` and the skills
under `plugins/`. Edit those and run the script.
