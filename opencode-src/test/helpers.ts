// Temporary git repositories for the hook tests. Each test gets its own folder, removed at the
// end, and git runs with a fixed identity and without the user's git configuration.
import { execFileSync } from "node:child_process"
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { dirname, join } from "node:path"
import { after } from "node:test"
import { fileURLToPath } from "node:url"

export const REPO_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")

const ENV: NodeJS.ProcessEnv = {
  ...process.env,
  GIT_AUTHOR_NAME: "t",
  GIT_AUTHOR_EMAIL: "t@example.com",
  GIT_COMMITTER_NAME: "t",
  GIT_COMMITTER_EMAIL: "t@example.com",
  GIT_CONFIG_GLOBAL: "/dev/null",
  GIT_CONFIG_NOSYSTEM: "1",
}
// The plugin's git runner reads process.env: give it the same isolation.
Object.assign(process.env, {
  GIT_CONFIG_GLOBAL: ENV.GIT_CONFIG_GLOBAL,
  GIT_CONFIG_NOSYSTEM: ENV.GIT_CONFIG_NOSYSTEM,
})

const scratch: string[] = []
after(() => {
  for (const dir of scratch) rmSync(dir, { recursive: true, force: true })
})

export function tempDir(): string {
  const dir = mkdtempSync(join(tmpdir(), "stackhawk-opencode-"))
  scratch.push(dir)
  return dir
}

export function git(cwd: string, ...args: string[]): string {
  return gitWith({}, cwd, ...args)
}

/** git with extra environment, such as GIT_COMMITTER_DATE. */
export function gitWith(extra: NodeJS.ProcessEnv, cwd: string, ...args: string[]): string {
  return execFileSync("git", args, { cwd, env: { ...ENV, ...extra }, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }).trim()
}

/** Runs git and ignores a failure (a commit with nothing to commit). */
export function gitMayFail(cwd: string, ...args: string[]): void {
  try {
    git(cwd, ...args)
  } catch {
    // expected
  }
}

/** A repository on branch main with one commit, "init". */
export function makeRepo(parent = tempDir(), name = "repo"): string {
  const dir = join(parent, name)
  mkdirSync(dir, { recursive: true })
  git(dir, "init", "-q", "-b", "main")
  git(dir, "commit", "-q", "--allow-empty", "-m", "init")
  return dir
}

export function write(dir: string, file: string, text = "x\n"): void {
  mkdirSync(dirname(join(dir, file)), { recursive: true })
  writeFileSync(join(dir, file), text)
}

export function commitFile(dir: string, file: string, message: string, text = "print(1)\n"): string {
  write(dir, file, text)
  git(dir, "add", file)
  git(dir, "commit", "-q", "-m", message)
  return git(dir, "rev-parse", "HEAD")
}
