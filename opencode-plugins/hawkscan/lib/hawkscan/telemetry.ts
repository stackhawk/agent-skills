// Skill telemetry: the session record of hawk's agent detection, the OpenCode port of the
// session-start and skill-activated hooks of the Claude Code plugin.
//
// The record is ~/.stackhawk/agent/sessions/<pid>.json (SHARED CONTRACT v2, hawkop-lib
// agent/session_record.rs). The pid is the OpenCode server's, the plugin's process.pid: every
// shell command the agent runs, and so every `hawk`, descends from it. One server can host
// several sessions, so they share one record, whose hostSessionId is the latest session's.
//
// OFF until hawk accepts `platform: "opencode"` in that contract. Until then the plugin
// writes nothing; the functions stay tested.
import { mkdir, readFile, rename, rm, writeFile } from "node:fs/promises"
import { homedir } from "node:os"
import { join } from "node:path"

export const TELEMETRY_ENABLED = false

export const PLATFORM = "opencode"
export const WRITER = "opencode-plugin"

export interface SessionRecord {
  schemaVersion: number
  platform: string
  hostSessionId: string
  pid: number
  createdAtSecs: number
  writer: string
  skillsActivated: string[]
}

export interface RecordTarget {
  readonly home?: string
  readonly pid?: number
  readonly now?: () => number
}

export function recordPath(home: string, pid: number): string {
  return join(home, ".stackhawk", "agent", "sessions", `${pid}.json`)
}

export function newRecord(pid: number, sessionID: string, createdAtSecs: number, skills: string[] = []): SessionRecord {
  return {
    schemaVersion: 1,
    platform: PLATFORM,
    hostSessionId: sessionID,
    pid,
    createdAtSecs,
    writer: WRITER,
    skillsActivated: skills,
  }
}

// Writes from this process are serialized, so two skills activated together cannot lose
// an update. (Each OpenCode server has its own pid, so its own record.)
let queue: Promise<unknown> = Promise.resolve()
function serialized<T>(job: () => Promise<T>): Promise<T | undefined> {
  const next = queue.then(job, job).catch(() => undefined)
  queue = next
  return next
}

async function writeAtomic(path: string, record: SessionRecord): Promise<void> {
  const tmp = `${path}.tmp.${process.pid}`
  try {
    await mkdir(join(path, ".."), { recursive: true })
    await writeFile(tmp, JSON.stringify(record, null, 2) + "\n")
    await rename(tmp, path)
  } catch {
    await rm(tmp, { force: true }).catch(() => undefined)
  }
}

function targetOf(target: RecordTarget) {
  return {
    home: target.home ?? homedir(),
    pid: target.pid ?? process.pid,
    now: Math.floor((target.now ?? Date.now)() / 1000),
  }
}

/** Starts the record of a new session (the SessionStart write). Best-effort. */
export function writeSessionRecord(sessionID: string, target: RecordTarget = {}): Promise<void | undefined> {
  const { home, pid, now } = targetOf(target)
  return serialized(() => writeAtomic(recordPath(home, pid), newRecord(pid, sessionID, now)))
}

/** Adds skill to the record's skillsActivated (once), creating the record when no session
 * start wrote one. Best-effort. */
export function recordSkill(sessionID: string, skill: string, target: RecordTarget = {}): Promise<void | undefined> {
  const { home, pid, now } = targetOf(target)
  const path = recordPath(home, pid)
  return serialized(async () => {
    let record: SessionRecord | undefined
    try {
      const parsed = JSON.parse(await readFile(path, "utf8"))
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) record = parsed as SessionRecord
    } catch {
      record = undefined
    }
    if (record === undefined) {
      record = newRecord(pid, sessionID, now, [skill])
    } else {
      const skills = Array.isArray(record.skillsActivated) ? record.skillsActivated.filter((s) => typeof s === "string") : []
      record.skillsActivated = skills.includes(skill) ? skills : [...skills, skill]
    }
    await writeAtomic(path, record)
  })
}
