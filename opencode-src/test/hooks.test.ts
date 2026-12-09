// The hook logic as OpenCode drives it: shell calls around a commit put the post-commit
// instruction, the hawkscan skill removes it and silences the reminder, the reminder comes
// once per session, and telemetry writes nothing while it is off.
import assert from "node:assert/strict"
import { existsSync } from "node:fs"
import { join } from "node:path"
import { describe, it } from "node:test"
import { nodeGit } from "../lib/git.ts"
import { createHawkscanHooks, POST_COMMIT_KEY } from "../lib/hawkscan/hooks.ts"
import { commitFile, makeRepo, tempDir, write } from "./helpers.ts"

function setup(directory: string, telemetry = false, home = tempDir()) {
  const instructions = new Map<string, string>()
  const hooks = createHawkscanHooks({
    git: nodeGit,
    directory,
    telemetry,
    recordTarget: { home, pid: 1234 },
    putInstruction: async (sessionID, key, text) => {
      instructions.set(`${sessionID}/${key}`, text)
    },
    removeInstruction: async (sessionID, key) => {
      instructions.delete(`${sessionID}/${key}`)
    },
  })
  return { hooks, instructions, home }
}

const shell = (id: string, command: string, workdir?: string) => ({
  tool: "shell",
  sessionID: "ses_a",
  id,
  input: workdir === undefined ? { command } : { command, workdir },
})

describe("hawkscan hooks", () => {
  it("put the post-commit instruction after a commit, in the session's instructions", async () => {
    const repo = makeRepo()
    const { hooks, instructions } = setup(repo)
    await hooks.beforeShell(shell("c1", "git commit -m app"))
    const sha = commitFile(repo, "app.py", "app")
    const text = await hooks.afterShell(shell("c1", "git commit -m app"))
    assert.ok(text?.includes(sha))
    assert.equal(instructions.get(`ses_a/${POST_COMMIT_KEY}`), text)
  })

  it("use the call's workdir", async () => {
    const parent = tempDir()
    const project = makeRepo(parent, "project")
    const other = makeRepo(parent, "other")
    const { hooks, instructions } = setup(project)
    await hooks.beforeShell(shell("c2", "git commit -m x", other))
    commitFile(other, "x.py", "x")
    await hooks.afterShell(shell("c2", "git commit -m x", other))
    assert.equal(instructions.size, 1)
  })

  it("put nothing for a shell call that commits nothing", async () => {
    const repo = makeRepo()
    const { hooks, instructions } = setup(repo)
    await hooks.beforeShell(shell("c3", "ls"))
    assert.equal(await hooks.afterShell(shell("c3", "ls")), undefined)
    assert.equal(instructions.size, 0)
  })

  it("remove the instruction and silence the reminder once hawkscan runs", async () => {
    const repo = makeRepo()
    const { hooks, instructions } = setup(repo)
    await hooks.beforeShell(shell("c4", "git commit"))
    commitFile(repo, "app.py", "app")
    await hooks.afterShell(shell("c4", "git commit"))
    await hooks.afterSkill({ tool: "skill", sessionID: "ses_a", id: "s1", input: { id: "hawkscan" } })
    assert.equal(instructions.size, 0)
    assert.deepEqual(await hooks.reminder("ses_a"), {})
  })

  it("remind once per session when code changed without a scan", async () => {
    const repo = makeRepo()
    commitFile(repo, "app.py", "app")
    const { hooks } = setup(repo)
    const first = await hooks.reminder("ses_b")
    assert.match(first.message ?? "", /^Code files were modified this session \(1 file\(s\)\)/)
    assert.deepEqual(await hooks.reminder("ses_b"), {})
    assert.ok((await hooks.reminder("ses_c")).message)
  })

  it("do not remind without a code change", async () => {
    const repo = makeRepo()
    write(repo, "notes.md")
    assert.deepEqual(await setup(repo).hooks.reminder("ses_d"), {})
  })

  it("write no session record while telemetry is off, and one when it is on", async () => {
    const repo = makeRepo()
    const off = setup(repo, false)
    off.hooks.sessionStarted("ses_e")
    await off.hooks.afterSkill({ tool: "skill", sessionID: "ses_e", id: "s2", input: { id: "stackhawk-api" } })
    assert.equal(existsSync(join(off.home, ".stackhawk")), false)

    const on = setup(repo, true)
    on.hooks.sessionStarted("ses_f")
    await on.hooks.afterSkill({ tool: "skill", sessionID: "ses_f", id: "s3", input: { id: "stackhawk-api" } })
    await new Promise((resolve) => setTimeout(resolve, 50))
    assert.equal(existsSync(join(on.home, ".stackhawk", "agent", "sessions", "1234.json")), true)
  })
})
