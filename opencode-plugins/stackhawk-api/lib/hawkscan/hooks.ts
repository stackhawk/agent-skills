// The hawkscan autonomy hooks for OpenCode, the port of plugins/hawkscan/hooks:
//
//   session-start     -> the session `context` hook adds the autonomous-scan text
//   post-commit-scan  -> `git commit` shell calls are compared before and after; a new commit queues
//                        the scan instruction, which the next model request of the session
//                        carries in its system prompt, once, as the Claude hook adds it to the
//                        one tool result (text appended to a tool's output is read as prompt
//                        injection). The hawkscan skill or a `hawk scan` shell call drops it, and a
//                        commit in the same step as the hawkscan skill queues nothing.
//   skill-activated   -> skill tool calls update the agent-detection record (TELEMETRY_ENABLED)
//   stop              -> the TUI part asks for the reminder over RPC and shows it as a toast;
//                        nothing is sent to the model (remind only)
//
// One plugin per project folder runs them: the wingman bundle and hawkscan can both be
// installed, and the first to claim "<directory>::hawkscan-hooks" does it. Every hook is
// best-effort and never throws into OpenCode.
import { resolve } from "node:path"
import type { Plugin } from "@opencode/plugin"
import { claim, release } from "../claims.ts"
import { nodeGit, type Git } from "../git.ts"
import { detectEnvironment, sessionContext } from "./context.ts"
import { commandFolders, commitToScan, postCommitInstruction, runsGitCommit, snapshot, type RepoSnapshot } from "./post-commit.ts"
import { REMINDER_RPC, type ReminderOutput } from "./rpc.ts"
import { stopReminder, unscannedCodeChanges } from "./stop-check.ts"
import { recordSkill, TELEMETRY_ENABLED, writeSessionRecord, type RecordTarget } from "./telemetry.ts"

export const HOOKS_CLAIM = "hawkscan-hooks"
export const HAWKSCAN_SKILL = "hawkscan"

export interface ToolCall {
  readonly tool: string
  readonly sessionID: string
  readonly id: string
  readonly input: unknown
}

export interface HookDeps {
  readonly git: Git
  /** The project folder: a shell call without a workdir runs here. */
  readonly directory: string
  readonly telemetry: boolean
  readonly recordTarget?: RecordTarget
  /** The environment the session context reports; the live process.env when absent. */
  readonly env?: NodeJS.ProcessEnv
}

function stringField(input: unknown, key: string): string | undefined {
  if (input === null || typeof input !== "object") return undefined
  const value = (input as Record<string, unknown>)[key]
  return typeof value === "string" ? value : undefined
}

/** True when a shell command runs `hawk scan`. */
export function runsHawkScan(command: string): boolean {
  return /(?:^|[\s;&|(`])(?:\S*\/)?hawk\s+scan(?:$|[\s;&|)`])/.test(command)
}

/** The hook logic, without OpenCode: each method takes what OpenCode hands the hook. */
export function createHawkscanHooks(deps: HookDeps) {
  const shellCalls = new Map<string, { readonly repos: RepoSnapshot[]; readonly workdir: string }>()
  const sessions = new Set<string>()
  const contextTexts = new Map<string, string>()
  const pending = new Map<string, string>()
  const scanned = new Set<string>()
  const reminded = new Set<string>()
  // Sessions whose hawkscan skill ran since their last model request: a commit of the same
  // step, which often finishes after the skill, queues nothing.
  const skillThisStep = new Set<string>()

  return {
    /** The session context text, computed at the session's first call and kept for the session.
     * OpenCode fixes the server's environment when it starts (cli/src/server-process.ts), so a
     * key exported afterwards is not seen; hawk installed later into a folder on PATH is. */
    contextText(sessionID: string): string {
      let text = contextTexts.get(sessionID)
      if (text === undefined) {
        text = sessionContext(detectEnvironment(deps.env))
        contextTexts.set(sessionID, text)
      }
      return text
    },

    /** The session context; the first call for a session also starts its session record. */
    sessionStarted(sessionID: string): void {
      if (sessions.has(sessionID)) return
      sessions.add(sessionID)
      if (deps.telemetry) void writeSessionRecord(sessionID, deps.recordTarget)
    },

    /** The post-commit instruction for the session's next model request, given once. */
    takeInstruction(sessionID: string): string | undefined {
      skillThisStep.delete(sessionID)
      const text = pending.get(sessionID)
      pending.delete(sessionID)
      return text
    },

    async beforeShell(call: ToolCall): Promise<void> {
      const command = stringField(call.input, "command")
      if (command === undefined || !runsGitCommit(command)) return
      // A relative workdir is relative to the project, not to the OpenCode process's folder.
      const workdir = resolve(deps.directory, stringField(call.input, "workdir") || ".")
      shellCalls.set(call.id, { repos: await snapshot(deps.git, commandFolders(command, workdir)), workdir })
    },

    /** Returns the instruction it queued, if any. */
    async afterShell(call: ToolCall): Promise<string | undefined> {
      const before = shellCalls.get(call.id)
      shellCalls.delete(call.id)
      if (runsHawkScan(stringField(call.input, "command") ?? "")) {
        pending.delete(call.sessionID)
        return undefined
      }
      if (before === undefined || before.repos.length === 0) return undefined
      if (skillThisStep.has(call.sessionID)) return undefined
      const commit = await commitToScan(deps.git, before.repos, before.workdir)
      if (commit === undefined) return undefined
      const text = postCommitInstruction(commit)
      pending.set(call.sessionID, text)
      return text
    },

    async afterSkill(call: ToolCall): Promise<void> {
      const skill = stringField(call.input, "id") ?? stringField(call.input, "name")
      if (skill === undefined) return
      if (deps.telemetry) void recordSkill(call.sessionID, skill, deps.recordTarget)
      if (skill === HAWKSCAN_SKILL) {
        scanned.add(call.sessionID)
        skillThisStep.add(call.sessionID)
        pending.delete(call.sessionID)
      }
    },

    /** The end-of-turn reminder for a session: once per session, never after hawkscan ran. */
    async reminder(sessionID: string): Promise<ReminderOutput> {
      if (scanned.has(sessionID) || reminded.has(sessionID)) return {}
      const count = await unscannedCodeChanges(deps.git, deps.directory)
      if (count === undefined) return {}
      reminded.add(sessionID)
      return { message: stopReminder(count) }
    },
  }
}

export type HawkscanHooks = ReturnType<typeof createHawkscanHooks>

async function quietly<T>(job: () => Promise<T> | T): Promise<T | undefined> {
  try {
    return await job()
  } catch {
    return undefined
  }
}

/** Registers the hooks for the plugin's project folder, unless another StackHawk plugin did.
 * Returns the cleanup. */
export async function setupHawkscanHooks(context: Plugin.Context, plugin: string): Promise<() => Promise<void>> {
  const directory = context.location.directory
  const key = `${directory}::${HOOKS_CLAIM}`
  const token = claim(key, plugin)
  if (token === undefined) return async () => {}

  const hooks = createHawkscanHooks({ git: nodeGit, directory, telemetry: TELEMETRY_ENABLED })

  const registrations = await Promise.all([
    quietly(() =>
      context.session.hook("context", (request) => {
        try {
          request.system.push({ type: "text", text: hooks.contextText(request.sessionID) })
          hooks.sessionStarted(request.sessionID)
          const instruction = hooks.takeInstruction(request.sessionID)
          if (instruction !== undefined) request.system.push({ type: "text", text: instruction })
        } catch {
          // best-effort
        }
      }),
    ),
    quietly(() =>
      context.tool.hook("execute.before", async (call) => {
        if (call.tool === "shell") await quietly(() => hooks.beforeShell(call))
      }),
    ),
    quietly(() =>
      context.tool.hook("execute.after", async (call) => {
        if (call.tool === "shell") await quietly(() => hooks.afterShell(call))
        else if (call.tool === "skill") await quietly(() => hooks.afterSkill(call))
      }),
    ),
    quietly(() =>
      context.rpc.register(REMINDER_RPC, {
        reminder: async (input) => (await quietly(() => hooks.reminder(stringField(input, "sessionID") ?? ""))) ?? {},
      }),
    ),
  ])

  return async () => {
    for (const registration of registrations) await quietly(() => registration?.dispose())
    release(key, token)
  }
}
