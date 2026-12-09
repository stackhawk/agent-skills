# hawk op CLI Contract (commands this skill calls)

| Purpose | Command |
|---------|---------|
| List policies (find base preset names) | `hawk op policy list --format json` |
| Fetch a base policy as JSON | `hawk op policy get --name <PRESET>` |
| Create/upsert a trial or permanent policy | `hawk op policy create --file <json> --name <NAME> [--display-name <DN>] [--dry-run]` |
| Delete a policy | `hawk op policy delete --name <NAME> --yes [--dry-run]` |
| (Optional) set app default | `hawk op policy assign --app <NAME\|UUID> --name <NAME> [--dry-run]` |
| Read canonical tech flags | `hawk op app tech-flags get --app <APP> --format json` |
| Get per-path scan metrics + signal flags | `hawk op scan metrics <SCAN_ID\|latest> [--sort heaviest\|slowest\|erroring\|most-requested] [--top N] [--method <VERB>] [--operations] --format json` |

Notes:
- `policy get` prints a full `ScanPolicy` JSON (tech flags + plugins) suitable for editing
  and re-submitting via `policy create --file`.
- Policy names must match `^[A-Z0-9_]+$`, ≤256 chars.
- All write commands support `--dry-run`, which validates the name and JSON locally and
  returns before any API call. It does **not** detect a missing `WRITE_POLICY` /
  `DELETE_POLICY` (it passes even for a Member); only a real write's `Access denied` /
  unauthorized-feature error does. A refused `policy create` means no `WRITE_POLICY`; a
  refused `policy delete` means only no `DELETE_POLICY` (e.g. a Team Admin).
- `scan metrics --format json` returns `MetricsJson` (paths[] with metrics + flags,
  operations[], request_health, scan_flags). The skill consumes this in the post-scan
  refine loop (see `metrics-and-refine.md`); it does not recompute metrics.
