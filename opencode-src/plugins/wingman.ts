// The OpenCode server entry of the wingman package, the umbrella bundle: the hawkscan, stackhawk-api, stackhawk-data-seed and stackhawk-optimize skills, with the hawkscan autonomy hooks.
// scripts/generate-opencode-plugins.py copies it to opencode-plugins/wingman/server.ts.
import { stackhawkPlugin } from "../lib/entry.ts"

export default stackhawkPlugin("stackhawk-wingman", { hawkscanHooks: true })
