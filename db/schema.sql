-- etymyriad: canonical Postgres schema.
--
-- A directed, provenance-carrying graph:
--   * term = one headword in one language (a node): a Wiktionary page's
--     language section, or a redlink known only from another page's
--     templates. A redlink is a term with no sense rows.
--   * edge = a typed relation, src -> dst meaning ancestor -> descendant.
--
-- Backtrace walks dst -> src; descendants walk src -> dst.
--
-- A section is Wiktionary's "Etymology N" number, stored on an edge end
-- or a sense only where the source states it. 0 means unspecified.
--
-- Every edge carries an anchor into the page that states it, and
-- source_ref() derives the full citation from the dataset's dump date.
-- Nothing here is unsourced, and nothing is AI-generated.

CREATE TYPE language_kind AS ENUM (
    'regular',
    'reconstructed',
    'appendix-constructed',
    'collective'
);

CREATE TABLE language (
    id   SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,  -- Wiktionary code: 'en', 'gem-pro', 'gem'
    name TEXT NOT NULL,
    kind language_kind NOT NULL
);

-- Etymology-only lects such as 'la-lat'. Wiktionary files their terms
-- under the full language, so a variety only ever labels an edge's src.
CREATE TABLE variety (
    id          SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    language_id SMALLINT NOT NULL REFERENCES language (id),
    code        TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL
);

CREATE INDEX variety_language_idx ON variety (language_id);

CREATE TABLE dataset (
    singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    dump_date DATE NOT NULL
);

CREATE TABLE term (
    id               INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    language_id      SMALLINT NOT NULL REFERENCES language (id),
    headword         TEXT NOT NULL,
    is_reconstructed BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT term_natural_key UNIQUE (language_id, headword)
);

CREATE TABLE sense (
    term_id        INTEGER NOT NULL REFERENCES term (id),
    section        SMALLINT NOT NULL DEFAULT 0,
    part_of_speech TEXT,
    gloss          TEXT,
    tags           TEXT[] NOT NULL DEFAULT '{}'
);

CREATE INDEX sense_term_idx ON sense (term_id);

-- Wiktionary's etymology prose for one section, verbatim; a section
-- with no prose has no row. An unnumbered page can state several
-- etymologies under section 0, so a section may hold several rows.
CREATE TABLE etymology (
    term_id INTEGER  NOT NULL REFERENCES term (id),
    section SMALLINT NOT NULL,
    text    TEXT     NOT NULL
);

CREATE INDEX etymology_term_idx ON etymology (term_id);

-- Wiktionary's entry-level categories, for lemma entries only. Names
-- are stored once; term_category joins them to terms.
CREATE TABLE category (
    id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE term_category (
    term_id     INTEGER NOT NULL REFERENCES term (id),
    category_id INTEGER NOT NULL REFERENCES category (id),
    PRIMARY KEY (category_id, term_id)
);

CREATE INDEX term_category_term_idx ON term_category (term_id);

-- Mirrors the relations Wiktionary encodes in its etymology templates.
CREATE TYPE edge_type AS ENUM (
    'inherited',              -- {{inh}}
    'borrowed',               -- {{bor}}
    'learned_borrowing',      -- {{lbor}}
    'semi_learned_borrowing', -- {{slbor}}
    'derived',                -- {{der}}
    'root',                   -- {{root}}
    'affix',                  -- {{af}}, {{prefix}}, {{suffix}}
    'compound',               -- {{com}}
    'calque',                 -- {{cal}}
    'mention',                -- {{m}}, excluded from tree walks
    'surface_analysis',       -- {{surf}}
    'inflection',             -- lemma -> a cited inflected form
    'blend',                  -- {{blend}}
    'shortening',             -- {{clipping}}, {{back-formation}}, ...
    'univerbation',           -- {{univerbation}}
    'influence',              -- etymon :influence
    'reduplication',          -- etymon :redup
    'metathesis',             -- etymon :metathesis
    'transliteration',        -- etymon :translit
    'semantic_loan',          -- {{semantic loan}}
    'alt_form',               -- senses[].alt_of
    'contains'                -- a zh character's Compounds list
);

CREATE TABLE edge (
    src_term_id    INTEGER   NOT NULL REFERENCES term (id),
    src_section    SMALLINT  NOT NULL DEFAULT 0,
    dst_term_id    INTEGER   NOT NULL REFERENCES term (id),
    dst_section    SMALLINT  NOT NULL DEFAULT 0,
    rel_type       edge_type NOT NULL,
    src_variety_id SMALLINT  REFERENCES variety (id),
    anchor         TEXT      NOT NULL,  -- e.g. 'etymology_templates:0:af'
    -- The page stating the edge: the dst's, or the src's when true (a
    -- Hanja page names its Hangul word, and a zh character's Compounds
    -- list names the words written with it). Hanja rule copy; see
    -- etl/src/etymyriad/normalize/scripts/cjk.py for the others.
    anchor_on_src  BOOLEAN   NOT NULL DEFAULT FALSE,
    piece_order    SMALLINT,            -- 1-based morpheme position
    CONSTRAINT edge_pkey PRIMARY KEY
        (src_term_id, dst_term_id, dst_section, rel_type, src_section),
    -- Tree nodes are terms, so a same-term edge would make a node its
    -- own parent.
    CONSTRAINT edge_no_self_loop CHECK (src_term_id <> dst_term_id)
);

CREATE INDEX edge_dst_idx ON edge (dst_term_id, dst_section);

CREATE TYPE relation_kind AS ENUM (
    'synonym',
    'antonym',
    'hypernym',
    'hyponym',
    'meronym',
    'holonym',
    'related',
    'coordinate_term'
);

-- A cited link from one word to another of its language, listed on the
-- src's page. Tree walks never read it, so it does not make a term
-- pickable. A listed word with no page is a redlink term.
CREATE TABLE relation (
    src_term_id INTEGER       NOT NULL REFERENCES term (id),
    src_section SMALLINT      NOT NULL DEFAULT 0,
    dst_term_id INTEGER       NOT NULL REFERENCES term (id),
    kind        relation_kind NOT NULL,
    anchor      TEXT          NOT NULL,  -- e.g. 'senses:2:antonyms:1'
    CONSTRAINT relation_pkey PRIMARY KEY
        (src_term_id, src_section, dst_term_id, kind),
    CONSTRAINT relation_no_self_loop CHECK (src_term_id <> dst_term_id)
);

-- Terms the random-word button may land on: a real entry with at least
-- one non-mention edge. Built once per load, after the edges.
-- pick_rank numbers the rows 1..N in (language_id, term_id) order with
-- no gaps, so a uniform random rank is a uniform random term, and each
-- language's ranks form one contiguous range.
CREATE TABLE pickable_term (
    term_id     INTEGER PRIMARY KEY REFERENCES term (id),
    language_id SMALLINT NOT NULL REFERENCES language (id),
    pick_rank   INTEGER NOT NULL UNIQUE
);

-- Ranks follow term_id within a language, so a language's first and
-- last rank come from this index alone.
CREATE INDEX pickable_term_language_idx
    ON pickable_term (language_id, term_id) INCLUDE (pick_rank);

-- The one place the citation format lives. to_char, not a cast, so the
-- session's DateStyle can't change it. An anchor's template index counts
-- within one section, so a nonzero section is part of the citation.
CREATE FUNCTION source_ref(
    lang_code TEXT, headword TEXT, anchor TEXT DEFAULT NULL,
    section INTEGER DEFAULT 0
) RETURNS TEXT
LANGUAGE sql STABLE
AS $$
    SELECT 'wiktionary:' || to_char(dump_date, 'YYYY-MM-DD') || ':'
           || lang_code || ':' || headword
           || CASE WHEN section > 0 THEN ':' || section ELSE '' END
           || COALESCE('#' || anchor, '')
    FROM dataset
$$;
