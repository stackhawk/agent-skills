// The agent-detection session record has the shape the Claude hooks write
// (tests/hooks/test_agent_session_records.py), with platform "opencode". Telemetry is off until
// hawk accepts that platform.
import assert from "node:assert/strict"
import { readFile, writeFile } from "node:fs/promises"
import { describe, it } from "node:test"
import { recordPath, recordSkill, TELEMETRY_ENABLED, writeSessionRecord } from "../lib/hawkscan/telemetry.ts"
import { tempDir } from "./helpers.ts"

const KEYS = ["schemaVersion", "platform", "hostSessionId", "pid", "createdAtSecs", "writer", "skillsActivated"]

async function read(home: string, pid: number) {
  return JSON.parse(await readFile(recordPath(home, pid), "utf8"))
}

describe("session record", () => {
  it("is off until hawk accepts platform opencode", () => {
    assert.equal(TELEMETRY_ENABLED, false)
  })

  it("writes the v1 record of a new session", async () => {
    const home = tempDir()
    await writeSessionRecord("ses_1", { home, pid: 4242, now: () => 1_700_000_000_000 })
    const record = await read(home, 4242)
    assert.deepEqual(Object.keys(record), KEYS)
    assert.deepEqual(record, {
      schemaVersion: 1,
      platform: "opencode",
      hostSessionId: "ses_1",
      pid: 4242,
      createdAtSecs: 1_700_000_000,
      writer: "opencode-plugin",
      skillsActivated: [],
    })
  })

  it("adds each skill once and keeps the other fields", async () => {
    const home = tempDir()
    const target = { home, pid: 7, now: () => 5_000 }
    await writeSessionRecord("ses_2", target)
    await Promise.all([recordSkill("ses_2", "hawkscan", target), recordSkill("ses_2", "stackhawk-api", target)])
    await recordSkill("ses_2", "hawkscan", target)
    const record = await read(home, 7)
    assert.deepEqual(record.skillsActivated, ["hawkscan", "stackhawk-api"])
    assert.equal(record.hostSessionId, "ses_2")
    assert.equal(record.createdAtSecs, 5)
  })

  it("creates the record when no session start wrote one", async () => {
    const home = tempDir()
    await recordSkill("ses_3", "hawkscan", { home, pid: 9, now: () => 9_000 })
    assert.deepEqual((await read(home, 9)).skillsActivated, ["hawkscan"])
  })

  it("replaces an unreadable record", async () => {
    const home = tempDir()
    await writeSessionRecord("ses_4", { home, pid: 11 })
    await writeFile(recordPath(home, 11), "{not json")
    await recordSkill("ses_4", "hawkscan", { home, pid: 11 })
    assert.equal((await read(home, 11)).platform, "opencode")
  })
})
