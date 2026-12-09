// Registers the skills a package carries in its skills/ folder.
//
// Each skills/<id>/SKILL.md becomes the skill <id>: the folder name is the ID, as OpenCode
// gives a skill folder in .opencode/skills or .agents/skills. A skill whose ID is already
// registered (by another StackHawk plugin, such as the wingman bundle next to hawkscan) is
// left as it is, so every skill is listed once. A skill file of the same ID in the project or
// the user's skill folders replaces the plugin's copy: OpenCode merges those afterwards.
import { readdirSync, readFileSync, statSync } from "node:fs"
import { join } from "node:path"
import type { Plugin } from "@opencode/plugin"

type SkillEditor = Parameters<Parameters<Plugin.Context["skill"]["transform"]>[0]>[0]
type SkillInfo = Parameters<SkillEditor["add"]>[0]

export interface PackageSkill {
  readonly id: string
  readonly name: string
  readonly description?: string
  /** The absolute path of SKILL.md. The skill tool reports its folder, so references/ resolve. */
  readonly path: string
  /** The body after the frontmatter, as OpenCode reads a skill file. */
  readonly content: string
}

const FRONTMATTER = /^---\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)/

/** The scalar fields of YAML frontmatter: plain and quoted values, and `>` / `|` block
 * scalars (folded into one line, or kept as lines). Enough for SKILL.md; not a YAML parser. */
export function parseFrontmatter(text: string): { fields: Record<string, string>; body: string } {
  const match = FRONTMATTER.exec(text)
  if (!match) return { fields: {}, body: text }
  const fields: Record<string, string> = {}
  const rows = match[1].split(/\r?\n/)
  for (let i = 0; i < rows.length; i++) {
    const field = /^([A-Za-z0-9_-]+):[ \t]*(.*)$/.exec(rows[i])
    if (!field) continue
    const [, key, raw] = field
    const value = raw.replace(/[ \t]+#.*$/, "").trim()
    if (/^[>|][+-]?$/.test(value)) {
      const block: string[] = []
      while (i + 1 < rows.length && (rows[i + 1].trim() === "" || /^[ \t]/.test(rows[i + 1]))) {
        block.push(rows[++i].trim())
      }
      while (block.length > 0 && block[block.length - 1] === "") block.pop()
      fields[key] = value.startsWith(">") ? block.filter((l) => l !== "").join(" ") : block.join("\n")
    } else if (/^(["']).*\1$/.test(value) && value.length >= 2) {
      fields[key] = value.slice(1, -1)
    } else {
      fields[key] = value
    }
  }
  return { fields, body: text.slice(match[0].length) }
}

/** The skills in dir: one per subfolder that holds a SKILL.md, sorted by ID. */
export function readPackageSkills(dir: string): PackageSkill[] {
  let names: string[]
  try {
    names = readdirSync(dir).sort()
  } catch {
    return []
  }
  const skills: PackageSkill[] = []
  for (const id of names) {
    const path = join(dir, id, "SKILL.md")
    try {
      if (!statSync(path).isFile()) continue
      const { fields, body } = parseFrontmatter(readFileSync(path, "utf8"))
      skills.push({ id, name: fields.name || id, description: fields.description || undefined, path, content: body })
    } catch {
      // An unreadable skill is skipped; the others still register.
    }
  }
  return skills
}

/** Adds each skill whose ID no plugin registered before. Returns the IDs this call added. */
export function addMissingSkills(editor: Pick<SkillEditor, "get" | "add">, skills: readonly PackageSkill[]): string[] {
  const added: string[] = []
  for (const skill of skills) {
    if (editor.get(skill.id) !== undefined) continue
    const info: Record<string, string> = { id: skill.id, name: skill.name, path: skill.path, content: skill.content }
    if (skill.description !== undefined) info.description = skill.description
    editor.add(info as unknown as SkillInfo)
    added.push(skill.id)
  }
  return added
}

/** Registers the skills of a package's skills/ folder with OpenCode. */
export async function registerSkills(context: Pick<Plugin.Context, "skill">, dir: string): Promise<void> {
  const skills = readPackageSkills(dir)
  if (skills.length === 0) return
  await context.skill.transform((editor) => {
    try {
      addMissingSkills(editor, skills)
    } catch {
      // Never throw into OpenCode.
    }
  })
}
