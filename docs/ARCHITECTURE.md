# Architecture

_Last updated: 2026-11-22_

How etymyriad is built, and why. This document records the foundational,
hard-to-reverse decisions and the mechanics behind them. The backlog on the
GitHub Project tracks features and plans. The look and feel of the UI lives in
[`DESIGN.md`](DESIGN.md).

## 1. Purpose

Show where words come from: a bounded family tree of a word's ancestors and
descendants, backed by a sourced, citable dataset. The audience is a mix of a
portfolio/learning showcase and a public tool for language enthusiasts, with
research-grade accuracy as a guiding constraint.

## 2. Guiding principle

The one irreversible asset is the data model and the ingestion pipeline.
Everything downstream (database host, API, frontend, AI) plugs into a stable
data layer and can be swapped. So the schema is provenance-first and protected
accordingly.

## 3. Scope

Every language Wiktionary describes. `filter` keeps an entry when the language
registry resolves its code, whatever the family, and Neon holds the same full
load as a local database. Indo-European words have the deepest chains, so they
make the best examples, but no part of the pipeline treats them specially.

## 4. System overview

```mermaid
flowchart TD
    dump["Wiktextract dump"] -->|offline, periodic| etl["Python ETL<br/>(etl/)"]
    etl -->|writes rows| db[("Postgres<br/>(Neon)")]
    db -->|recursive-CTE queries| web["SvelteKit<br/>(web/, CF Workers)"]
    web -->|bounded BFS slice| tree["/tree genealogy chart<br/>(browser)"]
```

Two languages, each where it is strongest, with Postgres as the boundary:

- ETL in Python. Wiktextract is a Python project, and the data-wrangling and NLP
  ecosystem is Python-first. The ETL runs offline and only writes rows, so it
  shares no code with the app.
- API and frontend in TypeScript with SvelteKit. One codebase for the product,
  with types shared between server routes and UI. SvelteKit's `+server.ts`
  routes are the API, and they query Postgres directly. There is no separate
  service.

| Path                 | Contents                                       |
| -------------------- | ---------------------------------------------- |
| `etl/`               | Python ETL (uv, src layout), CLI `etymyriad`   |
| `db/schema.sql`      | Canonical DDL                                  |
| `db/web_role.sql`    | Read-only grants for the Worker's role         |
| `web/`               | SvelteKit app: pages, API routes, tree layout  |
| `web/e2e/`           | Playwright specs                               |
| `.github/workflows/` | CI, CD, and the manual ETL workflow            |

A schema change has to reach `etl/src/etymyriad/model.py`, the loader in
`etl/src/etymyriad/load/`, and `web/src/lib/shared/types.ts`. Every reload
builds a fresh schema and swaps it in, so there are no migrations. The ETL and
web deploys are separate: when a change alters a column the web reads, ship web
code that tolerates both shapes first, then reload.

## 5. Data source

- Wiktextract / kaikki.org (Tatu Ylönen) is the only source. It is a
  machine-readable JSON extraction of Wiktionary. The ETL reads each entry's
  `etymology_templates` and its senses' `form_of` links.
- The project builds its own normalized database. It never queries Wiktionary
  live.
- The derived dataset inherits Wiktionary's CC BY-SA 4.0 license. The README's
  Licensing section covers attribution and share-alike duties.

## 6. Data model

`db/schema.sql` is the authoritative DDL. The model is a directed,
provenance-carrying graph: a `term` is a node, and an `edge` runs `src -> dst`,
meaning ancestor -> descendant.

```mermaid
erDiagram
    language ||--o{ variety : "has"
    language ||--o{ term : "contains"
    language ||--o{ pickable_term : "scopes"
    term ||--o{ edge : "src (ancestor)"
    term ||--o{ edge : "dst (descendant)"
    term ||--o{ sense : "has"
    term ||--o| pickable_term : "may be"
    variety |o--o{ edge : "labels src"

    dataset {
        boolean singleton PK "always true"
        date dump_date
    }
    language {
        smallint id PK
        text code UK "Wiktionary code"
        text name
        language_kind kind
    }
    variety {
        smallint id PK
        smallint language_id FK
        text code UK
        text name
    }
    term {
        integer id PK
        smallint language_id FK
        text headword "UK with language_id"
        boolean is_reconstructed
    }
    edge {
        integer src_term_id PK, FK
        smallint src_section PK
        integer dst_term_id PK, FK
        smallint dst_section PK
        edge_type rel_type PK
        smallint src_variety_id FK
        text anchor
        smallint piece_order
    }
    relation {
        integer src_term_id PK, FK
        smallint src_section PK
        integer dst_term_id PK, FK
        relation_kind kind PK
        text anchor
    }
    sense {
        integer term_id FK
        smallint section
        text part_of_speech
        text gloss
    }
    pickable_term {
        integer term_id PK, FK
        smallint language_id FK
    }
```

`dataset` holds one row and has no foreign keys. `source_ref()` reads it to
build every citation.

### Tables

- `language` and `variety`: one row per Wiktionary language code, with its name
  and kind (regular, reconstructed, appendix-constructed, or collective). A
  variety is an etymology-only lect such as `la-lat`. Wiktionary files its terms
  under the full language, so a variety only labels an edge's `src`.
- `dataset`: the dump date of the loaded generation.
- `term`: a headword in one language. Its identity is the pair (language,
  headword); sections and varieties belong to the edge or sense that mentions
  it. `is_reconstructed` marks proto-forms. A term with no `sense` rows is a
  redlink, known only from another page's templates.
- `sense`: a term's section, part of speech, and gloss. The ETL keeps one sense
  per Wiktextract entry: the first gloss and the entry's part of speech.
- `edge`: a directed, typed relation. Each end carries a section, and each edge
  carries an `anchor` into the page that states it: the dst page, or the src
  page when `anchor_on_src` is set, as a Hanja page names its Hangul word or a
  zh character lists its compounds. A
  section is Wiktionary's "Etymology N" number, stored only where the source
  states it; 0 means unspecified. The dst section is the entry's own number. A
  Hanja page doesn't number its Hangul word, so a Hanja link takes the Hangul
  etymology that declares the Hanja as its id (`{{etymid|ko|一}}`), or else the
  syllable etymology whose glosses list the Hanja as one of its readings
  (`麻: hemp`). The src section comes from the template's id (`id=`,
  `<id:...>`) where one of the ancestor's etymologies declares it, or else from
  the ancestor etymology whose Descendants or Derived terms list names the
  descendant. A list counts only when the descendant has a single etymology,
  and a claim two etymologies share counts for neither. `piece_order` is the
  1-based position of a morpheme in a multi-piece template. A check constraint
  forbids self-loops, since a tree node cannot be its own parent.
- `relation`: a synonym, antonym, hypernym, hyponym, meronym, holonym, related
  term, or coordinate term that a page lists, from
  the entry's own lists or a sense's. It is its own table, so tree
  walks and the random-word picker never see it. The src carries the entry's
  etymology section where the source states one, and the dst is a word of the
  same language, which becomes a redlink term when it has no page. The `anchor`
  names the list and slot (`synonyms:0`, `senses:2:antonyms:1`), so
  `source_ref()` cites it like an edge. Two lists naming one pair keep the
  earliest slot.
- `pickable_term`: real entries (at least one sense) with at least one
  non-mention edge. The random-word button draws from it. The loader builds it
  once per load.

### Edge types

`edge_type` mirrors the relations Wiktionary encodes in its etymology templates.
The ETL maps template names as follows.

| `edge_type`              | Templates                                                                                                                                                                                                |
| ------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `inherited`              | `inh`, `inherited`, `inh+`, `inh-lite`                                                                                                                                                                   |
| `borrowed`               | `bor`, `borrowed`, `bor+`, `ubor`, `obor`, `abor`, `unadapted borrowing`, `psm`                                                                                                                          |
| `learned_borrowing`      | `lbor`, `learned borrowing`                                                                                                                                                                              |
| `semi_learned_borrowing` | `slbor`                                                                                                                                                                                                  |
| `derived`                | `der`, `derived`, `der+`, `der-lite`, `uder`, `deverbal`, `nominalization`, `nom`, `denominal verb`, `vrd`, `pseudo-loan`, `it-deverbal`, `hi-derform`                                                   |
| `shortening`             | `clipping`, `clip`, `back-formation`, `back-form`, `backform`, `backformation`, `bf`, `ellipsis`, `abbrev`, `initialism`, `acronym`, `short for`, `apheretic form`, `sylabbr`, `clipcomp`, `contraction` |
| `reduplication`          | `reduplication`                                                                                                                                                                                          |
| `root`                   | `root`, `sa-root`                                                                                                                                                                                        |
| `affix`                  | `af`, `affix`, `prefix`, `pre`, `suffix`, `suf`, `infix`, `confix`, `con`, `sa-af`                                                                                                                       |
| `compound`               | `com`, `compound`, `com+`, `compound+`, `sa-com`                                                                                                                                                         |
| `blend`                  | `blend`                                                                                                                                                                                                  |
| `univerbation`           | `univerbation`, `univ`                                                                                                                                                                                   |
| `calque`                 | `cal`, `calque`, `clq`, `pcal`, `partial calque`, `pclq`                                                                                                                                                 |
| `semantic_loan`          | `sl`, `semantic loan`                                                                                                                                                                                    |
| `transliteration`        | `translit`, `transliteration`                                                                                                                                                                            |
| `mention`                | `m`, `mention`, `m+`, `m-lite`                                                                                                                                                                           |
| `surface_analysis`       | `surf`, `surface analysis`                                                                                                                                                                               |
| `inflection`             | a sense's `form_of` link (lemma -> form)                                                                                                                                                                 |
| `alt_form`               | a sense's `alt_of` link (main spelling -> variant), skipping abbreviation, symbol, and romanization senses                                                                                               |
| `contains`               | a zh character's Compounds list (character -> each listed word)                                                                                                                                          |

`{{etymon}}` and its older alias `{{ety}}` carry their relations as `:code`
arguments. A code applies to every term after it until the next code, and terms
before any code map to `derived`. Several terms under `affix`, `blend`,
`univerbation`, or `surface_analysis` are ordered pieces and carry a
`piece_order`. A term's inline `<ety:...>` chain uses the same codes.

| `edge_type`              | `{{etymon}}` codes                                                                                                                        |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `inherited`              | `inh`                                                                                                                                     |
| `borrowed`               | `bor`, `ubor`, `obor`, `psm`                                                                                                              |
| `learned_borrowing`      | `lbor`                                                                                                                                    |
| `semi_learned_borrowing` | `slbor`                                                                                                                                   |
| `derived`                | `der`, `derived`, `from`, `vrd`, `uder`, `deverbal`, `denominal`, `denom`, `nom`, `nominalization`                                        |
| `root`                   | `root`                                                                                                                                    |
| `affix`                  | `af`, `affix`, `sa-af`, `vrd-af`                                                                                                          |
| `surface_analysis`       | `afeq`                                                                                                                                    |
| `calque`                 | `calque`, `cal`, `clq`, `pcal`, `partial calque`                                                                                          |
| `blend`                  | `blend`                                                                                                                                   |
| `univerbation`           | `univ`, `univerbation`                                                                                                                    |
| `shortening`             | `clip`, `clipping`, `bf`, `back-formation`, `ellipsis`, `ellip`, `abbr`, `abbrev`, `abbreviation`, `acro`, `init`, `sylabbr`, `apheretic` |
| `reduplication`          | `redup`, `reduplication`                                                                                                                  |
| `metathesis`             | `metathesis`                                                                                                                              |
| `transliteration`        | `translit`, `transliteration`                                                                                                             |
| `semantic_loan`          | `sl`, `semantic loan`                                                                                                                     |
| `influence`              | `influence`                                                                                                                               |

Templates that state no ancestry, such as `cog`, `doublet`, or `unk`, sit in an
explicit ignore list (`IGNORED_TEMPLATES` in `normalize/templates.py`).
`normalize` counts every other template name and `{{etymon}}` code it cannot map
and logs the most used ones when the run ends, so a new relation shows up as a
gap, never a silent drop.

Tree walks skip `mention` edges. They show a `calque`, `semantic_loan`, or
`influence` source but never walk past it, as Wiktionary's own trees do: the
source shaped the word without being its ancestor.

### Citations

`source_ref()` turns a language code, a headword, an anchor, and a section into
a full citation:

```text
wiktionary:2026-09-02:en:word#etymology_templates:0:af
wiktionary:2026-09-02:en:bank:2#etymology_templates:0:inh
```

An anchor is `etymology_templates:<index>:<template>` for a template or
`senses:<index>:form_of` for an inflection (`senses:<index>:alt_of` for an
alternative form, `derived:<index>` for a Compounds list item). Its index counts
within one section, so a nonzero section goes after the headword. The function
reads the dump date from `dataset`, so the citation format lives in one place.
It uses `to_char` so the session's `DateStyle` cannot change the output.

### Sizes

Neon holds the 2026-10-01 dump in full. These sizes are a reference point, not
live counts.

| Table or measure                  | Value     |
| --------------------------------- | --------- |
| terms                             | 8,341,044 |
| edges                             | 8,481,324 |
| senses                            | 8,439,424 |
| pickable terms                    | 6,997,189 |
| redlink terms                     | 365,331   |
| edges with a numbered dst section | 287,294   |
| edges with a src section          | 179,148   |
| edges via a variety               | 76,976    |
| languages                         | 1,497     |
| varieties                         | 206       |

On disk, `sense` takes 856 MB, `term` 852 MB, `edge` 1,083 MB, and
`pickable_term` 542 MB. The whole database is 3.3 GB.

## 7. ETL pipeline

```mermaid
flowchart LR
    raw["kaikki.org dump<br/>(all languages)"]
    filtered["etymyriad-data.jsonl.zst"]
    reg["Wiktionary + Wikidata"]
    registry["registry.json"]
    raw -->|filter| filtered
    reg -->|sync-languages| registry
    filtered -->|normalize| edges["etymyriad-edges.jsonl.zst"]
    registry -.-> normalize
    edges -->|load| pg[("Postgres")]
```

### Commands

| Command          | Reads                   | Writes                        |
| ---------------- | ----------------------- | ----------------------------- |
| `fetch-dump`     | kaikki.org              | the raw dump in `data/`       |
| `filter`         | full dump (`.gz` ok)    | trimmed JSONL                 |
| `sync-languages` | Wiktionary and Wikidata | `languages/registry.json`     |
| `parse`          | the dump                | nothing; prints a count       |
| `normalize`      | the dump                | `etymyriad-edges.jsonl.zst`   |
| `load`           | the edge file           | Postgres                      |
| `crosscheck`     | edge file, Wiktionary   | stdout: edges the graph lacks |
| `all`            | the dump                | normalize if stale, then load |

`crosscheck` diffs the edge file against Wiktionary's rendered etymology
trees, fetching `--limit` trees at one request per second.

`all` re-normalizes only when the edge file is missing or older than the dump,
or with `--force-normalize`. A new filtered dump makes the edge file stale, but
a parser change needs the flag. `load` and `crosscheck` refuse an edge file
older than the dump.

| Variable       | Default          | Used by       |
| -------------- | ---------------- | ------------- |
| `DATABASE_URL` | the local dev DB | `load`, `all` |

`load`, `all`, and `crosscheck` take the dump date from the newest raw dump's
file name in `data/`, and exit if there is none. `fetch-dump` and `all` read
the date off kaikki.org's download page and exit if the page names none. A dump
kaikki.org publishes after you download changes nothing until you fetch it.
`load` logs the date it cites.

Every reader takes `data/etymyriad-data.jsonl.zst`, the one file `filter`
writes, so none can skip the language scope that only `filter` applies. Paths
resolve
against the repo's `data/` directory, never the working directory. With no dump
at all, `load` reads the edge file as it is.

### Language registry

`sync-languages` builds `etl/src/etymyriad/languages/registry.json` from two
sources:

- Wiktionary's `Module:JSON data` exports for languages, families, and
  etymology-only varieties, fetched through the MediaWiki API.
- Wikidata's ISO 639 codes, fetched with SPARQL and joined by code.

It validates the result and writes it atomically, so a failed sync leaves the
committed file intact. Run it once per dump refresh and commit the diff. The
reload workflow does not refresh it, so Neon and local reloads share one
registry.

Code resolution tries a table of drift aliases (renamed codes such as `sa-cls`
-> `cls`), then Wiktionary's shorthand codes (`LL.` -> `la-lat` and similar),
then the raw code. A case-insensitive match counts only when the base subtag
matches exactly. Every family code also registers as a `collective` language.

`filter` keeps an entry when the registry resolves its language code
(`languages/membership.py`). A code the registry does not know falls back to
the part before its first `-`. Entries that still do not resolve are dropped,
and `filter` logs how many it dropped for each code.
Only each language's code, name, and kind reach the database. The registry's
ISO codes, scripts, and Wikidata IDs are unused for now.

### Filter

`filter` streams the combined dump once. It keeps an entry when its language
is known to the registry (see Language registry), then trims it to the fields of
normalize's `WiktextractEntry` Struct, at every depth: it decodes each line
into the Struct and encodes it back out. That drops most of each entry,
including Wiktextract's `expansion` text, so research on an unread field
reads the raw `.gz`. Each run replaces
`data/etymyriad-data.jsonl.zst`, staged under `.tmp` and renamed into place when
done.

Beside each output, `filter` writes `<name>.fields.json`, the field paths it
kept. `normalize`, `all`, and `crosscheck` refuse a trimmed dump that lacks a
path the current Struct declares, or that has no sidecar, and say to re-run
`filter`. Without the guard, a parser change that reads a new field would run
against an older trimmed file and silently produce fewer edges. `filter` itself
applies the same check to its input, so re-trimming an old filtered file can't
write a sidecar for fields it no longer holds.

### Normalize

Normalize streams the dump once and replaces `data/etymyriad-edges.jsonl.zst`,
staged the same way. `all` reuses the file until the dump is newer.
Both JSONL files are zstd-compressed at level 1.

- Each line is decoded once, straight into a msgspec Struct that skips the
  fields normalize does not read. An entry with no `word` or `lang_code`, or a
  malformed JSON line, is skipped with a warning.
- The entry itself is the edge's `dst`. Its section is the entry's
  `etymology_number`.
- Each mapped template yields one edge per ancestor. A comma-joined language
  list gives one edge per language. Affix-family templates give one edge per
  morpheme with its `piece_order`, and add the implied dash to prefixes,
  suffixes, and infixes.
- A term is reconstructed when its headword starts with `*`, when its language
  code is a reconstructed one, or when the entry sits on a `Reconstruction:`
  page.
- A sense's `form_of` link yields an `inflection` edge from the lemma to the
  form. It is kept only when the lemma has a page of its own, compared without
  macrons and breves as the loader's stub alias does, so a `form_of` target with
  no entry never becomes an empty node. These edges are spooled to a temp file
  and written last. A page made only of form-of senses skips its own
  templates, since Wiktionary copies them from the lemma.
- A sense's `alt_of` link yields an `alt_form` edge from the main spelling to
  the variant. A sense tagged as an abbreviation, initialism, acronym,
  romanization, symbol, clipping, ellipsis, or contraction names a different
  word and yields nothing. Unlike an inflection, the edge is kept even when the
  main spelling has no page.
- A single zh character's `derived` list is its Compounds list. Each listed
  word yields a `contains` edge from the character, cited on the character
  page. The list names no other piece and no position, so the edge has no
  `piece_order`. Like an inflection, it is spooled and kept only when the word
  has an entry. A simplified word's soft redirects move the edge onto the
  traditional page they end on, so a Hant/Hans pair yields one edge. A word
  another edge already links to the character gets none.
- An entry that yields no structural edge is written as a lone term, so its
  senses still load.
- Self-loops are dropped. Duplicates are left for the load to remove.

Each line of the edge file is one JSON object. An edge has a `rel_type` key; a
lone term does not.

### Load

A load builds a whole new generation in a `loading` schema while the site keeps
reading `public`, then swaps the two.

1. Lock. A Postgres advisory lock stops a second load from running at the same
   time.
2. Schema. Recreate `loading`, run `db/schema.sql` in it, add unlogged staging
   tables, and drop the indexes and constraints that would slow the bulk insert.
3. Stage. Stream the edge file once, with two parallel `COPY` streams for terms
   and edges.
4. Merge. Insert languages, varieties, and the `dataset` row, then terms,
   senses, and edges. Edges are deduplicated on the primary key, keeping the one
   from the earliest template on the page. A senseless stub that differs from a
   real entry only by a macron or breve folds into that entry. So does a zh or
   ja soft-redirect page, which has no sense of its own, when it points at one
   real page.
5. Unknown-language gate. Fail if more than 0.1% of staged edges name a code
   missing from the registry. A handful (one today) is a Wiktionary typo, so the
   load drops those edges with a warning. The fix for a real failure is
   `sync-languages` and a reload. There is no bypass.
6. Indexes. Rebuild the deferred indexes and constraints.
7. Build `pickable_term`, then `VACUUM (ANALYZE)` the big tables.
8. Swap. In one transaction with a 5 s lock timeout, drop `public` and rename
   `loading` to `public`. A lock timeout retries after 5 s and then 15 s.

Any failure before the swap drops `loading` and leaves `public` alone. The swap
drops the old generation, so rolling back means Neon's 6 h instant restore or
reloading the previous dump. Locally, `make db-snapshot` and `make db-restore`
give the same rewind.

### Reloads

Production reloads run as the manual "ETL" GitHub Actions workflow. It
runs these steps:

1. Restore the newest raw dump from the Actions cache by key prefix, then
   run `fetch-dump`. It reads the dump date from kaikki.org's download page and
   downloads only if the served dump is newer than the cached one. kaikki.org
   serves only its latest dump at an undated URL, so `fetch-dump` reads the date
   again after downloading and fails if it changed. A new dump is cached under
   its date.
2. Filter to registry languages and parser fields. The output depends on the
   filter code and the registry as well as the dump, so every run filters
   again.
3. Normalize.
4. Load into Neon, citing the date in the raw dump's file name.

The reload stays one job. The filtered dump (5.5 GB) and the edge file (about
5 GB) are too large to hand between jobs, and with the raw dump (2.9 GB) they
come to about 13.4 GB, well inside the 145 GB a hosted runner has. The workflow
no longer logs free disk, since a run leaves over 70 GB free.

The run has no crosscheck. It samples live Wiktionary pages, so a page edited
after the dump gives false misses, and it would run after the load, too late to
protect Neon. Run `crosscheck` by hand.

On the Actions run of 2026-11-18, filter took 2.6 minutes, normalize 6.4, and
the load into Neon 14.4. A load into local Postgres takes about 10. If the Neon
load becomes a problem, run the whole load against local Postgres and ship only
the finished schema:

```sh
pg_dump -Fc -n loading "$LOCAL_DATABASE_URL" -f loading.dump
pg_restore -j 4 --no-owner -d "$NEON_DATABASE_URL" loading.dump
```

Then run the same swap on Neon. Neon only copies rows and rebuilds indexes, so
the load gets shorter, and so does the window where both generations take up
storage. This path isn't built yet.

## 8. Web app

### Pages

| Route                     | Behavior                                     |
| ------------------------- | -------------------------------------------- |
| `/`                       | Landing card over a static preview tree      |
| `/tree/[lang]/[headword]` | The tree for one word, or a homograph picker |

The landing page's preview is a checked-in snapshot of English "etymology"
(`web/src/lib/tree/defaultTree.ts`), so it makes no database call.

The tree page's load runs on the server and in the browser. It calls
`/api/terms` for the word. No match shows a not-found message. Several matches
(one per etymology section) show a homograph picker. One match fetches the tree
slice and the term's details in parallel. `?etym=N` selects a section; an
invalid value is ignored, and a section with no match falls back to the plain
word. URLs never end in a slash.

### API

All routes are `GET` and live under `web/src/routes/api/`.

| Route (`/api/`)    | Parameters                            | Returns         |
| ------------------ | ------------------------------------- | --------------- |
| `languages`        | none                                  | pickable langs  |
| `terms`            | `lang`, `headword`, `section?`        | one per section |
| `terms/:id`        | none                                  | term and senses |
| `terms/random`     | `lang?`                               | a random word   |
| `trees/:id`        | `section?`                            | a tree slice    |
| `trees/:id/expand` | `dir`, `depth`, `exclude`, `section?` | more children   |

`languages` lists only languages with a pickable term. `terms/:id` includes the
term's citation.

Errors are JSON `{message}`: 400 for a bad parameter, 404 for a bad or missing
id, 405 for a wrong method, and 429 when rate limited. `/api/terms` returns `[]`
for no match. `/api/languages` tells browsers to cache it for a day. No other
route is cached, since a reload renumbers every term and a cached id could
name the wrong word.

### Traversal

Never render the whole graph. `/api/trees/:id` walks ancestors and descendants
outward from the focus word with two Postgres recursive CTEs: ancestors follow
`dst -> src`, and descendants follow `src -> dst`. Depth is signed: negative for
ancestors, 0 for the focus, positive for descendants.

- Fan-out is capped per parent at each hop (10, `MAX_SIBLINGS_PER_PARENT` in
  `web/src/lib/tree/layout/coreSelection.ts`). A fixed total node count would
  let a hub crowd out the focus word's own neighborhood. With a per-parent cap,
  a node with a huge fan-out (English "-ly", 15k+ direct descendants) never
  inflates the query.
- Children are ranked by relation priority, then by id. The priority runs
  inherited, borrowed, learned borrowing, semi-learned borrowing,
  transliteration, derived, shortening, metathesis, calque, semantic loan,
  compound, blend, univerbation, affix, reduplication, surface analysis, root,
  influence, alternative form, inflection, contains. These three come last so a
  word's many spellings, forms, and listed compounds fill only the slots its
  other descendants leave. `mention`
  has no priority, so the walk never follows it. The
  same order lives in `queries.ts` and in the client's `parentEdges.ts`, and the
  two must match.
- A section of 0 on either side of a hop matches any section.
- The walk has no depth limit for callers. A 100-hop ceiling breaks the one
  known cycle in the data (Sanskrit "कागद" and its namesakes in Hindi and three
  other languages cite each other). A survey of 2,000 terms found no real chain
  longer than 11 hops.
- A node reached by several paths keeps its shortest depth.
- Each returned edge gets its citation from `source_ref()` on the dst term,
  computed over the bounded result only.
- A parent with more than 10 children reports an overflow count. The UI shows it
  as "+N more", and clicking it calls `/api/trees/:id/expand` with the parent's
  depth and the ids it already has.

Filtering by `rel_type` or language is future work. The full graph stays in
Postgres, and the browser only ever sees a focused slice.

### Tree layout

The browser lays out the slice deterministically, with no physics and no
server-computed coordinates (`web/src/lib/tree/layout/`).

1. Merge parallel edges between the same two terms.
2. Split the slice into an ancestor half and a descendant half. The focus
   belongs to both.
3. Give each node one placing edge toward the focus, by relation priority. A
   node linked by a lineage edge to a same-depth neighbor hangs off that
   neighbor instead.
4. Keep at most 10 children per parent, ranked the same way, unless the user
   expanded that parent.
5. Lay out each half with d3-hierarchy's `tree()`, at 80 px per generation, with
   siblings in a fixed order: morphemes in word order, then alphabetical, then
   the "+N more" marker. Flip the ancestor half above the focus.
6. Draw each edge as a cubic curve from a port on the parent's bottom border to
   the top of the child, with the relation's abbreviation at its midpoint.

d3-zoom handles pan and zoom. The initial fit keeps the scale between 0.5 (the
legibility floor) and 2.

### Server internals

- Database client (`web/src/lib/server/db.ts`). It is created lazily, so the
  build needs no `DATABASE_URL`. In dev it imports the `postgres` package for a
  TCP connection to local Postgres, with prepared statements off, since a
  generic plan turns the random-word probe into a sequential scan. In production
  it uses Neon's HTTP driver, because Workers cannot open raw TCP sockets.
- Rate limiting (`web/src/hooks.server.ts`). In production, every `/api/*`
  request passes two Cloudflare rate-limit bindings: 60 per minute per client
  (`RL_API`) and 1,200 per minute for all clients together (`RL_GLOBAL`). A
  client is an IPv4 address or an IPv6 /64, so rotating addresses inside one
  /64 doesn't buy a fresh bucket. Cloudflare counts both per location, so
  `RL_GLOBAL` bounds each location's load, not the whole site's. A denied
  request gets 429 with `Retry-After: 60`.
- Security headers. Every response sets
  `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`
  and `X-Content-Type-Options: nosniff`. `sveltekit.config.js` sets a CSP that
  allows only the site itself and Google Fonts, with a nonce for the inline
  theme script, and restricts `base-uri` and `form-action` to the site.
  Cloudflare sets HSTS at the edge (Edge Certificates in the dashboard), so
  the code does not.
- Random word. `/api/terms/random` picks a random id within `pickable_term`'s
  range and takes the next row, which avoids `ORDER BY random()` at the cost of
  a skew from id gaps.
- Shared types. `web/src/lib/shared/types.ts` mirrors the schema and holds
  the only copy of the relation labels.

## 9. Hosting and deployment

| Concern              | Choice                                             |
| -------------------- | -------------------------------------------------- |
| Database             | Neon (serverless Postgres, pay-as-you-go)          |
| App (frontend + API) | Cloudflare Workers (`adapter-cloudflare`)          |
| Domain               | etymyriad.com, registered at Cloudflare or Porkbun |
| Local dev DB         | Native Postgres via `systemctl` (no container)     |

Roughly $0/month until real traffic, then a few dollars. The domain fronts
everything and is portable, so none of this is locked in.

Pushing a `v*` tag deploys the site (`.github/workflows/cd.yml`). The job
refuses a tag that is not on `main`, builds the app, and runs `wrangler deploy`.
The Worker's `DATABASE_URL` is a Cloudflare secret. It connects as
`web_readonly`, which can only read, so a leaked secret cannot change the data.
Its queries stop after 5 seconds, so a slow one cannot tie up Neon's compute.
`make db-grant-web` runs `db/web_role.sql` once as the loading role. It uses
default privileges, since each reload replaces `public` and every grant on it.
Local dev still connects as the owner role.
`make release-bump-commit VERSION=vX.Y.Z` prepares the version bump, changelog,
and tag.

## 10. Testing and CI

| Suite            | Command            | Needs                        |
| ---------------- | ------------------ | ---------------------------- |
| ETL              | `uv run pytest`    | `pg_ctl` (spawns its own DB) |
| Web server tests | `npm run test`     | a loaded local DB            |
| Web client tests | `npm run test`     | nothing (jsdom)              |
| End to end       | `npm run test:e2e` | a loaded local DB            |

Playwright starts the dev server itself unless one is already running.

The web server tests run queries and route handlers against the real local
database. They insert `zzz-*` fixture rows and delete them afterwards. The
client tests render Svelte components in jsdom.

CI (`.github/workflows/ci.yml`) runs on pushes to `main` and on pull requests.
It runs ruff, ty, and pytest for the ETL, and Prettier, ESLint, `svelte-check`,
and a build for the web app. It does not run vitest or Playwright, since both
need a loaded database. `make release-preflight` runs the CI checks plus vitest
locally.

## 11. Known limits

- A src section is stated only where a template id or an ancestor's
  Descendants list names it. Most edges store 0.
- Each entry keeps only its first gloss.
- An entry's own variety is dropped; only an edge's src can carry one.
- `{{etymon}}` contributes only its first relation.
- `normalize` logs the most used unmapped templates, but nothing stores them.
- The unknown-language gate counts edges only, so lone terms in unknown
  languages vanish unreported.
- The 100-hop walk ceiling is a loop breaker, not real cycle detection.
- The random word skews toward terms after gaps in the id sequence.
- Node widths come from an average of 7 px per character.

## 12. AI (deferred)

Designed-for, not built. Because the data is structured and sourced, AI can
later add natural-language search and prose summaries without touching the
graph. The graph itself stays deterministic and citable. AI never generates
etymological facts.
