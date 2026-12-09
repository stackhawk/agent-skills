// The TUI reminder shows what the server answers, and falls back to its own git check when the
// RPC is unavailable. It never sends anything to the model: show() is a toast.
import assert from "node:assert/strict"
import { describe, it } from "node:test"
import { nodeGit } from "../lib/git.ts"
import { createStopReminder } from "../lib/tui/remind.ts"
import { commitFile, makeRepo } from "./helpers.ts"

describe("stop reminder", () => {
  it("shows the server's reminder", async () => {
    const shown: string[] = []
    const remind = createStopReminder({
      ask: async () => ({ message: "from the server" }),
      git: nodeGit,
      show: (_turn, message) => shown.push(message),
    })
    assert.equal(await remind({ sessionID: "s" }), "from the server")
    assert.deepEqual(shown, ["from the server"])
  })

  it("shows nothing when the server has no reminder", async () => {
    const shown: string[] = []
    const remind = createStopReminder({ ask: async () => ({}), git: nodeGit, show: (_t, m) => shown.push(m) })
    assert.equal(await remind({ sessionID: "s" }), undefined)
    assert.deepEqual(shown, [])
  })

  it("checks the folder itself, once per session, when the RPC fails", async () => {
    const repo = makeRepo()
    commitFile(repo, "app.py", "app")
    const shown: string[] = []
    const remind = createStopReminder({
      ask: async () => {
        throw new Error("rpc.unavailable")
      },
      git: nodeGit,
      show: (_t, m) => shown.push(m),
    })
    assert.match((await remind({ sessionID: "s", directory: repo })) ?? "", /no HawkScan security scan was detected/)
    assert.equal(await remind({ sessionID: "s", directory: repo }), undefined)
    assert.equal(await remind({ sessionID: "t" }), undefined)
    assert.equal(shown.length, 1)
  })
})
