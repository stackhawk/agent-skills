// The post-commit port reports the commit a shell call made, and only then. The cases follow
// tests/hooks/test_post_commit_scan.py, run against temporary repositories: git runs between
// the snapshot (execute.before) and the check (execute.after), as the agent's command would.
import assert from "node:assert/strict"
import { join } from "node:path"
import { describe, it } from "node:test"
import { nodeGit } from "../lib/git.ts"
import { commandFolders, commitToScan, postCommitInstruction, runsGitCommit, snapshot } from "../lib/hawkscan/post-commit.ts"
import { commitFile, git, gitMayFail, makeRepo, tempDir, write } from "./helpers.ts"

async function around(workdir: string, command: string, run: () => void) {
  const before = await snapshot(nodeGit, commandFolders(command, workdir))
  run()
  return commitToScan(nodeGit, before, workdir)
}

describe("commandFolders", () => {
  it("adds each git -C folder to the working folder", () => {
    assert.deepEqual(commandFolders("git -C ../other commit -m x", "/w/proj", "/home/u"), ["/w/proj", "/w/other"])
    assert.deepEqual(commandFolders('git -c a=b -C "/x y" commit', "/w", "/home/u"), ["/w", "/x y"])
    assert.deepEqual(commandFolders("cd x && git -C ~/r commit", "/w", "/home/u"), ["/w", "/home/u/r"])
    assert.deepEqual(commandFolders("echo git -C", "/w", "/home/u"), ["/w"])
  })
})

describe("runsGitCommit", () => {
  it("is true for a git commit command", () => {
    for (const command of [
      "git commit -m x",
      "git commit",
      "git -C dir commit",
      "git -c a=b commit -m x",
      "/usr/bin/git commit",
      "git --no-pager commit",
      "cd x && git commit -m y",
      "GIT_AUTHOR_NAME=a git commit",
    ]) {
      assert.equal(runsGitCommit(command), true, command)
    }
  })

  it("is false for anything else", () => {
    for (const command of ["git commit-tree HEAD^{tree}", "git commit-graph write", "npm version patch", "echo git commit", "git status", "sleep 1"]) {
      assert.equal(runsGitCommit(command), false, command)
    }
  })
})

describe("commitToScan", () => {
  it("reports a new commit with its short and full sha", async () => {
    const repo = makeRepo()
    let sha = ""
    const commit = await around(repo, "git commit -m 'add app'", () => {
      sha = commitFile(repo, "app.py", "add app")
    })
    assert.equal(commit?.sha, sha)
    assert.equal(commit?.shortSha, git(repo, "rev-parse", "--short", sha))
    assert.match(postCommitInstruction(commit!), new RegExp(`Code committed at ${commit!.shortSha} \\(${sha}\\)`))
  })

  it("is silent for a command that commits nothing", async () => {
    const repo = makeRepo()
    assert.equal(await around(repo, "git log --oneline", () => git(repo, "log", "--oneline")), undefined)
  })

  it("is silent for a failed commit", async () => {
    const repo = makeRepo()
    assert.equal(await around(repo, "git commit -m nothing", () => gitMayFail(repo, "commit", "-m", "nothing")), undefined)
  })

  it("is silent for a checkout, which moves HEAD without a commit", async () => {
    const repo = makeRepo()
    commitFile(repo, "a.py", "a")
    git(repo, "branch", "other", "HEAD~1")
    assert.equal(await around(repo, "git checkout other", () => git(repo, "checkout", "-q", "other")), undefined)
  })

  it("reports an amend", async () => {
    const repo = makeRepo()
    commitFile(repo, "a.py", "a")
    const commit = await around(repo, "git commit --amend", () => git(repo, "commit", "-q", "--amend", "-m", "a2"))
    assert.equal(commit?.sha, git(repo, "rev-parse", "HEAD"))
  })

  it("reports the first commit of a new repository", async () => {
    const dir = join(tempDir(), "fresh")
    git(tempDir(), "init", "-q", "-b", "main", dir)
    const commit = await around(dir, "git commit", () => commitFile(dir, "a.py", "first"))
    assert.equal(commit?.sha, git(dir, "rev-parse", "HEAD"))
  })

  it("reports a commit followed by a checkout in the same command", async () => {
    const repo = makeRepo()
    git(repo, "branch", "other")
    let sha = ""
    const commit = await around(repo, "git commit -m a && git checkout other", () => {
      sha = commitFile(repo, "a.py", "a")
      git(repo, "checkout", "-q", "other")
    })
    assert.equal(commit?.sha, sha)
  })

  it("reports the branch's new tip when a rebase in the same command rewrote the commit", async () => {
    const repo = makeRepo()
    git(repo, "checkout", "-q", "-b", "feature")
    git(repo, "checkout", "-q", "main")
    commitFile(repo, "main.py", "on main")
    git(repo, "checkout", "-q", "feature")
    const commit = await around(repo, "git commit -m f && git rebase main", () => {
      commitFile(repo, "f.py", "feature work")
      git(repo, "rebase", "-q", "main")
    })
    assert.equal(commit?.sha, git(repo, "rev-parse", "feature"))
  })

  it("reports a commit made with git -C in another repository", async () => {
    const parent = tempDir()
    const workdir = makeRepo(parent, "work")
    const other = makeRepo(parent, "other")
    let sha = ""
    const commit = await around(workdir, "git -C ../other commit -m x", () => {
      sha = commitFile(other, "x.py", "x")
    })
    assert.equal(commit?.sha, sha)
    assert.equal(commit?.dir, other)
  })

  it("is silent outside a git repository", async () => {
    assert.equal(await around(tempDir(), "git commit", () => undefined), undefined)
  })

  it("is silent when findings.json shows a scan already ran", async () => {
    const repo = makeRepo()
    write(repo, "findings.json", "{}\n")
    assert.equal(await around(repo, "git commit", () => commitFile(repo, "a.py", "a")), undefined)
  })

  it("is silent when a scan-related commit is recent", async () => {
    const repo = makeRepo()
    commitFile(repo, "s.py", "fix: resolve CWE-79 found by hawkscan")
    assert.equal(await around(repo, "git commit", () => commitFile(repo, "a.py", "a")), undefined)
  })
})
