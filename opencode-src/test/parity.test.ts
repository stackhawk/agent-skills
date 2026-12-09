// The OpenCode hooks say what the Claude Code hooks say, word for word: the texts are read
// from plugins/hawkscan/hooks and compared, so an edit to one side fails here until the other
// side follows.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { describe, it } from "node:test"
import { sessionContext } from "../lib/hawkscan/context.ts"
import { postCommitInstruction } from "../lib/hawkscan/post-commit.ts"
import { stopReminder } from "../lib/hawkscan/stop-check.ts"
import { REPO_ROOT } from "./helpers.ts"

function hookText(hook: string, variable: string): string {
  const script = readFileSync(join(REPO_ROOT, "plugins", "hawkscan", "hooks", hook), "utf8")
  const match = new RegExp(`^${variable}="([\\s\\S]*?)(?<!\\\\)"$`, "m").exec(script)
  assert.ok(match, `${hook} has no ${variable}`)
  return match[1].replace(/\\"/g, '"')
}

describe("parity with the Claude Code hooks", () => {
  it("session context", () => {
    const expected = hookText("session-start", "context_text")
      .replace("${hawk_available}", "true (CLI)")
      .replace("${has_api_key}", "false")
    assert.equal(sessionContext({ hawkRuntime: "true (CLI)", hasApiKey: false }), expected)
  })

  it("post-commit instruction", () => {
    const sha = "0123456789abcdef0123456789abcdef01234567"
    const expected = hookText("post-commit-scan", "context_text")
      .replaceAll("${short_sha}", "0123456")
      .replaceAll("${commit_sha}", sha)
    assert.equal(postCommitInstruction({ sha, shortSha: "0123456", dir: "/r" }), expected)
  })

  it("stop reminder", () => {
    const expected = hookText("stop", "reminder")
      .replace("<hawkscan-reminder>", "")
      .replace("</hawkscan-reminder>", "")
      .replace("${file_count}", "3")
    assert.equal(stopReminder(3), expected)
  })
})
