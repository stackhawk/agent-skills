// The post-commit scan instruction: the OpenCode port of plugins/hawkscan/hooks/post-commit-scan.
//
// Like the Claude hook, it acts only on a shell command that runs `git ... commit`
// (runsGitCommit). OpenCode calls the plugin before and after each shell tool call, so this
// port then confirms the commit by comparing the repository: it counts the HEAD reflog entries
// before the call, and after it reads the entries the call added. The newest `commit` entry
// among them (commit, amend, merge commit, initial commit) is the commit to scan. A command that
// does not run `git commit` (`npm version`, `sleep`) queues nothing even when a commit lands
// during the call from elsewhere; a failed commit and a commit in a repository the command did
// not name keep it silent too; a `git -C <dir>` repository is checked too. Later entries of the
// same command (a push, a checkout, a pull --rebase) are allowed; when a rebase of the branch
// the commit was made on rewrote it, the branch's new tip is the commit to scan, as in the
// Claude hook.
import { existsSync } from "node:fs"
import { homedir } from "node:os"
import { isAbsolute, join, resolve } from "node:path"
import { lines, type Git } from "../git.ts"

export interface RepoSnapshot {
  /** The repository's absolute git directory: the key that two paths of one repository share. */
  readonly gitDir: string
  /** A folder inside the repository to run git in. */
  readonly dir: string
  /** HEAD reflog entries before the call. */
  readonly entries: number
}

export interface Commit {
  readonly sha: string
  readonly shortSha: string
  readonly dir: string
}

const GIT_COMMIT =
  /(?:^|[;&|(`\n])\s*(?:(?:!|\{|if|then|elif|else|do|while|until|time)\s+)*(?:[A-Za-z_]\w*=\S*\s+)*(?:\S*\/)?git(?:\s+(?:-c\s+\S+|-C\s+(?:"[^"]*"|'[^']*'|[^\s;&|()`]+)|--no-pager|-[pP]))*\s+commit(?=$|[\s;&|()`])/

/** True when a shell command runs `git commit`, with any of git's -c, -C, --no-pager, -p and -P
 * options before it; `git commit-tree` and `echo git commit` are not. */
export function runsGitCommit(command: string): boolean {
  return GIT_COMMIT.test(command)
}

/** The folders a shell command can commit in: its working folder, and each `git -C <dir>`. */
export function commandFolders(command: string, workdir: string, home = homedir()): string[] {
  const folders = [workdir]
  const pattern = /(?:^|[\s;&|(`])git((?:\s+(?:-c\s+\S+|--no-pager|-[pP]|-C\s+(?:"[^"]*"|'[^']*'|[^\s;&|()`]+)))+)/g
  for (const match of command.matchAll(pattern)) {
    for (const option of match[1].matchAll(/-C\s+("([^"]*)"|'([^']*)'|([^\s;&|()`]+))/g)) {
      let dir = option[2] ?? option[3] ?? option[4] ?? ""
      if (dir === "~") dir = home
      else if (dir.startsWith("~/")) dir = join(home, dir.slice(2))
      folders.push(isAbsolute(dir) ? dir : resolve(workdir, dir))
    }
  }
  return [...new Set(folders)]
}

async function reflogCount(git: Git, dir: string): Promise<number> {
  return lines(await git(["reflog", "show", "--format=%H", "HEAD", "--"], dir)).length
}

/** The repositories of the folders, each once, with their HEAD reflog sizes. */
export async function snapshot(git: Git, folders: readonly string[]): Promise<RepoSnapshot[]> {
  const repos = new Map<string, RepoSnapshot>()
  for (const dir of folders) {
    const gitDir = (await git(["rev-parse", "--absolute-git-dir"], dir))?.trim()
    if (!gitDir || repos.has(gitDir)) continue
    repos.set(gitDir, { gitDir, dir, entries: await reflogCount(git, dir) })
  }
  return [...repos.values()]
}

/** The commit the call made in one repository, or undefined. */
export async function commitSince(git: Git, before: RepoSnapshot): Promise<Commit | undefined> {
  const added = (await reflogCount(git, before.dir)) - before.entries
  if (added <= 0) return undefined
  const entries = lines(await git(["reflog", "show", "-n", String(added), "--format=%H %gs", "HEAD", "--"], before.dir))
  let sha: string | undefined
  const rebased: string[] = []
  for (const entry of entries) {
    const space = entry.indexOf(" ")
    const entrySha = entry.slice(0, space)
    const subject = entry.slice(space + 1)
    if (subject.startsWith("commit")) {
      sha = entrySha
      break
    }
    const finish = /rebase.*\(finish\): returning to refs\/heads\/(.+)$/.exec(subject)
    if (finish) rebased.push(finish[1])
  }
  if (sha === undefined) return undefined
  for (const branch of rebased) {
    const branchLog = await git(["reflog", "show", "-n", "50", "--format=%H %gs", `refs/heads/${branch}`, "--"], before.dir)
    if (lines(branchLog).some((line) => line.startsWith(`${sha} commit`))) {
      sha = (await git(["rev-parse", `refs/heads/${branch}`], before.dir))?.trim() || sha
      break
    }
  }
  const shortSha = (await git(["rev-parse", "--short", sha], before.dir))?.trim() || "unknown"
  return { sha, shortSha, dir: before.dir }
}

const SCAN_COMMIT = /scan|hawkscan|security fix|vulnerability|resolve CWE/i

/** True when a scan seems to have run already: findings files in the working folder, or a
 * scan-related commit in the last five minutes. */
export async function scanEvidence(git: Git, workdir: string, repoDir: string): Promise<boolean> {
  if (existsSync(join(workdir, "findings.json")) || existsSync(join(workdir, "hawk_scan_output.json"))) return true
  const recent = await git(["log", "--no-show-signature", "--since=5 minutes ago", "--oneline"], repoDir)
  return lines(recent).some((line) => SCAN_COMMIT.test(line))
}

/** The commit a shell call made, unless a scan already ran. */
export async function commitToScan(git: Git, before: readonly RepoSnapshot[], workdir: string): Promise<Commit | undefined> {
  for (const repo of before) {
    const commit = await commitSince(git, repo)
    if (commit === undefined) continue
    if (await scanEvidence(git, workdir, repo.dir)) return undefined
    return commit
  }
  return undefined
}

export function postCommitInstruction(commit: Commit): string {
  return `<hawkscan-post-commit>
Code committed at ${commit.shortSha} (${commit.sha}). Invoke hawkscan to scan this commit. The scan results will be associated with commit ${commit.shortSha}.

If the application is running and HAWK_API_KEY is set, run the scan now. Fix all findings, commit fixes, then rescan to verify.
</hawkscan-post-commit>`
}
