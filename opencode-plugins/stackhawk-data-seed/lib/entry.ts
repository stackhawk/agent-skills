// What every StackHawk OpenCode package's server entry does: register the skills of its
// skills/ folder and, for the packages that carry the hawkscan skill (hawkscan, wingman), the
// hawkscan autonomy hooks. A failure is swallowed: a plugin never throws into OpenCode.
import { Plugin } from "@opencode/plugin"
import { fileURLToPath } from "node:url"
import { setupHawkscanHooks } from "./hawkscan/hooks.ts"
import { registerSkills } from "./skills.ts"

export interface PackageOptions {
  /** Register the hawkscan autonomy hooks (session context, post-commit scan, skill
   * telemetry and the reminder RPC of the TUI part). */
  readonly hawkscanHooks?: boolean
}

/** The package's skills/ folder: lib/ and skills/ sit side by side in a package. */
export const PACKAGE_SKILLS = fileURLToPath(new URL("../skills/", import.meta.url))

export function stackhawkPlugin(id: string, options: PackageOptions = {}) {
  return Plugin.define({
    id,
    async setup(context) {
      try {
        await registerSkills(context, PACKAGE_SKILLS)
      } catch {
        // The hooks still register.
      }
      if (!options.hawkscanHooks) return
      try {
        return await setupHawkscanHooks(context, id)
      } catch {
        return
      }
    },
  })
}
