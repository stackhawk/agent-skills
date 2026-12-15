// The end-of-turn reminder runs the heuristic of plugins/hawkscan/hooks/stop: modified code
// files (working tree or index against HEAD, else the index, else commits of the last hour)
// and no scan evidence (findings files, scan-related commits of the last hour).
import assert from "node:assert/strict"
import { describe, it } from "node:test"
import { nodeGit } from "../lib/git.ts"
import { unscannedCodeChanges } from "../lib/hawkscan/stop-check.ts"
import { commitFile, git, gitWith, makeRepo, tempDir, write } from "./helpers.ts"

function oldRepo(): string {
  // A repository whose only commit is two hours old, so "commits of the last hour" is empty.
  const dir = tempDir()
  git(dir, "init", "-q", "-b", "main")
  const old = new Date(Date.now() - 2 * 3600 * 1000).toISOString()
  write(dir, "README.md")
  write(dir, "main.py", "print(0)\n")
  git(dir, "add", ".")
  gitWith({ GIT_COMMITTER_DATE: old, GIT_AUTHOR_DATE: old }, dir, "commit", "-q", "-m", "init")
  return dir
}

describe("unscannedCodeChanges", () => {
  it("is silent outside a git repository", async () => {
    assert.equal(await unscannedCodeChanges(nodeGit, tempDir()), undefined)
  })

  it("is silent when nothing changed", async () => {
    assert.equal(await unscannedCodeChanges(nodeGit, oldRepo()), undefined)
  })

  it("counts a modified code file", async () => {
    const repo = oldRepo()
    write(repo, "main.py", "print(1)\n")
    assert.equal(await unscannedCodeChanges(nodeGit, repo), 1)
  })

  it("is silent for a documentation-only change", async () => {
    const repo = oldRepo()
    write(repo, "README.md", "changed\n")
    assert.equal(await unscannedCodeChanges(nodeGit, repo), undefined)
  })

  it("counts a staged new code file", async () => {
    const repo = oldRepo()
    write(repo, "new.ts", "export {}\n")
    git(repo, "add", "new.ts")
    assert.equal(await unscannedCodeChanges(nodeGit, repo), 1)
  })

  it("counts code files of the last hour's commits", async () => {
    const repo = makeRepo()
    commitFile(repo, "a.go", "add a")
    commitFile(repo, "b.rs", "add b")
    assert.equal(await unscannedCodeChanges(nodeGit, repo), 2)
  })

  it("is silent when findings.json shows a scan", async () => {
    const repo = oldRepo()
    write(repo, "main.py", "print(1)\n")
    write(repo, "findings.json", "{}\n")
    assert.equal(await unscannedCodeChanges(nodeGit, repo), undefined)
  })

  it("is silent after a scan-related commit of the last hour", async () => {
    const repo = makeRepo()
    commitFile(repo, "a.py", "security fix for the login form")
    assert.equal(await unscannedCodeChanges(nodeGit, repo), undefined)
  })
})
