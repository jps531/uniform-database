# Golden example suite

One composition per template per era, drawn from real elements, rendered and
checked so every layout is seen working at least once before the site relies
on it. Every era of every placement is covered — 90 of 90 archive-wide, 48 of
48 templates — and clipping is judged on ARTWORK, not padding.

**Run it after ANY change to a template, canvas or profile.** It has caught
a placement corrupted by a text replace, three templates with zero examples,
80 helmet backs whose profile described only 3 of them, and 1–3px clipping
in 16 templates.

## The workflow

```
uv run scripts/golden/golden_plan.py       # 1. plan
#    review golden/PLAN.md, edit golden/manifest.yaml
uv run scripts/golden/golden_run.py        # 2. run
#    review golden/run/index.html and golden/run/REPORT.md
```

Two phases on purpose: you approve **what** gets rendered before anything is
rendered.

## 1. Plan — `golden_plan.py`

Measures one file per element per viewpoint (cached in
`golden/inventory.json`, which records the sports it covers and measures any
missing one; `--rescan` to refresh), resolves each to an era, and
picks the smallest set of examples so that **every era of every viewpoint
each template places appears at least once**.

| Output | What it is |
|---|---|
| `golden/PLAN.md` | every template, its constraint, each example, and the eras it covers |
| `golden/manifest.yaml` | the same examples as data — **the file you edit** |
| `golden/inventory.json` | every element and its measured era per viewpoint |

How examples are chosen:

- **Greedy coverage** — each example covers as many still-uncovered eras as
  possible, so the suite stays small.
- **Same-year preferred** — within a team, elements from the same year are
  chosen together so a combination looks like something actually worn. When
  an era exists only in another year, coverage wins and the example mixes
  years (e.g. a 1950 helmet with a 1975 jersey, to reach helmet era B).
- **Numbered files preferred**, so number resolution is exercised.
- **Single team per example** — compose works one team at a time, so an era
  only one program has (Jones's Nike N2) is covered by that program.
- **Combos use different elements** for the two uniforms, so a mixed pairing
  actually appears.
- **`if_available` placements never rule an element out** — they are covered
  when present.
- **Explicit placements** (the football helmet-left inset) get one extra
  example each.

### Template constraints

Some templates only accept certain eras. The planner enforces these and prints
them above each template in `PLAN.md`:

| Templates | Rule |
|---|---|
| baseball `*-tq` | three-quarter sleeve jerseys only |
| baseball with a `-tq` sibling | no three-quarter jerseys |
| soccer `*-ls` (non-combo) | long-sleeve jerseys only |
| soccer with a `-ls` sibling | no long-sleeve jerseys |
| soccer `*-combo*` | uniform 1 a field kit, uniform 2 a keeper kit |
| soccer `*-combo-ls` | keeper must be long-sleeve |
| soccer `soccer-combo` | keeper must be short-sleeve |
| volleyball `*-combo-{a}-{b}` | uniform 1 cut `a`, uniform 2 cut `b` |

Folded templates (`volleyball-jersey`, `volleyball-combo`,
`soccer-condensed-combo`) take any cut.

### Gaps

Anything that can't be covered is listed under its template as **Not
coverable** — including eras that exist in the inventory but never fit a
template. Those are reported rather than skipped: a silent gap is how the
first draft of this planner missed Jones's N2 jerseys.

### Known pairings — `golden/pairings.yaml`

When the plan pairs elements you know weren't worn together, record the right
pairing here rather than editing the manifest:

```yaml
baseball:
  Mississippi State:
    - jersey: 2015 Natural Wool
      hat: 2015 Maroon Fauxback
      pants: 2015 Natural Wool
```

A pairing beats every heuristic — name, colourway, year. It exists because
filenames can't express it: nothing in "Natural Wool" and "Maroon Fauxback"
connects the two. And it **survives re-planning**, which a manifest edit
doesn't.

### Editing the manifest

An entry looks like this (illustrative — the ids, elements and eras in the
real `golden/manifest.yaml` differ):

```yaml
- id: football--full--05
  approved: true            # false to skip
  sport: football
  view: full
  team: Mississippi State
  uniform1: {helmet: 1950 Maroon, jersey: 1975 Maroon, pants: 1950 Maroon}
  number: '7'
  expect_eras: {1/helmet/front: B, 1/jersey/front: B, ...}
```

Change any element or number, or add entries of your own — but note that
`golden_plan.py` **overwrites the manifest** every time it runs. Anything you
want to keep across re-plans belongs in `pairings.yaml` instead. `expect_eras` is
what the runner checks against — update it if you swap an element for one of
a different era, or delete the key to skip that check.

## 2. Run — `golden_run.py`

```
uv run scripts/golden/golden_run.py                       # everything approved
uv run scripts/golden/golden_run.py --sport soccer
uv run scripts/golden/golden_run.py --only football--full--05
```

`--only` re-renders one example; the report and sheets still cover every
result on disk.

| Output | What it is |
|---|---|
| `golden/run/index.html` | every contact sheet on one page — **start here** |
| `golden/run/REPORT.md` | defects, notes, per-template summary |
| `golden/run/sheets/` | one sheet per template, defects outlined in red |
| `golden/run/{sport}/{view}/` | each composition, plus compose's JSON result |

### Automatic checks

| Check | Means |
|---|---|
| `FAILED` | a required placement couldn't be resolved, or compose exited without writing a result (its last error line is shown; the previous run's result is never reused) |
| `CLIPPED` | opaque **artwork** runs past the canvas by more than 2px. Transparent padding overhang is not a defect; 1–2px is reported as a note |
| `WRONG ERA` | the placed file isn't the era planned — e.g. a short sleeve in a `-ls` view |
| `NUMBER` | a number was asked for and a file with it exists, but another was placed. Filenames are parsed as compose parses them — tokens first, so `CWS21` is a patch, not number 21 |
| `EXTRA TOKEN` | the placed file carries unrequested tokens while a plainer one with the same number exists — a ranking bug |
| `EMPTY` | the output has no opaque pixels |

### What the checks can't see

Anything that **looks** wrong but measures right: an element sitting
awkwardly, z-order where pieces overlap, a scale that fits but looks off, a
rotation that reads badly. That's what the contact sheets are for — review
every sheet regardless of the defect count.

## 3. CI — `golden/fixture/` and `golden_ci.py`

This section is the one description of the fixture and CI workflow; the
README, CONTRIBUTING.md and CLAUDE.md point here.

CI can't see the iCloud tree, so it runs the suite on `golden/fixture/`: a
copy, at the same paths relative to the artwork root `assets/`, of exactly
the artwork the suite uses — `assets/Marks/Football/…` is
`golden/fixture/Marks/Football/…`. `golden/fixture/` is the only artwork in
git.

```
uv run scripts/golden/golden_run.py                 # full run on the Mac first
uv run scripts/golden/golden_fixture.py             # dry run: files to add, update, remove
uv run scripts/golden/golden_fixture.py --apply     # then commit golden/fixture/
uv run scripts/golden/golden_ci.py                  # what CI runs; --keep to inspect
```

`golden_fixture.py` reads the last run's results, so it copies what was
actually placed. It copies:

| What | Why |
|---|---|
| Each placed element's files with the requested number, plus its unnumbered files | the candidates compose ranks; a file with another number is never placed. With no number requested: the unnumbered files, else the whole folder |
| Every Helmets Left/Right element used, whole, and its folder in `Marks/` | so CI can re-pad the marks and compare |
| One more helmet element for any era (A–F, per side) not reached | so every helmet era is re-padded |
| The first and last file of every Fields/Courts Full folder, and their cropped copies | so every sport's crop is re-derived |

It refuses while any approved example has no result, or a result older than
the manifest, or a needed file is still in iCloud only. It writes and deletes
only inside `golden/fixture/`.

`golden_ci.py` copies the fixture into a temporary project, as that
project's `assets/`, and fails on any of these:

| Check | Fails when |
|---|---|
| Compositions | `golden_run.py --strict` finds a defect, a note (1–2px clipping), or no approved example to check |
| Helmets | a re-padded mark is missing, extra, or differs by a single pixel from the fixture's generated helmet, or an era isn't covered |
| Venues | a re-derived crop is missing, extra, or differs, or a sport with `derived_from` canvases has no venue in the fixture |

Pixels are compared, not bytes, so a Pillow upgrade that compresses
differently doesn't fail it. The job summary lists every failure, and the
`golden-run` artifact holds the contact sheets and REPORT.md. Locally,
`golden_ci.py` writes those to `golden/run-ci/`, leaving the full run in
`golden/run/` for `golden_fixture.py`.

`golden_plan.py --sport S` re-plans only that sport: its manifest entries and
PLAN.md sections are replaced and every other sport's are kept, so it's safe
before a `golden_fixture.py --apply`.

**Refresh the fixture in the same PR** as any re-plan, or any change to
artwork the fixture copies — and any PR touching a template, canvas, era
profile, or what `compose.py`, `standardize.py` or the golden scripts do
needs a full run on the Mac first. CI compares the fixture with itself, so
it can't tell that the iCloud original has moved on. A checkout without the
iCloud folder (a cloud session, say) can run `golden_ci.py`, but not a full
run.
