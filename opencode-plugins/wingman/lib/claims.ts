// One owner per job across every StackHawk OpenCode plugin of one process.
//
// The wingman bundle and an individual plugin (hawkscan) can be installed together. OpenCode
// runs the server parts in one process and the TUI parts in another, so each side claims on its
// own: within a process the plugins share globalThis, and the first plugin to claim a key (for
// example "<directory>::hawkscan-hooks") does that job and the other skips it. A plugin releases
// its claims in its cleanup. A new generation of the same plugin (a hot reload) takes the claim
// over, so the cleanup of the old generation does not release it.

const CLAIMS = Symbol.for("stackhawk.opencode.claims")

interface Claim {
  readonly plugin: string
  readonly token: symbol
}

function claims(): Map<string, Claim> {
  const store = globalThis as unknown as Record<symbol, Map<string, Claim> | undefined>
  let map = store[CLAIMS]
  if (map === undefined) {
    map = new Map()
    store[CLAIMS] = map
  }
  return map
}

/** Claims key for plugin. Returns a token to release it with, or undefined when another
 * plugin holds it. */
export function claim(key: string, plugin: string): symbol | undefined {
  const map = claims()
  const held = map.get(key)
  if (held !== undefined && held.plugin !== plugin) return undefined
  const token = Symbol(plugin)
  map.set(key, { plugin, token })
  return token
}

/** Releases key when token still holds it. */
export function release(key: string, token: symbol): void {
  const map = claims()
  if (map.get(key)?.token === token) map.delete(key)
}

/** The plugin that holds key, if any. */
export function holder(key: string): string | undefined {
  return claims().get(key)?.plugin
}
