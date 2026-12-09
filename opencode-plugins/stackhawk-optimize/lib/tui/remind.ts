// The end-of-turn scan reminder, shown in the OpenCode TUI: the port of the Stop hook of the
// Claude Code plugin, which only shows its stopReason to the user.
//
// OpenCode has no display-only message from a server plugin: a synthetic message from the
// idle hook restarts the agent loop. So the reminder is a toast of this TUI part. When a turn
// ends (session.execution.succeeded), it asks the server part over RPC whether code changed
// without a scan, and shows the answer. It never calls synthetic or prompt: remind only.
// Headless `opencode run` and the desktop app show no reminder.
//
// When the RPC is unavailable (the server part of this package did not claim the hooks of
// that folder, or an older server), the TUI runs the same check with git in the event's
// folder, when that folder is on this machine.
import { existsSync } from "node:fs"
import type { Plugin } from "@opencode/plugin/tui"
import { claim, release } from "../claims.ts"
import { nodeGit, type Git } from "../git.ts"
import { REMINDER_RPC, type ReminderOutput } from "../hawkscan/rpc.ts"
import { stopReminder, unscannedCodeChanges } from "../hawkscan/stop-check.ts"

export const TUI_CLAIM = "tui::hawkscan-stop-reminder"
export const TOAST_TITLE = "StackHawk"

export interface FinishedTurn {
  readonly sessionID: string
  readonly directory?: string
}

export interface ReminderDeps {
  readonly ask: (turn: FinishedTurn) => Promise<ReminderOutput>
  readonly git: Git
  readonly show: (turn: FinishedTurn, message: string) => void
}

/** Shows the reminder of one finished turn, if there is one. The local fallback reminds once
 * per session, as the server does. */
export function createStopReminder(deps: ReminderDeps) {
  const remindedLocally = new Set<string>()
  return async (turn: FinishedTurn): Promise<string | undefined> => {
    let message: string | undefined
    try {
      message = (await deps.ask(turn)).message
    } catch {
      if (turn.directory === undefined || !existsSync(turn.directory) || remindedLocally.has(turn.sessionID)) return undefined
      const count = await unscannedCodeChanges(deps.git, turn.directory)
      if (count === undefined) return undefined
      remindedLocally.add(turn.sessionID)
      message = stopReminder(count)
    }
    if (message) deps.show(turn, message)
    return message
  }
}

/** Registers the reminder, unless another StackHawk TUI part did. Returns the cleanup. */
export function setupStopReminder(context: Plugin.Context, plugin: string): () => void {
  const token = claim(TUI_CLAIM, plugin)
  if (token === undefined) return () => {}
  const rpc = context.client.rpc(REMINDER_RPC)
  const remind = createStopReminder({
    ask: async (turn) => {
      const options = turn.directory === undefined ? undefined : { location: { directory: turn.directory } }
      return (await rpc.reminder({ sessionID: turn.sessionID }, options)) as ReminderOutput
    },
    git: nodeGit,
    show: (turn, message) => {
      context.ui.toast.show({ title: TOAST_TITLE, message, variant: "warning", sessionID: turn.sessionID })
    },
  })
  let stop: () => void = () => {}
  try {
    stop = context.data.on("session.execution.succeeded", (event) => {
      const sessionID = event?.data?.sessionID
      if (typeof sessionID !== "string") return
      void remind({ sessionID, directory: event.location?.directory }).catch(() => undefined)
    })
  } catch {
    // best-effort
  }
  return () => {
    stop()
    release(TUI_CLAIM, token)
  }
}
