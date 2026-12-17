// The OpenCode server entry of the stackhawk-api package: the stackhawk-api skill.
// scripts/generate-opencode-plugins.py copies it to <dest>/stackhawk-api/server.ts.
import { stackhawkPlugin } from "../lib/entry.ts"

export default stackhawkPlugin("stackhawk-api")
