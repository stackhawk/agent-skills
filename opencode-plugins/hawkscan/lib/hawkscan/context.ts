// The session context of the hawkscan plugin: the same text as the SessionStart hook of the
// Claude Code plugin (plugins/hawkscan/hooks/session-start), so every agent gets the same
// guidance. Keep the two in step.
import { accessSync, constants } from "node:fs"
import { delimiter, join } from "node:path"

/** True when an executable named command is on PATH (with the PATHEXT suffixes on Windows). */
export function onPath(command: string, env: NodeJS.ProcessEnv = process.env, platform = process.platform): boolean {
  const dirs = (env.PATH ?? env.Path ?? "").split(platform === "win32" ? ";" : delimiter).filter(Boolean)
  const suffixes = platform === "win32" ? ["", ...(env.PATHEXT ?? ".EXE;.CMD;.BAT;.COM").split(";")] : [""]
  for (const dir of dirs) {
    for (const suffix of suffixes) {
      try {
        accessSync(join(dir, command + suffix), platform === "win32" ? constants.F_OK : constants.X_OK)
        return true
      } catch {
        // not here
      }
    }
  }
  return false
}

export interface Environment {
  /** "true (CLI)", "true (Docker)" or "false", as the Claude hook reports it. */
  readonly hawkRuntime: string
  readonly hasApiKey: boolean
}

export function detectEnvironment(env: NodeJS.ProcessEnv = process.env, platform = process.platform): Environment {
  let hawkRuntime = "false"
  if (onPath("hawk", env, platform)) hawkRuntime = "true (CLI)"
  else if (onPath("docker", env, platform)) hawkRuntime = "true (Docker)"
  return { hawkRuntime, hasApiKey: Boolean(env.HAWK_API_KEY) }
}

export function sessionContext(environment: Environment): string {
  return `<hawkscan-autonomous-security>
The HawkScan DAST security scanning skill (hawkscan:hawkscan) is active.

AUTONOMOUS BEHAVIOR — after completing any meaningful code change (feature, bugfix, refactor):
1. Invoke the hawkscan skill to run the security scan loop
2. Fix any vulnerabilities found
3. Rescan to verify the fixes

Do not ask for permission. "Done" means "done and secure."
This applies to actual code changes and explicit scan requests only. Do NOT scan for: informational questions about what HawkScan is or detects; editing stackhawk.yml or other config without a scan; querying existing findings, security posture, or scan history (use the stackhawk-api skill); documentation-only changes; CLI install/setup; or when the user explicitly says to skip.

Environment: hawk runtime=${environment.hawkRuntime}, HAWK_API_KEY=${environment.hasApiKey ? "true" : "false"}
</hawkscan-autonomous-security>`
}
