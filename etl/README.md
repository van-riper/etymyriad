# etymyriad (etl)

The offline ETL that turns Wiktextract data into the etymology graph.

```mermaid
flowchart LR
    fetch["fetch-dump<br/>(kaikki.org)"]
    filter["filter<br/>(registry languages, parser fields)"]
    normalize["normalize<br/>(raw entries → graph model)"]
    load["load<br/>(build a fresh schema, gate it, swap it live, drop the old one)"]
    fetch --> filter --> normalize --> load
```

## Usage

```sh
uv sync  # install (fetches Python 3.14)
# DATABASE_URL defaults to the standard local dev DB (see config.py), and
# every dump reader reads ../data/etymyriad-data.jsonl.zst, which filter
# writes.
# load and crosscheck take the dump date from the raw dump's file name; all
# and fetch-dump read kaikki.org, so they need network access.

# kaikki.org only distributes one combined dump (every language mixed
# together). fetch-dump downloads it to
# ../data/wiktextract-data-<date>.jsonl.gz unless that file is already there,
# and prints the path. `all` does this itself.
uv run etymyriad fetch-dump

# Keep registry languages and parser fields. This writes
# ../data/etymyriad-data.jsonl.zst:
uv run etymyriad filter --input ../data/wiktextract-data-<date>.jsonl.gz

uv run etymyriad --help     # every command and its options
uv run pytest               # tests
```
