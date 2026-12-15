// The claims guard: with the wingman bundle and hawkscan installed together, one of them runs
// the hawkscan hooks of a folder, and the other skips them.
import assert from "node:assert/strict"
import { describe, it } from "node:test"
import { claim, holder, release } from "../lib/claims.ts"

describe("claims", () => {
  it("gives a key to the first plugin and refuses another", () => {
    const token = claim("/p::hawkscan-hooks", "stackhawk-hawkscan")
    assert.ok(token)
    assert.equal(claim("/p::hawkscan-hooks", "stackhawk-wingman"), undefined)
    assert.equal(holder("/p::hawkscan-hooks"), "stackhawk-hawkscan")
    release("/p::hawkscan-hooks", token)
    assert.equal(holder("/p::hawkscan-hooks"), undefined)
    assert.ok(claim("/p::hawkscan-hooks", "stackhawk-wingman"))
  })

  it("keys each folder on its own", () => {
    assert.ok(claim("/a::hawkscan-hooks", "stackhawk-hawkscan"))
    assert.ok(claim("/b::hawkscan-hooks", "stackhawk-wingman"))
  })

  it("lets a new generation of the same plugin take over, so the old cleanup keeps it", () => {
    const old = claim("/r::hawkscan-hooks", "stackhawk-hawkscan")!
    const fresh = claim("/r::hawkscan-hooks", "stackhawk-hawkscan")
    assert.ok(fresh)
    release("/r::hawkscan-hooks", old)
    assert.equal(holder("/r::hawkscan-hooks"), "stackhawk-hawkscan")
    release("/r::hawkscan-hooks", fresh)
    assert.equal(holder("/r::hawkscan-hooks"), undefined)
  })

  it("shares one store across copies of the module, through globalThis", async () => {
    const token = claim("/g::hawkscan-hooks", "stackhawk-hawkscan")!
    const copy = await import(`../lib/claims.ts?copy=${Date.now()}`)
    assert.equal(copy.claim("/g::hawkscan-hooks", "stackhawk-wingman"), undefined)
    release("/g::hawkscan-hooks", token)
  })
})
