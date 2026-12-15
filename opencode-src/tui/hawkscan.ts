// The OpenCode TUI entry of the hawkscan package: the end-of-turn scan reminder, a toast.
// scripts/generate-opencode-plugins.py copies it to opencode-plugins/hawkscan/tui.ts.
import { Plugin } from "@opencode/plugin/tui"
import { setupStopReminder } from "../lib/tui/remind.ts"

const ID = "stackhawk-hawkscan"

export default Plugin.define({
  id: ID,
  setup(context) {
    try {
      return setupStopReminder(context, ID)
    } catch {
      return
    }
  },
})
