# Architecture

How the thing works. No implementation history — that is `docs/status/`. No rationale
for individual rulings — that is the status files and (going forward)
`docs/decisions/`.

## The one rule

**Dependencies run one way: `ui → engine → models`.** Nothing flows back inward. The
engine never imports the UI, the models never import the engine, and no game rule is
ever decided outside `engine/`.

```
        data/*.json                    a .character.json
             │                                │
             ▼                                ▼
        rules_db.py                     persistence.py          ← the edges: I/O lives here
     (+ custom_content.py)
             │                                │
             ▼                                ▼
          RuleSet  ─────────┐      ┌────────  Character
        (immutable)         │      │        (mutable, yours)
                            ▼      ▼
                    engine/  validate · derive · costs
                             advancement · lifecycle · refit
                       pure functions of (RuleSet, Character)
                                   │
                                   ▼
                              ui/view/                          ← presenter: view models, no toolkit
                                   │
                                   ▼
                        ui/*  (NiceGUI: builder, picker, sheet, …)
```

`RuleSet` and `Character` are **two independent inputs**. The character is not derived
from the rule set — it is loaded from its own file and merely *references* the rules by
id. Keeping those two domains apart is the central idea of the whole design.

## The two data domains

| | Rules data | Character data |
|---|---|---|
| What | The rulebook: Charms, spells, costs, budgets, gear | One character's current state and its audit trail |
| Where | `exalted_builder/data/*.json` (+ the user's `custom/`) | A `.character.json` wherever the user put it |
| Lifetime | Loaded once at startup, read-only | Mutated constantly while building |
| Shape | `models/rules/` → `RuleSet` | `models/character.py` → `Character` |
| Identity | Stable string ids (`solar.melee.fire-and-stones-strike`) | References rules **by id, never by name** |

## Module responsibilities

### `models/` — shape only

Pydantic models enforce **structural** invariants and nothing else: non-negative
ratings, valid enums, ratings ≤ 5 where the trait is bounded. Game legality — budgets,
caps, prerequisites, whether that Charm is learnable — is `engine/validate.py`'s job,
because it needs the `RuleSet` and the models deliberately do not have it.

* `rules/` — the catalogue: `Charm`, `Spell`, `CasteDefinition`, `ExaltDefinition`,
  the cost/budget tables, `RuleSet` itself, and the shared enums. A package since
  2026-10-09, split like `ui/view/` (below): `rules.X` is the one public path, and the
  modules in dependency order are `_base` (the enums and the shared small models) ·
  `charms` · `castes` · `thaumaturgy` · `gear` · `backgrounds` · `traits` · `budgets` ·
  `ruleset`. `tests/test_package_facades.py` guards it.
* `character.py` — the save file. It imports the shared **enums** from `rules`
  (`AbilityName`, `AttributeName`, `VirtueName`, `Damage`, `Orientation`) because both
  domains name the same traits; it must never import the **catalogue** — no `RuleSet`,
  no `Charm`. That is the line, and it is what "the models don't import the rules"
  means in practice.

### `rules_db.py` — the loader (an edge)

Reads `data/` into an immutable `RuleSet`, indexes Charms and spells by id, and
**link-checks referential integrity at load time**: every prerequisite id resolves,
every spell's circle is granted by some Charm, camps and Callings point at real
Charms, thaumaturgy's aspects are globally unique. Errors **accumulate** and raise
together as one `RuleDataError`, because fixing a hand-entered data set one error per
run is miserable.

Optional tables (`costs_bonus.json`, `costs_xp.json`, `chargen_budgets.json`) fall
back to the model defaults, so a partial data set still loads.

### `custom_content.py` — the user's homebrew (an edge)

A second, optional data source overlaid on the book: the user's `custom/` library, same
file shapes, merged by `load_app_ruleset`. Its failures are **non-fatal** — reported on
`RuleSet.custom_problems`, never raised — because homebrew must not be able to stop the
app from starting. It also owns embedding definitions into a save and absorbing them
back out. See `docs/status/custom-content.md`.

### `engine/` — where the rules live

Every function here is pure: `(RuleSet, Character) → result`. No I/O, no UI, and
(except for the lifecycle and advancement mutators, which exist to edit a character)
no mutation.

| Module | Answers |
|---|---|
| `validate/` | Is this legal? Chargen budgets, trait minimums, Charm prerequisites, Combos, Arrays, spell access, splat gates, the canonical Charm-pick enumeration. **A package of 15 domain modules** — see below |
| `derive.py` | What follows from the traits? Willpower, Essence pools, the health track, soak, Clarity |
| `costs.py` | What did chargen cost? Bonus-point accounting and the per-purchase breakdown |
| `advancement/` | What does this cost now, and was the ledger honest? Post-lock purchases and the XP audit. **A package since 2026-10-09**, split like `ui/view/`: `advancement.X` is the one public path; modules `_base` (the ledger) · `undo` · `traits` · `magic` · `charm_slots` · `thaumaturgy` · `audit` · `merit_purchases` · `fetters`. ⚠ A new `XpEntry.target` domain needs a purchase function, a branch in `undo.undo_last` and one in `audit._expected_cost` — three modules now |
| `lifecycle.py` | `lock_chargen` / `unlock_chargen` — the transition between the two modes |
| `refit.py` | Alchemical vat refit: moving Charms between Slots and the Panoply |
| `adversaries.py` | The little the GM roster needs: template instantiation, the printed health/trait/attack notation codec, damage track, armour+shield soak and dodge. No validation — an `Adversary` is never built to a budget |
| `thaum_actions.py` | The lock-aware thaumaturgy purchases: a chargen list edit before the lock, an `advancement` purchase after it. Returns the message to show; raises `AdvancementError` on refusal (`ui/picker.py` catches exactly that) |

`validate/` is by far the largest area, and that is where the splat-specific
mechanics live — Charm Slots, Colleges, the Immaculate path, Attribute-keyed Charms.
The data-driven design covers *content*; a splat's novel *subsystem* is code.

#### `engine/validate/` — a package, split 2026-08-17

It was one 5,791-line file. It is now 15 modules whose imports form a DAG, and the
order below IS that DAG — a module may import only the ones above it:

    _base            Issue, the shared trait readers, effective_budgets
    castes           caste/favoured membership
    charms           access, prerequisites, picks, slots, Ox-Body, Gifts
    backgrounds · spells · combos · thaumaturgy · illuminated · alchemical · elemental
    artifact_checks · merit_checks · traits
    budgets          the chargen point accounting and validate_chargen
    __init__         validate() and the facade

Three rules hold it together, and `docs/plans/validate-refactor.md` is the full record:

* **`validate.X` is the ONE public path in.** `__init__.py` re-exports every name, so a
  domain module is an implementation detail rather than a second front door — that is
  what let the split change 3 call sites out of 1,465. A rule that moves gains a
  re-export line. ⚠ Imported MODULES count as public surface too.
* **`_base` and `castes` are the bottom and must import no sibling.** Two genuine cycles
  exist (`charms` ↔ `illuminated`, `charms` ↔ `alchemical`) and are handled by call-time
  imports inside the two functions that need them, each with a comment saying why.
* ⚠ **`artifact_checks.py` and `merit_checks.py` are deliberately not named after the
  `engine/` modules they read.** They use `artifacts.X` and `merits.X` throughout, which a
  same-named sibling makes ambiguous — and a second `merits.py` would have exempted itself
  from decision 0011's containment test, which used to key on the basename.

`tests/test_validator_rollup.py` guards all of it: every `check_*` must be reachable from
`validate()`, `validate_chargen` or `validate_xp`; the facade must be complete in both
directions; and no function in `engine/` may read a name it never binds.

### `persistence.py` — save files (an edge)

Character and party files share a parser. It checks the document kind and version,
validates the entire document, then migrates each character, including party members.
Only after validation can the loader import embedded homebrew into the local library.

File saves and browser downloads prepare a copy with the relevant homebrew definitions.
A file save uses a temporary file and `os.replace`. Only a successful write updates the
live definitions. A download through `export_json` leaves the open document unchanged.

### `editor_context.py` — editor state

Qt and NiceGUI share an `EditorContext`. It owns the open character, party, file paths
and saved-state fingerprints. Use its transition methods to open a member, replace a
document or save to a new path. Opening a member makes the editor and party refer to
the same character. Forking a session copies both together to preserve that relationship
inside the new session. `HostedContext` adds the stored character row, campaign binding
and library access.

### `qt/` — native desktop

`main_window.py` hosts the editor and opens the separate party window. `party_page.py`
owns live trackers. The trait pages share `trait_page.py` and `trait_widgets.py`.
`merit_controls.py` supplies purchase controls in both chargen and play. The Charm page
uses `charm_catalogue.py` for grouping, `charm_layout.py` for geometry, `charm_tree.py`
for Qt rendering and interaction, and `charm_packages.py` for package selection.

### `ui/` — disposable frontend

Contains **zero game logic**. Two layers:

* `view/` — the presenter. Turns `(RuleSet, Character)` into display-ready view
  models (`SheetView`, `CharmDetail`, `CharmGraph`, …). Imports no UI toolkit, so it is
  unit-testable on its own; this is where most UI tests actually aim. Read by `ui/`,
  `qt/` and `server/` alike. **A package of 21 domain modules** — see below.
* everything else — NiceGUI renderers, one per screen: `builder.py` (the shell and tab
  bar), `editor.py` (chargen), `picker.py` (the Cytoscape Charm tree), `combos.py`,
  `xp.py`, `play.py`, `storyteller.py` (ST options), `custom.py` (homebrew authoring),
  `app.py` (the read-only sheet), `gm.py` (the party page), plus `theme.py` for the
  per-splat palette. The picker delegates graph construction to `picker_graph.py` and
  individual panels to `picker_powers.py` and `picker_thaumaturgy.py`. Shared editor
  controls live in `trait_widgets.py`.

If a renderer needs to know a rule, the answer is to add a function to the engine or
the presenter, not an `if` to the render.

#### `ui/view/` — a package, split 2026-10-09

It was one 5,143-line file. It is now 21 modules, largest `sheet.py` (~780 lines), split
the `engine/validate/` way. The imports form a DAG; a module may import only the ones
above it:

    _base            the shared row types and formatters (_cost_str, source_label, …)
    dice_pools       the base dice pools
    inventory        gear stat lines, the inventory, the Buy shop
    charm_trees      Charm/spell detail cards, the Charm tree graph
    spell_picker · xp_log
    sheet            SheetView and build_sheet_view
    packages · augments · play_state
    adversary_rows · roller · batch_roll · custom_forms
    combo_rows · tabs · origins · thaumaturgy · house_rules · trait_info · advantages_text
                     (these import no sibling)

* **`view.X` is the ONE public path in**, through `ui/view/__init__.py`, exactly as for
  `validate.X`. No call site changed. A name that moves gains a re-export line.
* ⚠ **A monkeypatch on the facade does not reach a domain module.** Patch the module
  that READS the name (`view.play_state.build_play_view` for the party card).
* ⚠ **No domain module shares a basename with a `ui/` module** — `ui/play.py` and a
  `ui/view/play.py` would make `from .. import play` and `from . import play` two
  different modules. Hence `play_state`, `combo_rows`, `custom_forms`, `adversary_rows`.

`tests/test_package_facades.py` guards it (and `models/rules/`): every `view.X` read anywhere must resolve, every
public name must be on the facade, no function reads an unbound name, every relative
import resolves (a function-local `from ..engine import dice` broke in the split and
nothing else saw it statically), and the basename rule.

`ui/wiki_view.py` is a second presenter, for the public wiki: `(RuleSet, filters)` →
list and entry view models, **no `Character`**. It formats through `view`'s helpers
(`charm_requirements`, `source_label`, `_cost_str`, …) rather than its own copies. Its
renderer is `server/wiki.py`, which writes plain HTML, not NiceGUI.

### `server/` — the hosted deployment's state

Holds what a hosted deployment needs and the desktop and Qt shells do not: **one `ctx`
per browser session** instead of the one process-wide `ctx` that `ui/builder.py:main()`
builds. `session.py` is the registry — `ctx_for`, a bounded LRU with an idle sweep, and
an `on_evict` hook for auto-save.

Two boundaries hold here:

* **It imports no web toolkit and no database.** The caller supplies the session key and
  a typed context factory. The authentication layer maps cookies to users.
* **It is not on the engine side.** `tests/test_engine_seam.py` does not police it, and
  it must not become a dependency of `engine/` or `models/`.

⚠ Those two boundaries describe `session.py`. `server/` has since grown the hosted
entry point (`main.py`), auth (`auth.py`, `db.py`, `throttle.py`, `quota.py`, `users.py`)
and the **public pages** (`site.py`, `public.py`, `wiki.py` — `docs/plans/vtt.md` §9),
which do import NiceGUI/FastAPI and SQLite. ⚠ The public pages are plain FastAPI routes
returning HTML, and the wiki is handed a **book-only** `RuleSet` (`load_ruleset`, never
`load_app_ruleset`) so homebrew never goes public.

The hosted table page in `table_view.py` coordinates updates and renders the table.
`table_widgets.py` contains the reusable controls for individual participants.

⚠ The registry holds live `Character` objects, so it can never be JSON, so it can never
move between processes. **Run one worker.** `docs/plans/hosting-state-model.md` §3.4 has
the evidence, including why Redis is not an alternative.

## The character lifecycle

Chargen and advancement are **different shapes**, not two settings of one shape.

```
   building                          lock_chargen()                       in play
─────────────────────────────────────────────────────────────────────────────────────
current traits are the truth   ──▶  snapshot frozen   ──▶   snapshot + append-only
validated against the budgets       wp_virtue_component     xp_log, audited against
(a constraint snapshot)             pinned                  current state
```

* **Before the lock**, current state is canonical and freely editable. The engine
  *computes* the point accounting; the user never hand-tags which dot came from where.
  `validate_chargen` compares current traits to `ChargenBudgets`.
* **`lock_chargen()`** deep-copies every purchasable collection into a
  `ChargenSnapshot` and pins `wp_virtue_component` — the two highest Virtues *at lock*.
  That pin is the mechanism by which raising a Virtue later can never raise Willpower.
  It does not judge legality; validate first if you want to refuse an illegal lock.
* **After the lock**, every change is an `XpEntry` in an append-only log.
  `advancement.validate_xp` reconciles current state against snapshot + log and
  re-prices each entry, so a hand-edited save is caught rather than trusted.

## Invariants worth knowing before you change anything

1. **Play-state is validation-isolated.** `Character.play` (spent motes, marked
   health, temporary Willpower, Limit) must never enter chargen validation, the XP
   audit, or any permanent derivation. Capacities flow *out* of the engine into the
   tracker; nothing flows back. It is a deliberately dumb manual tracker — no
   auto-accounting.
2. **Charms and spells are referenced by id; equipment and Backgrounds are inline
   copies.** Charms never vary between characters, so an id is right. A named artifact
   or a Background does vary, so the catalogue is an autofill source and the character
   carries its own copy. The asymmetry is intentional.
3. **Charm prerequisites are AND-of-OR**: `list[list[str]]`. Every inner group must be
   satisfied; any one id inside a group satisfies it. Breadth prerequisites ("any three
   Lore Charms") are a *count over a category* and live in `prerequisite_counts`,
   because AND-of-OR cannot express them.
4. **One enumeration for what a character holds.** Charms live on four lists
   (`charms`, `retainer_charms`, `granted_charms`, and the repeatable purchase records).
   Consumers call `validate.charm_picks` instead of walking them — the last time four
   call sites each walked their own subset, all four missed Gifts when Gifts landed.
5. **Unresolvable ids degrade, they do not crash.** A Charm id with no definition still
   produces a row (marked missing) and an `unknown-charm` error, everywhere.
6. **Cost tables are data.** Never hardcode a price; `costs_bonus.json`,
   `costs_xp.json` and `chargen_budgets.json` are keyed by exalt type with a `default`
   row, and the `*_for()` accessors handle the fallback.

## Data conventions

* **Schemas live in code.** The authoritative field-level truth is
  `models/rules/` and `models/character.py`. Do not duplicate a schema into prose
  where it can drift; for a working example of a data file, copy
  `data/charm.example.json` or `data/armor.json`.
* **Ids are stable, namespaced strings** — `solar.melee.fire-and-stones-strike`. User
  homebrew is namespaced `custom.` so it can never collide with printed content.
* **A Charm's `category`** is an `AbilityName` value, `"sorcery"`, or a Martial Arts
  style written `martial_arts:<slug>`. The picker derives its style groups from that
  string, which is why a new style needs no schema change at all.
* **Backgrounds are soft free text** — `BackgroundEntry.name` is a name, not an id, and
  the catalogue is autofill. The single exception is
  `ChargenBudgets.background_rules`, which attaches per-splat chargen mechanics to a
  Background *by name* (added for the Alchemical; empty for every other splat).
* **Charms are split per ability/splat** across `data/charms/*.json`. The filename
  carries no meaning; `category` and `exalt_type` do.

## Testing

`tests/` is engine-first (~1,180 tests). Pure engine and presenter behaviour is tested
directly; render behaviour goes through NiceGUI's `User` harness against routes defined
in `tests/_ui_main.py`, which is the only way to catch the failure mode that has bitten
this project most — a `ui.select` whose initial value is not among its options, which
500s at render time and never in a unit test. A `@ui.page` route builds once per
session, so each test state gets its own route.
