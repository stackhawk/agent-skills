// The TUI reminder shows what the server answers, and nothing when the RPC fails. It never
// sends anything to the model: show() is a toast.
import assert from "node:assert/strict"
import { describe, it } from "node:test"
import { createStopReminder, turnDirectory } from "../lib/tui/remind.ts"

describe("stop reminder", () => {
  it("shows the server's reminder", async () => {
    const shown: string[] = []
    const remind = createStopReminder({
      ask: async () => ({ message: "from the server" }),
      show: (_turn, message) => shown.push(message),
    })
    assert.equal(await remind({ sessionID: "s" }), "from the server")
    assert.deepEqual(shown, ["from the server"])
  })

  it("shows nothing when the server has no reminder", async () => {
    const shown: string[] = []
    const remind = createStopReminder({ ask: async () => ({}), show: (_t, m) => shown.push(m) })
    assert.equal(await remind({ sessionID: "s" }), undefined)
    assert.deepEqual(shown, [])
  })

  it("shows nothing when the RPC fails", async () => {
    const shown: string[] = []
    const remind = createStopReminder({
      ask: async () => {
        throw new Error("rpc.unavailable")
      },
      show: (_t, m) => shown.push(m),
    })
    assert.equal(await remind({ sessionID: "s", directory: "/tmp" }), undefined)
    assert.deepEqual(shown, [])
  })
})

describe("turn directory", () => {
  it("uses the event's location", () => {
    assert.equal(turnDirectory("/event", { location: { directory: "/session" } }), "/event")
  })

  it("uses the session's folder when the event has no location (background service)", () => {
    assert.equal(turnDirectory(undefined, { location: { directory: "/project" } }), "/project")
  })

  it("is unknown when neither is known", () => {
    assert.equal(turnDirectory(undefined, undefined), undefined)
  })
})
