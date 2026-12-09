// The one way the plugin runs git: the `git` binary, never a shell, so it works the same on
// macOS, Linux and Windows. Every hook takes a Git as an argument, so tests can run the real
// binary against temporary repositories.
import { execFile } from "node:child_process"

/** Runs git with args in cwd. Resolves its stdout, or undefined when git fails or is missing. */
export type Git = (args: readonly string[], cwd: string) => Promise<string | undefined>

export const nodeGit: Git = (args, cwd) =>
  new Promise((resolve) => {
    try {
      execFile(
        "git",
        [...args],
        {
          cwd,
          timeout: 10_000,
          maxBuffer: 16 * 1024 * 1024,
          windowsHide: true,
          // Read-only commands such as `git diff` must not take the index lock while the
          // agent's own git commands run.
          env: { ...process.env, GIT_OPTIONAL_LOCKS: "0" },
        },
        (error, stdout) => resolve(error ? undefined : String(stdout)),
      )
    } catch {
      resolve(undefined)
    }
  })

/** The non-empty lines of git output. */
export function lines(output: string | undefined): string[] {
  return (output ?? "").split(/\r?\n/).filter((line) => line.length > 0)
}
