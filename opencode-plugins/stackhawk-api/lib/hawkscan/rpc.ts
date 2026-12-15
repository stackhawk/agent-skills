// The RPC between the two parts of a hawkscan package: the TUI part asks the server part,
// which tracks each session's skills and runs git in the project, for the end-of-turn reminder.
export const REMINDER_RPC = {
  id: "stackhawk.hawkscan",
  methods: {
    reminder: {
      input: {
        type: "object",
        properties: { sessionID: { type: "string" } },
        required: ["sessionID"],
      },
      output: {
        type: "object",
        properties: { message: { type: "string" } },
      },
    },
  },
  events: {},
} as const

export interface ReminderInput {
  readonly sessionID: string
}

export interface ReminderOutput {
  /** The reminder to show, when there is one. */
  readonly message?: string
}
