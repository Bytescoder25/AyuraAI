-- Phase 3 schema: the Charaka Samhita corpus, ready for search.
--
--   .venv/bin/python processing/ingest.py --schema
--
-- Safe to apply twice: everything is IF NOT EXISTS, and ingest replaces rows by
-- primary key rather than appending. See phase-3-plan.md.

CREATE EXTENSION IF NOT EXISTS vector;      -- embeddings
CREATE EXTENSION IF NOT EXISTS pg_trgm;     -- fuzzy term lookup
CREATE EXTENSION IF NOT EXISTS unaccent;    -- "kuṣṭha" = "kustha"

-- ---------------------------------------------------------------- the text

-- One row per searchable piece of the book: a verse group, a piece of
-- commentary, or a note. chunk_id is derived from the content
-- ("sutrasthana_ch13_v009-011"), so it survives a rebuild of Phase 2.
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id            text PRIMARY KEY,
    chunk_type          text NOT NULL CHECK (chunk_type IN ('verse', 'commentary', 'note')),
    sthana              text NOT NULL,
    sthana_number       int  NOT NULL,
    chapter_number      int  NOT NULL,
    pada                int,                      -- quarter, only Chikitsasthana 1-2
    chapter_title       text,
    chapter_title_sanskrit text,
    verse_start         int,
    verse_end           int,
    verse_range         text,
    part_index          int,                      -- long passages are cut into parts
    part_of             int,
    section             text,
    sections            text[],
    headings            text[],
    citation            text NOT NULL,
    commentary_source   text,                     -- 'carakaonline_modern'; Chakrapani later
    english_text        text NOT NULL,
    english_alt_text    text,                     -- the second translation, verse chunks only
    sanskrit_text       text,
    transliteration     text,
    -- What is actually embedded. Tags are deliberately NOT in here: that is what
    -- makes a tag fix free (see phase-3-plan.md §1).
    embedding_text      text NOT NULL,
    embedding           vector(3072),
    embedding_model     text,
    topic_tags          text[] NOT NULL DEFAULT '{}',
    mentions            jsonb  NOT NULL DEFAULT '{}',
    -- Every term the chunk names, with the category flattened away. `mentions`
    -- keeps the categories for display; this is what retrieval filters on, so
    -- "which chunks name arsha" is one index lookup rather than a jsonb walk.
    mentions_flat       text[] NOT NULL DEFAULT '{}',
    passage_ids         text[],
    english_sources     text[],
    sanskrit_sources    text[],
    source_urls         text[],
    word_count          int,
    embedding_tokens_est int,
    source_version      text,
    search              tsvector GENERATED ALWAYS AS (
                            to_tsvector('english',
                                coalesce(english_text, '') || ' ' ||
                                coalesce(english_alt_text, '') || ' ' ||
                                coalesce(chapter_title, ''))) STORED
);

-- Columns added after the first release. CREATE TABLE IF NOT EXISTS does nothing
-- on an existing database, so every later column needs its own idempotent ALTER.
-- Keep them here, in order, and this file stays the single description of the schema.
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS mentions_flat text[] NOT NULL DEFAULT '{}';

CREATE INDEX IF NOT EXISTS chunks_place     ON chunks (sthana, chapter_number, verse_start);
CREATE INDEX IF NOT EXISTS chunks_type      ON chunks (chunk_type);
CREATE INDEX IF NOT EXISTS chunks_tags      ON chunks USING gin (topic_tags);
CREATE INDEX IF NOT EXISTS chunks_mentions  ON chunks USING gin (mentions);
CREATE INDEX IF NOT EXISTS chunks_mentioned ON chunks USING gin (mentions_flat);
CREATE INDEX IF NOT EXISTS chunks_search    ON chunks USING gin (search);
-- pgvector cannot index a 3072-dimension `vector` (limit 2000) but can index a
-- halfvec up to 4000, so the index is built on a cast. Full precision is kept in
-- the column; only the index is halved.
CREATE INDEX IF NOT EXISTS chunks_embedding ON chunks
    USING hnsw ((embedding::halfvec(3072)) halfvec_cosine_ops);

-- One row per verse (or per group the sources print together), so a reader can
-- open a single verse and so chunks can be rebuilt from the database if needed.
CREATE TABLE IF NOT EXISTS passages (
    passage_id        text PRIMARY KEY,
    sthana            text NOT NULL,
    chapter_number    int  NOT NULL,
    pada              int,
    verse_start       int  NOT NULL,
    verse_end         int  NOT NULL,
    section           text,
    english           text,
    english_alt       text,
    sanskrit          text,
    transliteration   text,
    english_source    text,
    sanskrit_source   text,
    word_count        int
);
CREATE INDEX IF NOT EXISTS passages_place ON passages (sthana, chapter_number, verse_start);

-- The colophons. Part of the book, shown when browsing a chapter, never embedded.
CREATE TABLE IF NOT EXISTS closing_lines (
    closing_line_id  text PRIMARY KEY,
    chapter_slug     text NOT NULL,
    sthana           text NOT NULL,
    sthana_number    int  NOT NULL,
    chapter_number   int  NOT NULL,
    pada             int,
    chapter_title    text,
    kind             text NOT NULL,          -- colophon | heading
    label            text,
    sanskrit         text,
    english          text,
    source           text,
    citation         text NOT NULL,
    source_version   text
);
CREATE INDEX IF NOT EXISTS closing_place ON closing_lines (sthana, chapter_number);

-- "This commentary explains that verse". kind records how we know:
--   explicit  - the commentary names the verse itself (537 of these, all verified)
--   aligned   - inferred later, only if it clears its precision bar (TODO item 1)
CREATE TABLE IF NOT EXISTS chunk_links (
    from_chunk_id  text NOT NULL REFERENCES chunks (chunk_id) ON DELETE CASCADE,
    to_chunk_id    text NOT NULL REFERENCES chunks (chunk_id) ON DELETE CASCADE,
    kind           text NOT NULL CHECK (kind IN ('explicit', 'aligned', 'cites')),
    PRIMARY KEY (from_chunk_id, to_chunk_id, kind)
);
CREATE INDEX IF NOT EXISTS links_to ON chunk_links (to_chunk_id);

-- The Ayurveda vocabulary built from the text itself: used for filters, for the
-- glossary a reader sees, and to expand a query before searching.
CREATE TABLE IF NOT EXISTS vocabulary (
    tag        text PRIMARY KEY,
    category   text NOT NULL,
    english    text,
    variants   text[] NOT NULL DEFAULT '{}',
    chunks     int,
    reviewed   boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS vocabulary_category ON vocabulary (category);
CREATE INDEX IF NOT EXISTS vocabulary_english  ON vocabulary USING gin (english gin_trgm_ops);

-- ------------------------------------------------- learning from real use
-- Built now because history that was never written cannot be recovered.

-- Every answer the system gives. Without this a complaint cannot be reproduced.
CREATE TABLE IF NOT EXISTS answers_log (
    answer_id       bigserial PRIMARY KEY,
    asked_at        timestamptz NOT NULL DEFAULT now(),
    user_ref        text,                      -- whatever identifies a session
    question        text NOT NULL,
    expanded_query  text,                      -- after synonyms were applied
    retrieved       text[] NOT NULL DEFAULT '{}',   -- chunk ids, in rank order
    scores          real[],
    answer          text,
    citations       text[],                    -- what the reader was shown
    embedding_model text,
    answer_model    text,
    latency_ms      int
);
CREATE INDEX IF NOT EXISTS answers_when ON answers_log (asked_at DESC);

-- What a user said was wrong, and what we did about it.
CREATE TABLE IF NOT EXISTS feedback (
    feedback_id   bigserial PRIMARY KEY,
    answer_id     bigint REFERENCES answers_log (answer_id) ON DELETE SET NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    verdict       text NOT NULL CHECK (verdict IN ('good', 'bad', 'unsure')),
    comment       text,
    -- Filled by triage. The seven causes from phase-4-feedback-plan.md:
    cause         text CHECK (cause IN ('retrieval_missed', 'retrieval_wrong',
                                        'model_misread', 'not_in_corpus',
                                        'needs_list_not_passage', 'translation',
                                        'user_expectation')),
    status        text NOT NULL DEFAULT 'new'
                       CHECK (status IN ('new', 'triaged', 'fixed', 'wont_fix')),
    resolution    text
);
CREATE INDEX IF NOT EXISTS feedback_status ON feedback (status, created_at DESC);

-- The commonest fix, editable without a deploy: what people type -> what the book
-- calls it. Seeded from vocabulary + the alias table, then grown from feedback.
CREATE TABLE IF NOT EXISTS synonyms (
    phrase      text PRIMARY KEY,              -- lower case, what a user types
    tag         text NOT NULL,                 -- the vocabulary term it means
    source      text NOT NULL DEFAULT 'manual',-- vocabulary | alias | feedback | manual
    added_at    timestamptz NOT NULL DEFAULT now()
);

-- Things the text genuinely does not contain. Answering "this text does not cover
-- shirodhara" is correct; inventing a paragraph about it is not.
-- People misspell. "diabetis", "hairfall", "chawanprash" must still reach the
-- right term, so the phrase column is searched by trigram similarity too.
CREATE INDEX IF NOT EXISTS synonyms_phrase_trgm ON synonyms USING gin (phrase gin_trgm_ops);

CREATE TABLE IF NOT EXISTS known_gaps (
    phrase     text PRIMARY KEY,
    note       text NOT NULL,
    related    text,
    added_at   timestamptz NOT NULL DEFAULT now()
);

-- The 500 questions, and any chunk a correct answer must have retrieved.
-- Regression test and pinned routes in one table.
-- The same question gets asked over and over, and a reference text gives the same
-- answer every time. Measured: an answer costs about $0.0009 and 6.6 seconds, and
-- almost all of that is the one model call. A cache turns the second asking into
-- a database lookup.
--
-- `question_key` is the normalised question plus a hash of the recipe - the two
-- models and the system prompt - so changing any of those orphans the old rows
-- instead of serving them. `backend/triage.py` empties the table when it adds a
-- synonym or a gap, because the whole point of that loop is that a fix shows up
-- on the next question.
CREATE TABLE IF NOT EXISTS answer_cache (
    question_key   text PRIMARY KEY,
    question       text NOT NULL,              -- as it was first asked
    answer         text NOT NULL,
    citations      text[] NOT NULL DEFAULT '{}',
    retrieved      text[] NOT NULL DEFAULT '{}',   -- chunk ids, to rebuild the passages
    matched_terms  text[] NOT NULL DEFAULT '{}',
    route          text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    last_used_at   timestamptz NOT NULL DEFAULT now(),
    hits           int NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS cache_age ON answer_cache (created_at);
CREATE INDEX IF NOT EXISTS cache_popular ON answer_cache (hits DESC);

CREATE TABLE IF NOT EXISTS golden_questions (
    question_id    bigserial PRIMARY KEY,
    question       text UNIQUE NOT NULL,
    category       text,
    must_retrieve  text[] NOT NULL DEFAULT '{}',
    note           text,
    added_at       timestamptz NOT NULL DEFAULT now(),
    last_verdict   text,                        -- yes | partly | no, from the last run
    last_checked   timestamptz
);


-- ===================================================== people, Phase 6
-- A reader needs no account to read a classical text. These exist so that one
-- who wants their history and their saved verses can have them.

CREATE TABLE IF NOT EXISTS users (
    user_id       bigserial PRIMARY KEY,
    email         text UNIQUE NOT NULL,
    -- scrypt, salted, from the standard library. The plain password is never
    -- stored, never logged, and never returned by any route.
    password_hash text NOT NULL,
    display_name  text,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz,
    is_active     boolean NOT NULL DEFAULT true
);
CREATE INDEX IF NOT EXISTS users_email ON users (lower(email));

-- One conversation. Anonymous readers keep theirs in the browser; a signed-in
-- reader keeps theirs here.
CREATE TABLE IF NOT EXISTS chat_sessions (
    session_id   bigserial PRIMARY KEY,
    session_uuid uuid UNIQUE NOT NULL DEFAULT gen_random_uuid(),
    user_id      bigint NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    title        text,                      -- taken from the first question asked
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS sessions_of_user ON chat_sessions (user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS chat_messages (
    message_id   bigserial PRIMARY KEY,
    session_id   bigint NOT NULL REFERENCES chat_sessions (session_id) ON DELETE CASCADE,
    role         text NOT NULL CHECK (role IN ('user', 'assistant')),
    content      text NOT NULL,
    -- what the answer was built from, so an old conversation can still be checked
    answer_id    bigint REFERENCES answers_log (answer_id) ON DELETE SET NULL,
    citations    text[],
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_of_session ON chat_messages (session_id, created_at);

-- Starred verses, passages and answers, with a note of one's own.
CREATE TABLE IF NOT EXISTS favorites (
    favorite_id  bigserial PRIMARY KEY,
    user_id      bigint NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    kind         text NOT NULL CHECK (kind IN ('chunk', 'answer')),
    chunk_id     text REFERENCES chunks (chunk_id) ON DELETE CASCADE,
    answer_id    bigint REFERENCES answers_log (answer_id) ON DELETE CASCADE,
    note         text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    -- the same thing cannot be starred twice
    UNIQUE (user_id, chunk_id, answer_id),
    CHECK ((kind = 'chunk' AND chunk_id IS NOT NULL)
        OR (kind = 'answer' AND answer_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS favorites_of_user ON favorites (user_id, created_at DESC);

-- answers_log was written before there were accounts; link a row to its reader
-- when there is one, so "my history" and "what the system was asked" agree.
ALTER TABLE answers_log ADD COLUMN IF NOT EXISTS user_id bigint
    REFERENCES users (user_id) ON DELETE SET NULL;
