// The end-of-turn scan reminder: the OpenCode port of plugins/hawkscan/hooks/stop, the same
// heuristic and the same text. It only reminds: the TUI shows the text as a toast, and nothing
// is sent to the model.
import { existsSync } from "node:fs"
import { join } from "node:path"
import { lines, type Git } from "../git.ts"

const CODE_FILE = /\.(java|kt|py|js|ts|tsx|jsx|go|rs|rb|php|cs|c|cpp|h|swift|scala|groovy|clj)$/
const SCAN_COMMIT = /scan|hawkscan|security fix|vulnerability|resolve CWE/i

function codeFiles(output: string | undefined): string[] {
  return lines(output).filter((file) => CODE_FILE.test(file))
}

/** The number of code files modified (working tree and index against HEAD, else the index,
 * else commits of the last hour) when no scan evidence is found; else undefined. */
export async function unscannedCodeChanges(git: Git, dir: string): Promise<number | undefined> {
  if ((await git(["rev-parse", "--git-dir"], dir)) === undefined) return undefined
  let modified = codeFiles(await git(["diff", "--name-only", "HEAD"], dir))
  if (modified.length === 0) modified = codeFiles(await git(["diff", "--cached", "--name-only"], dir))
  if (modified.length === 0) {
    modified = codeFiles(await git(["log", "--no-show-signature", "--since=1 hour ago", "--name-only", "--pretty=format:"], dir))
  }
  if (modified.length === 0) return undefined
  if (existsSync(join(dir, "findings.json")) || existsSync(join(dir, "hawk_scan_output.json"))) return undefined
  const recent = await git(["log", "--no-show-signature", "--since=1 hour ago", "--oneline"], dir)
  if (lines(recent).some((line) => SCAN_COMMIT.test(line))) return undefined
  return new Set(modified).size
}

export function stopReminder(fileCount: number): string {
  return `Code files were modified this session (${fileCount} file(s)) but no HawkScan security scan was detected. Consider running the hawkscan skill to scan for vulnerabilities before shipping.`
}
