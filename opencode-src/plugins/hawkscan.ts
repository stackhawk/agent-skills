// The OpenCode server entry of the hawkscan package: the hawkscan skill, with the hawkscan autonomy hooks.
// scripts/generate-opencode-plugins.py copies it to <dest>/hawkscan/server.ts.
import { stackhawkPlugin } from "../lib/entry.ts"

export default stackhawkPlugin("stackhawk-hawkscan", { hawkscanHooks: true })
