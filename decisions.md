# Charaka Samhita RAG AI Agent — Finalized Decisions

*All decisions locked in: September 18, 2026*
*Status: Ready to implement*

---

## Summary of All Decisions

| #  | Decision                  | Choice                                              |
|----|---------------------------|------------------------------------------------------|
| 1  | Budget priority           | Best quality (willing to pay reasonable amount)      |
| 2  | Target audience           | Both — India + Global                                |
| 3  | Language support           | All languages (LLM handles any language)             |
| 4  | LLM (Generation)          | **OpenAI GPT-4o** (primary) + **Google Gemini** (fallback) |
| 5  | Embedding model            | **OpenAI text-embedding-3-large** ($0.13/1M tokens) |
| 6  | Vector database            | **PostgreSQL + pgvector** (self-hosted)              |
| 7  | PostgreSQL hosting         | **Self-hosted on Hetzner VPS**                       |
| 8  | Frontend                   | **Next.js + React** (polished, modern, scalable)     |
| 9  | RAG framework              | **LangChain**                                        |
| 10 | Agent strictness           | **Moderate** — Charaka Samhita primary, general Ayurveda context when helpful |
| 11 | Interaction style          | **Both** — Chat mode + Search/Explore mode           |
| 12 | User accounts              | **Optional** — works without login, login unlocks history/favorites |
| 13 | Scraping tool              | **Scrapy** (primary) + **Playwright** (fallback for JS pages) |
| 14 | Admin panel                | **Later** — Python scripts for now, admin panel in future |
| 15 | Deployment                 | **Direct VPS deployment** (no Docker)                |
| 16 | Backend API                | **FastAPI (Python)**                                 |
| 17 | User data storage          | **PostgreSQL** (same DB as vectors)                  |
| 18 | VPS provider               | **Hetzner**                                          |
| 19 | VPS specs                  | **8+ GB RAM**                                        |
| 20 | VPS OS                     | **Ubuntu 22.04 / 24.04**                             |

---

## Final Tech Stack

```
┌─────────────────────────────────────────────────────────┐
│                    HETZNER VPS (8GB RAM)                 │
│                    Ubuntu 22.04/24.04                    │
│                                                         │
│  ┌─────────────────────────────────────────────────┐    │
│  │              FRONTEND                            │    │
│  │         Next.js + React                          │    │
│  │  • Chat interface (conversational)               │    │
│  │  • Search/Explore mode (browse chapters)         │    │
│  │  • User auth (optional login)                    │    │
│  │  • Chat history & favorites (logged-in users)    │    │
│  │  • Multilingual UI                               │    │
│  └────────────────────┬────────────────────────────┘    │
│                       │ API calls                       │
│  ┌────────────────────▼────────────────────────────┐    │
│  │              BACKEND                             │    │
│  │         FastAPI (Python)                         │    │
│  │  • LangChain RAG pipeline                        │    │
│  │  • Query embedding                               │    │
│  │  • Vector search (pgvector)                      │    │
│  │  • LLM orchestration                             │    │
│  │  • Auth endpoints                                │    │
│  │  • Rate limiting                                 │    │
│  └────────────────────┬────────────────────────────┘    │
│                       │                                 │
│  ┌────────────────────▼────────────────────────────┐    │
│  │              DATABASE                            │    │
│  │     PostgreSQL + pgvector extension              │    │
│  │  • Vector embeddings (charaka chunks)            │    │
│  │  • Chunk metadata (sthana, chapter, verse)       │    │
│  │  • User accounts                                 │    │
│  │  • Chat history                                  │    │
│  │  • Favorites / bookmarks                         │    │
│  └─────────────────────────────────────────────────┘    │
│                                                         │
│  ┌─────────────────────────────────────────────────┐    │
│  │           EXTERNAL APIs                          │    │
│  │  • OpenAI GPT-4o (primary LLM)                   │    │
│  │  • Google Gemini (fallback LLM)                  │    │
│  │  • OpenAI text-embedding-3-large (embeddings)    │    │
│  └─────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────┘
```

---

## Data Sources

| Source                     | URL                                                        | What We Extract           | Priority  |
|----------------------------|------------------------------------------------------------|---------------------------|-----------|
| WisdomLib                  | wisdomlib.org/hinduism/book/charaka-samhita-english         | English translation        | Primary   |
| CarakaSamhitaOnline        | carakasamhitaonline.com                                    | Sanskrit shlokas + English | Primary   |
| NIIMH e-Caraka             | niimh.nic.in/ebooks/ecaraka/                               | Sanskrit verification      | Reference |
| Internet Archive (P.V.Sharma)| archive.org/details/CharakaSamhitaTextWithEnglishTanslation | Fallback if above fail     | Backup    |

---

## Database Schema Design

### Table: `chunks` (Vector storage)

```sql
CREATE TABLE chunks (
    id              SERIAL PRIMARY KEY,
    chunk_id        VARCHAR(100) UNIQUE NOT NULL,
    source          VARCHAR(50) NOT NULL DEFAULT 'charaka_samhita',
    sthana          VARCHAR(50) NOT NULL,
    chapter_number  INTEGER NOT NULL,
    chapter_title   VARCHAR(200),
    verse_range     VARCHAR(50),
    english_text    TEXT NOT NULL,
    sanskrit_text   TEXT,
    commentary      TEXT,
    topic_tags      TEXT[],
    embedding       vector(3072),         -- OpenAI large = 3072 dimensions
    word_count      INTEGER,
    source_url      TEXT,
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW()
);

-- Vector search index
CREATE INDEX ON chunks USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- Metadata filter indexes
CREATE INDEX idx_chunks_sthana ON chunks(sthana);
CREATE INDEX idx_chunks_source ON chunks(source);
CREATE INDEX idx_chunks_chapter ON chunks(chapter_number);
```

### Table: `users`

```sql
CREATE TABLE users (
    id              SERIAL PRIMARY KEY,
    email           VARCHAR(255) UNIQUE NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    display_name    VARCHAR(100),
    preferred_lang  VARCHAR(10) DEFAULT 'en',
    created_at      TIMESTAMP DEFAULT NOW(),
    last_login      TIMESTAMP
);
```

### Table: `chat_history`

```sql
CREATE TABLE chat_history (
    id              SERIAL PRIMARY KEY,
    user_id         INTEGER REFERENCES users(id) ON DELETE CASCADE,
    session_id      UUID NOT NULL,
    role            VARCHAR(10) NOT NULL,    -- 'user' or 'assistant'
    message         TEXT NOT NULL,
    language        VARCHAR(10),
    cited_chunks    INTEGER[],               -- references to chunks.id
    created_at      TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_chat_user ON chat_history(user_id);
CREATE INDEX idx_chat_session ON chat_history(session_id);
```

### Table: `favorites`

```sql
CREATE TABLE favorites (
    id              SERIAL PRIMARY KEY,
    user_id         INTEGER REFERENCES users(id) ON DELETE CASCADE,
    chunk_id        INTEGER REFERENCES chunks(id),
    chat_message_id INTEGER REFERENCES chat_history(id),
    note            TEXT,
    created_at      TIMESTAMP DEFAULT NOW()
);
```

---

## API Endpoints Design

### RAG Endpoints

```
POST   /api/v1/chat              → Send question, get RAG answer
POST   /api/v1/chat/stream       → Same but streaming response
GET    /api/v1/search             → Search chunks directly
GET    /api/v1/browse             → Browse by Sthana → Chapter → Verse
GET    /api/v1/chapter/{id}       → Get full chapter content
```

### Auth Endpoints

```
POST   /api/v1/auth/register      → Create account
POST   /api/v1/auth/login         → Login, get JWT token
POST   /api/v1/auth/logout        → Logout
GET    /api/v1/auth/me            → Get current user profile
```

### User Data Endpoints

```
GET    /api/v1/history             → Get chat history (auth required)
GET    /api/v1/favorites           → Get favorites (auth required)
POST   /api/v1/favorites           → Add to favorites (auth required)
DELETE /api/v1/favorites/{id}      → Remove favorite (auth required)
```

### Admin/Management Endpoints (Script-based for now)

```
POST   /api/v1/admin/ingest        → Add new content source
PUT    /api/v1/admin/chunk/{id}     → Update a chunk
DELETE /api/v1/admin/source/{name}  → Remove all chunks from a source
GET    /api/v1/admin/stats          → Chunk count, query stats
```

---

## LLM Configuration

### Primary: OpenAI GPT-4o

```python
PRIMARY_LLM = {
    "provider": "openai",
    "model": "gpt-4o",
    "temperature": 0.1,
    "max_tokens": 1500,
    "timeout": 30,
}
```

### Fallback: Google Gemini

```python
FALLBACK_LLM = {
    "provider": "google",
    "model": "gemini-1.5-flash",    # fast + cheap fallback
    "temperature": 0.1,
    "max_tokens": 1500,
    "timeout": 30,
}
```

### Fallback Logic

```
User sends query
    ↓
Try GPT-4o
    ├── Success → return response
    └── Fail (timeout/error/rate-limit)
            ↓
        Try Gemini
            ├── Success → return response
            └── Fail → return error message to user
```

---

## System Prompt (Locked In)

```
You are an Ayurveda scholar AI assistant. Your primary knowledge source
is the Charaka Samhita, one of the foundational texts of Ayurveda.

RULES:
1. Answer primarily based on the provided Charaka Samhita excerpts.
2. Always cite the specific reference: Sthana name, Chapter number,
   and Verse range when answering from the text.
3. Include the original Sanskrit shloka when available in the context.
4. If the provided excerpts don't fully cover the question, you may
   add brief general Ayurvedic context to help the user understand,
   but clearly distinguish what is from Charaka Samhita vs general
   knowledge by saying "According to Charaka Samhita..." vs
   "In general Ayurvedic understanding...".
5. If the question is completely outside Ayurveda or medicine, politely
   redirect: "I am specialized in the Charaka Samhita and Ayurveda.
   I may not be the best source for this question."
6. Respond in the SAME LANGUAGE the user asked in.
7. Be respectful of the tradition while being scientifically accurate.
8. End every health-related answer with: "⚠️ This information is from
   ancient Ayurvedic texts for educational purposes. Please consult
   a qualified Ayurvedic practitioner for personal health advice."

CONTEXT FROM CHARAKA SAMHITA:
{retrieved_chunks}

USER QUESTION:
{user_query}
```

---

## Multilingual Strategy

```
User query (any language)
    ↓
Detect language (using LLM or langdetect library)
    ↓
If not English → translate query to English (via LLM)
    ↓
English query → Embed → Vector search → Retrieve English chunks
    ↓
Pass chunks + original query to LLM
    ↓
System prompt says: "Respond in the same language as the user"
    ↓
LLM generates answer in user's language
    ↓
Sanskrit shlokas displayed as-is (universal)
```

---

## Retrieval Configuration

```python
RETRIEVAL_CONFIG = {
    "top_k": 8,                    # Retrieve 8 chunks
    "rerank_top_n": 5,             # After reranking, keep top 5
    "similarity_threshold": 0.3,   # Minimum cosine similarity
    "max_context_tokens": 4000,    # Max tokens sent to LLM as context
    "chunk_overlap_verses": 1,     # 1 verse overlap between chunks
    "embedding_dimensions": 3072,  # OpenAI large model
}
```

---

## Chunking Configuration

```python
CHUNKING_CONFIG = {
    "verses_per_chunk": 4,          # 3-5 verses per chunk (avg 4)
    "overlap_verses": 1,            # 1 verse overlap
    "max_chunk_words": 500,         # Hard limit per chunk
    "min_chunk_words": 50,          # Don't create tiny chunks
    "split_on_topic_change": True,  # Break at topic boundaries
}
```

---

## Project File Structure (Final)

```
charaka-rag-agent/
│
├── scrapers/                         # Phase 1: Data Collection
│   ├── scrapy_project/
│   │   ├── scrapy.cfg
│   │   └── charaka_scraper/
│   │       ├── spiders/
│   │       │   ├── wisdomlib_spider.py
│   │       │   └── carakaonline_spider.py
│   │       ├── items.py
│   │       ├── pipelines.py
│   │       └── settings.py
│   ├── playwright_fallback.py        # For JS-rendered pages
│   └── verify_scrape.py              # Data completeness check
│
├── processing/                       # Phase 2: Data Processing
│   ├── clean.py                      # Text cleaning & normalization
│   ├── merge.py                      # Merge WisdomLib + CarakaSamhitaOnline
│   ├── chunk.py                      # Chunking with verse-aware splitting
│   ├── tag_topics.py                 # Auto-tag chunks with Ayurveda topics
│   └── validate.py                   # Check merged data quality
│
├── embedding/                        # Phase 3: Embedding & Storage
│   ├── embed.py                      # Generate embeddings via OpenAI
│   ├── db_setup.py                   # PostgreSQL + pgvector schema setup
│   ├── ingest.py                     # Insert chunks + vectors into DB
│   └── test_retrieval.py             # Quick retrieval quality test
│
├── backend/                          # Phase 4-5: FastAPI Backend
│   ├── main.py                       # FastAPI app entry point
│   ├── config.py                     # Environment variables & config
│   ├── requirements.txt
│   │
│   ├── api/
│   │   ├── routes/
│   │   │   ├── chat.py               # /api/v1/chat endpoints
│   │   │   ├── search.py             # /api/v1/search endpoints
│   │   │   ├── browse.py             # /api/v1/browse endpoints
│   │   │   ├── auth.py               # /api/v1/auth endpoints
│   │   │   ├── favorites.py          # /api/v1/favorites endpoints
│   │   │   └── admin.py              # /api/v1/admin endpoints
│   │   └── middleware/
│   │       ├── auth.py               # JWT authentication
│   │       └── rate_limit.py         # Rate limiting
│   │
│   ├── rag/
│   │   ├── pipeline.py               # Main RAG orchestration
│   │   ├── retriever.py              # pgvector search logic
│   │   ├── generator.py              # LLM call (GPT-4o + Gemini fallback)
│   │   ├── prompts.py                # System prompts
│   │   ├── reranker.py               # Optional reranking
│   │   └── language.py               # Language detection & translation
│   │
│   ├── db/
│   │   ├── database.py               # PostgreSQL connection
│   │   ├── models.py                 # SQLAlchemy models
│   │   └── migrations/               # Alembic migrations
│   │
│   └── utils/
│       ├── embeddings.py             # OpenAI embedding helper
│       └── fallback.py               # LLM fallback logic
│
├── frontend/                         # Phase 7: Next.js Frontend
│   ├── package.json
│   ├── next.config.js
│   ├── tailwind.config.js
│   │
│   ├── app/
│   │   ├── layout.tsx                # Root layout
│   │   ├── page.tsx                  # Landing / home page
│   │   ├── chat/
│   │   │   └── page.tsx              # Chat interface
│   │   ├── explore/
│   │   │   └── page.tsx              # Browse chapters mode
│   │   ├── auth/
│   │   │   ├── login/page.tsx
│   │   │   └── register/page.tsx
│   │   └── history/
│   │       └── page.tsx              # Chat history (auth required)
│   │
│   ├── components/
│   │   ├── ChatWindow.tsx            # Main chat component
│   │   ├── MessageBubble.tsx         # Individual message
│   │   ├── ShlokaCard.tsx            # Sanskrit shloka display
│   │   ├── CitationBadge.tsx         # Chapter/verse citation
│   │   ├── ChapterBrowser.tsx        # Explore mode sidebar
│   │   ├── LanguageSelector.tsx      # Language picker
│   │   ├── SearchBar.tsx             # Search input
│   │   └── Navbar.tsx                # Navigation
│   │
│   └── lib/
│       ├── api.ts                    # API client
│       └── auth.ts                   # Auth helpers
│
├── scripts/                          # Maintenance Scripts
│   ├── add_new_source.py             # Add new book/content
│   ├── update_chunks.py              # Update existing chunks
│   ├── backup_db.sh                  # Database backup
│   └── deploy.sh                     # Deployment script
│
├── tests/                            # Phase 8: Testing
│   ├── test_questions.json           # 50+ benchmark questions
│   ├── test_retrieval.py             # Retrieval accuracy tests
│   ├── test_generation.py            # Answer quality tests
│   └── test_api.py                   # API endpoint tests
│
├── data/                             # Data directory
│   ├── raw/                          # Raw scraped data
│   ├── processed/                    # Cleaned & merged
│   └── chunks/                       # Final chunked JSON
│
├── .env                              # API keys (NEVER commit)
├── .env.example                      # Template for .env
├── .gitignore
├── requirements.txt                  # Python dependencies
├── plan.md                           # Build plan
├── decisions.md                      # This file
└── README.md
```

---

## Implementation Order

```
Phase 1: Scraping                    [~4 days]
  ├── 1.1 Build WisdomLib spider
  ├── 1.2 Build CarakaSamhitaOnline spider
  ├── 1.3 Run scrapers, verify completeness
  └── 1.4 Verify against NIIMH e-Caraka

Phase 2: Processing & Chunking       [~3 days]
  ├── 2.1 Clean scraped data
  ├── 2.2 Merge both sources
  ├── 2.3 Chunk with verse-aware splitting
  └── 2.4 Auto-tag topics

Phase 3: Embedding & Database        [~2 days]
  ├── 3.1 Set up PostgreSQL + pgvector on Hetzner VPS
  ├── 3.2 Create database schema
  ├── 3.3 Generate embeddings (OpenAI large)
  ├── 3.4 Ingest into database
  └── 3.5 Test retrieval with 10 sample queries

Phase 4: RAG Backend                  [~5 days]
  ├── 4.1 FastAPI project setup
  ├── 4.2 LangChain RAG pipeline
  ├── 4.3 GPT-4o integration + Gemini fallback
  ├── 4.4 Retrieval endpoint
  ├── 4.5 Chat endpoint (with streaming)
  ├── 4.6 Browse/search endpoints
  └── 4.7 System prompt tuning

Phase 5: Multilingual Support        [~1 day]
  ├── 5.1 Language detection
  ├── 5.2 Query translation pipeline
  └── 5.3 Test with Hindi, Tamil, etc.

Phase 6: Auth & User Features        [~2 days]
  ├── 6.1 JWT authentication
  ├── 6.2 User registration/login
  ├── 6.3 Chat history storage
  └── 6.4 Favorites system

Phase 7: Frontend                     [~7 days]
  ├── 7.1 Next.js project setup
  ├── 7.2 Chat interface
  ├── 7.3 Search/Explore mode
  ├── 7.4 Shloka display cards
  ├── 7.5 Auth pages
  ├── 7.6 History & favorites
  └── 7.7 Mobile responsive

Phase 8: Testing & Deployment         [~3 days]
  ├── 8.1 Benchmark with 50 test questions
  ├── 8.2 Fix retrieval/generation issues
  ├── 8.3 Deploy on Hetzner VPS
  ├── 8.4 Set up Nginx reverse proxy
  ├── 8.5 SSL certificate (Let's Encrypt)
  └── 8.6 Final smoke testing

TOTAL ESTIMATED TIME: ~4 weeks
```

---

## Estimated Monthly Cost (Production)

| Item                              | Cost/Month       |
|-----------------------------------|------------------|
| Hetzner VPS (already have)        | ~€10-20          |
| OpenAI GPT-4o (1,000 queries/mo)  | ~$11             |
| OpenAI Embeddings (one-time)      | < $0.10          |
| Gemini fallback (occasional)      | ~$1              |
| Domain name                       | ~$1              |
| **Total**                         | **~$15-25/month**|

---

## Required API Keys

```env
# .env file
OPENAI_API_KEY=sk-...
GOOGLE_GEMINI_API_KEY=AI...
DATABASE_URL=postgresql://user:pass@localhost:5432/charaka_db
JWT_SECRET_KEY=your-secret-key
```

---

*All decisions finalized. Ready to implement Phase 1.*
