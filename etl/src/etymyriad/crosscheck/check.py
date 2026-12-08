"""Fetch each sampled tree and list the edges the graph lacks."""

import time
from typing import TYPE_CHECKING, NamedTuple

from etymyriad.config import CROSSCHECK_FETCH_DELAY_SECONDS
from etymyriad.crosscheck.compare import missing_edges
from etymyriad.crosscheck.fetch import edited_after_dump, fetch_tree
from etymyriad.crosscheck.tree import TreeEdge, tree_edges

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    import httpx

    from etymyriad.crosscheck.compare import GraphIndex


class Miss(NamedTuple):
    """A tree edge the graph lacks.

    Attributes:
        edge: The missing edge.
        edited_after_dump: Whether its descendant's page changed after
            the dump, so the dump may never have had the edge.
    """

    edge: TreeEdge
    edited_after_dump: bool


class TreeCheck(NamedTuple):
    """The diff of one fetched tree against the graph.

    Attributes:
        headword: The tree's focus headword.
        lang_code: The focus headword's language code.
        edge_count: How many edges the tree has.
        misses: The tree's edges the graph lacks, in sorted order.
    """

    headword: str
    lang_code: str
    edge_count: int
    misses: list[Miss]


def check_trees(
    client: httpx.Client,
    headwords: Iterable[tuple[str, str]],
    index: GraphIndex,
    dump_date: str,
) -> Iterator[TreeCheck]:
    """Diff each headword's rendered tree against the graph.

    Fetches pause between requests, to stay polite to Wiktionary. The
    focus page renders at its revision as of the dump, but its ancestors
    render as they are today, so a miss on an ancestor page is checked
    for a later edit.

    Args:
        client: The HTTP client to use.
        headwords: (headword, language code) pairs to fetch.
        index: The ETL's edges, from `graph_index`.
        dump_date: The dump's date, as YYYY-MM-DD.

    Yields:
        One check per headword whose page renders a tree.
    """
    for position, (headword, lang_code) in enumerate(headwords):
        if position:
            time.sleep(CROSSCHECK_FETCH_DELAY_SECONDS)
        tree = fetch_tree(client, headword, lang_code, dump_date)
        if tree is None:
            continue
        edges = tree_edges(tree)
        misses = [
            Miss(
                edge,
                (edge.dst_lang, edge.dst_term) != (lang_code, headword)
                and edited_after_dump(
                    client, edge.dst_lang, edge.dst_term, dump_date
                ),
            )
            for edge in missing_edges(edges, index)
        ]
        yield TreeCheck(headword, lang_code, len(edges), misses)
