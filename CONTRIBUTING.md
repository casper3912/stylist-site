# Contributing

## Writing code for this repo (human or AI)

The block below is the whole code-writing standard. It is deliberately short: in the owner's
readability variant trial (2026-08-28, 50 agents, 5 prompt variants, all gated on an identical
41-test suite), this stripped tier-1 form outperformed the full 969-word evidence skill on every
mechanism metric — so the levers ship here and the evidence stays in its own section below.

> **Write for a reader with ~4 slots of working memory.**
> Keep each function's set of distinct identifiers small — split a function that needs many.
> Use full, accurate words for every parameter and any variable alive more than a few lines;
> single letters only in conventional roles (`i`, `e`, `x/y`) with tiny scopes; never a
> misleading name — that is worse than a meaningless one.
> Prefer flat control flow over nested; an early return beats an `else` ladder; `for` costs
> more than `if`; avoid negated conditions where a positive reads the same.
> Keep a variable's definition close to its last use.
> Repeat structure — parallel code should look parallel, so a reader can chunk it.
> Consistency with this file beats your preference.

Mechanics: the gate that enforces the non-negotiable part runs in CI and locally —

```bash
python3 verify/readability_surrogates_py.py --baseline check verify/readability-baseline.json \
    build.py validate_content.py verify/readability_surrogates_py.py make_placeholders.py
```

It fails only on regressions the evidence ranks worst: new wide-scope naming flags, deeper
nesting, or a bigger max per-function vocabulary. McCabe is recorded as a **negative control**
and never gated. If your change legitimately moves a gated number (a new feature adds a
function), re-baseline consciously with `--baseline write` and say so in the commit message.
These are mechanism surrogates, not readability scores — treat them like a smoke alarm, not a
grade.

## Where the standard comes from (the advice path)

The levers above are the tier-1, mechanism-backed findings from the owner's
`code-readability-evidence` skill — an evidence review of controlled experiments, eye-tracking,
and fMRI work: vocabulary/size drives working-memory load (Peitek et al. 2021), full-word names
beat abbreviations ~19% on defect-finding and misleading names are worst (Hofmeister et al. 2019;
Avidan & Feitelson 2017), nesting and `for` cost more than flat `if` (Ajami et al. 2019,
220 professionals), data-flow span tracks cognitive load where McCabe does not (Peitek et al.
2021), and regular structure is cheaper than its size because experts chunk it (Jbara &
Feitelson 2017). Formatting choices (case style, braces, line width) are **convention, not
evidence** — this repo follows ruff defaults for consistency and claims no more than that.
When reviewing, tag advice honestly: *(well-supported)*, *(convention)*, *(contested)*,
*(untested)*.

## Everything else

Any change must leave the whole gauntlet green (`python3 -m pytest -q && npm run verify`), keep
the invariants in `README.md` §Deviations/Invariants, and — before GATE-1 — introduce no real
client data. New behaviors need an assertion at the layer that can see their regression (usually
both L1 and L2); a defect one layer caught and another missed goes in
`docs/oracle_gap_ledger.md`.
