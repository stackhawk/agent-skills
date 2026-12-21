# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- OpenCode plugins (not yet published): one OpenCode 2.x plugin per marketplace plugin plus the `wingman` bundle, generated into `opencode-plugins/` from `opencode-src/` by `scripts/generate-opencode-plugins.py`. Each registers its skills; `hawkscan` and `wingman` also add the hawkscan session context, a one-time prompt to scan after a commit, and a TUI warning toast when the agent finishes with code changed and no scan (display-only; it never starts a turn). The packages carry the release version. CI type-checks and unit-tests the sources and loads every package in a pinned OpenCode; `marketplace-install-verify.yml` has an `opencode` job (`plugin add` from a local fixture). The marketplace export stays format 2: publishing the plugins to the marketplace ships in a later change. Session telemetry is written by the plugin code but off (`TELEMETRY_ENABLED = false`).
- `hawkscan`: `references/scan-policy.md` — the first scan is one broad detected-stack policy run to completion; when several full scans run, the broadest runs last (the last completed scan is the result); follow-up full scans prune tech flags or fix auth/spec rather than raising strength across all plugins; a named org policy attaches only via `app.scanPolicy.name`; hand-built policy traps (`STRENGTH_LOW`/`THRESHOLD_LOW` are protobuf zero values and are silently dropped; stripping `pluginType` drops every passive rule); a short note that tech flags must match the detected stack before the first scan (a new app has every flag enabled, which lengthens the scan with no coverage gain), pointing to Phase 0c and the tech-flags and platform-model references for the commands.
- `hawkscan`: `references/input-vectors.md` — HAR seed (`hawk.spider.har`) for `application/xml` and other non-JSON bodies (the OpenAPI request builder emits JSON for XML operations, which 500s and blocks XXE), `app.openApiConf.customVariables` scoped per resource with the field-name collision caveat, and the rule that active injection rules need a reachable sink.
- `hawkscan`: auth guidance now warns that an `app.authentication.profiles` block **without** `--profile-scan-mode=primary-full` runs only the hidden `BUSINESS_LOGIC` preset (BOLA/BFLA, 2 plugins, 0 general findings) — configure one user, or profiles plus that mode when BOLA/BFLA coverage is the goal and the installed hawk has the flag (builds without it must not use profiles) — and to scan as a non-privileged user or pinned token because an admin scan can mutate its own login.
- `hawkscan`: memory and crash-detection guidance — `--hawk-mem` default (9g), the SIGABRT heap-exhaustion symptom, never shortening `hawk.scan.maxRuleDurationMinutes` to fit memory (it truncates injection rules), and `hawk.scan.crashDetection.action: WARN` for endpoints that block on DNS or shell out.
- `stackhawk-api`: names the 10-plugin cap of `hawk op scan get --detail full` and points at the `hawk scan --json-output` file as the complete list.
- `skill-authoring` skill: changelog update guidance — documents when and how to add CHANGELOG entries for every substantive skill change
- `wingman` umbrella plugin: `/plugin install wingman@stackhawk` installs the default skill set.
- `skills` CLI support: `npx skills add stackhawk/agent-skills-marketplace --all` installs the current GA release for any agent the CLI detects, and `npx skills update` moves to the next release. The CLI discovers SKILL.md files only and ignores marketplace.json, so `release.yml` now vendors the five public skills (`hawkscan`, `stackhawk-api`, `hawkscan-ci`, `stackhawk-data-seed`, `stackhawk-optimize`; namespaced like the wingman Copilot bundle) into the marketplace repo's `skills/` via the new `scripts/generate-marketplace-skills.py`. Previously `npx skills add stackhawk/agent-skills-marketplace` found nothing and `npx skills add stackhawk/agent-skills` installed unversioned `main` plus the maintainer-only `skill-authoring` skill. A `skills-cli` job in `marketplace-install-verify.yml` checks the vendored output.

### Fixed
- `optimize` and `hawkscan` never detected a missing `WRITE_POLICY`: the preflight probed with `hawk op policy create --dry-run`, which returns before any API call and so passed even for a Member, who then hit the platform's refusal mid-run. The probe is now reactive: only a real `policy create` refused with `Access denied` / an unauthorized-feature error means no `WRITE_POLICY`, with no retry and no other policy route, and optimize degrades to recommend-only (policy JSON written to a file plus a ready-to-paste admin hand-off). A refused `policy delete` (stale trial orphan, Promote, Discard, failure cleanup) means only no `DELETE_POLICY`, e.g. a Team Admin: the run continues and the user is told which trial policy remains and given the exact `hawk op policy delete --name <NAME> --yes` for an Owner or Admin. `hawkscan` `references/scan-policy.md` adds a "No WRITE_POLICY (Member / View Only)" ladder: tech flags, `app.excludePaths`, a stuck-rule `hawk.scan.maxRuleDurationMinutes`, an existing org policy with `excludePluginIds` only for a plugin that is slow or noisy and finds nothing (verified with `hawk op policy list`, disclosed in the summary, never to clear an open finding), then the admin hand-off. `references/false-positives.md` no longer recommends `hawk.scan.excludePlugins`, a key hawk ignores and `hawk validate config` accepts; plugin exclusion goes through `app.scanPolicy.excludePluginIds` on a named policy.
- `hawkscan` Phase 0a never linked the app to its repo: it matched the local remote against `repo.url`, a field `hawk op repo list` never emits, so every run fell through to the `git_origin` tag. It now runs `hawk op repo link --repo <bare-name> --app-id <id>` (server-side name lookup, additive link; HawkScan 6.7.4 / hawkop 0.13.0 or later). On "No repository found matching" it keeps the `git_origin` tag fallback. hawk older than 6.7.4 skips linking with a one-line upgrade note and uses the tag. No time box: the lookup is one search, not a walk of every repo. `references/repo-linking.md` now documents that `--app-name` links an existing app only and never creates one, and that `link` is an additive server-side update; the `frameworkNames` hint is gone from `references/tech-flags.md` because the CLI never returns it. Agents also ran `hawk op repo list` against an org with 126,909 repos while linking and hung for minutes, so the "List ASM repos" row and the `repo list` output-shape section are gone from the skill, a rule says never to list repos to find one, and on "Ambiguous" the skill links the matching candidate with `--repo-id` when the error lists any; otherwise it ignores the error's `repo list` hint, falls back to the `git_origin` tag, and every `git_origin` fallback points the user to the StackHawk UI. `stackhawk-api` keeps its `hawk op repo list` row, now marked for browsing only (slow in large orgs, never to find a repo to link). New eval `hw-23` fails any run that executes `hawk op repo list` or names it among the commands it would run.
- `hawkscan` app creation failed for users on two or more teams without the team-write permission: since the platform began requiring a team in that case, `hawk create app` without `--team-id` returns HTTP 400 naming `teamId` and creates no app, and the skill never sent one (ENG-1456). Step 1c now runs `hawk op team list --format json` (the teams the caller can put the app on: their own teams, or every org team with the READ_ALL_APPLICATIONS permission) before creating. With 0 or 1 team it creates without `--team-id` as before (the platform puts the app on a creator's only team). With two or more it asks which team, also offering "Don't pick a team (you'll get your only team if you're on exactly one; otherwise the app has no team and the whole org can see it)", and passes `--team-id` for the chosen one; a headless run creates without a team as before, so keys with the team-write permission keep working. On the `teamId` 400 an interactive run explains and asks again without the "Don't pick a team" option, and a headless run stops and reports the choices instead of guessing. After creating, the skill reads the team back (the passed team, or `hawk op team get` for a single listed team) before announcing it, and when the team is unknown it never claims the whole org can see the app. "Invalid team ID provided" is explained and asked about, never retried blindly; if the team list itself fails (for example a scan-only key), the app is created without a team and a `teamId` 400 asks the user for a team ID. Details are in `references/platform-model.md` ("Choosing a team for a new App") and `references/cli-reference.md`.
- `hawkscan` agent attribution read environment variables Claude Code does not set. The detection block in `references/agent-detection.md` tested `CLAUDE_CODE`, so Claude Code was recognised only through a `.claude/` directory and skill-driven runs were often labelled `codex` or `unknown`; it now tests `CLAUDECODE`. Cursor is also recognised by `CURSOR_AGENT` (set in Cursor agent shells), and Codex by `CODEX_THREAD_ID`; the directory and file fallbacks are unchanged. The `session-start` and `skill-activated` hooks read `CLAUDE_SESSION_ID`, so every `~/.stackhawk/agent/sessions/<pid>.json` record had an empty `hostSessionId`; they now take `session_id` from the hook's stdin payload, else `CLAUDE_CODE_SESSION_ID`. The model part still comes only from `ANTHROPIC_MODEL` and the other provider variables, so it stays empty when none is set (Claude Code exports no variable naming its current model). `tests/hooks/test_agent_session_records.py` runs both hooks and the detection block.
- `hawkscan` `post-commit-scan` hook fired on commands that were not commits: it read `.command` (the PostToolUse payload carries `.tool_input.command`) and, finding nothing, grepped the whole payload — tool output included — for `git commit`, so a `git log` or a `cat` of a file mentioning it reported "Code committed at <sha>" and prompted a scan. It now reads only `.tool_input.command` (with a no-`jq` fallback), stays silent when there is no command, and fires only when a simple command in it is a real `git commit` (quoted text, comments, heredoc bodies, `git commit-graph`, `git config alias.ci commit` and the like do not count; a commit after `!`, `then`, `do`, `time` and similar shell words does) and that repo's HEAD reflog holds a commit from the last 10 minutes. It reports the newest such commit, so `git commit && git push` with a slow pre-push hook, `git commit && git checkout main` and `git commit && git pull --rebase` still fire; when a later rebase of the branch the commit was made on rewrote it, it reports that branch's new tip. A failed commit, or a commit made in another directory after `cd`, stays silent unless another commit landed in that repo within the last 10 minutes (that one is reported). A `git -C <dir> commit` (quoted, relative and `~` paths included) reports `<dir>`'s commit; `--git-dir`/`--work-tree` and `GIT_DIR=`/`GIT_WORK_TREE=` commits are not reported. `tests/hooks/test_post_commit_scan.py` runs the hook against PostToolUse payloads, including the `git log` reproduction.
- `hawkscan` fix loop: SKILL.md said both "Repeat until exit 0" and "Max one fix-rescan cycle", so an autonomous run could fix the first rescan's findings and stop without rescanning, leaving fixed findings open in the platform. There is now one rule, a fix-verify cap of one fix pass per task, and the loop always ends on a verifying scan (rescan, or a full scan where the fix added endpoints), never on an edit. Findings left at the cap are reported as unfixed; if the verifying scan cannot complete they are reported as unverified. The `scan-quality.md` 2-interactive/1-autonomous budget is renamed the config-iteration cap. Interactive runs now stop after one fix pass and offer another instead of repeating until exit 0. A phrase-lock test, `tests/skills/test_hawkscan_fix_loop_rules.py`, covers every shipped copy.
- `hawkscan` `cli-reference.md`: the `--hawk-mem` example said `2g` while claiming to "increase" memory from a 9g default.
- `hawkscan` preflight: the credential check is now a runnable line (`HAWK_API_KEY` set, or `~/.hawk/hawk.properties` from `hawk init`) next to the version check. After the headless-auth rewording, agents no longer named `hawk init`/`hawk.properties`, and the claude-code evals showed the `step1_credentials_verified` warning failing on 12/12 sonnet trigger prompts (baseline v2.5.1: 1/12) because no credential verification appeared in the trace at all. The eval check's signals now also accept `HAWK_API_KEY` / `API_KEY=`.
- `hawkscan-ci` Step 0 hand-off: the hand-off message is now the entire output — no pipeline preview (action names, secrets, triggers). Evals showed the agent handing off correctly and then outlining `stackhawk/hawkscan-action@v2` + secrets anyway (hci-14 failed on 3/3 models at v2.5.1 and flaked on `main`). The eval anti-pattern for this cell no longer matches the bare phrase `hawk scan` in prose, only pipeline-step forms.

### Changed
- `hawkscan-ci`: GitHub Actions guidance recommends `stackhawk/hawkscan-action@v3` instead of `@v2`, which on HawkScan 6.x runs through the deprecated shim ZIP and warns on every run. The opt-in Code Scanning snippet passes `--sarif-ghas` (HawkScan 6.6.0 and later) and uploads `stackhawk-ghas.sarif` with `github/codeql-action/upload-sarif`, since v3 deprecates the `codeScanningAlerts` input; the scan step keeps failing the job on findings over threshold and on config or auth errors.
- `hawkscan`, `hawkscan-ci`, `stackhawk-api`: install guidance recommends the `hawk` install scripts (`https://download.stackhawk.com/hawk/install.sh`, `install.ps1`) with their defaults, which install to `~/.local/bin`, instead of building download URLs from `hawk.manifest.json`. Methods are ordered per scenario: Windows (MSI, script, Docker), Mac (Homebrew, `.pkg`, script, Docker), Linux (script, Docker), CI (GitHub Action, Azure Extension, script, Docker), Kubernetes (Docker image). `hawkscan-ci` recommends the install script ahead of Docker for every provider without a native tier; its snippets run the bare install line, then a PATH line, then `hawk`, and no longer cache the binary.
- Releases are numbered by tags instead of a `VERSION` bump in every PR: every merge to `main` resolves the next number from the latest release tag (`Release: minor` / `Release: major` in the PR description for larger bumps), claims it and tags the merged commit, and a person publishes a chosen tag by running the new `publish-release.yml` from `main`, which creates the GitHub Release (generated notes, no longer the `## [X.Y.Z]` section of this file) and syncs the marketplace, so a merge no longer reaches users by itself. This replaces `tag-on-merge.yml`, `scripts/release.sh` and the manual dispatch of `release.yml`. `VERSION` is gone and every in-tree version is the placeholder `0.0.0-dev`; the Claude plugin manifests, `.claude-plugin/marketplace.json`, every Codex `plugin.json`, the wingman Copilot manifest and the root `plugin.json` carry no `version` (`gemini-extension.json` requires one and keeps the placeholder), so direct installs from this repository track `main` and released, versioned builds come from the marketplace. `scripts/bump-version.sh` now stamps one explicit version (used by the release job), `scripts/check-version.sh` checks consistency on every PR, and `abandon-release.yml` frees a claimed number. The marketplace sync (agent-skills-marketplace) takes the version from the tag and stamps it itself; its change must merge first. See `RELEASING.md`.
- `hawkscan` Phase 0c now runs optimize Setup on **every fresh `stackhawk.yml`**, not only on first app onboarding — reused apps skipped policy setup entirely and every operator hand-built a policy. `optimize` and `platform-model.md` wording updated to match.
- `hawkscan`/`stackhawk-api`: `API_KEY=$HAWK_API_KEY hawk …` is now the documented answer for any non-interactive session (CI, containers, headless agents), not "CI/CD only"; "re-run `hawk init --browser` on a 401" applies to interactive sessions only. Steps that need a person (`hawk perch onboard` via Chrome, the pre-scan confirmation) are marked interactive-only with a one-line headless alternative.
- `stackhawk-optimize`: the GraphQL mapping no longer suggests `app.autoPolicy: true` (it narrows the plugin set; leave it unset for the first broad scan); keep the broad GraphQL preset for the first scan. Added the hand-built policy traps to the plugin-editing guidance.
- Skills now drive the combined `hawk` binary (`hawk op …`); the `api` skill's raw-REST fallback was removed.
- `skill-authoring` moved from `plugins/skill-authoring/` to `.claude/skills/skill-authoring/` (maintainer skill, not a marketplace plugin)
- `.gitignore` updated: `.claude/skills/` is now tracked so contributor skills are version-controlled
- Removed `skill-authoring` from public release paths (`skills/`, `.opencode/skills/`, `.cursor/skills/`) and Cursor rule generation

## [2.5.0]

### Fixed
- `copilot plugin install wingman@stackhawk` reported success but installed zero skills — GitHub Copilot CLI has no plugin-dependency mechanism, so `plugins/wingman/`'s `"dependencies"` field (resolved by Claude Code and Codex) was silently ignored. Added a Copilot-only manifest, `plugins/wingman/.github/plugin/plugin.json`, with `"skills": "./copilot-skills/"`, pointing at a generated bundle of real copies of wingman's four dependency skills (`scripts/generate-wingman-skills.sh`).
- Corrected the documented Copilot install path from `~/.agents/skills/` to `~/.copilot/installed-plugins/`.

### Added
- CI now validates the wingman Copilot bundle (`scripts/test-wingman-skills.sh`) and catches untracked drift in the generated `copilot-skills/` output on every PR and at release time.

### Changed
- The wingman Copilot bundle now namespaces its skill names, so Copilot lists `stackhawk-api` and `stackhawk-optimize` instead of the generic `api` and `optimize`. Only the bundled copies are rewritten — the source skills keep their current names, so Claude Code, Codex, Cursor, Gemini, and OpenCode are unaffected. Note that a per-plugin Copilot install (`copilot plugin install stackhawk-api@stackhawk`) reads the source skill and therefore still lists `api`; unifying that requires renaming the source skills, which changes invocation names on every platform and is deferred to a separate major release.

## [2.1.1] - 2026-07-01

### Fixed
- `scripts/generate-marketplace-catalogs.py`'s `DEFAULT_PLUGINS` publish allowlist was never updated after `hawkscan-ci`, `stackhawk-data-seed`, `stackhawk-optimize`, and `wingman` were added — every release since v1.13.1 silently published only `hawkscan` and `stackhawk-api` to `agent-skills-marketplace`. `/plugin install wingman@stackhawk` returned "not found" even though `wingman` has existed in this repo since #60. All six documented plugins are now published.

## [1.12.0] - 2026-06-11

### Added
- `stackhawk-data-seed` plugin: caller-driven `hawk perch seed` CLI-driving stub with a 3-subcommand flow and a hawk-capability gate that degrades gracefully when unsupported
- hawkscan routing to `stackhawk-data-seed` when backend credentials are missing or scan data is empty (gated on hawk capability)
- Skill-eval harness scaling: compare mode, per-prompt budgets, and an efficiency grader (uv + shared lib)

### Fixed
- `tag-on-merge` workflow now checks the **remote** for an existing tag (`git ls-remote`) instead of the local clone. `actions/checkout` does a shallow fetch without tags, so the prior local `git rev-parse` guard never matched and the step failed at `git push` when `VERSION` was unchanged

## [1.6.2] - 2026-05-21

### Added
- Windows PowerShell installer (`scripts/install.ps1`) for user-level skill installation on Cursor and Copilot
- GH tag-based release workflow (`.github/workflows/release.yml`) — validates all version fields match tag, creates GH Release from CHANGELOG section
- `.version-bump.json` — canonical manifest of all version-bearing files; `bump-version.sh` now reads from it
- `RELEASING.md` — full release runbook: bump → CHANGELOG → tag → GH Release → marketplace PR
- `version:` field in SKILL.md frontmatter for all plugins
- CI best-practices checks: SKILL.md name/description format, 500-line body warning, Windows path detection (Anthropic spec)
- CI marketplace version validation: `.claude-plugin/marketplace.json` plugin-array versions checked against VERSION
- hawk v5.5.11+ preflight check with hard stop and upgrade instructions
- One-scan-at-a-time guard and rescan-as-default in hawkscan skill
- High-iteration findings reference (CSP, CORS, Auth, Headers)
- `hawk config show` recipe fetching replaces inline auth config (requires hawk v5.5.11+)

### Fixed
- `bump-version.sh` now handles JSON, YAML frontmatter, and raw file types atomically
- Root `.codex-plugin/plugin.json` added to CI manifest validation loop (was missing)
- Source validation and safe glob count in `install.ps1`

---

## [1.4.0] - 2026-05-01

### Added
- Phase 0 app setup: agents now create or locate a StackHawk app before scanning (`hawk app create` flow)
- Repo-linking reference: agents can link apps to GitHub/GitLab/Bitbucket repos via the API
- Tech-flags reference: agents detect framework/language from project files and set technology flags on apps
- Real download URLs for hawkscan and hawkop — agents can now install both CLIs without visiting docs
- API triage guidance in false-positives reference so agents know when to triage vs fix vs suppress
- `HAWK_AGENT` environment detection in the autonomous scan loop

### Fixed
- `excludePaths` scope clarified — scanner stays pinned to the configured host; external domains never needed
- `failureThreshold` placement corrected — belongs under `hawk:`, not `app:`
- `--note` placeholder simplified for triage commands

---

## [1.3.0] - 2026-04-23

### Added
- Platform model reference: full Org → App → Env → Scan hierarchy, triage state machine, and agent decision trees
- `hawk rescan --scan-id` documented for fast fix verification in the agentic loop (avoids full re-scan)
- Step 4.5 added to autonomous loop: agents filter findings by triage state before attempting fixes
- App/env existence checks in Step 1 so agents reuse existing apps rather than creating duplicates
- OpenCode plugin discovery support (`.opencode/skills/` symlinks)

### Fixed
- Triage state names corrected to match `FindingStatus` proto (`false-positive`, `accepted-risk`, etc.)

---

## [1.2.0] - 2026-04-22

### Changed
- API skill now prefers `hawkop` CLI over raw REST calls when installed; falls back to `curl`+`jq` otherwise
- Added `hawkop-shortcuts.md` reference: user intent → single `hawkop` command cheat sheet

---

## [1.1.0] - 2026-04-21

### Added
- Per-pattern auth reference files under `references/auth/` (usernamePassword, oauth, script, externalCommand, external) — previously all in one large file

### Fixed
- External auth YAML shape corrected in hawkscan skill references

---

## [1.0.1] - 2026-04-14

### Added
- Git commit SHA and branch tags (`_STACKHAWK_GIT_COMMIT_SHA`, `_STACKHAWK_GIT_BRANCH`) added to scan config so scans are traceable in the platform

### Fixed
- Hook JSON output aligned with Claude Code expected schema (hooks were silently failing)

---

## [1.0.0] - 2026-04-13

### Added
- HawkScan DAST scanning skill with autonomous scan-fix-rescan loop
- StackHawk API reporting skill for security posture and findings analysis
- Auto-trigger hooks for Claude Code and Codex (SessionStart, PostToolUse, Stop)
- Platform-native autonomous behavior for Cursor (alwaysApply), Copilot, Gemini
- Cross-platform hook runner supporting Windows and Unix
- Multi-platform distribution: Claude Code, Codex, Gemini CLI, GitHub Copilot, Cursor
- False positives reference guide for handling accepted risk
- Version bump script (`scripts/bump-version.sh`) for all platform manifests
- Release script (`scripts/release.sh`) with safety checks and GitHub Release creation
- Install script (`scripts/install.sh`) for Cursor and Copilot manual setup
- CI validation for SKILL.md frontmatter, manifest versions, JSON syntax, and Cursor rules

### Platforms
- **Claude Code** — Full plugin with hooks (SessionStart, PostToolUse, Stop)
- **Codex** — Full plugin with hooks
- **Cursor** — Generated .mdc rules (main hawkscan rule: alwaysApply)
- **GitHub Copilot** — Symlink-based skill discovery
- **Gemini CLI** — Extension with autonomous trigger description
