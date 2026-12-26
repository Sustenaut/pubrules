// Release flow: audit judged on a branch, author rebases, queue lands, nightly moves pins, prepare.
module flow {
  const LAND: str            // how a PR lands: "merge" keeps its commits, "squash" replaces them
  const CHECK_ANCESTOR: bool // audit.py's unreachable_commit (#387), at the PR gate and at prepare
  const PINS_IN_SCOPE: bool  // false since audit_scope.py blanks the pins (#405)
  const MAX: int

  type Option[a] = Some(a) | None
  type Audit = { commit: int, code: int, pins: int, again: bool } // again: judged again after a rebase

  var onMain: Set[int]          // commit ids reachable from main
  var code: int                 // what main's code is
  var pins: int                 // what main's version pins are
  var branch: Option[{ commits: Set[int], base: int, audit: Audit }]
  var landed: Option[Audit]     // the audit file on main
  var released: Option[Audit]
  var refused: bool
  var moves: int                // main has moved this many times (branch is behind when base < moves)
  var fresh: int

  action keep = all { onMain' = onMain, code' = code, pins' = pins, branch' = branch, landed' = landed,
    released' = released, refused' = refused, moves' = moves, fresh' = fresh }

  action init = all { onMain' = Set(0), code' = 0, pins' = 0, branch' = None, landed' = None,
    released' = None, refused' = false, moves' = 0, fresh' = 1 }

  action judge = all { fresh < MAX, branch == None, landed == None,
    branch' = Some({ commits: Set(fresh), base: moves, audit: { commit: fresh, code: code, pins: pins, again: false } }),
    fresh' = fresh + 1, onMain' = onMain, code' = code, pins' = pins, landed' = landed,
    released' = released, refused' = refused, moves' = moves }

  // The author rebases: new commit ids, the audit file still names the old one.
  action rebase = match branch {
    | None => all { false, keep }
    | Some(b) => all { fresh < MAX, b.base < moves,
        branch' = Some({ commits: Set(fresh), base: moves, audit: b.audit }),
        fresh' = fresh + 1, onMain' = onMain, code' = code, pins' = pins, landed' = landed,
        released' = released, refused' = refused, moves' = moves } }

  // The author judges the rebased branch again, so its audit names a commit it has.
  action rescope = match branch {
    | None => all { false, keep }
    | Some(b) => all { fresh < MAX, not(b.commits.contains(b.audit.commit)),
        branch' = Some({ commits: b.commits.union(Set(fresh)), base: b.base,
          audit: { commit: fresh, code: code, pins: pins, again: true } }),
        fresh' = fresh + 1, onMain' = onMain, code' = code, pins' = pins, landed' = landed,
        released' = released, refused' = refused, moves' = moves } }

  // The PR lands when its gate passes.
  action land = match branch {
    | None => all { false, keep }
    | Some(b) => all { fresh < MAX, b.base == moves,
        CHECK_ANCESTOR implies b.commits.contains(b.audit.commit),
        onMain' = if (LAND == "merge") onMain.union(b.commits).union(Set(fresh)) else onMain.union(Set(fresh)),
        landed' = Some(b.audit), branch' = None, fresh' = fresh + 1, moves' = moves + 1,
        code' = code, pins' = pins, released' = released, refused' = refused } }

  action move(dc, dp) = all { fresh < MAX, onMain' = onMain.union(Set(fresh)), code' = code + dc, pins' = pins + dp,
    fresh' = fresh + 1, moves' = moves + 1, branch' = branch, landed' = landed, released' = released, refused' = refused }
  action nightly = all { move(0, 1), true }     // version pins move
  action change = all { move(1, 0), true }      // the judged code changes
  action unrelated = all { move(0, 0), true }  // a merge outside what the audit judged

  def current(a) = and { a.code == code, PINS_IN_SCOPE implies a.pins == pins,
    CHECK_ANCESTOR implies onMain.contains(a.commit) }

  action prepare = match landed {
    | None => all { false, keep }
    | Some(a) => all { released == None,
        released' = if (current(a)) Some(a) else None, refused' = not(current(a)),
        onMain' = onMain, code' = code, pins' = pins, branch' = branch, landed' = landed, moves' = moves, fresh' = fresh } }

  action step = any { judge, rebase, rescope, land, nightly, change, unrelated, prepare }

  // @rule:audit.on-main
  // A release names a judgement that can be found on main.
  val auditedOnMain = match released { | None => true | Some(a) => onMain.contains(a.commit) }
  // Broken on purpose: a release is possible at all.
  val nothingReleased = released == None
  // Broken on purpose: so is one whose audit was judged again.
  val nothingRescopedReleased = match released { | None => true | Some(a) => not(a.again) }
  // @rule:audit_scope.pins
  // Prepare refuses only when the judged code really changed.
  val refusesOnlyRealChange = refused implies match landed { | None => true | Some(a) => a.code != code }

  // What makes both properties hold for any number of steps: each step keeps
  // this true, and it implies them under the rules in force (README.md, "For any size").
  val whole = and {
    auditedOnMain,
    refusesOnlyRealChange,
    match branch { | None => true | Some(b) => and { landed == None, b.audit.code <= code } },
    match landed { | None => not(refused) | Some(a) => and {
      a.code <= code, onMain.contains(a.commit), refused implies a.code < code } },
  }
}
module before    { import flow(LAND="merge",  CHECK_ANCESTOR=false, PINS_IN_SCOPE=true,  MAX=7).* }
module ancestor  { import flow(LAND="merge",  CHECK_ANCESTOR=true,  PINS_IN_SCOPE=true,  MAX=7).* }
module now       { import flow(LAND="merge",  CHECK_ANCESTOR=true,  PINS_IN_SCOPE=false, MAX=7).* }
module squash    { import flow(LAND="squash", CHECK_ANCESTOR=true,  PINS_IN_SCOPE=false, MAX=7).* }
