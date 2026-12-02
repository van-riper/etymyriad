"""Tests for the normalization layer's edge builders and dispatch."""

from operator import attrgetter
from typing import TYPE_CHECKING, Any

import pytest
from tests.normalize.entries import entry, template

from etymyriad.model import RelType, Term
from etymyriad.normalize._edges import _edges_from_entry

if TYPE_CHECKING:
    from etymyriad.model import EtymEdge
    from etymyriad.normalize import WiktextractEntry

AFFIX = RelType.AFFIX
ALT_FORM = RelType.ALT_FORM
BLEND = RelType.BLEND
BORROWED = RelType.BORROWED
CALQUE = RelType.CALQUE
COMPOUND = RelType.COMPOUND
CONTAINS = RelType.CONTAINS
DERIVED = RelType.DERIVED
INFLECTION = RelType.INFLECTION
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
    return list(_edges_from_entry(record))


def _project(record: WiktextractEntry, *fields: str) -> list[Any]:
    get = attrgetter(*fields)
    return [get(edge) for edge in _edges_from_entry(record)]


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


def _form_sense(target: str, *tags: str) -> dict[str, object]:
    return {"tags": ["form-of", *tags], "form_of": [{"word": target}]}


def _alt_sense(target: str, *tags: str) -> dict[str, object]:
    return {"tags": list(tags), "alt_of": [{"word": target}]}


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry("adamantem", "la", senses=[_form_sense("adamās")]),
            [(INFLECTION, "la", "adamās", "senses:0:form_of")],
            id="la-adamantem",
        ),
        pytest.param(
            entry("-ito", "es", senses=[_form_sense("diminutive suffix")]),
            [],
            id="form-of-a-phrase",
        ),
        pytest.param(
            entry(
                "pyr-",
                "en",
                senses=[_alt_sense("pyro-", "alt-of", "alternative")],
            ),
            [(ALT_FORM, "en", "pyro-", "senses:0:alt_of")],
            id="en-pyr-",
        ),
        pytest.param(
            entry(
                "hemo-",
                "en",
                senses=[_alt_sense("haemo-", "US", "alt-of", "standard")],
            ),
            [(ALT_FORM, "en", "haemo-", "senses:0:alt_of")],
            id="en-hemo-",
        ),
        pytest.param(
            entry("pyr-", "en", senses=[_alt_sense("pyro-", "alternative")]),
            [],
            id="alt-of-without-its-tag",
        ),
        pytest.param(
            entry(
                "TTYL", "en", senses=[_alt_sense("ttyl", "alt-of", "acronym")]
            ),
            [],
            id="alt-of-blocked-acronym",
        ),
        pytest.param(
            entry(
                "TTYL",
                "en",
                senses=[_alt_sense("ttyl", "alt-of", "romanization")],
            ),
            [],
            id="alt-of-blocked-romanization",
        ),
        pytest.param(
            entry(
                "ttyl",
                "en",
                senses=[
                    _alt_sense("talk to you later", "alt-of", "alternative")
                ],
            ),
            [],
            id="alt-of-a-phrase",
        ),
        pytest.param(
            entry(
                "baked",
                "en",
                template("inh", "en", "gem-pro", "*bakan"),
                senses=[_form_sense("bake")],
            ),
            [(INFLECTION, "en", "bake", "senses:0:form_of")],
            id="en-baked",
        ),
        pytest.param(
            entry(
                "avvertito",
                "it",
                template("der", "it", "la", "", "advertere"),
                senses=[{"glosses": ["warned"]}, _form_sense("avvertire")],
            ),
            [
                (DERIVED, "la", "advertere", "etymology_templates:0:der"),
                (INFLECTION, "it", "avvertire", "senses:1:form_of"),
            ],
            id="it-avvertito",
        ),
    ],
)
def test_form_and_alt_senses_link_their_target(
    record: WiktextractEntry, expected: list[tuple[RelType, str, str, str]]
) -> None:
    """A page of only form-of senses drops its own etymology templates."""
    fields = ("rel_type", "src.lang_code", "src.headword", "anchor")
    assert _project(record, *fields) == expected
    assert set(_project(record, "dst.headword")) <= {record.word}


def _hanja_entry(target: str) -> WiktextractEntry:
    return entry(
        "一",
        "ko",
        template("der", "ko", "ltc", "一", sc="Hant"),
        pos="character",
        senses=[
            {
                "glosses": ["hanja form of 일 (“one”)"],
                **_form_sense(target, "hanja"),
            }
        ],
    )


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        pytest.param(
            "일",
            [
                (DERIVED, ("ltc", "一"), ("ko", "一"), False),
                (ALT_FORM, ("ko", "一"), ("ko", "일"), True),
            ],
            id="ko-一",
        ),
        pytest.param(
            "룡/용",
            [
                (DERIVED, ("ltc", "一"), ("ko", "一"), False),
                (ALT_FORM, ("ko", "一"), ("ko", "룡"), True),
                (ALT_FORM, ("ko", "一"), ("ko", "용"), True),
            ],
            id="ko-龍",
        ),
        pytest.param(
            "한 일",
            [(DERIVED, ("ltc", "一"), ("ko", "一"), False)],
            id="phrase-target",
        ),
    ],
)
def test_hanja_form_of_links_the_hanja_to_its_hangul(
    target: str, expected: list[tuple[RelType, object, object, bool]]
) -> None:
    """The Hanja page keeps its own etymology and is cited on src."""
    record = _hanja_entry(target)

    fields = ("rel_type", "src.key", "dst.key", "anchor_on_src")
    assert _project(record, *fields) == expected
    alt_anchors = {
        edge.anchor for edge in _edges(record) if edge.rel_type is ALT_FORM
    }
    assert alt_anchors <= {"senses:0:form_of"}


@pytest.mark.parametrize(
    ("word", "args", "expected"),
    [
        pytest.param(
            "人造人間",
            template("ja-com", "人%造", "じん%ぞう", "人%間", "にん%げん"),
            [("人造", 1), ("人間", 2)],
            id="ja-人造人間",
        ),
        pytest.param(
            "来る",
            template("ja-com", "来", "き", "至る", "いたる", linkto1="来る"),
            [("来る", 1), ("至る", 2)],
            id="ja-来る",
        ),
        pytest.param(
            "入る",
            template(
                "ja-com",
                "這ひ",
                "はひ",
                "入る",
                "いる",
                linkto2="入る#Japanese:_iru",
            ),
            [("這ひ", 1), ("入る", 2)],
            id="ja-入る",
        ),
        pytest.param(
            "男",
            template("ja-com", "おと", "", "子", "こ", linkto="-"),
            [("子", 2)],
            id="ja-男",
        ),
        pytest.param(
            "己",
            template("ja-com", "己", "おの", "-れ"),
            [("己", 1), ("れ", 2)],
            id="ja-己",
        ),
        pytest.param(
            "ジャイアニズム",
            template(
                "ja-com",
                "ジャイアン",
                "",
                "イズム",
                linkto="w:List of Doraemon characters",
            ),
            [("イズム", 2)],
            id="ja-ジャイアニズム",
        ),
    ],
)
def test_ja_compound_links_each_piece_target(
    word: str, args: dict[str, object], expected: list[tuple[str, int]]
) -> None:
    """Terms sit at odd args; linkto overrides, unlinks, or leaves a page."""
    record = entry(word, "ja", args)

    assert _project(record, "src.headword", "piece_order") == expected
    assert set(_project(record, "rel_type", "src.lang_code")) == {
        (COMPOUND, "ja")
    }


@pytest.mark.parametrize(
    ("word", "lang_code", "args", "expected"),
    [
        pytest.param(
            "여성",
            "ko",
            template("ko-etym-sino", "女", "female", "性", "sex"),
            [(COMPOUND, "ko", "女", 1), (COMPOUND, "ko", "性", 2)],
            id="ko-여성",
        ),
        pytest.param(
            "한국어",
            "ko",
            template(
                "ko-etym-sino",
                "^한국(韓國)",
                "Korea",
                "-어(語)",
                "language",
                suffix="어 (語)",
            ),
            [(COMPOUND, "ko", "한국", 1), (COMPOUND, "ko", "-어", 2)],
            id="ko-한국어",
        ),
        pytest.param(
            "가나다라마",
            "ko",
            template(
                "ko-etym-Sino",
                *("家", "", "羅", "", "多", "", "羅", "", "馬", "horse"),
            ),
            [
                (COMPOUND, "ko", "家", 1),
                (COMPOUND, "ko", "羅", 2),
                (COMPOUND, "ko", "多", 3),
                (COMPOUND, "ko", "羅", 4),
                (COMPOUND, "ko", "馬", 5),
            ],
            id="piece-five-at-arg-nine",
        ),
        pytest.param(
            "교재",
            "ko",
            template("ko-etym-Sino", "敎材", "teaching materials"),
            [],
            id="ko-교재",
        ),
        pytest.param(
            "lâm tặc",
            "vi",
            template("vi-etym-sino", "林", "", "賊"),
            [(COMPOUND, "vi", "林", 1), (COMPOUND, "vi", "賊", 2)],
            id="vi-lâm-tặc",
        ),
        *(
            pytest.param(
                "the",
                "vi",
                template("vi-etym-sino", "紗", "", "sa", **{mode: "y"}),
                [(DERIVED, "zh", "紗", None)],
                id=f"vi-the-{mode}",
            )
            for mode in ("hv", "nat", "preMC")
        ),
    ],
)
def test_sino_template_links_each_hanja_piece(
    word: str,
    lang_code: str,
    args: dict[str, object],
    expected: list[tuple[RelType, str, str, int | None]],
) -> None:
    """One piece is the word's own spelling; a reading mode derives from zh."""
    record = entry(word, lang_code, args)

    fields = ("rel_type", "src.lang_code", "src.headword", "piece_order")
    assert _project(record, *fields) == expected


@pytest.mark.parametrize(
    ("word", "args", "expected"),
    [
        pytest.param(
            "일",
            {"1": "yb", "2": "일〯", "3": "ǐl"},
            [("okm", "일〯", None)],
            id="ko-일",
        ),
        pytest.param(
            "두릅",
            {"1": "du", "form": "둘훕"},
            [("ko-ear", "둘훕", None)],
            id="early-modern-work",
        ),
        pytest.param(
            "일곱",
            {"1": "gy", "2": "一急"},
            [("oko", "一急", "oko-lat")],
            id="late-old-work",
        ),
        pytest.param(
            "고슴도치",
            {"1": "使高麗錄", "2": "苦苫", "year": "1123"},
            [("oko", "苦苫", "oko-lat")],
            id="year-before-1300",
        ),
        pytest.param(
            "두꺼비",
            {"1": "Saseong tonghae", "2": "둗거비〮", "4": "1517"},
            [("okm", "둗거비〮", None)],
            id="year-before-1598",
        ),
        pytest.param(
            "고구마",
            {"1": "Mulmyeonggo", "2": "고금아", "4": "1824"},
            [("ko-ear", "고금아", None)],
            id="later-year",
        ),
        pytest.param(
            "어이",
            {"1": "순천김씨묘출토언간", "year": "16c", "2": "어이"},
            [("okm", "어이", None)],
            id="non-numeric-year",
        ),
        pytest.param("일", {}, [], id="no-args"),
        pytest.param("일", {"1": "yb", "3": "ǐl"}, [], id="no-form"),
        pytest.param("일", {"1": "unlisted", "2": "일〯"}, [], id="unknown-work"),
    ],
)
def test_ko_etym_native_takes_the_language_of_the_work(
    word: str,
    args: dict[str, str],
    expected: list[tuple[str, str, str | None]],
) -> None:
    """The work, or else the year, sets the form's language."""
    record = entry(word, "ko", {"name": "ko-etym-native", "args": args})

    fields = ("src.lang_code", "src.headword", "src.variety_code")
    assert _project(record, *fields) == expected
    assert set(_project(record, "rel_type")) <= {INHERITED}


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry("גבריאל", "he", template("he-rootbox", "ג־ב־ר", "א־ל")),
            [("he", "ג־ב־ר", None), ("he", "א־ל", None)],
            id="he-גבריאל",
        ),
        pytest.param(
            entry(
                "עבר", "he", template("he-rootbox", "ע־ב־ר", sense="pregnancy")
            ),
            [("he", "ע־ב־ר", "pregnancy")],
            id="he-עבר",
        ),
        pytest.param(
            entry("ܓܚܟܐ", "aii", template("aii-root", "", "ܓ ܚ ܟ")),
            [("aii", "ܓ ܚ ܟ", None)],
            id="aii-ܓܚܟܐ",
        ),
        pytest.param(
            entry("مقلاة", "ar", template("ar-rootbox", "ق ل ي", "ق ل و")),
            [("ar", "ق ل ي", None), ("ar", "ق ل و", None)],
            id="ar-مقلاة",
        ),
    ],
)
def test_root_box_links_each_root(
    record: WiktextractEntry, expected: list[tuple[str, str, str | None]]
) -> None:
    """A box's sense= is the root link's id; an empty root arg is skipped."""
    fields = ("src.lang_code", "src.headword", "src_wiktionary_id")
    assert _project(record, *fields) == expected
    assert set(_project(record, "rel_type")) == {ROOT}


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry(
                "رشد",
                "ar",
                categories=[
                    "Arabic lemmas",
                    "Arabic terms belonging to the root ر ش د",
                ],
            ),
            [("ar", "ر ش د", None, "categories:1")],
            id="ar-رشد",
        ),
        pytest.param(
            entry(
                "שבוע",
                "he",
                senses=[
                    {
                        "glosses": ["week"],
                        "categories": [
                            "Hebrew lemmas",
                            "Hebrew terms belonging to the root שׁ־ב־ע",
                        ],
                    }
                ],
            ),
            [("he", "שׁ־ב־ע", None, "senses:0:categories:1")],
            id="he-שבוע",
        ),
        pytest.param(
            entry(
                "far",
                "mt",
                categories=["Maltese terms belonging to the root f-w-r"],
            ),
            [("mt", "f-w-r", None, "categories:0")],
            id="mt-far",
        ),
        pytest.param(
            entry(
                "ܝܫܛܐ",
                "syc",
                categories=[
                    "Classical Syriac terms belonging to the root ܘ ܫ ܛ"
                ],
            ),
            [("syc", "ܘ ܫ ܛ", None, "categories:0")],
            id="syc-ܝܫܛܐ",
        ),
        pytest.param(
            entry(
                "वस्तु",
                "sa",
                categories=[
                    "Sanskrit terms belonging to the root वस्",
                    "Sanskrit terms belonging to the root वस् (dwell)",
                ],
            ),
            [
                ("sa", "वस्", None, "categories:0"),
                ("sa", "वस्", "dwell", "categories:1"),
            ],
            id="sa-वस्तु",
        ),
        pytest.param(
            entry(
                "názbąs",
                "nv",
                categories=["Navajo terms belonging to the root -BĄ́Ą́Z (roll)"],
            ),
            [("nv", "-BĄ́Ą́Z", "roll", "categories:0")],
            id="nv-názbąs",
        ),
        pytest.param(
            entry(
                "حبيب",
                "ar",
                categories=[
                    "Arabic terms belonging to the root ح ب ب",
                    "South Levantine Arabic terms belonging to the root ح ب ب",
                ],
            ),
            [("ar", "ح ب ب", None, "categories:0")],
            id="another-languages-root",
        ),
        pytest.param(
            entry(
                "rosa",
                "pi",
                categories=["Pali terms belonging to the root rus"],
            ),
            [],
            id="uncovered-language",
        ),
    ],
)
def test_root_category_links_the_root(
    record: WiktextractEntry,
    expected: list[tuple[str, str, str | None, str]],
) -> None:
    """A root box above Etymology survives only as its category."""
    fields = ("src.lang_code", "src.headword", "src_wiktionary_id", "anchor")
    assert _project(record, *fields) == expected
    assert set(_project(record, "rel_type")) <= {ROOT}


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


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        *(
            pytest.param(
                entry(
                    word,
                    lang_code,
                    template("der", lang_code, "ltc", "-"),
                    {"name": "ltc-l", "args": ltc_args},
                ),
                [(("ltc", term), "etymology_templates:0:der", None)],
                id=f"{lang_code}-{word}",
            )
            for word, lang_code, ltc_args, term in (
                ("日", "ko", {"1": "日"}, "日"),
                ("数", "ja", {"1": "數", "id": "1+2"}, "數"),
                (
                    "xã hội",
                    "vi",
                    {"1": "社會", "id": "1,1", "2": "festival"},
                    "社會",
                ),
            )
        ),
        pytest.param(
            entry(
                "一",
                "ko",
                template("der", "ko", "ltc", "一"),
                template("ltc-l", "壹"),
            ),
            [(("ltc", "一"), "etymology_templates:0:der", None)],
            id="named-term-wins",
        ),
        pytest.param(
            entry(
                "日",
                "ko",
                template("der", "ko", "ltc", "-"),
                template("okm-l", "날〮", "nál"),
            ),
            [],
            id="no-ltc-l-after",
        ),
        pytest.param(
            entry("底", "ja", template("der", "ja", "ltc", "-")),
            [],
            id="ja-底-nothing-after",
        ),
        pytest.param(
            entry(
                "日",
                "ko",
                template("der", "ko", "och", "-"),
                template("ltc-l", "日"),
            ),
            [],
            id="other-language",
        ),
    ],
)
def test_dash_middle_chinese_term_reads_the_following_ltc_l(
    record: WiktextractEntry,
    expected: list[tuple[tuple[str, str], str, str | None]],
) -> None:
    """The ltc-l's id picks a reading, not a sense, so the edge has none."""
    fields = ("src.key", "anchor", "src_wiktionary_id")
    assert _project(record, *fields) == expected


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


def _character_entry(
    lang_code: str, word: str, derived: list[str], **fields: object
) -> WiktextractEntry:
    return entry(
        word,
        lang_code,
        pos="character",
        derived=[{"word": listed} for listed in derived],
        **fields,
    )


def _contains_edges(record: WiktextractEntry) -> list[EtymEdge]:
    return [edge for edge in _edges(record) if edge.rel_type is CONTAINS]


def test_compounds_list_links_character_to_each_word_cited_on_src() -> None:
    """Real record: zh "馬" Etymology 4 lists 彼馬, 彼马, 這馬, 这马."""
    record = _character_entry(
        "zh", "馬", ["彼馬", "彼马", "這馬", "这马"], etymology_number="4"
    )

    edges = _contains_edges(record)

    assert [
        (edge.src.key, edge.src.section, edge.dst.key, edge.anchor)
        for edge in edges
    ] == [
        (("zh", "馬"), 4, ("zh", "彼馬"), "derived:0"),
        (("zh", "馬"), 4, ("zh", "彼马"), "derived:1"),
        (("zh", "馬"), 4, ("zh", "這馬"), "derived:2"),
        (("zh", "馬"), 4, ("zh", "这马"), "derived:3"),
    ]
    assert all(edge.anchor_on_src for edge in edges)


@pytest.mark.parametrize(
    ("lang_code", "word", "derived"),
    [
        pytest.param("zh", "火車", ["火車站"], id="multi-character zh"),
        pytest.param("ja", "火", ["火山"], id="ja character"),
        pytest.param("ko", "犬", ["견공"], id="ko hanja"),
    ],
)
def test_other_derived_lists_yield_no_contains_edge(
    lang_code: str, word: str, derived: list[str]
) -> None:
    """Only a zh character's list states that a word contains it."""
    assert _contains_edges(_character_entry(lang_code, word, derived)) == []
