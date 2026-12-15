// The end-of-turn scan reminder, shown in the OpenCode TUI: the port of the Stop hook of the
// Claude Code plugin, which only shows its stopReason to the user.
//
// OpenCode has no display-only message from a server plugin: a synthetic message from the
// idle hook restarts the agent loop. So the reminder is a toast of this TUI part. When a turn
// ends (session.execution.succeeded), it asks the server part over RPC whether code changed
// without a scan, and shows the answer. It never calls synthetic or prompt: remind only.
// Headless `opencode run` and the desktop app show no reminder. When the RPC fails, it shows
// nothing.
import type { Plugin } from "@opencode/plugin/tui"
import { claim, release } from "../claims.ts"
import { REMINDER_RPC, type ReminderOutput } from "../hawkscan/rpc.ts"

export const TUI_CLAIM = "tui::hawkscan-stop-reminder"
export const TOAST_TITLE = "StackHawk"

export interface FinishedTurn {
  readonly sessionID: string
  readonly directory?: string
}

export interface ReminderDeps {
  readonly ask: (turn: FinishedTurn) => Promise<ReminderOutput>
  readonly show: (turn: FinishedTurn, message: string) => void
}

/** Shows the reminder of one finished turn, if the server has one. */
export function createStopReminder(deps: ReminderDeps) {
  return async (turn: FinishedTurn): Promise<string | undefined> => {
    let message: string | undefined
    try {
      message = (await deps.ask(turn)).message
    } catch {
      return undefined
    }
    if (message) deps.show(turn, message)
    return message
  }
}

/** The project folder of a finished turn. The background service sends the event without a
 * location, and an RPC without one runs in the service's own folder, so fall back to the
 * session's folder. */
export function turnDirectory(
  eventDirectory: string | undefined,
  session: { readonly location?: { readonly directory?: string } } | undefined,
): string | undefined {
  return eventDirectory ?? session?.location?.directory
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
    show: (turn, message) => {
      context.ui.toast.show({ title: TOAST_TITLE, message, variant: "warning", sessionID: turn.sessionID })
    },
  })
  let stop: () => void = () => {}
  try {
    stop = context.data.on("session.execution.succeeded", (event) => {
      const sessionID = event?.data?.sessionID
      if (typeof sessionID !== "string") return
      const directory = turnDirectory(event.location?.directory, context.data.session.get(sessionID))
      void remind({ sessionID, directory }).catch(() => undefined)
    })
  } catch {
    // best-effort
  }
  return () => {
    stop()
    release(TUI_CLAIM, token)
  }
}
