# A model of the release flow

`release-flow.qnt` is a short [Quint](https://quint-lang.org) model of how an
audit gets from a branch to a release. The rules it checks span several
people, branches and repositories, where a test of one program sees only the
order its author thought of. A search visits every state the model can reach,
so an order nobody thought of is found too.

| Property | Rule it checks | What it asks |
| --- | --- | --- |
| `auditedOnMain` | `audit.on-main` | Does a release always name an audit whose commit is on main? |
| `refusesOnlyRealChange` | `audit_scope.pins` | Is one refused only when the audited code really changed? |

`refusesOnlyRealChange` checks the first half of its rule, that a moved pin leaves an
audit current. That a change to what CI runs makes one stale is for the rule's
scenarios to show.

```sh
make models        # needs Node and Java
```

`features/` says what each search must find. The model holds the rules in
force (`now`) and three versions with one or more of them missing, so the
suite also shows that the search catches the faults it was written for. A
search that finds nothing under a rule known to be broken fails. The steps are
pubtest's (its GRAMMAR.md, "Quint models").

## What the searches found

- **Without the ancestor check, an audit whose commit a rebase replaced is
  released**, and nothing on main has the commit it names (#387).
- **While pins count, a moved one refuses a release nothing else changed**,
  with or without the ancestor check (#405).
- **The ancestor check needs pull requests to land as merge commits.** A
  squash or a rebase by GitHub replaces the audited commit, so every audit
  would then be refused. The ruleset `pubrules protect` applies allows merge
  commits only; a change to that must come with a change to the check.

## What it does not show

A model is a description, and nothing here reads the Python: the rules'
scenarios in `tests/features` test that. When `unreachable_commit` in
`src/pubrules/audit.py`, or what `src/pubrules/audit_scope.py` leaves out of a
scope, changes, change the model in the same pull request.

A search is complete for the size the model fixes: seven commits.

## For any size

Quint can also hand a model to [Veil](https://github.com/verse-lab/veil), in
Lean, to show that a property holds after any number of steps: true at the
start, and kept by every step from any state it holds in. Both properties
pass, and still did in a copy with the size raised to a billion commits:

```sh
node_modules/.bin/quint verify release-flow.qnt --main=now \
  --backend=veil --inductive-invariant=whole
```

`whole` is `auditedOnMain` and `refusesOnlyRealChange` with what they need to
be kept by each step. The first run builds Veil, which took over ten minutes
on four cores, so CI runs only the search. The check trusts the solver Veil
asks (cvc5); it is not a proof that Lean's kernel has checked throughout.

## Reading a run

To see the steps that break a property:

```sh
cd models && QUINT_HOME=$PWD/.quint node_modules/.bin/quint verify release-flow.qnt \
  --main=before --invariant=auditedOnMain --backend=tlc
```

`--main` names the rules and `--invariant` the property, both as in the
feature. Quint asks for Apalache by version: when `package.json` moves Quint,
`quint verify --help` names the version, and the Makefile pins it by hash.
`package.json` overrides `tar`: every 7.x release, which Quint asks for, has
open advisories, and Quint uses it only for a download the Makefile makes
itself.
