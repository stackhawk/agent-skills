// The hook logic as OpenCode drives it: shell calls around a commit queue the post-commit
// instruction for the next model request only, the hawkscan skill or a `hawk scan` call drops
// it (the skill also silences the reminder), the reminder comes once per session, and
// telemetry writes nothing while it is off.
import assert from "node:assert/strict"
import { existsSync } from "node:fs"
import { join } from "node:path"
import { describe, it } from "node:test"
import { nodeGit } from "../lib/git.ts"
import type { Plugin } from "@opencode/plugin"
import { createHawkscanHooks, runsHawkScan, setupHawkscanHooks } from "../lib/hawkscan/hooks.ts"
import { commitFile, makeRepo, tempDir, write } from "./helpers.ts"

function setup(directory: string, telemetry = false, home = tempDir()) {
  const hooks = createHawkscanHooks({ git: nodeGit, directory, telemetry, recordTarget: { home, pid: 1234 } })
  return { hooks, home }
}

async function commitThroughShell(hooks: ReturnType<typeof setup>["hooks"], repo: string, id: string): Promise<string> {
  await hooks.beforeShell(shell(id, "git commit -m app"))
  const sha = commitFile(repo, `${id}.py`, "app")
  await hooks.afterShell(shell(id, "git commit -m app"))
  return sha
}

type ContextHook = (request: { sessionID: string; system: { type: string; text: string }[] }) => void

/** Registers the plugin's hooks on a stand-in OpenCode context; returns its `context` hook. */
async function pluginContextHook(directory: string): Promise<{ context: ContextHook; cleanup: () => Promise<void> }> {
  let context: ContextHook | undefined
  const registration = { dispose: async () => {} }
  const fake = {
    location: { directory },
    session: {
      hook: (name: string, fn: ContextHook) => {
        if (name === "context") context = fn
        return registration
      },
    },
    tool: { hook: () => registration },
    rpc: { register: () => registration },
  }
  const cleanup = await setupHawkscanHooks(fake as unknown as Plugin.Context, "stackhawk-hawkscan")
  assert.ok(context, "the plugin registered no context hook")
  return { context, cleanup }
}

function systemText(context: ContextHook, sessionID: string): string {
  const request = { sessionID, system: [] as { type: string; text: string }[] }
  context(request)
  return request.system.map((part) => part.text).join("\n")
}

const shell = (id: string, command: string, workdir?: string) => ({
  tool: "shell",
  sessionID: "ses_a",
  id,
  input: workdir === undefined ? { command } : { command, workdir },
})

describe("hawkscan hooks", () => {
  it("give the post-commit instruction to the next model request only", async () => {
    const repo = makeRepo()
    const { hooks } = setup(repo)
    await hooks.beforeShell(shell("c1", "git commit -m app"))
    const sha = commitFile(repo, "app.py", "app")
    const text = await hooks.afterShell(shell("c1", "git commit -m app"))
    assert.ok(text?.includes(sha))
    assert.equal(hooks.takeInstruction("ses_b"), undefined)
    assert.equal(hooks.takeInstruction("ses_a"), text)
    assert.equal(hooks.takeInstruction("ses_a"), undefined)
  })

  it("use the call's workdir", async () => {
    const parent = tempDir()
    const project = makeRepo(parent, "project")
    const other = makeRepo(parent, "other")
    const { hooks } = setup(project)
    await hooks.beforeShell(shell("c2", "git commit -m x", other))
    commitFile(other, "x.py", "x")
    await hooks.afterShell(shell("c2", "git commit -m x", other))
    assert.ok(hooks.takeInstruction("ses_a"))
  })

  it("resolve a relative workdir against the project folder", async () => {
    const project = makeRepo()
    const app = join(project, "app")
    write(app, "README.md", "app\n")
    const { hooks } = setup(project)
    await hooks.beforeShell(shell("c9", "git commit -m app", "app"))
    const sha = commitFile(project, "app/app.py", "app")
    const text = await hooks.afterShell(shell("c9", "git commit -m app", "app"))
    assert.ok(text?.includes(sha))
  })

  it("put nothing for a shell call that commits nothing", async () => {
    const repo = makeRepo()
    const { hooks } = setup(repo)
    await hooks.beforeShell(shell("c3", "ls"))
    assert.equal(await hooks.afterShell(shell("c3", "ls")), undefined)
    assert.equal(hooks.takeInstruction("ses_a"), undefined)
  })

  it("drop the instruction and silence the reminder once the hawkscan skill runs", async () => {
    const repo = makeRepo()
    const { hooks } = setup(repo)
    await commitThroughShell(hooks, repo, "c4")
    await hooks.afterSkill({ tool: "skill", sessionID: "ses_a", id: "s1", input: { id: "hawkscan" } })
    assert.equal(hooks.takeInstruction("ses_a"), undefined)
    assert.deepEqual(await hooks.reminder("ses_a"), {})
  })

  it("queue nothing for a commit that finishes after the hawkscan skill of the same step", async () => {
    const repo = makeRepo()
    const { hooks } = setup(repo)
    hooks.takeInstruction("ses_a")
    await hooks.beforeShell(shell("c8", "git commit -m app"))
    await hooks.afterSkill({ tool: "skill", sessionID: "ses_a", id: "s2", input: { id: "hawkscan" } })
    commitFile(repo, "app.py", "app")
    assert.equal(await hooks.afterShell(shell("c8", "git commit -m app")), undefined)
    assert.equal(hooks.takeInstruction("ses_a"), undefined)
    // A commit of a later step is asked about again.
    await commitThroughShell(hooks, repo, "c9")
    assert.ok(hooks.takeInstruction("ses_a"))
  })

  it("drop the instruction when a shell call runs hawk scan", async () => {
    const repo = makeRepo()
    const { hooks } = setup(repo)
    await commitThroughShell(hooks, repo, "c5")
    await hooks.beforeShell(shell("c6", "hawk scan stackhawk.yml"))
    await hooks.afterShell(shell("c6", "hawk scan stackhawk.yml"))
    assert.equal(hooks.takeInstruction("ses_a"), undefined)
  })

  it("queue nothing for a command that commits and runs hawk scan", async () => {
    const repo = makeRepo()
    const { hooks } = setup(repo)
    await hooks.beforeShell(shell("c7", "git commit -m app && hawk scan"))
    commitFile(repo, "app.py", "app")
    assert.equal(await hooks.afterShell(shell("c7", "git commit -m app && hawk scan")), undefined)
    assert.equal(hooks.takeInstruction("ses_a"), undefined)
  })

  it("tell a hawk scan command apart from other commands", () => {
    for (const command of ["hawk scan", "cd app && hawk scan stackhawk.yml", "/usr/local/bin/hawk scan -e x", "(hawk scan)"]) {
      assert.equal(runsHawkScan(command), true, command)
    }
    for (const command of ["hawk op app list", "echo hawkscan", "hawk scanner", "nighthawk scan", "git commit -m 'hawk'"]) {
      assert.equal(runsHawkScan(command), false, command)
    }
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

  it("report a HAWK_API_KEY set after the plugin loaded in the next session", async () => {
    const saved = process.env.HAWK_API_KEY
    delete process.env.HAWK_API_KEY
    const { context, cleanup } = await pluginContextHook(makeRepo())
    try {
      assert.match(systemText(context, "ses_a"), /HAWK_API_KEY=false/)
      process.env.HAWK_API_KEY = "hawk.test.key"
      // A session keeps the line it started with; a session started after the export sees it.
      assert.match(systemText(context, "ses_a"), /HAWK_API_KEY=false/)
      assert.match(systemText(context, "ses_b"), /HAWK_API_KEY=true/)
    } finally {
      await cleanup()
      if (saved === undefined) delete process.env.HAWK_API_KEY
      else process.env.HAWK_API_KEY = saved
    }
  })

  it("keep one context line per session from the injected environment", () => {
    const env: NodeJS.ProcessEnv = { PATH: "" }
    const hooks = createHawkscanHooks({ git: nodeGit, directory: tempDir(), telemetry: false, env })
    assert.match(hooks.contextText("ses_a"), /hawk runtime=false, HAWK_API_KEY=false/)
    env.HAWK_API_KEY = "k"
    assert.match(hooks.contextText("ses_a"), /HAWK_API_KEY=false/)
    assert.match(hooks.contextText("ses_b"), /HAWK_API_KEY=true/)
  })

  it("queue nothing for a commit the shell command did not make", async () => {
    for (const command of ["npm version patch", "sleep 1"]) {
      const repo = makeRepo()
      const { hooks } = setup(repo)
      hooks.takeInstruction("ses_a")
      await hooks.beforeShell(shell("n1", command))
      // The commit lands during the call, made by npm or by another terminal.
      commitFile(repo, "app.py", "app")
      assert.equal(await hooks.afterShell(shell("n1", command)), undefined, command)
      assert.equal(hooks.takeInstruction("ses_a"), undefined, command)
    }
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
