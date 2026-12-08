# ETL refactor plan

A review of the `etl/` package's layout and test suite, with a plan to
restructure the first and cull the second. Reviewed at `a62787e`,
re-checked against `f39d600` (v0.5.4, 2026-10-12), against `101d4a1`
(v0.5.8, 2026-11-19), against `3b41fb9` (2026-11-22), and again against
`d82ecbf` (v0.6.1, 2026-11-30). Steps 0 to 4 are done (2026-12-01),
and steps 5 to 13 (2026-12-07). Every phase is done.

Line numbers in P7, P8, P10, and the "Re-check at `d82ecbf`" section
are current. Elsewhere in Part 1 and in the appendices they are as of
`101d4a1` and have moved since.

`feat/full-dump-scope` has merged. It renamed `is_in_scope` to
`is_known_language`, rewrote the stub fold in `load/_merge.py`, and
changed the strip rules in `languages/`. The places marked "after
full-dump-scope" below are now ready to re-check.

## Summary

The package splits by pipeline stage, and that split is sound. Six
things weaken it:

- `__main__.py` holds pipeline logic that belongs in library modules.
- `normalize/` spreads template knowledge over two files and term string
  cleanup over two more.
- Underscore names cross module lines 44 times, so an underscore no
  longer tells a reader what is private.
- Underscore prefixes on module file names repeat what each package's
  `__init__` already says.
- Language-specific rules (Hangul, Hanja, kanji, zh Compounds lists,
  Semitic roots) sit inside the generic code: about 425 lines of
  `_edges.py` and 80 of `_normalize.py`. The Hanja rule exists in four
  files with nothing tying them together.
- Function order follows no single rule. About 80% of in-file
  dependencies read helpers first, but 14 files put the entry point
  first, and six files mix both inside one file.

The test suite checks real behavior and fakes only real boundaries
(network, DB). It grew one test per bug, each with a hand-built 20-line
entry and a docstring that retells the bug. Some tests run the whole
pipeline to reach one branch because the logic sits in the wrong module.

| Verdict | Functions | Meaning                                      |
| ------- | --------- | -------------------------------------------- |
| KEEP    | 158       | core contract, or the only check on a branch |
| MERGE   | 217       | same branch as others; folds into ~66 tables |
| CUT     | 70        | redundant, restates a constant, tests a lib  |
| MOVE    | 14        | right check, wrong level or file             |

These counts cover all 459 test functions on `main` after `d82ecbf`.
Appendices D, E, and F sort the tests added after the first review.

After the plan: about 240 test functions instead of 459, and a suite of
about 8s instead of 29s. The first review also estimated 3.8K test lines
instead of 7.5K; that figure dates from `101d4a1` and was not redone.

The suite kept growing one test per bug in the old style: 90 docstrings
in `test_edges.py` open with "Real record:". To stop the pile growing
while the cull runs, `CLAUDE.md` gained the lean-suite rules in step 0
(`1c8126b`).

Put simply, the code is cut into the right big pieces, but a few pieces
do their neighbors' work. Many tests check the same thing in different
words. A sixth can go now, and almost half fit into tables.

## Baseline

| Metric           | `f39d600`  | `101d4a1`  | `3b41fb9`  | `d82ecbf`  |
| ---------------- | ---------- | ---------- | ---------- | ---------- |
| Source lines     | 5.5K       | 5.7K       | 6.8K       | 7.0K       |
| Test lines       | 6.7K       | 7.5K       | 9.0K       | 9.4K       |
| Test functions   | 331        | 370        | 447        | 459        |
| Collected cases  | 473        | 525        | 616        | 630        |
| Branch coverage  | 98%        | 98%        | 98%        | 98%        |
| Wall time        | 28 to 31s  | 28s        | 35s        | 29s        |
| 2 swap tests     | 20s        | 20s        | 20s        | 20s        |
| `_edges.py`      | 842        | 945        | 1351       | 1390       |
| `test_edges.py`  | 2239       | 2542       | 3260       | 3336       |
| `__main__` lines | n/a        | 513        | 587        | 630        |
| "Real record:"   | n/a        | 60         | 89         | 90         |

`_edges.py` and `test_edges.py` are still the biggest source and test
files. "Real record:" counts hits in `test_edges.py`.

85 of the 246 commits that touch `etl/tests` are `fix:` commits.

## Re-check at `d82ecbf` (v0.6.1)

Nine commits touched `etl/` after `3b41fb9`. Two matter here:
`e4157d5` links each zh character to the words its Compounds list
names, and `bbcc907` removes the count drift gate. The rest add a log
file per run, a dense `pick_rank` to `pickable_term`, and dependency
bumps. None of the plan's steps has been done.

Still accurate:

- All of P6 is still present. Five of the six unused fixtures have no
  reference. `absquatulate` appears in `test_edges.py`, so check it
  before deleting.
- All of P7 still holds. Its line numbers are updated below.
- Every Appendix A CUT test still exists, except
  `test_scope_follows_scope_families`, which full-dump-scope deleted.
- Underscore names cross module lines 44 times. `_normalize.py` now
  imports `_COMPOUNDS_LIST_LANGUAGE` from `_edges.py`, in place of a
  name that went.
- Crosscheck sampling (`_sample_headwords`, `_miss_marker`) still
  lives in `__main__.py`, so the move to `check_trees()` in P1 is
  bigger than the first review said.

Overtaken:

- The drift gate is gone, and with it `MAX_COUNT_DRIFT`, the
  `check_drift` argument, and two tests in `test_finalize.py`. One of
  them was the MOVE `test_drift_gate_skips_when_public_*`, so Appendix C
  has 11 rows now. The unknown-language gate remains, so
  `test_failed_gate_leaves_public_untouched` still has a gate to test.
- `--skip-sanity-gate` went before `3b41fb9`, along with
  `test_load_passes_the_gate_flag` and `test_all_passes_the_gate_flag`.
  Appendix B no longer lists them.
- Full-dump-scope renamed `test_strip_rule_in_a_module_is_skipped` to
  `test_strip_rule_in_a_module_keeps_the_probed_marks`.
- `ARCHITECTURE.md` names `_IGNORED_TEMPLATES` at line 228 now.

New since `3b41fb9`:

- 14 test functions were added and 2 removed. Appendix E gives each new
  one a verdict. Appendix F sorts the 83 added between `101d4a1` and
  `3b41fb9`.
- The zh Compounds list is a new language rule, split over two files:
  `_edges_from_compounds_list` in `_edges.py`, and `_redirect_end`,
  `_listed_compounds`, and the zh redirect and citation tracking in
  `normalize()`. P8 covers it.
- Hanja and zh Compounds edges now share `anchor_on_src`. The merge's
  two Hanja section joins key on that flag alone, so they run for
  Compounds edges too (see P8).
- `_InflectionSpool` became a generic `_EdgeSpool`, keyed by
  `_DEFERRED_REL_TYPES`. The plan needs no change for it.
- `__main__.py` gained `--log-file`, `_open_log_file`, and `_run`. Log
  setup is a CLI job, so it stays in `__main__`, but `main` and `_run`
  now call four helpers defined below them (P10).
- `REL_TYPE_LABELS` gained `CONTAINS`, added by hand in Python and in
  `types.ts` in the same commit. That is the drift risk P6 names.

## Part 1: package layout

### Parts to keep

- The stage packages `normalize/`, `load/`, `languages/`, and
  `crosscheck/`, each with a small `__init__` that re-exports its public
  names.
- `model.py` as the single graph model, mirrored by `db/schema.sql`.
- `edgefile.py` as the intermediate format between normalize and load.
- The blue/green flow in `load/`. Its files (schema, staging, merge,
  finalize, swap) follow the pipeline steps.

### P1. `__main__.py` holds business logic

Of its 630 lines, about 250 are argparse, usage errors, log setup,
dispatch, and printing. The rest belongs elsewhere:

| Function in `__main__`                  | Belongs in                  |
| --------------------------------------- | --------------------------- |
| `_served_dump_date`, `_ensure_raw_dump` | `dump.py` (see P5)          |
| `_filter_dump`, `_write_entries`,       | `dump.py` (see P5)          |
| `_ensure_filtered_dump`                 |                             |
| `_default_edges` (mtime rules)          | `datafiles.py`              |
| `_missing_fields_error` (sidecar check) | `datafiles.py`              |
| `_local_dump_date` (raising wrapper)    | `datafiles.py`              |
| `_crosscheck` loop (fetch, sleep, diff) | `crosscheck/`               |
| `_sample_headwords`, `_miss_marker`     | `crosscheck/`               |
| load, print, and breakdown              | one helper (two copies now) |

This is the main reason `test_cli.py` runs to 1265 lines. About 20 CLI
tests set file mtimes and run `main()` to reach a single branch of
`_default_edges` or `_ensure_raw_dump`. `feat/full-dump-scope` added a
dropped-language log to `_filter_dump`, so this part keeps growing
until it moves.

### P2. Underscore names cross module lines

- `_edges.py` imports 12 underscore names from `_terms.py`, 2 from
  `_nodes.py`, and 2 from `_wiktextract.py`.
- `load/_load.py` imports 11 underscore names from all 5 of its
  siblings, and `_staging.py` and `_swap.py` read `_schema.py`'s schema
  name constants.
- `_nodes.py`, `_inline.py`, `_sections.py`, and `_normalize.py` import
  12 more between them, among them `_COMPOUNDS_LIST_LANGUAGE`.
- `_wiktextract.py` imports `model._MAX_SECTION`.

A `_module.py` file name already marks the module as private to its
package. Inside it, an underscore should mean "only this file uses
this". Today the underscore is on nearly everything, so a reader can't
tell the module's API to its siblings from its own helpers. P9 drops
the file name prefix, which leaves the symbol underscore as the only
privacy marker.

### P3. `normalize/_edges.py` repeats the template tables

- `TEMPLATE_REL_TYPES` holds the names in
  `_DIRECTIONAL_TEMPLATES | _AFFIX_FAMILY_TEMPLATES | _MENTION_TEMPLATES`
  plus `root`, which now has its own builder.
- Only the directional and affix builders read the map. Its mention
  and `root` entries are never read.
- A name added to a shape set but not to the map raises `KeyError` at
  run time. No test checks that the two agree.
- `_SINGLE_SOURCE_TEMPLATES` and `_ETYMON_SUB_REL_TYPES` share 10 keys.
- `_IGNORED_TEMPLATES`, `_MAPPED_TEMPLATES`, and
  `_unmapped_relation_names` (about 110 lines) exist only for the
  unmapped template log in `_normalize.py`.
- About 390 of the 945 lines are data.
- About 100 lines build edges from senses, not templates:
  `_edges_from_form_of`, `_edges_from_alt_of`, the gender label trim,
  `_ALT_FORM_BLOCKED_TAGS`, and the form-of sense checks.

Smaller point in the same file: builders take different arguments.
Some take `_TemplateContext`, others `(dst, anchor)`.

### P4. `normalize/_terms.py` mixes two concerns

- About 60% of `_terms.py` (379 lines) is affix, `{{surf}}`, and
  confix dash logic that only `_edges.py` uses. `_add_affix_dash` is
  the exception: `_nodes.py` uses it too, so it stays with the cleanup.
- The rest is raw string cleanup (star, PUA markers, inline annotations,
  `lang:` prefixes). `_nodes.py` turns that cleanup into `Term`s, so the
  two files share one job.
- There is no `test_terms.py`. The string parsing in `_lang_and_term`
  and its regex is tested only through the full edge dispatcher.

### P5. The dump stage is spread over five modules

- `kaikki.py` (156 lines): served date, download with retry and
  progress logging.
- `parse.py` (78 lines): `stream_entries`, a msgspec JSONL reader that
  skips redirects and malformed lines.
- `__main__.py`: ensure raw dump, ensure filtered dump, filter and
  write.
- `languages/_membership.py`: `is_in_scope`, called only by the filter.
- `datafiles.py`: the fields sidecar.

The first review moved `is_in_scope` into the dump module too, because
`config.SCOPE_FAMILIES` made `config` and `languages` import each other.
`feat/full-dump-scope` deletes `SCOPE_FAMILIES` and turns `is_in_scope`
into "the registry knows this code". That breaks the cycle and makes it
a registry question, so after full-dump-scope it stays in `languages/`.

### P6. Dead and test-only code

| Item                                    | Status                   |
| --------------------------------------- | ------------------------ |
| `languages.canonical_code`              | no callers, untested     |
| `languages.get_language_set`            | only tests call it       |
| `normalize.TEMPLATE_REL_TYPES` export   | only one test uses it    |
| `__main__._require_dump_path` raise     | unreachable              |
| `Config.dump_path`                      | re-probes `datafiles`    |
| `model.REL_TYPE_LABELS`, `RelTypeLabel` | no Python consumer       |
| `model.PROTO_LANG_SUFFIX`               | only `languages` uses it |
| 6 files in `tests/crosscheck/fixtures/` | unused, about 120 KB     |

The unused fixtures are `absquatulate`, `antidisestablishmentarianism`,
`buff`, `encyclopedia`, `incomprehensible`, and `myriad`.

`REL_TYPE_LABELS` claims to be the source for
`web/src/lib/shared/types.ts`, but no test compares the two copies, and
the web app is the only consumer. The proposal is to delete the Python
copy and make the TS copy canonical. That touches `web/`, so it is an
open decision below.

### P7. Smaller issues

- `_SWAP_SCHEMAS_SQL` bakes the 5s lock timeout in at import time. Tests
  can't shorten it, so the two swap-retry tests take 20s.
- `_resolve_usage` writes `args.edges` while it validates.
- Five `return`s in `_edges.py` (lines 622, 682, 722, 754, 806) drop a
  template that names no language, with no log line. No test reaches
  them. At minimum they should feed the unmapped template log.
- `kaikki.download_raw_dump`'s retry loop has a dead exit branch
  (`95->exit`): the last attempt either returns or raises. Writing it
  like `_swap_schemas` (retry N-1 times in the loop, then one final
  call) removes the dead branch.
- No test checks:
  - a diacritic stub with two real twins (the `HAVING` at
    `_merge.py` line 112). `test_page_title_rule_never_merges_two_real_entries`
    does not cover it: replacing the `HAVING` with `true` fails no test
    in `tests/load/`.
  - `_run_all` with a current filtered dump but a bad sidecar
    (`__main__.py` lines 558 to 559)
  - `kaikki._format_size` in GiB (lines 78 to 79), the unit the real
    dump logs in
  - the unmapped log's handling of `{{ety}}`: it skips stringified
    copies and counts inline `<ety:>` keywords (`_edges.py` lines 1302
    and 1306 to 1307). The unmapped log is a contract (rule 6).
  - `_lemma_page` for a lemma whose language the registry lacks
    (`_normalize.py` line 77)

The merge's self-loop filter had no test at `f39d600`.
`test_alias_folded_same_term_edge_is_dropped_and_logged` covers it now.

### P8. Language-specific rules sit in the generic code

Rules that apply to one language or script are spread through the
package, and most sit in `normalize/_edges.py` next to generic template
handling.

- `_edges.py` 832 to 1014 (~180 lines): Japanese (`_ja_link_target`,
  `_edges_from_ja_compound`), Sino-Korean, Korean native (`okm` before
  1598, else `ko-ear`), and Vietnamese builders.
- `_edges.py` 1015 to 1093 (~80 lines plus two tables): root boxes and
  root categories for ar, he, mt, syc, sa, nv, and aii, with
  `_ROOT_BOX_LANGUAGES` and `_ROOT_CATEGORY_PREFIXES`.
- `_edges.py` 1139 to 1172 (~35 lines): `_edges_from_hanja_form_of` and
  `_HANJA_TAG`.
- `_edges.py` 1173 to 1204 (~30 lines): `_edges_from_compounds_list`
  and `_COMPOUNDS_LIST_LANGUAGE`, for zh characters.
- `_normalize.py` 135 to 202 plus about 12 lines in `normalize()`:
  `_redirect_end`, `_listed_compounds`, and the zh `redirects` and
  `cited` sets. They filter the Compounds edges once the stream ends,
  so they need the stream's page set.
- `_edges.py` 41 to 471 (~25 entries): language-keyed template names
  such as `sa-com`, `ja-com`, `zh-l`, `ltc-l`, `och-l`, and `ar-root`,
  mixed into the generic tables, plus `_with_ltc_l_term` in the
  dispatcher.
- `_korean_works.py` (203 lines): the Korean reference work table.
- `_sections.py` (~20 lines): `_hanja_readings`, hard-coded to `ko` and
  `syllable`.
- `load/_merge.py` ~210, `db/schema.sql` ~99, and `model.py` ~158 to
  198: the Hanja-page-names-a-Hangul-word rule, as SQL in
  `_MERGE_EDGES_SQL`, the `anchor_on_src` column, and model docs.
- `web/src/lib/tree/wiktionary.ts` (3 lines): the Arabic roots URL
  special case.

Findings:

- About 425 of the 1390 lines of `_edges.py` depend on a language. The
  template tables mix generic and language entries, so a split has to
  separate the table rows too.
- The Hanja rule has four copies: `_hanja_readings`,
  `_edges_from_hanja_form_of`, `_MERGE_EDGES_SQL`, and the
  `anchor_on_src` column. Nothing ties them together, so a change to
  the rule means finding all four by hand.
- `anchor_on_src` no longer means Hanja alone. zh Compounds edges set it
  too, but the docs in `model.py` and `db/schema.sql` still give only
  the Hanja case. The merge's `dst_id_section` and
  `dst_reading_section` joins fire on the flag alone, so a Compounds
  edge runs the Hanja section lookups. That is mostly harmless: reading
  sections are ko only, and the id join needs a zh word section that
  declares the character as its id. The dump was not checked for one.
  `test_contains_edge_into_a_word_with_several_entries_loads` pins the
  result (`dst_section` 0).
- Registry data (`strip_marks`, `strip_exceptions`, `_aliases.py`) is
  already clean. The parsing and graph rules are the problem.
- The web app has one three-line Arabic case. It is not worth a
  refactor.
- `test_edges.py` has 99 hits for these languages, and the
  language-specific tests in `test_sections.py`, `test_normalize.py`,
  and `test_merge.py` sit in generic files.

Proposal: a `normalize/scripts/` package. `cjk.py` takes the ja, ko, vi,
zh, ltc, and och builders, the Hanja form-of builder, `hanja_readings`,
the Compounds list builder, and `redirect_end` and `listed_compounds`.
`pipeline.py` still gathers the zh redirects and citations while it
streams, since only it sees every entry. `roots.py` takes the root box
and category builders. `korean_works.py` stays a data file. `edges.py`
imports the builders and lists them in its dispatch table by name.
Self-registering handlers would be an abstraction for four to six
builders, so skip them. Add one only if a fourth script module appears.

The Hanja rule in the SQL and the schema can't move into a script module.
Put a one-line pointer comment in each of the four places, and add one
`load_edges` test that follows a Hanja through all four. The test is the
real guard against the copies drifting apart. Describe `anchor_on_src`
by what it means (the src page states the edge) with both cases, and
gate the two Hanja joins on `rel_type = 'alt_form'` so a Compounds edge
skips them. That gate is a behavior change, so it needs its failing
test first.

Language-specific tests move with their code, into
`tests/normalize/scripts/`.

### P9. Underscore prefixes on file names

- Every stage package already re-exports its public names from
  `__init__.py`, so a `_` on each file name repeats what the package
  says.
- With the prefix gone, an underscore carries one meaning: this name is
  private to its file (P2).
- All `_*.py` files in `normalize/`, `load/`, `languages/`, and
  `crosscheck/` lose the prefix. Use `git mv` so history follows.
- `normalize/_normalize.py` can't become `normalize/normalize.py`. The
  package `__init__` re-exports the `normalize` function, which would
  shadow the submodule attribute. Name it `pipeline.py`, and name
  `load/_load.py` the same, for symmetry.
- Tests already import from the package `__init__` where they can, so
  most of the change is import lines in `src/`.

### P10. Function order inside files

About 80% of in-file dependencies read helpers first, with the entry
point last. That is the house convention, but 14 files break it, and six
break it inside one file.

| Pattern                       | Files                                |
| ----------------------------- | ------------------------------------ |
| Helpers first (the convention)| `_snapshot`, `_fetch`, `_inline`,    |
|                               | `_nodes`, `_terms`, `datafiles`,     |
|                               | `model`, `_finalize`                 |
| Public function first         | `kaikki`, `_sources`, `_load`,       |
|                               | `_swap`, `parse`, `_sections`,       |
|                               | `_wiktextract`, `__main__.main`      |
| Mixed in one file             | `_normalize`, `_merge`, `edgefile`,  |
|                               | `_staging`, `_registry`, `_edges`    |

In the mixed files the entry point sits in the middle. `_lemma_page`
comes before `normalize` in `_normalize.py`, but `_log_self_loops` and
`_log_unmapped` come after it. `_merge.py`, `edgefile.py`, and
`_staging.py` do the same.

Rule for every file:

1. Order each file as constants, types, helpers, then public functions.
   The entry point comes last.
2. A helper sits directly above its first caller. A helper shared by
   several callers sits above the first of them.
3. Group by topic, not by when the code was added.
4. A constant sits directly above its first user. Tables that are the
   module's data go at the top, or in their own module.

Files with real problems:

| File             | Problem                                         |
| ---------------- | ----------------------------------------------- |
| `__main__.py`    | `main` sits at line 212. It and `_run` call     |
|                  | `_open_log_file`, `_run`, `_resolve_usage`, and |
|                  | `_dispatch`, all defined below them. The dump   |
|                  | functions sit at 59, 331, 342, 362, 396, 426,   |
|                  | and 454, with parser, `main`, and edge-file     |
|                  | logic between them. The print helpers (88 to    |
|                  | 96) sit far from `_run_all` (547), their only   |
|                  | user.                                           |
| `_edges.py`      | About 430 lines of tables come first.           |
|                  | `_HANJA_TAG`, `_COMPOUNDS_LIST_LANGUAGE`, and   |
|                  | `_ALT_FORM_BLOCKED_TAGS` sit about 900 lines    |
|                  | above their first use, and                      |
|                  | `_GENDER_LABEL` sits mid-file. The form-of      |
|                  | builders use sense checks defined below them.   |
|                  | The root builders are split between lines 662   |
|                  | and 1015 to 1047. `_unmapped_relation_names`    |
|                  | is a log helper sitting among the builders.     |
| `_terms.py`      | Three concerns are interleaved: string cleanup, |
|                  | language-prefix parsing, and affix logic.       |
| `_registry.py`   | `Registry` comes first and uses three helpers   |
|                  | defined below it.                               |
| `_wiktextract.py`| `_section_of`, `_struct_in`, and `_paths_under` |
|                  | sit away from the only code that uses them.     |

`_merge.py` is already in good order: its SQL constants appear in the
order the merge runs them.

A check of about 25 lines of `ast` keeps the order from drifting. It
fails when a module-level function uses one defined below it. Ruff has
no rule for this. Whether it lives as a test or a make target is an open
decision. Class method order, test files, and `web/` were not checked.

### Target layout

```text
etymyriad/
  __main__.py     argparse, usage errors, log setup, dispatch,
                  printing (~250)
  config.py       constants, Config(database_url), redaction
  model.py        Term, EtymEdge, SectionClaim, RelType, MAX_SECTION
  datafiles.py    paths, staged_path, is_current, current_edge_file,
                  fields sidecar and its check, local_dump_date
  dump.py         NEW: kaikki.py + parse.py + filter code from
                  __main__ (served_dump_date, download_raw_dump
                  with its retry and progress log, ensure_raw_dump,
                  stream_entries, filter_dump with its dropped
                  language log, ensure_filtered_dump), ~380 lines
  edgefile.py     unchanged
  languages/      no file prefixes; minus canonical_code and
                  get_language_set; gains PROTO_LANG_SUFFIX; keeps
                  membership.py
  normalize/      no file prefixes
    pipeline.py     was _normalize.py: stream facade, edge spool,
                    lemma page match, self-loop and unmapped logs
    templates.py    NEW: one name -> (shape, rel_type) catalog for
                    generic templates, etymon codes, implied-language
                    table, ignored set, unmapped_relation_names
    edges.py        generic template builders and dispatch only
    forms.py        NEW: form_of and alt_of edges, gender label trim,
                    form-of sense checks (~100)
    affix.py        NEW: affix/surf/confix dash rules from terms
    terms.py        string cleanup from _terms.py + _nodes.py
                    (term_of_entry, referenced_term, lang_and_term)
    inline.py       unchanged
    sections.py     unchanged, minus hanja_readings
    wiktextract.py  unchanged; the form-of check becomes a property
                    on the sense model
    scripts/        NEW: per-language rules (P8)
      cjk.py          ja, ko, vi, zh, ltc, och builders, Hanja
                      form-of, hanja_readings, Compounds list
                      builder and its stream-end filter
      roots.py        root box and root category builders
      korean_works.py data, moved from normalize/
  load/           no file prefixes; pipeline.py was _load.py; SQL
                  built at call time
  crosscheck/     no file prefixes; gains check_trees(): the fetch,
                  sleep, diff loop
```

Naming rule for the whole package: file names carry no underscore, and a
name that a sibling uses has no underscore. An underscore means "this
file only".
Tests import from the package `__init__` where they can, and otherwise
only names without an underscore.

`dump.py` stays one flat module at about 380 lines. A `dump/` package
would add files without a reader who needs them.

Left as they are:

- The six files in `load/`. They map to pipeline steps; fixing the
  naming (P2) is enough.
- `edgefile.write_edges` and `read_edges`. They also carry terms and
  claims, so the names are slightly off, but renaming them would touch
  every caller for little gain.
- The four small files in `crosscheck/`, which are cohesive and well
  tested.
- `load/_load.py` reading `db/schema.sql` by relative path. That only
  works from a checkout, which is the only way the ETL runs.
- The two hand-written retry loops (`download_raw_dump`,
  `_swap_schemas`). Two copies don't justify a shared helper.

## Part 2: the test cull

### Method

Three subagents read all 327 test functions at `a62787e` and sorted each
one into KEEP, MERGE, CUT, or MOVE. They checked each CUT by running
branch coverage with it deselected. The 4 tests added to `test_kaikki.py`
since then were classified by hand: the two retry tests are KEEP, and
the two progress-log tests form one MERGE group.

Deselecting all 65 CUT tests leaves every module's coverage unchanged,
except for three spots that are safe to lose:

- `languages/_membership.py`: the CLI filter test still covers it.
- `languages/_registry.py` line 216: `get_language_set`, which P6
  deletes.
- `load/_staging.py` lines 191 to 192: a progress log line.

At `101d4a1`, two of the 65 are gone (`f9dbbe1` and `f76bbda` removed
them) and one new test joins the list. The 56 tests
added since `f39d600` were classified by hand (Appendix D). Deselecting
the 63 surviving CUTs again lost only `_registry.py` line 216 and
`_staging.py` lines 191 to 192.

Coverage records which lines ran. It does not record which results a
test asserted, so a deleted test can be the only one that checks a value
on a line other tests also run. Those cases are listed under "Checks
that must not lapse" and ship with the change that would drop them.

### Where the bulk comes from

- `test_edges.py` writes a full entry dict 66 times, 12 to 20 lines
  each. Its 5 overlapping helpers (from line 1737 on) serve only the
  tests below them.
- Docstrings in `test_edges.py` take 353 lines, mostly "Real record:"
  narration and bug history.
- Logic in the wrong module (P1, P4) forces whole-pipeline setup for
  checks of a single branch.

### What gets cut

| Kind                            | Count | Example                   |
| ------------------------------- | ----- | ------------------------- |
| Same branch as another test     | 32    | `*_strips_inline_id_*`    |
| Upstream data facts, not code   | 9     | `test_registry_data.py`   |
| Retired names or removed bugs   | 8     | `test_filter_ine_is_gone` |
| Restates a constant or enum     | 7     | `test_template_map_*`     |
| Tests a library or Postgres DDL | 5     | `test_filter_has_no_*`    |
| Log format only                 | 4     | `test_fmt_uses_*`         |

Some tests fit two kinds, so the counts are approximate. Appendix A
lists every CUT test.

### Rules to keep the suite lean

Step 0 added these to the TDD section of `CLAUDE.md` (`1c8126b`), lightly
reworded, so new tests stop adding to the pile. Rule 8 there asks for a
file per script or language, since `normalize/scripts/` arrives only in
step 9:

1. A bug fix adds a row, not a test. Add a new test function only when
   the fix adds a new branch. Name the row after the real record
   (`id="hrx-China"`) instead of retelling it in a docstring.
2. Test at the entry point, except for dense string parsing. Edge
   behavior goes through `_edges_from_entry` or `normalize()`. Load
   behavior goes through `load_edges` and the final `public` tables.
   String helpers with many input shapes (`lang_and_term`,
   `section_of`) get their own table test.
3. Don't restate a constant. The exceptions are mirrors across
   artifacts: the SQL enum and `RelType`, and (new) the template
   catalog and the ignore list.
4. Don't test a library: argparse, httpx `raise_for_status`,
   `json.loads`, or Postgres enforcing declared DDL.
5. Upstream data gets invariants only. Keep "every dump code resolves"
   and "drift aliases never shadow a live code". Drop "English has this
   6-level hierarchy".
6. Test a log only when it is a contract. The unmapped template log, DSN
   redaction, and the dump download progress (the only feedback during
   a long download) count. A progress log in each module gets one table
   at most. Number formatting helpers get none.
7. One-line docstrings. History belongs in git.
8. Language-specific tests live next to their script module, not in a
   generic test file.

### Checks that must not lapse

These results are checked only by a test the plan cuts or merges.
Coverage won't flag their loss, so each ships in the same commit as that
cut or merge. "Blind" means coverage.py can't see the branch at all,
since it is a short-circuit inside one `if`.

| Check                                 | Checked only by      | Lands with   |
| ------------------------------------- | -------------------- | ------------ |
| `{{etymon}}` `:root` maps to `ROOT`   | a CUT test           | the cut      |
| `{{etymon}}` `:af` gives AFFIX pieces | a MERGE test         | the G5 table |
| crosscheck skips a `None` tree        | a MERGE test         | that merge   |
| `redact_dsn` on a DSN with no port    | a MERGE test         | that merge   |
| `all --force-normalize` re-parses     | a MERGE test (blind) | that merge   |

Appendix F lists more such checks for the tests step 0 sorted.

Each cull commit names in its body what every deleted test asserted,
and points to the surviving test that asserts it, or adds that row in
the same commit.

### Gaps nothing checks today

These are new tests rather than replacements, so they can wait for
Phase 2:

- a diacritic stub with two real twins
- a blank line in `stream_entries` and `read_edges`
- `_format_size` in GiB
- the unmapped log's `{{ety}}` stringified copy and inline keywords
- `_lemma_page` for an unregistered language

Step 0 found four more. For each, breaking the code fails no test,
and the counts come from the filtered 2026-10-01 dump. Each row must
land before Phase 3 moves the code it guards.

- An ltc `-` term with no template after it (261 entries, such as ja
  底, 文, and 井). Without the `not following` guard in
  `_with_ltc_l_term`, `normalize` raises IndexError. Add a row to the
  ltc-l fill table.
- zh soft-redirect pages whose entries name different targets (83
  pages, such as 儿 naming both 人 and 兒). `stg_term_key` names no
  target for them. With a plain `min()`, 儿 would fold into 人. It is
  SQL, so coverage can't see it. Add a row to the soft redirect alias
  table.
- A ko syllable sense with no glosses (6 entries, such as ko 평, 궐,
  and 능). Without the guard in `_hanja_readings`, `glosses[-1]`
  raises IndexError. Add a row to the Hanja readings table.
- The `stg_reading_section` index. The full-dump merge stalls without
  it, and no small test notices. Add the table to the `IN` list and
  expected rows of `test_section_picks_are_indexed_on_their_join_keys`.
  This needs no fold, so it can ship at any time.

The `_has_term` guard in `_edges_from_ja_compound` (`_edges.py` line
875) is also unchecked, and it is redundant: `_referenced_terms`
already drops `""` and `"-"`. It changes the result only for an empty
piece with a `linkto`, and none of the dump's 21 empty pieces has one.
Step 9 deletes it rather than testing it.

## Part 3: keeping the structure

After Phase 3, nothing stops new code from drifting back. The rules
above already slipped once: 44 underscore names cross files, and 14
files break the house function order. Step 13 writes the rules down as
agent instructions, and `tests/test_structure.py` checks the ones a
machine can check.

### Where the instructions live

`etl/CLAUDE.md`, with a three-line pointer in the root `CLAUDE.md`.
Claude Code loads a nested `CLAUDE.md` only when it reads files under
that directory. Long ETL rules there don't cost a session that only
touches `web/`. Step 0's lean-suite rules move there in the same
commit, so every ETL rule lives in one file.

### Structure checks

Five AST checks in one file, about 120 lines. A failing check is a
failing test: fix the code, never the check. Each check reports the
file, line, and rule it broke.

| Check                       | Fails when                                   |
| --------------------------- | -------------------------------------------- |
| function order (P10)        | a module-level function calls one below it   |
| file-private names (P2)     | a file imports `_name` from another file     |
| file names (P9)             | a module file name starts with `_`           |
| package boundaries          | an import breaks the direction below, or     |
|                             | reaches past another package's `__init__`    |
| language literals (P8)      | a generic module compares `lang_code` to a   |
|                             | literal or keys a table by language code     |

The language literal check needs an allowlist. Each entry names its
file and the reason, such as the Hanja rule's SQL in `load/merge.py`.
An entry without a reason fails the check.

Tests are exempt from the order and literal checks. They are not exempt
from the private name check, since a test that imports `_name` pins a
file's internals.

### Draft of `etl/CLAUDE.md`

Step 13 committed this text, matched to the landed layout, as
`etl/CLAUDE.md`. That file is now the source; this draft is kept as the
plan wrote it.

```markdown
# etl/CLAUDE.md

Rules for writing code in `etl/`. They keep the layout from
`docs/etl-refactor-plan.md`. `tests/test_structure.py` checks every rule
marked (checked). A failing structure check is a failing test: fix the
code, never the check or its allowlist.

## Pick the module first

Decide where code goes before you write it. Find the row that matches
what you are adding.

| You are adding                           | It goes in                    |
| ---------------------------------------- | ----------------------------- |
| a CLI flag, subcommand, usage error,     | `__main__.py`                 |
| log setup, or printed summary            |                               |
| logic a test could call without argv     | a library module, never       |
|                                          | `__main__.py`                 |
| a data file path, freshness rule, or     | `datafiles.py`                |
| sidecar check                            |                               |
| downloading, reading, or filtering the   | `dump.py`                     |
| raw dump                                 |                               |
| a change to the edge file format         | `edgefile.py`, reader and     |
|                                          | writer in one commit          |
| a graph type, relation, or field         | `model.py`, then the mirrors  |
|                                          | listed in the root CLAUDE.md  |
| a language fact: code, name, family,     | `languages/registry.json` via |
| strip rule                               | `sync-languages`; drift goes  |
|                                          | in `languages/aliases.py`     |
| a template name and its relation         | one row in                    |
|                                          | `normalize/templates.py`      |
| a new template shape                     | a builder in                  |
|                                          | `normalize/edges.py`, listed  |
|                                          | in its dispatch               |
| an edge from a sense (form_of, alt_of)   | `normalize/forms.py`          |
| an affix, `{{surf}}`, or confix dash     | `normalize/affix.py`          |
| rule                                     |                               |
| cleanup of a term string                 | `normalize/terms.py`          |
| a rule for one language or script        | `normalize/scripts/`          |
| a filter that needs the whole stream     | a pure helper next to its     |
|                                          | rule, called from             |
|                                          | `normalize/pipeline.py`       |
| a load step                              | the `load/` file for that     |
|                                          | step; `load/pipeline.py` only |
|                                          | runs the steps in order       |
| a check against rendered Wiktionary      | `crosscheck/`                 |

If no row fits, stop and ask the owner before you add a module. Never
add `utils.py`, `helpers.py`, `common.py`, or a module named for a
pattern instead of its job.

## Package boundaries (checked)

Imports point one way. A package may import only what its row lists.

| Package or module | May import                                     |
| ----------------- | ---------------------------------------------- |
| `datafiles`       | nothing from etymyriad                         |
| `model`           | nothing from etymyriad                         |
| `config`          | `datafiles`                                    |
| `edgefile`        | `config`, `datafiles`, `model`                 |
| `languages/`      | `config`, `model`                              |
| `normalize/`      | `config`, `model`, `languages`                 |
| `dump`            | `config`, `datafiles`, `languages`,            |
|                   | `normalize`                                    |
| `load/`           | `config`, `model`, `languages`                 |
| `crosscheck/`     | `config`, `model`, `languages`, `normalize`    |
| `__main__`        | any of the above                               |

- `load/` never imports `normalize/`. The edge file is the only bridge
  between them, so the two stages can run on different days.
- Outside a package, import only from its `__init__`, never from a
  module inside it.
- A package's `__init__` re-exports the names other packages use, and
  nothing else. Add an export only with a caller outside the package.
- A new import that this table does not allow needs the owner's
  approval and a new row here, never a quiet edit to the check.

## Names say who may use them

- No module file name starts with `_`. (checked)
- `_name` means "this file only". (checked)
- When a sibling file needs a `_name`, drop the underscore and give it
  a name that says what it is. Never import `_name` from another file,
  and never add an alias to dodge the check.
- A name is public inside its package once a sibling uses it. Whether
  other packages may use it is up to the package `__init__`.
- Prefer a long, exact name to a short one: `referenced_term_key`, not
  `ref_key`.

## Language rules stay in one place (checked)

- Generic modules never name a language. Comparing `lang_code` to a
  literal, or keying a table by language code, belongs in
  `normalize/scripts/` or the registry.
- `normalize/scripts/` holds one module per script family: `cjk.py`
  (ja, ko, vi, zh, ltc, och) and `roots.py` (root boxes and
  categories). Put a new rule in the module whose script it shares. Add
  a module only for a script none of them covers, and ask first.
- `normalize/edges.py` lists every script builder by name in its
  dispatch table. Do not add self-registering handlers, decorators, or
  a plugin registry.
- A data table for one language (such as `korean_works.py`) is its own
  module inside `scripts/`, with no logic in it.
- A stream-wide rule for one language (such as the zh Compounds
  redirect filter) keeps its logic in its script module. The pipeline
  only collects what the rule needs while it streams, then calls it.
- The Hanja rule has copies that cannot share a module: the script
  builder, `hanja_readings`, the merge SQL, and the `anchor_on_src`
  column. Each carries a one-line comment naming the others. Change
  all of them in one commit, and keep the `load_edges` test that
  follows a Hanja through all four passing.
- The structure check's allowlist names each generic file allowed a
  language literal, with the reason. Adding an entry needs the
  owner's approval.

## One template catalog

- `normalize/templates.py` holds the one catalog from template name to
  shape and relation, the etymon codes, the implied-language table,
  and the ignored set.
- Adding a template is one catalog row. If it has a new shape, it also
  gets one builder. Never add a second set of template names anywhere.
- A template that is known but has no ancestry goes in the ignored set,
  so the unmapped template log stays a true list of what is unhandled.
- Builders all take the same context argument.

## `__main__.py` stays thin

- It holds only argparse, usage errors (exit 2), log setup, dispatch,
  and printing.
- A command's function reads its arguments, calls one library function,
  and prints the result. If it branches on files, dates, or data, that
  branch belongs in a library module with its own test.
- Never write into `args` while validating it. Return the resolved
  values instead.
- The file should stay near 250 lines. If a change pushes it well past
  that, logic is leaking in.

## Order inside a file (checked)

1. Constants, types, helpers, then public functions. The entry point
   comes last.
2. A helper sits directly above its first caller. A helper several
   callers share sits above the first of them.
3. Group by topic, not by when the code was added.
4. A constant sits directly above its first user. Tables that are the
   module's data go at the top, or in their own module.

## When a module grows

- Past about 600 lines, or once a module does the work of two rows in
  "Pick the module first", propose a split to the owner before adding
  more. Do not split on your own initiative mid-feature.
- When you move code, delete the old copy in the same commit. Leave no
  re-export shim behind.
- When you add, move, or rename a module, update the table in "Pick
  the module first", the boundary table if imports change, and
  `docs/ARCHITECTURE.md`, in the same commit.

## Tests mirror the source

- `src/etymyriad/<package>/<module>.py` is tested in
  `tests/<package>/test_<module>.py`. Script rules are tested in
  `tests/normalize/scripts/test_<module>.py`.
- Tests import from the package `__init__`, or else names without an
  underscore. (checked)
- Lean-suite rules: (moved here from step 0's `CLAUDE.md` section)

## Before you call ETL work done

- [ ] `make etl-lint etl-ty etl-cov` passes, including
      `tests/test_structure.py`.
- [ ] Every new function sits in the module its row names.
- [ ] No new `_name` crosses a file, and no new import breaks the
      boundary table.
- [ ] No generic module names a language.
- [ ] Tables in this file match the code.
```

## Plan

Each step is one atomic commit or a short series, and the suite stays
green throughout. Check coverage after each step with
`COVERAGE_FILE=/tmp/etl-cov uv run pytest --cov --cov-branch`. Use a
private coverage file, because parallel runs that share `.coverage`
corrupt each other's data.

### Phase 0: freeze the target

0. Done. Appendix F sorts the 83 tests added between `101d4a1` and
   `3b41fb9`. No `etl/` commit landed after `d82ecbf`, so Appendices A
   to E stand. The lean-suite rules are in `CLAUDE.md` (`1c8126b`).

### Phase 1: cut and delete

No source logic changes in this phase.

1. Delete the 70 CUT tests, one commit per package. The `test_edges.py`
   commit adds the `:root` row to the existing
   `test_etymon_keyword_maps_to_its_relation`. The `languages/` commit
   turns `test_middle_korean_titles_drop_tone_marks` into an okm row of
   `test_stub_folds_into_the_real_twin_its_page_title_names`.
2. Delete the dead code from P6 and the 6 unused fixtures. The
   `REL_TYPE_LABELS` part waits on its open decision.

Expected result: about 389 functions, coverage unchanged, and every
check in "Checks that must not lapse" still asserted somewhere.

Done (2026-12-01): 388 functions, since the okm test became a row. The
only coverage lost is `get_language_set`'s line, now deleted, and the
staging progress log. `winemerchant` and `incomprehensibleness` lost
their one test, so they went with the 6 fixtures.
`_require_dump_path` stays: its raise narrows `Config.dump_path`, so
both go in step 8. `Registry.get_set` is now test-only and stays as
the registry's set lookup.

### Phase 2: fold tests into tables

3. Write one `entry(...)` builder for `tests/normalize/` and rewrite
   `test_edges.py` on top of it as merge groups G1 to G9 (Appendix B)
   and the `test_edges.py` groups in Appendix F. The file should shrink
   to well under half of its 3336 lines.
4. Fold the other merge groups, including those in Appendices E and F.
   Each merge keeps its rows from "Checks that must not lapse" and
   Appendix F's list as explicit parameters. Add the tests from
   "Gaps nothing checks today".

Expected result: about 240 functions, coverage at 98% or higher.

Done (2026-12-01): 223 functions and 528 cases, with branch coverage
at 99%. The gap rows cover lines no test ran before, and no module
lost a line. Every blind row in "Checks that must not lapse" and
Appendix F fails when the code it guards is broken. A few KEEP tests
of the same shape became rows of their group's table. `entry()` and
`template()` live in `tests/normalize/entries.py`, and pytest has
`pythonpath = ["."]` so tests can import them. None of the gap tests
found a bug.

### Phase 3: restructure the source

This is refactoring under green tests. For logic that moves, TDD still
applies: write the unit test at the new location first, watch it fail on
the missing name, then move the code and delete the CLI tests it
replaces.

5. Drop the underscore prefix from file names (P9), one commit per
   package, with `git mv`. Rename `_normalize.py` and `_load.py` to
   `pipeline.py`. Mechanical.
6. Rename the cross-module underscore names (P2). Mechanical.
7. Build the swap SQL at call time and shorten the lock timeout in the
   retry test. Saves about 20s.
8. Move logic out of `__main__` into `datafiles.py`, `dump.py`, and
   `crosscheck/` (P1, P5). `test_kaikki.py`, `test_parse.py`, and the
   CLI filter tests become `test_dump.py`. `test_cli.py` keeps one smoke
   test per subcommand, the exit-2 usage errors, and DSN redaction, and
   shrinks from 1183 lines to about 400.
9. Split normalize into `templates.py` (one catalog), `forms.py`,
   `affix.py`, a `terms.py` merged with `nodes.py` (P3, P4), and the
   `scripts/` package (P8). Split `edges.py` before reordering it, so
   its order is set once. Add `test_terms.py` for the moved string
   cases. The gender label rows of the lemma page table become a unit
   table in a `test_forms.py`. Language-specific tests move to
   `tests/normalize/scripts/`. Add the Hanja `load_edges` test and the
   pointer comments. Gate the merge's Hanja joins on `alt_form`, test
   first (P8). Delete the unused `_has_term` guard in
   `_edges_from_ja_compound` (see "Gaps nothing checks today").
10. Switch `test_merge.py` from its private `_merge` harness to
    `load_edges` plus queries on `public`. Three tests are exceptions.
    The unknown-language test asserts the gate's error instead.
    `test_alias_joins_match_on_the_headword` and
    `test_section_picks_are_indexed_on_their_join_keys` read staging
    SQL and tables that are gone once `load_edges` returns.
11. Reorder the functions of every file by the P10 rule, and add the
    order check as the first test in `tests/test_structure.py`.

Done (2026-12-07): 26 commits on `refactor/etl-phase-3`, 582 cases
(540 plus 42 order checks), branch coverage still 99%, and a suite of
about 8s. Where it differs from the plan:

- `__main__.py` is 405 lines, not about 250. argparse alone is about
  115 of them, and the rest is printing and usage errors.
  `test_cli.py` is 642 lines, not about 400.
- `unmapped_relation_names` stays in `normalize/edges.py`, since it
  needs the dispatch table's names and `templates.py` can't import
  `edges.py`. `templates.py` holds `TemplateContext` instead, because
  the script builders need it.
- Template names that name a language but use a generic shape (such as
  `sa-com`, `zh-l`, and `ltc-l`) stay rows in `templates.py`, beside
  the implied-language table. Step 13's literal check needs allowlist
  entries for them.
- Crosscheck gained `crosscheck/check.py` for `check_trees`, and
  `sample_headwords` joined `report.py`.
- Length folding moved to `normalize/terms.py`, since the pipeline and
  the zh Compounds filter both use it.
- Tests still import five `_name`s: `_section_of`, `_LOAD_LOCK_KEY`,
  and the three staging SQL constants the two index tests read. Step
  13's private name check will flag them.

### Phase 4: docs and guards

12. Update `docs/ARCHITECTURE.md`. Line 228 names `_IGNORED_TEMPLATES`
    in `normalize/_edges.py`. Update every file name it gives for the
    renames and splits above.
13. Add `etl/CLAUDE.md` from the Part 3 draft, matched to the layout
    Phase 3 actually landed, and move step 0's lean-suite rules into
    it. Point to it from the root `CLAUDE.md`. Add the four Part 3
    checks that step 11 did not, in `tests/test_structure.py` beside
    the order check. Write each check failing first against a fixture
    module that breaks its rule, then run it against `src/`. Run the
    draft through the humanizer before committing.

Done (2026-12-07): `docs/ARCHITECTURE.md` named only two stale files,
and both are fixed. `etl/CLAUDE.md` holds the rules and the lean-suite
rules, and the root `CLAUDE.md` points to it. `tests/test_structure.py`
runs all five checks through one entry point, and a fixture table shows
each one failing on a module that breaks its rule. Where it differs
from the plan:

- The language literal check has no allowlist. No generic module
  compares a language to a literal or keys a table by code, and a
  template name such as `sa-com` is not a code, so nothing needed an
  entry.
- The private name check covers tests too. Ruff's `PLC2701` skips
  imports inside one package, so it could not do the job. The five
  `_name`s tests imported lost their underscore.
- `config` may import nothing from etymyriad, since step 7 cut its
  `datafiles` import.

Cutting comes first so the restructure has fewer tests to move. Folding
comes before restructuring so each moved behavior has one table to
update instead of five tests.

### Open decisions

| Question                                    | Proposed default      |
| ------------------------------------------- | --------------------- |
| Delete Python `REL_TYPE_LABELS`; TS owns it | yes, done             |
| Silent no-language `return`s in `_edges.py` | count them in the log |
| `Config` keeps only `database_url`          | yes                   |
| Keep data facts in `test_registry_data.py`  | no, keep 2 invariants |
| Move form_of/alt_of edges to `_forms.py`    | yes                   |
| Lean rules in `CLAUDE.md` before the cull   | yes                   |
| Drop `_` prefixes from file names (P9)      | yes                   |
| Name for `_normalize.py` and `_load.py`     | `pipeline.py`         |
| Group language rules in `normalize/scripts` | yes, explicit list    |
| Self-registering script handlers            | no                    |
| Order check as a test or a make target      | test                  |
| Move the web Arabic URL case                | no, leave it          |
| Gate the Hanja joins off Compounds edges    | yes, on `alt_form`    |
| Where the ETL structure rules live          | `etl/CLAUDE.md`       |
| Enforce the rules with structure checks     | yes, 5 AST checks     |

## Appendix A: CUT list (70)

`tests/normalize/test_edges.py` (17):

- `test_template_map_covers_core_relations`
- `test_directional_strips_inline_id_annotation_from_term`
- `test_same_language_affix_piece_carries_no_section`
- `test_etymon_inh_relation_matches_sibling_inh_template`
- `test_etymon_from_relation_with_explicit_lang_prefix`
- `test_etymon_strips_inline_id_annotation_from_term`
- `test_directional_template_edge_carries_no_piece_order`
- `test_compound_template_yields_one_edge_per_morpheme`
- `test_suf_and_infix_gaps_are_filled`
- `test_affix_family_strips_inline_id_annotation_from_term`
- `test_etymon_af_relation_yields_one_edge_per_morpheme_beyond_two`
- `test_etymon_single_term_relation_carries_no_piece_order`
- `test_mention_strips_inline_id_annotation_from_term`
- `test_m_plus_falls_back_to_base_term`
- `test_dercat_yields_no_edge_even_with_a_non_language_second_arg`
- `test_surf_template_yields_one_edge_per_morpheme`
- `test_surf_lang_specific_type_flag_yields_one_edge_per_morpheme`

`tests/test_cli.py` (9):

- `test_fmt_uses_thousands_separators`
- `test_rel_type_breakdown_uses_thousands_separators`
- `test_filter_has_no_output_flag`
- `test_filter_ine_is_gone`
- `test_readers_ignore_wiktextract_dump`
- `test_normalize_never_reads_the_dump_date`
- `test_debug_flag_sets_the_root_log_level`
- `test_all_skips_the_download_when_the_local_dump_is_current`
- `test_normalize_replaces_the_previous_edge_file`

Other top-level files (8):

- `test_config.py::test_dump_env_is_ignored`
- `test_datafiles.py::test_paths_are_fixed_names_in_the_data_dir`
- `test_edgefile.py::test_write_edges_leaves_no_temp_file`
- `test_edgefile.py::test_reads_an_edge_file_with_sorted_spaced_keys`:
  spacing and key order are msgspec's job, and
  `test_writes_compact_utf8_lines` pins the field names
- `test_kaikki.py::test_a_server_error_raises`
- `test_model.py::test_rel_type_labels_cover_every_rel_type`
- `test_model.py::test_rel_type_labels_are_nonempty_and_distinct`
- `test_model.py::test_rel_types_match_what_normalize_can_emit`

`tests/load/` (7):

- `test_load.py::test_log_progress_uses_thousands_separators`
- `test_merge.py::test_dataset_records_the_dump_date`
- `test_schema.py::test_dataset_holds_one_row`
- `test_schema.py::test_no_extension_schema`
- `test_staging.py::test_stages_an_edge_and_both_terms`
- `test_staging.py::test_stage_items_progress_log_includes_a_rate`
- `test_swap.py::test_swap_schemas_promotes_loading`

`tests/languages/` (12):

- `test_membership.py::test_scope_follows_scope_families` (full-dump-scope
  deletes it anyway)
- `test_registry_data.py`: every test except
  `test_every_dump_code_resolves` and
  `test_drift_aliases_only_cover_removed_codes` (9)
- `test_registry.py::test_split_variety`
- `test_sources.py::test_fetch_wikidata_iso_rejects_html_error_page`

`tests/crosscheck/` (2):

- `test_report.py::test_headword_repeats_once_per_entry`
- `test_tree.py::test_compound_tree_joins_both_branches`

`tests/normalize/`, other files (9):

- `test_inline.py::test_affix_chain_nested_inside_another_chain`
- `test_inline.py::test_modifier_text_with_commas_does_not_split_the_term`
- `test_nodes.py::test_term_carries_section_and_one_sense`
- `test_nodes.py::test_term_section_is_zero_when_not_given`
- `test_nodes.py::test_reconstructed_headword_is_flagged`
- `test_nodes.py::test_referenced_code_resolves_to_full_language_and_variety`
- `test_normalize.py::test_form_of_page_merges_with_its_homograph_lemma`
- `test_normalize.py::test_normalize_yields_solo_entirely_form_of_entry`
- `test_normalize.py::test_normalize_mixed_entry_inflection_edge_keeps_its_own_key`

Total: 17 + 9 + 8 + 7 + 12 + 2 + 9 = 64. Full-dump-scope deleted
`test_scope_follows_scope_families`, so 63 of them remain.

Step 0 adds 7 from the tests sorted in Appendix F:

- `test_edges.py`: `test_ko_etym_native_and_inh_of_one_form_name_one_edge`,
  `test_aii_root_links_the_root_in_assyrian_neo_aramaic`,
  `test_sanskrit_prefixed_and_bare_roots_both_link`
- `test_merge.py::test_src_cited_edge_keeps_its_flag`
- `test_nodes.py::test_soft_redirect_page_names_its_one_target`,
  `test_soft_redirect_to_several_targets_names_none`
- `test_normalize.py::`
  `test_normalize_does_not_log_the_non_indo_european_templates`

Total on `main`: 63 + 7 = 70.

Two CUTs from `f39d600` are already gone:
`test_same_word_der_template_yields_no_self_loop_edge` and
`test_filter_in_scope_keeps_only_matching_entries`.

## Appendix B: merge groups (150 tests)

Each group becomes one test, usually parametrized. Tests outside
Appendices A to C are KEEP, except the MERGE rows in Appendices E and
F.

### `tests/normalize/test_edges.py` (42)

G1, no term yields no edge (`-` or empty):

- `test_directional_literal_dash_term_yields_no_edge`
- `test_etymon_literal_dash_term_yields_no_edge`
- `test_affix_family_skips_a_literal_dash_piece`
- `test_mention_literal_dash_term_yields_no_edge`
- `test_single_source_template_without_a_term_yields_nothing`

G2, affix dash side and base piece (add the two confix rows from
`test_piece_template_yields_ordered_pieces`):

- `test_prefix_template_yields_one_edge_per_morpheme`
- `test_affix_family_skips_a_missing_piece`
- `test_suffix_template_adds_missing_dash`
- `test_prefix_template_chain_adds_missing_dash_except_on_base`
- `test_infix_template_adds_missing_leading_and_trailing_dash`

G3, `{{surf}}` `+type` flag offset and dash:

- `test_surf_template_type_flag_is_not_a_language`
- `test_surf_suffix_flag_adds_missing_dash`
- `test_surf_prefix_flag_adds_missing_dash`
- `test_surf_confix_flag_adds_missing_dashes`
- `test_surf_lang_specific_type_flag_has_no_language_arg`

G4, template name to relation catalog (keep 1 or 2 ignored rows):

- `test_non_ancestor_templates_yield_no_edge`
- `test_directional_alias_template_yields_its_relation`
- `test_piece_template_yields_ordered_pieces`
- `test_single_source_template_yields_its_relation`
- `test_spelling_alias_template_yields_its_relation`
- `test_leftover_template_yields_its_relation`

G5, etymon keywords and grouping (add `:root`; keep `:af`):

- `test_etymon_strips_uncertainty_annotation_from_relation_code`
- `test_etymon_af_relation_yields_one_edge_per_morpheme`
- `test_etymon_keyword_maps_to_its_relation`
- `test_etymon_psm_code_maps_to_borrowed`

G6, inline `<ety:>` chain hops and their anchor:

- `test_etymon_inline_chain_yields_an_edge_per_hop`
- `test_etymon_inline_affix_hop_carries_piece_order`
- `test_etymon_inline_hop_shares_the_templates_anchor`
- `test_inline_chain_uses_the_same_keyword_map`

G7, `//` alternants (keep the affix piece order and etymon chain rows):

- `test_directional_double_slash_yields_one_edge_per_alternant`
- `test_single_source_double_slash_yields_one_edge_per_alternant`
- `test_affix_double_slash_alternants_share_a_piece_order`
- `test_etymon_double_slash_splits_the_term_and_its_chain`
- `test_double_slash_drops_an_empty_alternant`

G8, link target in args 3, shown text in args 4:

- `test_directional_links_args3_not_its_display_text`
- `test_directional_falls_back_to_args4_when_args3_is_empty`
- `test_der_links_args3_even_when_args4_shows_another_form`

G9, alt_of senses (one edge row, four no-edge rows):

- `test_alt_of_yields_alt_form_edge_to_variant`
- `test_alt_of_keeps_standard_spelling_without_alternative_tag`
- `test_alt_of_without_alt_of_tag_yields_no_edge`
- `test_alt_of_with_blocked_tag_yields_no_edge`
- `test_alt_of_multiword_target_yields_no_edge`

### `tests/test_cli.py` (24)

Most of these become unit tests of the moved logic in Phase 3.

- normalize output path: `test_normalize_writes_edge_file`,
  `test_normalize_writes_the_default_edge_file`
- load to loader: `test_load_passes_edges_and_dump_date_to_the_loader`,
  `test_load_cites_the_local_raw_dump_date`
- `all` happy path: `test_all_writes_edges_file_and_loads_it`,
  `test_all_normalizes_into_the_default_edge_file`
- `all` download: `test_all_downloads_and_filters_when_nothing_is_local`,
  `test_all_downloads_when_the_served_dump_is_newer`
- `all` edge reuse: `test_all_reuses_an_existing_edge_file`,
  `test_all_reuses_a_current_default_edge_file`
- `all` renormalize (keep `--force-normalize` as a row):
  `test_all_force_normalize_rebuilds_an_existing_edge_file`,
  `test_all_renormalizes_an_edge_file_older_than_its_dump`
- crosscheck (keep a `None` tree row):
  `test_crosscheck_reports_tree_edges_the_graph_lacks`,
  `test_crosscheck_fetches_trees_as_of_the_local_dump_date`
- default edge file: `test_load_defaults_to_the_current_edge_file`,
  `test_load_refuses_an_edge_file_older_than_its_dump`,
  `test_load_refuses_edges_older_than_the_raw_dump`,
  `test_load_without_a_dump_reads_the_edge_file`,
  `test_edge_readers_exit_2_without_an_edge_file`
- fields guard:
  `test_normalize_refuses_a_filtered_dump_without_a_sidecar`,
  `test_normalize_refuses_a_dump_missing_a_parsed_field`,
  `test_normalize_accepts_a_sidecar_with_retired_fields`,
  `test_filter_refuses_a_trimmed_input_missing_parsed_fields`,
  `test_filter_refuses_a_sidecarless_dump_named_relatively`

### Other top-level files (16)

- `redact_dsn` (add a no-port row): `test_config.py::`
  `test_redact_dsn_masks_password`,
  `test_redact_dsn_without_password_is_unchanged`
- `dump_path` (drops out if `Config` loses the field):
  `test_config.py::test_from_env_defaults_dump_path_to_the_filtered_dump`,
  `test_config.py::test_dump_path_is_none_without_a_dump`
- `is_current`, newer, equal, older, missing: `test_datafiles.py::`
  `test_is_current_when_the_edge_file_is_no_older`,
  `test_is_not_current_when_the_dump_is_newer`,
  `test_is_current_is_false_for_a_missing_edge_file`
- edge file progress log: `test_edgefile.py::`
  `test_write_edges_logs_progress_periodically`,
  `test_write_edges_does_not_repeat_a_final_periodic_log`,
  `test_write_edges_progress_log_includes_a_rate`
- download progress log, known and unknown size: `test_kaikki.py::`
  `test_download_logs_progress_against_the_known_size`,
  `test_download_logs_progress_without_a_known_size`
- SectionClaim validation: `test_model.py::`
  `test_section_claim_needs_a_numbered_section`,
  `test_section_claim_states_exactly_one_thing`
- skipped dump lines (add a blank line row): `test_parse.py::`
  `test_stream_skips_malformed_lines`,
  `test_stream_logs_malformed_line_number`,
  `test_stream_skips_an_entry_naming_no_word`,
  `test_stream_skips_a_redirect_quietly`

### load, languages, crosscheck, normalize (66)

- end-to-end load, anchored on the KEEP test
  `test_load.py::test_load_edges_runs_full_pipeline_and_returns_edge_count`:
  `test_finalize.py::test_pickable_terms_skip_redlinks_and_mention_only_terms`,
  `test_merge.py::test_staging_tables_are_dropped`,
  `test_swap.py::test_swap_replaces_public_and_keeps_no_old_copy`
- failed load: `test_finalize.py::test_failed_load_drops_the_loading_schema`,
  `test_swap.py::test_failed_gate_leaves_public_untouched`
- swap retry (needs the P7 timeout fix):
  `test_swap.py::test_swap_schemas_retries_after_a_lock_timeout`,
  `test_swap.py::test_swap_schemas_gives_up_after_three_attempts`
- diacritic alias (add the two-twin row; Appendix F adds the three
  page-title rule tests, one row each):
  `test_merge.py::`
  `test_diacritic_stub_folds_into_its_unique_real_twin`,
  `test_diacritic_stub_folds_into_its_unmarked_stub_twin`,
  `test_real_twin_beats_an_unmarked_stub_twin`,
  `test_reconstructed_stub_keeps_its_macron`
- undeclared id log: `test_merge.py::test_undeclared_id_is_logged`,
  `test_id_on_a_single_section_page_is_not_logged`
- duplicate edge: `test_merge.py::`
  `test_duplicate_edges_keep_the_lowest_anchor`,
  `test_duplicate_edges_keep_one_templates_provenance`
- ISO join: `test_snapshot_build.py::`
  `test_two_letter_code_joins_through_its_iso639_1_item`,
  `test_deprecated_two_letter_code_keeps_only_iso639_1`,
  `test_bibliographic_code_is_the_iso639_2_value_that_differs`,
  `test_three_letter_code_needs_wikidata_confirmation`,
  `test_custom_code_never_borrows_its_qid_items_iso_code`
- page title rule: `test_registry.py::`
  `test_strip_diacritics_follows_the_language_rule`,
  `test_strip_diacritics_without_a_rule_keeps_text`
- strip rule parsing (full-dump-scope renamed one; Appendix F adds the
  am, aa, and syc rows): `test_snapshot_build.py::`
  `test_strip_rule_keeps_marks_and_exceptions`,
  `test_strip_rule_merges_every_script`,
  `test_strip_rule_reads_exceptions_sent_as_a_list`,
  `test_strip_rule_skips_lua_pattern_exceptions`,
  `test_strip_rule_in_a_module_keeps_the_probed_marks`
- sync failure: `test_sources.py::`
  `test_sync_snapshot_leaves_file_untouched_on_failure`,
  `test_sync_snapshot_refuses_a_snapshot_the_registry_cannot_link`
- tree selection: `test_fetch.py::test_tree_of_another_language_is_skipped`,
  `test_fetch.py::test_first_tree_of_the_language_wins`
- no tree flag: `test_report.py::test_entry_without_a_tree_flag_is_skipped`,
  `test_report.py::test_other_template_with_a_tree_arg_is_skipped`
- inline default language: `test_inline.py::`
  `test_unprefixed_child_takes_its_parents_language`,
  `test_unprefixed_top_level_term_takes_the_default_language`
- inline modifier children: `test_inline.py::`
  `test_dash_placeholder_child_is_not_a_term`,
  `test_literal_gloss_modifier_child_is_not_a_term`,
  `test_uncertain_modifier_child_is_not_a_term`,
  `test_language_code_that_matches_a_modifier_stays_a_term`
- decoding trims to the Struct: `test_wiktextract.py::`
  `test_decoding_drops_undeclared_keys`,
  `test_decoding_trims_nested_structs`,
  `test_decoding_trims_descendants_at_every_depth`
- first gloss: `test_nodes.py::test_gloss_read_from_first_sense`,
  `test_nodes.py::test_gloss_absent_when_no_senses`
- reconstructed flag: `test_nodes.py::`
  `test_proto_own_entry_is_reconstructed_without_star`,
  `test_starred_headword_is_normalized`,
  `test_plain_headword_is_not_reconstructed`,
  `test_reconstruction_namespace_entry_is_reconstructed`,
  `test_mainspace_entry_of_attested_proto_language_is_not`
- variety reference: `test_nodes.py::`
  `test_referenced_provencal_is_not_reconstructed`,
  `test_variety_reference_lands_on_the_full_language`,
  `test_reconstructed_variety_reference_is_reconstructed`
- referenced term cleanup, folding in the `<id:>` cases the CUT
  `*_strips_inline_id_*` tests had:
  `test_nodes.py::test_referenced_term_drops_whitespace_before_annotation`
- form to lemma page (step 9 splits the gender rows off):
  `test_normalize.py::`
  `test_normalize_yields_inflection_edge_when_the_lemma_has_a_page`,
  `test_normalize_drops_inflection_edge_when_the_lemma_has_no_page`,
  `test_stress_marked_lemma_links_to_its_page_title`,
  `test_lemma_with_a_page_as_cited_keeps_its_marks`,
  `test_lemma_cited_with_a_gender_label_links_to_its_page`,
  `test_label_letters_inside_a_word_are_kept`,
  `test_alt_form_edge_kept_when_main_form_has_no_page`
- self-loop drop and its log: `test_normalize.py::`
  `test_normalize_drops_an_edge_from_a_term_to_itself`,
  `test_normalize_logs_dropped_self_loops_by_kind`
- unmapped log: `test_normalize.py::`
  `test_normalize_logs_a_template_it_neither_maps_nor_ignores`,
  `test_normalize_logs_an_unmapped_etymon_code`
- ignored template, 1 or 2 rows: `test_normalize.py::`
  `test_normalize_does_not_log_an_ignored_template`,
  `test_template_with_no_ancestry_is_ignored`

## Appendix C: MOVE list (14)

| Test                                             | To                    |
| ------------------------------------------------ | --------------------- |
| `test_referenced_term_strips_*_markers`          | `test_terms.py`       |
| `test_directional_latin_period_shorthand_*`      | `lang_and_term` table |
| `test_referenced_term_carries_no_senses`         | `test_terms.py`       |
| `test_etymon_af_term_with_embedded_colon_*`      | `lang_and_term` table |
| `test_etymon_wiki_interlink_prefix_is_not_a_*`   | `lang_and_term` table |
| `test_affix_piece_with_latin_period_shorthand_*` | `lang_and_term` table |
| `test_etymon_af_piece_written_only_as_alt_*`     | `lang_and_term` table |
| `test_filter_reports_a_missing_input`            | `test_dump.py`        |
| `test_filter_writes_compact_utf8_lines`          | `test_dump.py`        |
| `test_edge_rejects_a_same_term_edge`             | `test_alias_folded_*` |
| `test_ignored_templates_overlap_no_mapped_*`     | `test_templates.py`   |
| `test_crosscheck_marks_misses_on_pages_*`        | `tests/crosscheck/`   |
| `test_crosscheck_samples_each_chosen_language`   | `tests/crosscheck/`   |
| `test_filter_logs_the_codes_it_drops`            | `test_dump.py`        |

The first seven are in `test_edges.py`. The rest come from
`test_cli.py` (two), `test_schema.py`, and `test_normalize.py`, in that
order. The last three are from `test_cli.py` and sorted in step 0. The
crosscheck pair become unit tests of `check_trees()` in step 8. Some of
the `lang_and_term` rows are
the only checks on `_terms.py` lines 139 to 141 and 173 to 174, so
they move rather than go.

## Handoff notes

Context for whoever starts the refactor:

- Start from a fresh branch off local `main`, not `origin/main`. Re-check
  this plan against any `etl/` commits after `d82ecbf` first:
  `git log d82ecbf..main -- etl/`. New tests need a verdict, and line
  numbers outside P7, P8, and P10 have moved since `101d4a1`.
- The 70 CUT tests, plus three that step 0 later kept as rows, were
  deselected together in step 0, on `main` at
  `6510ba2` (630 cases, 92 deselected). The only coverage lost is
  `_registry.py` line 216 (`get_language_set`) and `_staging.py` lines
  215 to 216 (a progress log line), as expected. If `etl/` has changed
  since, re-run that check and compare per-module misses with a full run:

  ```sh
  cd etl
  COVERAGE_FILE=/tmp/etl-cov uv run pytest --cov=etymyriad \
    --cov-branch --cov-report=term-missing --deselect <test-id> ...
  ```

- The DB tests spawn their own Postgres through pytest-postgresql, using
  `/usr/bin/pg_ctl`. They need no running local DB.
- Ask the owner about the open decisions before step 2 (the
  `REL_TYPE_LABELS` deletion) and step 8 (`Config.dump_path`).
- `CLAUDE.md`'s TDD section mentions golden tests, but the ETL has none;
  the closest is `crosscheck/test_tree.py`'s `wine` fixture. Adding a
  golden corpus was considered and left out. The tables in Appendix B
  pin the same behavior with less upkeep.
- The project board (`gh project ... 4 --owner van-riper`) has one Task
  item per phase, titled "ETL refactor phase N: ...". Set a phase's item
  to In Progress when its work starts and Done when it ships, and keep
  ticket IDs out of commit messages and code comments.
- Subagents may help with the mechanical steps (1, 3, 5, 6, 11), but they must
  not commit. Review and commit their work in the main session.

## Appendix D: tests added after f39d600 (56)

Three are renames of tests the plan already sorted:
`test_load_edges_runs_full_pipeline_and_returns_edge_count` (KEEP) and
the two inflection tests now in "form to lemma page" (MERGE). The other
53 split like this. Their MERGE groups are in Appendix B, the one CUT in
Appendix A, and the one MOVE in Appendix C.

| Verdict | Count | Tests                                             |
| ------- | ----- | ------------------------------------------------- |
| KEEP    | 11    | see below                                         |
| MERGE   | 40    | G7 to G9; form to lemma page; self-loop; inline   |
|         |       | modifiers; decoding; diacritic alias; undeclared  |
|         |       | id; skipped dump lines; page title rule; strip    |
|         |       | rule parsing                                      |
| CUT     | 1     | `test_reads_an_edge_file_with_sorted_spaced_keys` |
| MOVE    | 1     | `test_filter_writes_compact_utf8_lines`           |

KEEP:

- `test_edges.py`: `test_root_yields_one_edge_per_listed_root`,
  `test_etymon_chain_survives_a_term_less_head`,
  `test_etymon_skips_stringified_template_copy`
- `test_inline.py::test_chain_below_a_dash_placeholder_is_kept`
- `test_wiktextract.py::test_field_paths_list_every_field_the_struct_reads`
- `test_merge.py::test_alias_folded_same_term_edge_is_dropped_and_logged`
- `test_cli.py::test_load_reports_merged_edges_against_staged_edges`
- `test_edgefile.py::test_writes_compact_utf8_lines`
- `test_web_role.py`: all three. A reload swaps in a fresh `public`, so
  the grants and the role's timeout must be checked on the new
  generation.

Seventeen tests from `f39d600` are gone. Two were CUTs and two were the
entry validation MERGE group, which went with pydantic;
`test_stream_skips_an_entry_naming_no_word` now covers that ground.
The `project_entry` tests became the decoding group. The rest were KEEP
tests that later commits replaced.

## Appendix E: tests added after 3b41fb9 (14)

Sorted by hand at `d82ecbf`. Two tests went in the same span: the drift
gate tests in `test_finalize.py`, with the gate itself.

| Verdict | Count |
| ------- | ----- |
| KEEP    | 7     |
| MERGE   | 7     |

KEEP:

- `test_edges.py::test_compounds_list_links_character_to_each_word_cited_on_src`
- `test_edges.py::test_other_derived_lists_yield_no_contains_edge`: the
  only check on the zh and one-character guard
- `test_normalize.py::test_compounds_list_links_each_listed_zh_word_once`
- `test_normalize.py::`
  `test_compounds_list_skips_a_word_that_is_a_form_of_the_character`:
  the only check on the `cited` skip
- `test_merge.py::test_contains_edge_into_a_word_with_several_entries_loads`:
  pins `dst_section` 0 for a Compounds edge (see P8)
- `test_finalize.py::test_pick_ranks_count_up_by_language_then_term_id`:
  the web's uniform random pick relies on dense ranks
- `test_cli.py::test_unwritable_log_file_exits_before_any_work`: an
  exit-2 usage error, which `test_cli.py` keeps

MERGE:

- G1 gains a row, keeping its anchor index check:
  `test_edges.py::test_compounds_list_item_with_no_word_is_skipped`
- new group, Compounds redirect end (three rows: chain, loop, no
  entry): `test_normalize.py::`
  `test_compounds_list_word_follows_a_redirect_chain_to_its_page`,
  `test_compounds_list_redirect_loop_stops_where_it_started`,
  `test_compounds_list_word_redirecting_to_no_entry_keeps_its_page`
- new group, log file path (two rows: default and `--log-file`, each
  also asserting the path is the first stderr line): `test_cli.py::`
  `test_run_writes_a_default_log_file_named_for_the_command`,
  `test_log_file_flag_replaces_the_default_path`,
  `test_run_prints_the_log_file_path_to_stderr_first`

The Compounds tests are language-specific, so by rule 8 they move to
`tests/normalize/scripts/` in step 9. The merge test moves to the
`load_edges` harness in step 10.

## Appendix F: tests added between 101d4a1 and 3b41fb9 (83)

Sorted in step 0 (2026-12-01). Two are renames of tests the plan had
already sorted: `test_is_known_language` was `test_is_in_scope` (KEEP),
and `test_strip_rule_in_a_module_keeps_the_probed_marks` sits in
Appendix B's strip rule parsing group.

| Verdict | Count | Where                |
| ------- | ----- | -------------------- |
| KEEP    | 12    | below                |
| MERGE   | 61    | below; 15 new groups |
| CUT     | 7     | Appendix A           |
| MOVE    | 3     | Appendix C           |

Deselecting these CUTs together with Appendix A's other 63 loses only
the two spots the Handoff notes name.

KEEP:

- `test_edges.py::test_vi_etym_sino_reading_mode_derives_from_chinese`:
  the only check on the hv, nat, and preMC modes; already a table
- `test_merge.py::test_alias_joins_match_on_the_headword`: guards the
  query plan, since an OR join stalls the full-dump alias pass on zh
  and ja
- `test_merge.py::test_section_picks_are_indexed_on_their_join_keys`:
  the full-dump merge never finishes without these indexes (`d4e3da5`).
  Postgres enforces nothing here, so rule 4 doesn't apply.
- `test_merge.py::test_dst_cited_edge_ignores_the_dst_pages_ids`: the
  only check on the `anchor_on_src` gate of the dst id and reading
  joins. Step 9's `alt_form` gate test goes beside it.
- `test_fetch.py::`
  `test_reconstruction_in_an_unknown_language_is_not_edited`: the only
  check on the `language is None` return
- `test_report.py::test_sample_stops_reading_once_every_quota_is_full`:
  the only check on the early `break`
- `test_membership.py::test_is_known_language`: the only direct check
  on the family prefix fallback. Its rows left over from the old scope
  can shrink to known, the two prefix rows, and unknown.
- `test_snapshot_build.py::`
  `test_strip_modules_names_each_script_a_module_handles`: the only
  table on `strip_modules`. It takes the xga row from
  `test_only_the_main_script_falls_back_to_its_scripts_rule`.
- `test_sources.py`: `test_fetch_module_marks_keeps_the_marks_a_module_drops`
  (the probe and the dropped marks),
  `test_fetch_module_marks_rejects_a_reply_that_lost_words` (the only
  check on the lost-words raise), and
  `test_fetch_module_marks_skips_the_request_with_nothing_to_probe` (the
  only one that asserts no request goes out; a weak KEEP)
- `test_load.py::test_load_edges_logs_each_slow_step_with_its_duration`:
  load's one progress log table under rule 6, since Appendix A cuts the
  other two

MERGE, `test_edges.py` (32):

- ja-compound link targets: `test_ja_compound_`
  `links_odd_args_and_skips_readings`,
  `linkto_overrides_a_piece_target`,
  `linkto_drops_its_section_fragment`,
  `bare_linkto_of_a_dash_unlinks_piece_one`,
  `piece_without_reading_drops_its_dash`,
  `skips_a_wikipedia_linkto`
- Sino pieces (`_sino_edges`):
  `test_ko_etym_sino_links_odd_args_and_skips_glosses`,
  `test_ko_etym_sino_links_the_hangul_before_its_hanja`,
  `test_ko_etym_sino_reads_piece_five_at_arg_nine`,
  `test_sino_template_with_one_piece_yields_nothing`,
  `test_vi_etym_sino_links_each_piece_in_vietnamese`
- ko-etym-native: `test_ko_etym_native_`
  `inherits_from_the_middle_korean_form`,
  `takes_the_language_of_the_work`,
  `without_a_stated_form_yields_nothing`
- root box: `test_he_rootbox_links_each_root_in_hebrew`,
  `test_he_rootbox_sense_names_the_root_sense`,
  `test_root_box_skips_an_empty_root_arg`,
  `test_ar_rootbox_links_each_root_in_arabic`
- root category: `test_root_category_links_the_root`,
  `test_sense_root_category_links_the_root`,
  `test_root_category_of_another_language_is_skipped`,
  `test_root_category_gloss_is_the_root_id`,
  `test_root_category_outside_the_covered_languages_is_skipped`,
  `test_root_category_covers_maltese_and_syriac`,
  `test_navajo_root_category_strips_the_gloss`. The positive row runs
  once per language in `_ROOT_CATEGORY_PREFIXES`.
- `{{root}}` ids, anchored on Appendix D's KEEP
  `test_root_yields_one_edge_per_listed_root`:
  `test_root_id_in_parentheses_is_the_root_id`
- Hanja form-of: `test_hanja_form_of_`
  `page_keeps_own_etymology`,
  `links_hanja_to_hangul_cited_on_src`,
  `slash_target_links_each_reading`,
  `phrase_target_yields_no_link`
- ltc-l fill (ko, ja, and vi rows for the first):
  `test_dash_middle_chinese_term_reads_following_ltc_l`,
  `test_named_middle_chinese_term_ignores_following_ltc_l`,
  `test_dash_middle_chinese_term_without_ltc_l_yields_no_edge`,
  `test_dash_term_from_other_language_ignores_following_ltc_l`

MERGE, load and normalize (14):

- Hanja dst section (rows: id, reading, id beats reading):
  `test_merge.py::`
  `test_hanja_link_lands_on_the_section_declaring_it`,
  `test_hanja_link_lands_on_the_syllable_reading_it`,
  `test_etymid_beats_an_earlier_syllable_reading`
- Appendix B's diacritic alias, renamed stub alias, one row each:
  `test_merge.py::`
  `test_stub_folds_into_the_real_twin_its_page_title_names`,
  `test_page_title_rule_never_merges_two_real_entries`,
  `test_page_title_rule_spares_a_reconstruction`, and an okm row from
  `test_registry_data.py::test_middle_korean_titles_drop_tone_marks`
- soft redirect alias, one row per guard: `test_merge.py::`
  `test_soft_redirect_folds_into_the_real_page_it_names`,
  `test_soft_redirect_never_folds_a_real_entry`,
  `test_soft_redirect_never_folds_into_a_redlink`
- Appendix B's first gloss, both its rows:
  `test_nodes.py::test_gloss_skips_a_rendered_reading_table`
- lone soft redirect (one target yielded, several dropped):
  `test_normalize.py::`
  `test_normalize_yields_a_lone_soft_redirect_to_one_target`,
  `test_normalize_drops_a_lone_soft_redirect_with_no_one_target`
- Hanja readings (syllable yields, noun yields none):
  `test_sections.py::`
  `test_korean_syllable_section_lists_its_hanja_readings`,
  `test_non_syllable_section_lists_no_readings`

MERGE, crosscheck and languages (12):

- edit check titles: `test_fetch.py::`
  `test_lookup_tries_the_term_with_and_without_marks`,
  `test_reconstruction_is_looked_up_under_its_namespace`
- edit vs dump date (rows: dump day, day before, missing page):
  `test_fetch.py::`
  `test_missing_page_is_not_edited`,
  `test_page_edited_on_the_dump_day_counts_as_edited`,
  `test_page_untouched_since_before_the_dump_is_not_edited`
- per-language sample: `test_report.py::`
  `test_sample_keeps_a_language_with_no_trees`,
  `test_sample_skips_unchosen_languages`,
  `test_sample_takes_up_to_the_limit_per_language`
- Appendix B's strip rule parsing: `test_snapshot_build.py::`
  `test_language_without_a_rule_uses_its_scripts_rule` (am),
  `test_only_the_main_script_falls_back_to_its_scripts_rule` (its aa
  row; the xga row goes to the `strip_modules` KEEP),
  `test_strip_rule_expands_lua_ranges` (syc), and the renamed
  `test_strip_rule_in_a_module_keeps_the_probed_marks`

Each of these values has only one check today, and coverage can't see
most of them ("blind"). Each must stay a row when its group folds:

| Group               | Row that must survive                        |
| ------------------- | -------------------------------------------- |
| ko-etym-native      | `rel_type` INHERITED and variety None        |
| Sino pieces         | `^` and `(Hanja)` stripped (blind)           |
| Sino pieces         | piece 5 read at arg 9 (blind)                |
| Sino pieces         | vi pieces with no reading mode               |
| root box            | `sense=` becomes the id (blind)              |
| root category       | the prefix must start the name (blind)       |
| root category       | one positive row per language prefix         |
| Hanja form-of       | `anchor_on_src` and `senses:N:form_of`       |
| Hanja form-of       | the full edge list, DERIVED included (blind) |
| Hanja form-of       | `/` splits readings (blind)                  |
| ltc-l fill          | `src_wiktionary_id` stays None               |
| ltc-l fill          | a named ltc term beats a following ltc-l     |
| ja-compound         | `linkto` drops its `#fragment` (blind)       |
| stub alias          | two real entries never merge                 |
| stub alias          | the title rule spares a reconstruction       |
| stub alias          | okm `일〯` folds into `일`                    |
| soft redirect alias | all three rows                               |
| Hanja dst section   | id beats reading (`COALESCE` order)          |
| Hanja readings      | the noun row                                 |
| lone soft redirect  | the drop row                                 |
| edit vs dump date   | dump day (`>=`) and missing page             |
| per-language sample | new row: a full language skips its next word |
| strip rule parsing  | the am, aa, and syc rows (syc is blind)      |

More that ride on other steps:

- The cut `test_src_cited_edge_keeps_its_flag` relies on
  `test_contains_edge_into_a_word_with_several_entries_loads` still
  asserting `anchor_on_src` True. Keep that if step 9 edits it.
- The two crosscheck MOVEs are the only coverage of `__main__` lines
  479 to 483, 507, 509, and 521. Their moved form keeps the focus skip
  and marker asserts, and at least two headwords so the sleep runs.
  Only `test_crosscheck_samples_each_chosen_language` asserts that a
  full language skips its next word, so the sample row above lands
  with that move.
- Only `test_filter_logs_the_codes_it_drops` asserts the dropped-codes
  log text. Step 8 folds its two asserts into
  `test_filter_writes_the_default_file_of_trimmed_entries`, which
  already drops `xx-nonexistent`. A second `xx` entry there keeps the
  per-code count.

Three tests first sorted as CUT or as a doubtful MOVE were looked at
again against the filtered 2026-10-01 dump:

- `test_middle_korean_titles_drop_tone_marks` becomes an okm row of
  the stub alias group. 1,423 okm citations write a tone-marked form
  (1,233 `{{ko-etym-native}}` and 190 other okm templates), while only
  2 of the 1,033 okm page titles carry marks. If a re-sync lost okm's
  `strip_marks`, those citations would become redlink stubs and `load`
  would still pass. The ru row of that test already reads the real
  registry, so the okm row fits beside it.
- `test_root_category_covers_maltese_and_syriac` and
  `test_navajo_root_category_strips_the_gloss` become rows of the root
  category group. `_ROOT_CATEGORY_PREFIXES` copies Wiktionary category
  names by hand, so a typo drops every ROOT edge for that language
  with no error. That is a mirror across artifacts, the exception rule
  3 names. The Navajo row also covers a root that starts with a dash.
  `test_sanskrit_prefixed_and_bare_roots_both_link` stays a CUT.
- `test_filter_logs_the_codes_it_drops` stays a MOVE. `filter` drops
  unknown-language entries before `load`'s unknown-language gate can
  see them, so this WARNING is the only sign they went. That makes it
  a contract under rule 6.

By rule 8, every `test_edges.py` group above except `{{root}}` ids
moves to `tests/normalize/scripts/` in step 9: the root groups to
`roots`, the rest to `cjk`, along with the Hanja readings group. The
`test_merge.py` groups move to the `load_edges` harness in step 10.
