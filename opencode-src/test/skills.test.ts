// Skill registration: each skills/<id>/SKILL.md is the skill <id>, with the body after the
// frontmatter as its content (as OpenCode reads a skill file), and an ID another plugin
// registered first is skipped, so the bundle and an individual plugin list each skill once.
import assert from "node:assert/strict"
import { join } from "node:path"
import { describe, it } from "node:test"
import { addMissingSkills, parseFrontmatter, readPackageSkills } from "../lib/skills.ts"
import { tempDir, write } from "./helpers.ts"

const SKILL = `---
name: api
version: 1.2.3
description: >
  Query the platform.
  Do NOT scan.
license: "MIT"
note: |
  line one
  line two
---

# Body
text
`

function fakeEditor(existing: string[] = []) {
  const skills = new Map<string, Record<string, unknown>>(existing.map((id) => [id, { id }]))
  return {
    skills,
    get: (id: string) => skills.get(id) as never,
    add: (skill: unknown) => {
      const info = skill as Record<string, unknown>
      skills.set(String(info.id), info)
    },
  }
}

describe("parseFrontmatter", () => {
  it("reads plain, quoted, folded and literal values, and returns the body", () => {
    const { fields, body } = parseFrontmatter(SKILL)
    assert.equal(fields.name, "api")
    assert.equal(fields.version, "1.2.3")
    assert.equal(fields.description, "Query the platform. Do NOT scan.")
    assert.equal(fields.license, "MIT")
    assert.equal(fields.note, "line one\nline two")
    assert.equal(body, "\n# Body\ntext\n")
  })

  it("leaves text without frontmatter as the body", () => {
    assert.deepEqual(parseFrontmatter("# no frontmatter\n"), { fields: {}, body: "# no frontmatter\n" })
  })
})

describe("readPackageSkills", () => {
  it("lists each folder with a SKILL.md as a skill named by its folder", () => {
    const dir = tempDir()
    write(dir, "stackhawk-api/SKILL.md", SKILL)
    write(dir, "stackhawk-api/references/x.md")
    write(dir, "not-a-skill/README.md")
    const skills = readPackageSkills(dir)
    assert.equal(skills.length, 1)
    assert.equal(skills[0].id, "stackhawk-api")
    assert.equal(skills[0].name, "api")
    assert.equal(skills[0].description, "Query the platform. Do NOT scan.")
    assert.equal(skills[0].path, join(dir, "stackhawk-api", "SKILL.md"))
    assert.equal(skills[0].content, "\n# Body\ntext\n")
  })

  it("returns no skills for a missing folder", () => {
    assert.deepEqual(readPackageSkills(join(tempDir(), "missing")), [])
  })
})

describe("addMissingSkills", () => {
  it("adds every skill to an empty registry", () => {
    const dir = tempDir()
    write(dir, "hawkscan/SKILL.md", SKILL.replace("name: api", "name: hawkscan"))
    write(dir, "stackhawk-api/SKILL.md", SKILL)
    const editor = fakeEditor()
    assert.deepEqual(addMissingSkills(editor, readPackageSkills(dir)), ["hawkscan", "stackhawk-api"])
    assert.equal(editor.skills.get("hawkscan")?.name, "hawkscan")
  })

  it("skips the skills an earlier plugin registered", () => {
    const dir = tempDir()
    write(dir, "hawkscan/SKILL.md", SKILL)
    write(dir, "stackhawk-api/SKILL.md", SKILL)
    const editor = fakeEditor(["hawkscan"])
    assert.deepEqual(addMissingSkills(editor, readPackageSkills(dir)), ["stackhawk-api"])
    assert.deepEqual(editor.skills.get("hawkscan"), { id: "hawkscan" })
  })
})
