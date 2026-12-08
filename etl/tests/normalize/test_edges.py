"""Tests for the normalization layer's edge builders and dispatch."""

from operator import attrgetter
from typing import TYPE_CHECKING, Any

import pytest
from tests.normalize.entries import entry, template

from etymyriad.model import RelType, Term
from etymyriad.normalize.edges import edges_from_entry

if TYPE_CHECKING:
    from etymyriad.model import EtymEdge
    from etymyriad.normalize import WiktextractEntry

AFFIX = RelType.AFFIX
BLEND = RelType.BLEND
BORROWED = RelType.BORROWED
CALQUE = RelType.CALQUE
COMPOUND = RelType.COMPOUND
DERIVED = RelType.DERIVED
INFLUENCE = RelType.INFLUENCE
INHERITED = RelType.INHERITED
LEARNED_BORROWING = RelType.LEARNED_BORROWING
MENTION = RelType.MENTION
METATHESIS = RelType.METATHESIS
REDUPLICATION = RelType.REDUPLICATION
ROOT = RelType.ROOT
SEMANTIC_LOAN = RelType.SEMANTIC_LOAN
SHORTENING = RelType.SHORTENING
SURFACE_ANALYSIS = RelType.SURFACE_ANALYSIS
TRANSLITERATION = RelType.TRANSLITERATION
UNIVERBATION = RelType.UNIVERBATION


def _edges(record: WiktextractEntry) -> list[EtymEdge]:
    return list(edges_from_entry(record))


def _project(record: WiktextractEntry, *fields: str) -> list[Any]:
    get = attrgetter(*fields)
    return [get(edge) for edge in edges_from_entry(record)]


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry("example", "en", template("der", "en", "la", "-")),
            [],
            id="directional",
        ),
        pytest.param(
            entry("example", "en", template("etymon", "en", ":der", "-")),
            [],
            id="etymon",
        ),
        pytest.param(
            entry("linguistic", "en", template("suf", "en", "linguist", "-")),
            [("linguist", "linguistic", "etymology_templates:0:suf")],
            id="affix-piece",
        ),
        pytest.param(
            entry("gudą", "gem-pro", template("m", "ine-pro", "-")),
            [],
            id="mention",
        ),
        pytest.param(
            entry("book", "en", template("clipping", "en", nocap="1")),
            [],
            id="en-book-clipping",
        ),
        pytest.param(
            entry(
                "火",
                "zh",
                pos="character",
                derived=[{"word": ""}, {"word": "一火"}],
            ),
            [("火", "一火", "derived:1")],
            id="compounds-list-item",
        ),
    ],
)
def test_a_missing_term_yields_no_edge(
    record: WiktextractEntry, expected: list[tuple[str, str, str]]
) -> None:
    """A "-" or empty term names nothing; later pieces keep their index."""
    assert (
        _project(record, "src.headword", "dst.headword", "anchor") == expected
    )


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry(
                "bilībaną",
                "gem-pro",
                template("prefix", "gem-pro", "*bi", "*lībaną", pos="verb"),
            ),
            [("bi-", 1), ("lībaną", 2)],
            id="gem-pro-bilībaną",
        ),
        pytest.param(
            entry(
                "frumô",
                "gem-pro",
                template("suffix", "gem-pro", "", "*umô", t2="superlative"),
            ),
            [("-umô", 2)],
            id="gem-pro-frumô",
        ),
        pytest.param(
            entry("linguistic", "en", template("suf", "en", "linguist", "ic")),
            [("linguist", 1), ("-ic", 2)],
            id="en-linguistic",
        ),
        pytest.param(
            entry(
                "trinitrotoluene",
                "it",
                template("prefix", "it", "tri", "nitro", "toluene"),
            ),
            [("tri-", 1), ("nitro-", 2), ("toluene", 3)],
            id="it-trinitrotoluene",
        ),
        pytest.param(
            entry("sumulat", "tl", template("infix", "tl", "sulat", "um")),
            [("sulat", 1), ("-um-", 2)],
            id="tl-sumulat",
        ),
        pytest.param(
            entry("x", "en", template("confix", "en", "lexico", "graphy")),
            [("lexico-", 1), ("-graphy", 2)],
            id="confix",
        ),
        pytest.param(
            entry(
                "x",
                "en",
                template("confix", "en", "bio", "luminesce", "ent"),
            ),
            [("bio-", 1), ("luminesce", 2), ("-ent", 3)],
            id="confix-with-a-middle-piece",
        ),
    ],
)
def test_affix_template_dashes_every_piece_but_the_base(
    record: WiktextractEntry, expected: list[tuple[str, int]]
) -> None:
    """A bare affix piece gains the dash its template implies."""
    assert _project(record, "src.headword", "piece_order") == expected
    assert set(_project(record, "rel_type")) == {AFFIX}


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry(
                "community",
                "en",
                template(
                    "surf", "+suf", "en", "commune", "ity", alt1="commun(e)"
                ),
            ),
            [("en", "commun(e)", 1), ("en", "-ity", 2)],
            id="en-community",
        ),
        pytest.param(
            entry(
                "inheritor",
                "en",
                template("surf", "+suf", "en", "inherit", "or"),
            ),
            [("en", "inherit", 1), ("en", "-or", 2)],
            id="en-inheritor",
        ),
        pytest.param(
            entry(
                "abreast",
                "en",
                template("surf", "+pre", "en", "a", "breast", t1="on, at"),
            ),
            [("en", "a-", 1), ("en", "breast", 2)],
            id="en-abreast",
        ),
        pytest.param(
            entry(
                "equanimity",
                "en",
                template(
                    "surf",
                    "+con",
                    "en",
                    "equ",
                    "animus",
                    "ity",
                    alt2="anim(us)",
                ),
            ),
            [("en", "equ-", 1), ("en", "anim(us)", 2), ("en", "-ity", 3)],
            id="en-equanimity",
        ),
        pytest.param(
            entry("rutto", "it", template("surf", "+it-deverbal", "ruttare")),
            [("it", "ruttare", 1)],
            id="it-rutto",
        ),
    ],
)
def test_surf_type_flag_shifts_args_and_sets_the_dashes(
    record: WiktextractEntry, expected: list[tuple[str, str, int | None]]
) -> None:
    """A "+suf" flag is no language; a "+<lang>-..." flag takes no arg."""
    fields = ("src.lang_code", "src.headword", "piece_order")
    assert _project(record, *fields) == expected
    assert set(_project(record, "rel_type")) == {SURFACE_ANALYSIS}


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    [
        ("cog", ("lt", "nù", "", "now, well now"), []),
        ("unk", ("gem-pro",), []),
        *(
            (name, ("en", "la", "vannus"), [("la", "vannus", rel_type, None)])
            for name, rel_type in {
                "uder": DERIVED,
                "der+": DERIVED,
                "der-lite": DERIVED,
                "inh-lite": INHERITED,
                "ubor": BORROWED,
                "obor": BORROWED,
                "learned borrowing": LEARNED_BORROWING,
                "clq": CALQUE,
                "pcal": CALQUE,
                "partial calque": CALQUE,
                "sl": SEMANTIC_LOAN,
                "semantic loan": SEMANTIC_LOAN,
                "translit": TRANSLITERATION,
                "transliteration": TRANSLITERATION,
            }.items()
        ),
        *(
            (name, ("en", "ponder"), [("en", "ponder", rel_type, None)])
            for name, rel_type in {
                "clipping": SHORTENING,
                "back-formation": SHORTENING,
                "bf": SHORTENING,
                "ellipsis": SHORTENING,
                "abbrev": SHORTENING,
                "initialism": SHORTENING,
                "acronym": SHORTENING,
                "short for": SHORTENING,
                "deverbal": DERIVED,
                "nominalization": DERIVED,
                "reduplication": REDUPLICATION,
            }.items()
        ),
        (
            "com+",
            ("en", "home", "world"),
            [("en", "home", COMPOUND, 1), ("en", "world", COMPOUND, 2)],
        ),
        (
            "compound+",
            ("en", "home", "world"),
            [("en", "home", COMPOUND, 1), ("en", "world", COMPOUND, 2)],
        ),
        (
            "pre",
            ("en", "trans", "finite"),
            [("en", "trans-", AFFIX, 1), ("en", "finite", AFFIX, 2)],
        ),
        (
            "surface analysis",
            ("fr", "abysse", "-al"),
            [
                ("fr", "abysse", SURFACE_ANALYSIS, 1),
                ("fr", "-al", SURFACE_ANALYSIS, 2),
            ],
        ),
        (
            "blend",
            ("en", "swing", "hip-hop"),
            [("en", "swing", BLEND, 1), ("en", "hip-hop", BLEND, 2)],
        ),
        (
            "univerbation",
            ("en", "be", "gone"),
            [("en", "be", UNIVERBATION, 1), ("en", "gone", UNIVERBATION, 2)],
        ),
        (
            "back-form",
            ("en", "abduction"),
            [("en", "abduction", SHORTENING, None)],
        ),
        (
            "backform",
            ("en", "ordination"),
            [("en", "ordination", SHORTENING, None)],
        ),
        (
            "backformation",
            ("en", "Arabic"),
            [("en", "Arabic", SHORTENING, None)],
        ),
        ("clip", ("fr", "bulldozer"), [("fr", "bulldozer", SHORTENING, None)]),
        (
            "clip",
            ("en", "advertise,advertisement"),
            [
                ("en", "advertise", SHORTENING, None),
                ("en", "advertisement", SHORTENING, None),
            ],
        ),
        ("nom", ("la", "albus", "", "white"), [("la", "albus", DERIVED, None)]),
        ("nom", ("la", "", "oblātus"), [("la", "oblātus", DERIVED, None)]),
        (
            "univ",
            ("dsb", "až", "by"),
            [("dsb", "až", UNIVERBATION, 1), ("dsb", "by", UNIVERBATION, 2)],
        ),
        ("m-lite", ("ang", "mec"), [("ang", "mec", MENTION, None)]),
        ("abor", ("kw", "en", "nerve"), [("en", "nerve", BORROWED, None)]),
        (
            "unadapted borrowing",
            ("fr", "en", "fuel"),
            [("en", "fuel", BORROWED, None)],
        ),
        ("psm", ("en", "de", "Braut"), [("de", "Braut", BORROWED, None)]),
        (
            "pclq",
            ("nl", "en", "waterproof"),
            [("en", "waterproof", CALQUE, None)],
        ),
        (
            "pseudo-loan",
            ("pt", "en", "point"),
            [("en", "point", DERIVED, None)],
        ),
        ("pseudo-loan", ("en", "la"), []),
        (
            "denominal verb",
            ("en", "jerky"),
            [("en", "jerky", DERIVED, None)],
        ),
        ("vrd", ("sa", "तमस्"), [("sa", "तमस्", DERIVED, None)]),
        (
            "apheretic form",
            ("en", "escarp"),
            [("en", "escarp", SHORTENING, None)],
        ),
        (
            "sylabbr",
            ("en", "natural language"),
            [("en", "natural language", SHORTENING, None)],
        ),
        (
            "clipcomp",
            ("ru", "медици́нская сестра́"),
            [("ru", "медици́нская сестра́", SHORTENING, None)],
        ),
        (
            "con",
            ("en", "tri", "angle"),
            [("en", "tri-", AFFIX, 1), ("en", "-angle", AFFIX, 2)],
        ),
        (
            "contraction",
            ("en", "it", "is"),
            [("en", "it", SHORTENING, 1), ("en", "is", SHORTENING, 2)],
        ),
        (
            "sa-com",
            ("hi", "द्रव्य", "मान"),
            [("hi", "द्रव्य", COMPOUND, 1), ("hi", "मान", COMPOUND, 2)],
        ),
        (
            "sa-af",
            ("hi", "मध्य", "प्रदेश"),
            [("hi", "मध्य", AFFIX, 1), ("hi", "प्रदेश", AFFIX, 2)],
        ),
    ],
)
def test_template_name_yields_its_relation(
    name: str,
    args: tuple[str, ...],
    expected: list[tuple[str, str, RelType, int | None]],
) -> None:
    """Each template name maps to one relation and one argument shape."""
    record = entry("x", args[0], template(name, *args))

    fields = ("src.lang_code", "src.headword", "rel_type", "piece_order")
    assert _project(record, *fields) == expected


def test_alias_template_keeps_its_own_name_in_the_anchor() -> None:
    """The citation points at the template the page actually uses."""
    record = entry("x", "en", template("pre", "en", "trans", "finite"))

    assert set(_project(record, "anchor")) == {"etymology_templates:0:pre"}


@pytest.mark.parametrize(
    ("lang_code", "args", "expected"),
    [
        pytest.param(
            "gem-pro",
            ("*maistaz",),
            [("gem-pro", "maistaz", DERIVED, None)],
            id="gem-pro-maist",
        ),
        pytest.param(
            "gem-pro",
            (":der<unc>", "ine-pro:*bʰuHyéti"),
            [("ine-pro", "bʰuHyéti", DERIVED, None)],
            id="gem-pro-beuną",
        ),
        pytest.param(
            "gem-pro",
            (":af", "*lizaną", "*-janą<id:causative>"),
            [("gem-pro", "lizaną", AFFIX, 1), ("gem-pro", "-janą", AFFIX, 2)],
            id="gem-pro-laizijaną",
        ),
        pytest.param(
            "en",
            (":blend", "abscond", "squat<id:short>", "perambulate"),
            [
                ("en", "abscond", BLEND, 1),
                ("en", "squat", BLEND, 2),
                ("en", "perambulate", BLEND, 3),
            ],
            id="en-absquatulate",
        ),
        pytest.param(
            "en",
            (
                ":inh",
                "enm:dixionare<id:dictionary>",
                ":afeq",
                "diction",
                "-ary",
            ),
            [
                ("enm", "dixionare", INHERITED, None),
                ("en", "diction", SURFACE_ANALYSIS, 1),
                ("en", "-ary", SURFACE_ANALYSIS, 2),
            ],
            id="en-dictionary",
        ),
        pytest.param(
            "en",
            (":bor", "frm:abscondre", "la:abscondō"),
            [
                ("frm", "abscondre", BORROWED, None),
                ("la", "abscondō", BORROWED, None),
            ],
            id="en-abscond",
        ),
        pytest.param(
            "en",
            (":psm", "de:Braut"),
            [("de", "Braut", BORROWED, None)],
            id="en-broad",
        ),
        *(
            pytest.param(
                "en",
                (f":{code}", "la:y"),
                [("la", "y", rel_type, None)],
                id=code,
            )
            for code, rel_type in {
                "deverbal": DERIVED,
                "denominal": DERIVED,
                "uder": DERIVED,
                "ubor": BORROWED,
                "obor": BORROWED,
                "pcal": CALQUE,
                "clq": CALQUE,
                "clipping": SHORTENING,
                "bf": SHORTENING,
                "ellipsis": SHORTENING,
                "univ": UNIVERBATION,
                "redup": REDUPLICATION,
                "metathesis": METATHESIS,
                "translit": TRANSLITERATION,
                "sl": SEMANTIC_LOAN,
                "influence": INFLUENCE,
                "root": ROOT,
            }.items()
        ),
    ],
)
def test_etymon_keyword_sets_the_relation_of_the_terms_after_it(
    lang_code: str,
    args: tuple[str, ...],
    expected: list[tuple[str, str, RelType, int | None]],
) -> None:
    """A ":kw" groups the terms up to the next one; no keyword is DERIVED."""
    record = entry("x", lang_code, template("etymon", lang_code, *args))

    fields = ("src.lang_code", "src.headword", "rel_type", "piece_order")
    assert _project(record, *fields) == expected


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry(
                "merchant",
                "en",
                template(
                    "etymon",
                    "en",
                    ":inh",
                    "enm:marchaunt<ety:bor<xno:marchaunt<ety:der<la:mercāns"
                    ">>>>",
                ),
            ),
            [
                ("enm", "marchaunt", "en", "merchant", INHERITED, None),
                ("fro", "marchaunt", "enm", "marchaunt", BORROWED, None),
                ("la", "mercāns", "fro", "marchaunt", DERIVED, None),
            ],
            id="en-merchant",
        ),
        pytest.param(
            entry(
                "because",
                "en",
                template(
                    "etymon", "en", ":inh", "enm:bi cause<ety:af<by><cause>>"
                ),
            ),
            [
                ("enm", "bi cause", "en", "because", INHERITED, None),
                ("enm", "by", "enm", "bi cause", AFFIX, 1),
                ("enm", "cause", "enm", "bi cause", AFFIX, 2),
            ],
            id="en-because",
        ),
        pytest.param(
            entry(
                "oxide",
                "en",
                template(
                    "etymon",
                    "en",
                    ":bor",
                    "fr:oxide<ety:blend<oxygène><acide>>",
                ),
            ),
            [
                ("fr", "oxide", "en", "oxide", BORROWED, None),
                ("fr", "oxygène", "fr", "oxide", BLEND, 1),
                ("fr", "acide", "fr", "oxide", BLEND, 2),
            ],
            id="en-oxide",
        ),
        pytest.param(
            entry(
                "x",
                "en",
                template(
                    "etymon", "en", ":inh", "enm:foo<ety:nosuchkeyword<la:bar>>"
                ),
            ),
            [("enm", "foo", "en", "x", INHERITED, None)],
            id="unmapped-keyword",
        ),
    ],
)
def test_etymon_inline_chain_yields_an_edge_per_hop(
    record: WiktextractEntry, expected: list[tuple[object, ...]]
) -> None:
    """Each <ety:...> hop is an edge, cited on the template that states it."""
    fields = (
        "src.lang_code",
        "src.headword",
        "dst.lang_code",
        "dst.headword",
        "rel_type",
        "piece_order",
    )
    assert _project(record, *fields) == expected
    assert set(_project(record, "anchor")) == {"etymology_templates:0:etymon"}


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry(
                "Trieux",
                "fr",
                template("bor", "fr", "wa", "try//trixhe//triche"),
            ),
            [
                ("wa", "try", "Trieux", None),
                ("wa", "trixhe", "Trieux", None),
                ("wa", "triche", "Trieux", None),
            ],
            id="fr-Trieux",
        ),
        pytest.param(
            entry("Tony", "en", template("clipping", "en", "Anthony//Antony")),
            [("en", "Anthony", "Tony", None), ("en", "Antony", "Tony", None)],
            id="en-Tony",
        ),
        pytest.param(
            entry(
                "programming",
                "en",
                template("suffix", "en", "program//programme", "ing"),
            ),
            [
                ("en", "program", "programming", 1),
                ("en", "programme", "programming", 1),
                ("en", "-ing", "programming", 2),
            ],
            id="en-programming",
        ),
        pytest.param(
            entry(
                "thin",
                "en",
                template(
                    "ety",
                    "en",
                    ":inh",
                    "enm:thinne//thenne<ety:inh<ang:þynne>>",
                ),
            ),
            [
                ("enm", "thinne", "thin", None),
                ("enm", "thenne", "thin", None),
                ("ang", "þynne", "thinne", None),
                ("ang", "þynne", "thenne", None),
            ],
            id="en-thin",
        ),
        pytest.param(
            entry("Meinung", "de", template("bor", "de", "nan-hbl", "美濃//")),
            [("nan-hbl", "美濃", "Meinung", None)],
            id="de-Meinung",
        ),
    ],
)
def test_double_slash_yields_one_edge_per_alternant(
    record: WiktextractEntry, expected: list[tuple[str, str, str, int | None]]
) -> None:
    """Alternants share a piece order and the chain below them."""
    fields = ("src.lang_code", "src.headword", "dst.headword", "piece_order")
    assert _project(record, *fields) == expected


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry(
                "mariculture",
                "en",
                template("der", "en", "la", "mare", "mare, maris", "sea"),
            ),
            [(DERIVED, "la", "mare")],
            id="en-mariculture",
        ),
        pytest.param(
            entry("mariculture", "en", template("der", "en", "la", "", "mare")),
            [(DERIVED, "la", "mare")],
            id="args3-empty",
        ),
        pytest.param(
            entry(
                "an",
                "gem-pro",
                template("root", "gem-pro", "ine-pro", "*h₂en-"),
                template(
                    "der",
                    "gem-pro",
                    "ine-pro",
                    "*h₂en-",
                    "*h₂én",
                    "up, on high",
                ),
            ),
            [(ROOT, "ine-pro", "h₂en-"), (DERIVED, "ine-pro", "h₂en-")],
            id="gem-pro-an",
        ),
    ],
)
def test_directional_links_args3_over_its_shown_text(
    record: WiktextractEntry, expected: list[tuple[RelType, str, str]]
) -> None:
    """args["4"] is only shown, so it names the term only with no args["3"]."""
    fields = ("rel_type", "src.lang_code", "src.headword")
    assert _project(record, *fields) == expected


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry(
                "word",
                "en",
                template(
                    "root",
                    "en",
                    "ine-pro",
                    "*werh₁-",
                    "*dʰeh₁-",
                    id="speak",
                    id2="put",
                ),
            ),
            [("werh₁-", "speak"), ("dʰeh₁-", "put")],
            id="en-word",
        ),
        pytest.param(
            entry("खेळ करणे", "mr", template("root", "mr", "sa", "खेल्", "कृ (do)")),
            [("खेल्", None), ("कृ", "do")],
            id="mr-खेळ-करणे",
        ),
    ],
)
def test_root_yields_one_edge_per_listed_root(
    record: WiktextractEntry, expected: list[tuple[str, str | None]]
) -> None:
    """Each root takes its idN, a bare id is the first's, or "(id)" names it."""
    assert _project(record, "src.headword", "src_wiktionary_id") == expected
    assert set(_project(record, "rel_type")) == {ROOT}


def test_referenced_term_strips_wiktextract_pua_markers() -> None:
    """Real record: it "idrogeno" cites idr\U000f003fogeno\U000f0041."""
    record = entry(
        "idrogeno",
        "it",
        template("der", "it", "grc", "", "idr\U000f003fogeno\U000f0041"),
    )

    assert _project(record, "src.headword") == ["idrogeno"]


def test_inh_template_yields_ancestor_to_entry_edge() -> None:
    """Real record: gem-pro "frijaz", inherited from ine-pro *priHós."""
    record = entry(
        "frijaz",
        "gem-pro",
        template("inh", "gem-pro", "ine-pro", "*priHós", "", "beloved"),
        pos="adj",
        senses=[{"glosses": ["free"]}],
    )

    [edge] = _edges(record)
    assert edge.rel_type is INHERITED
    assert edge.src == Term("ine-pro", "priHós", is_reconstructed=True)
    assert edge.dst.key == ("gem-pro", "frijaz")
    assert edge.anchor == "etymology_templates:0:inh"


def test_directional_comma_joined_lang_yields_one_edge_per_language() -> None:
    """Real record: hrx "China", {{bor+|hrx|pt-BR,de|China}}."""
    record = entry("China", "hrx", template("bor+", "hrx", "pt-BR,de", "China"))

    fields = ("rel_type", "src.lang_code", "src.variety_code", "src.headword")
    assert sorted(_project(record, *fields)) == [
        (BORROWED, "de", None, "China"),
        (BORROWED, "pt", "pt-BR", "China"),
    ]


_LATIN_PERIODS = pytest.mark.parametrize(
    ("shorthand", "canonical"),
    [
        pytest.param("EL.", "la-ecc", id="Ecclesiastical Latin"),
        pytest.param("LL.", "la-lat", id="Late Latin"),
        pytest.param("ML.", "la-med", id="Medieval Latin"),
        pytest.param("NL.", "la-new", id="New Latin"),
        pytest.param("VL.", "la-vul", id="Vulgar Latin"),
    ],
)


@_LATIN_PERIODS
def test_directional_latin_period_shorthand_files_under_la_with_variety(
    shorthand: str, canonical: str
) -> None:
    """Real record: ca "reliquiarium", {{bor|ca|EL.|reliquiarium}}."""
    record = entry(
        "reliquiarium", "ca", template("bor", "ca", shorthand, "reliquiarium")
    )

    assert _project(record, "src.lang_code", "src.variety_code") == [
        ("la", canonical)
    ]


@_LATIN_PERIODS
def test_affix_piece_with_latin_period_shorthand_prefix_resolves(
    shorthand: str, canonical: str
) -> None:
    """Real record: en "chemical", {{af|en|NL.:chēmicus|-ic}}."""
    record = entry(
        "chemical", "en", template("af", "en", f"{shorthand}:chēmicus", "-ic")
    )

    fields = ("src.headword", "src.lang_code", "src.variety_code")
    assert _project(record, *fields) == [
        ("chēmicus", "la", canonical),
        ("-ic", "en", None),
    ]


def test_referenced_term_carries_no_senses() -> None:
    """A template's gloss is not the ancestor's own first sense."""
    record = entry(
        "frijaz",
        "gem-pro",
        template("inh", "gem-pro", "ine-pro", "*priHós", "", "beloved"),
    )

    assert _project(record, "src.section", "src.senses") == [(0, ())]


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        pytest.param(
            ("de", ":af", "Forum (plural: Foren)", "Benutzer"),
            [("de", "Forum (plural: Foren)"), ("de", "Benutzer")],
            id="de-Forenbenutzer",
        ),
        pytest.param(
            (
                "en",
                ":af",
                "w:Walking Liberty half dollar<alt:Walk(ing Liberty)>",
                "-er<id:relational>",
            ),
            [("en", "w:Walking Liberty half dollar"), ("en", "-er")],
            id="en-Walker",
        ),
    ],
)
def test_etymon_colon_inside_a_term_is_not_a_language_prefix(
    args: tuple[str, ...], expected: list[tuple[str, str]]
) -> None:
    """A gloss's colon or a "w:" interlink keeps the entry's language."""
    record = entry("x", args[0], template("ety", *args))

    assert _project(record, "src.lang_code", "src.headword") == expected


def test_etymon_af_piece_written_only_as_alt_still_yields_an_edge() -> None:
    """Real record: ine-pro "h₂óyu", {{etymon|ine-pro|:af|*h₂ey-|<alt:*-u>}}."""
    record = entry(
        "h₂óyu",
        "ine-pro",
        template(
            "etymon",
            "ine-pro",
            ":af",
            "*h₂ey-<id:life>",
            "<alt:*-u>",
            id="lifetime",
            pos="word",
        ),
    )

    assert _project(record, "src.headword", "piece_order") == [
        ("h₂ey-", 1),
        ("-u", 2),
    ]


def test_suffix_template_prefers_alt_over_base_term() -> None:
    """Real record: gem-pro "þar", {{suffix|gem-pro|sa|alt1=þa-|r}}."""
    record = entry(
        "þar",
        "gem-pro",
        template(
            "suffix",
            "gem-pro",
            "*sa",
            "*r",
            alt1="*þa-",
            t1="that",
            t2="locative suffix",
        ),
    )

    assert _project(record, "src.headword") == ["þa-", "-r"]


def test_suffix_template_piece_with_lang_prefix_uses_own_language() -> None:
    """Real record: en "vasal", {{suffix|en|la:vās|al}}."""
    record = entry("vasal", "en", template("suffix", "en", "la:vās", "al"))

    assert _project(record, "src.lang_code", "src.headword") == [
        ("la", "vās"),
        ("en", "-al"),
    ]


def test_m_plus_prefers_alt_term_over_base() -> None:
    """Real record: gem-pro "gudą", {{m+|ine-pro|gʷʰutós|gʷʰutóm}}."""
    record = entry(
        "gudą", "gem-pro", template("m+", "ine-pro", "*gʷʰutós", "*gʷʰutóm")
    )

    fields = ("rel_type", "src.lang_code", "src.headword")
    assert _project(record, *fields) == [(MENTION, "ine-pro", "gʷʰutóm")]


def test_template_anchor_names_index_and_template() -> None:
    """An edge anchors to its template by index and name."""
    record = entry(
        "aqua",
        "en",
        template("cog", "fr", "eau"),
        template("bor", "en", "la", "aqua"),
        pos="noun",
        senses=[{"glosses": ["water"]}],
    )

    assert _project(record, "anchor", "dst.section") == [
        ("etymology_templates:1:bor", 0)
    ]


@pytest.mark.parametrize(
    ("name", "args", "expected_src"),
    [
        ("sa-root", {"1": "खन्", "t": "to dig"}, ("sa", "खन्")),
        ("it-deverbal", {"1": "pesare"}, ("it", "pesare")),
        ("hi-derform", {"1": "deverb", "2": "खेलना"}, ("hi", "खेलना")),
    ],
)
def test_template_with_an_implied_language(
    name: str, args: dict[str, str], expected_src: tuple[str, str]
) -> None:
    """Real shapes: {{sa-root|खन्}}, {{it-deverbal|pesare}}."""
    record = entry("x", "hi", {"name": name, "args": args})

    assert _project(record, "src.key") == [expected_src]


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    [
        pytest.param(
            "inh",
            {"1": "en", "2": "enm", "3": "or", "id": "conj"},
            {"or": "conj"},
            id="directional id=",
        ),
        pytest.param(
            "der",
            {"1": "en", "2": "la", "3": "exemplum<id:sample>"},
            {"exemplum": "sample"},
            id="directional inline",
        ),
        pytest.param(
            "af",
            {"1": "en", "2": "un-<id:reversive>", "3": "do"},
            {"un-": "reversive", "do": None},
            id="affix inline",
        ),
        pytest.param(
            "af",
            {"1": "en", "2": "un-", "3": "kind", "id1": "negative"},
            {"un-": "negative", "kind": None},
            id="affix idN=",
        ),
        pytest.param(
            "etymon",
            {"1": "en", "2": ":inh", "3": "enm:or<id:conj>"},
            {"or": "conj"},
            id="etymon inline",
        ),
    ],
)
def test_edge_keeps_the_id_its_template_gives_the_ancestor(
    name: str, args: dict[str, str], expected: dict[str, str | None]
) -> None:
    """The id names which etymology of the ancestor a link means."""
    record = entry("x", args["1"], {"name": name, "args": args})

    assert dict(_project(record, "src.headword", "src_wiktionary_id")) == (
        expected
    )


def test_etymon_skips_stringified_template_copy() -> None:
    """Real record: pl "abandon", whose copy holds a repr of parse nodes."""
    repr_arg = (
        "['fr:abandon<ref:', <TEMPLATE(['R:pl:WSWO']){} >, ' !!! ', "
        "<TEMPLATE(['R:pl:SJPD']){} >, '>']"
    )
    record = entry(
        "abandon",
        "pl",
        template("ety", "bor:fr", repr_arg),
        template("ety", "bor:fr", "fr:abandon"),
        pos="noun",
    )

    fields = ("src.lang_code", "src.headword", "anchor")
    assert _project(record, *fields) == [
        ("fr", "abandon", "etymology_templates:1:ety")
    ]


def test_etymon_chain_survives_a_term_less_head() -> None:
    """Real record: fa "فربه", a Pahlavi head with only a transcription."""
    record = entry(
        "فربه",
        "fa",
        template(
            "etymon",
            "fa",
            ":inh",
            "pal:\n<ts:frabīh><ety:inh<peo:*frapīδwa-<ety:inh<iir-pro:*piHtú>>>>",
        ),
        pos="adj",
    )

    assert _project(record, "src.key", "dst.key") == [
        (("iir-pro", "piHtú"), ("peo", "frapīδwa-"))
    ]
