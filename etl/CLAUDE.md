# etl/CLAUDE.md

Rules for writing code in `etl/`. They keep the layout that
`docs/etl-refactor-plan.md` set up. `tests/test_structure.py` checks
every rule marked (checked). A failing structure check is a failing
test: fix the code, never the check or its tables.

## Pick the module first

Decide where code goes before you write it. Find the row that matches
what you are adding.

| You are adding                                                     | It goes in                                                                           |
| ------------------------------------------------------------------ | ------------------------------------------------------------------------------------ |
| a CLI flag, subcommand, usage error, log setup, or printed summary | `__main__.py`                                                                        |
| logic a test could call without argv                               | a library module, never `__main__.py`                                                |
| a tuning value, URL, or the DSN                                    | `config.py`                                                                          |
| a data file path, freshness rule, or sidecar check                 | `datafiles.py`                                                                       |
| downloading, reading, or filtering the raw dump                    | `dump.py`                                                                            |
| a change to the edge file format                                   | `edgefile.py`, reader and writer in one commit                                       |
| a graph type, relation, or field                                   | `model.py`, then the mirrors listed in the root CLAUDE.md                            |
| a language fact: code, name, family, strip rule                    | `languages/registry.json` via `sync-languages`; drift goes in `languages/aliases.py` |
| a dump field the normalizer reads                                  | `normalize/wiktextract.py`                                                           |
| a template name and its relation                                   | one row in `normalize/templates.py`                                                  |
| a new template shape                                               | a builder in `normalize/edges.py`, listed in its dispatch                            |
| an edge from a sense (form_of, alt_of)                             | `normalize/forms.py`                                                                 |
| an affix, `{{surf}}`, or confix dash rule                          | `normalize/affix.py`                                                                 |
| a relation written inline in etymology text                        | `normalize/inline.py`                                                                |
| a section a term's page states                                     | `normalize/sections.py`                                                              |
| cleanup of a term string                                           | `normalize/terms.py`                                                                 |
| a rule for one language or script                                  | `normalize/scripts/`                                                                 |
| a filter that needs the whole stream                               | a pure helper next to its rule, called from `normalize/pipeline.py`                  |
| a load step                                                        | the `load/` file for that step; `load/pipeline.py` only runs the steps in order      |
| a check against rendered Wiktionary                                | `crosscheck/`                                                                        |

If no row fits, stop and ask the owner before you add a module. Never
add `utils.py`, `helpers.py`, `common.py`, or a module named for a
pattern instead of its job.

## Package boundaries (checked)

Imports point one way. A package may import only what its row lists.

| Package or module | May import                                      |
| ----------------- | ----------------------------------------------- |
| `datafiles`       | nothing from etymyriad                          |
| `model`           | nothing from etymyriad                          |
| `config`          | nothing from etymyriad                          |
| `edgefile`        | `config`, `datafiles`, `model`                  |
| `languages/`      | `config`, `model`                               |
| `normalize/`      | `config`, `model`, `languages`                  |
| `dump`            | `config`, `datafiles`, `languages`, `normalize` |
| `load/`           | `config`, `model`, `languages`                  |
| `crosscheck/`     | `config`, `model`, `languages`, `normalize`     |
| `__main__`        | any of the above                                |

- `load/` never imports `normalize/`. The edge file is the only bridge
  between them, so the two stages can run on different days.
- Outside a package, import only from its `__init__`, never from a
  module inside it.
- A package's `__init__` re-exports the names other packages use, and
  nothing else. Add an export only when a caller outside the package
  needs it.
- A new import that this table does not allow needs the owner's
  approval and a new row here and in the check, never a quiet edit to
  the check alone.

## Names say who may use them

- No module file name starts with `_`. (checked)
- `_name` means "this file only". No module imports a `_name` from
  another file, tests included. (checked)
- When another file needs a `_name`, drop the underscore and give it a
  name that says what it is. Never add an alias to dodge the check.
- A name is public inside its package once a sibling uses it. The
  package `__init__` decides whether other packages may use it.
- Prefer a long, exact name to a short one: `referenced_term_key`, not
  `ref_key`.

## Language rules stay in one place (checked)

- Generic modules never name a language. Comparing a language to a
  code literal, or a table keyed by language codes, belongs in
  `normalize/scripts/` or the registry. The check has no allowlist. If
  a generic module needs a language literal, ask the owner first.
- A template whose name holds a language code but whose shape is
  generic still lives in `normalize/templates.py`: `sa-com` in the
  catalog, `zh-l` in the ignored set. A template that implies its
  source language goes in the implied-language table there.
- `normalize/scripts/` holds one module per script family: `cjk.py`
  (ja, ko, vi, zh, ltc, och) and `roots.py` (root boxes and root
  categories). Put a new rule in the module whose script it shares. Add
  a module only for a script neither covers, and ask first.
- `normalize/edges.py` lists every script builder by name in its
  dispatch table. Do not add self-registering handlers, decorators, or
  a plugin registry.
- A data table for one language, such as `korean_works.py`, is its own
  module inside `scripts/`, with no logic in it.
- A stream-wide rule for one language, such as the zh Compounds
  redirect filter, keeps its logic in its script module. The pipeline
  only collects what the rule needs while it streams, then calls it.
- The Hanja rule has copies that cannot share a module: the builder
  and `hanja_readings` in `scripts/cjk.py`, the dst joins in
  `load/merge.py`, and the `anchor_on_src` column in `db/schema.sql`
  and `model.py`. Each carries a comment that points to the others.
  Change them all in one commit, and keep
  `test_a_hanja_link_loads_onto_the_syllable_section_reading_it`
  passing, since it follows a Hanja through every copy.

## One template catalog

- `normalize/templates.py` holds the one catalog from template name to
  shape and relation. The etymon codes, the name aliases, the
  implied-language table, the ignored set, and `TemplateContext` live
  there too.
- Adding a template is one catalog row. A new shape also gets one
  builder in `normalize/edges.py`. Never add a second set of template
  names anywhere.
- A template that is known but states no ancestry goes in the ignored
  set, so the unmapped template log lists only what is unhandled.
- Every builder takes a `TemplateContext`.

## `__main__.py` stays thin

- It holds only argparse, usage errors (exit 2), log setup, dispatch,
  and printing.
- A command's function reads its arguments, calls the library, and
  prints the result. If it branches on files, dates, or data, that
  branch belongs in a library module with its own test.
- Never write into `args` while validating it. Return the resolved
  values instead.
- The file is about 400 lines, and argparse alone takes over 100 of
  them. If a change pushes it well past that, logic is leaking in.

## Order inside a file (checked)

1. Constants, types, helpers, then public functions. The entry point
   comes last.
2. A helper sits directly above its first caller. A helper several
   callers share sits above the first of them.
3. Group by topic, not by when the code was added.
4. A constant sits directly above its first user. Tables that are the
   module's data go at the top, or in their own module.

Tests are exempt from this rule and the language rule.

## When a module grows

- Past about 600 lines, or once a module does the work of two rows in
  "Pick the module first", propose a split to the owner before adding
  more. Do not split on your own initiative mid-feature.
- When you move code, delete the old copy in the same commit. Leave no
  re-export shim behind.
- When you add, move, or rename a module, update "Pick the module
  first", the boundary table and its copy in the check if imports
  change, and `docs/ARCHITECTURE.md`, all in the same commit.

## Tests

`src/etymyriad/<package>/<module>.py` is tested in
`tests/<package>/test_<module>.py`, and a top-level module in
`tests/test_<module>.py`. Script rules are tested in
`tests/normalize/scripts/test_<module>.py`. `__main__.py` is tested in
`tests/test_cli.py`, and each `pipeline.py` in its package's
`test_load.py` or `test_normalize.py`.

The suite grew one test per bug. These rules keep new tests from adding
to the pile:

1. A bug fix adds a row to an existing table test. Add a new test
   function only when the fix adds a new branch. Name the row after the
   real record (`id="hrx-China"`) instead of retelling it in a
   docstring.
2. Test at the entry point, except for dense string parsing. Edge
   behavior goes through `edges_from_entry` or `normalize()`. Load
   behavior goes through `load_edges` and the final `public` tables.
   String helpers with many input shapes (`lang_and_term`,
   `section_of`) get their own table test.
3. Don't restate a constant. The exceptions are mirrors across
   artifacts, such as the SQL enum and `RelType`, the template catalog
   and the ignore list, or the boundary table and its check.
4. Don't test a library: argparse, httpx `raise_for_status`,
   `json.loads`, or Postgres enforcing declared DDL.
5. Upstream data gets invariants only, such as "every dump code
   resolves", and never facts like "English has this 6-level
   hierarchy".
6. Test a log only when it is a contract: the unmapped template log,
   DSN redaction, and the dump download progress. A module's progress
   logs get one table at most, and number formatting helpers get none.
7. Keep test docstrings to one line. History belongs in git.
8. Keep language-specific tests out of generic test files. Give each
   script or language its own file.

## Before you call ETL work done

- [ ] `make etl-lint etl-ty etl-cov` passes, `tests/test_structure.py`
      included.
- [ ] Every new function sits in the module its row names.
- [ ] No new `_name` crosses a file, and no new import breaks the
      boundary table.
- [ ] No generic module names a language.
- [ ] The tables in this file still match the code.
