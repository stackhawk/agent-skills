// The OpenCode server entry of the hawkscan-ci package: the hawkscan-ci skill.
// scripts/generate-opencode-plugins.py copies it to opencode-plugins/hawkscan-ci/server.ts.
import { stackhawkPlugin } from "../lib/entry.ts"

export default stackhawkPlugin("stackhawk-hawkscan-ci")
