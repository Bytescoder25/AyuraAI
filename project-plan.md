# Charaka Samhita RAG AI Agent — Detailed Project Plan

*Created: September 18, 2026*
*Status: All decisions finalized — Ready to implement*

---

## Table of Contents

1. Project Overview
2. Architecture & Tech Stack
3. Phase 1 — Data Collection (Scraping)
4. Phase 2 — Data Processing & Chunking
5. Phase 3 — Embedding & Database Setup
6. Phase 4 — RAG Backend (FastAPI + LangChain)
7. Phase 5 — Multilingual Support
8. Phase 6 — Authentication & User Features
9. Phase 7 — Frontend (Next.js + React)
10. Phase 8 — Testing & Quality Assurance
11. Phase 9 — Deployment on Hostinger VPS
12. Phase 10 — Future Enhancements & Content Updates
13. Cost Estimation
14. Risk & Mitigation
15. File Structure Reference

---

## 1. Project Overview

### 1.1 What We Are Building

An AI-powered question-answering agent grounded in the Charaka Samhita, the foundational text of Ayurveda (Indian traditional medicine). The agent uses Retrieval-Augmented Generation (RAG) to provide accurate, cited answers strictly from the text, with the ability to respond in any language.

### 1.2 Core Features

- Ask questions about Ayurveda and get answers grounded in the Charaka Samhita
- Every answer includes citations (Sthana, Chapter, Verse number)
- Original Sanskrit shlokas displayed alongside English translations
- Chat mode (conversational) and Explore mode (browse chapters)
- Multilingual — user can ask in any language, agent responds in the same language
- Optional user accounts with chat history and favorites
- Updatable knowledge base — new books and sources can be added anytime

### 1.3 Target Audience

- Ayurveda students and scholars (India)
- Ayurvedic practitioners and clinicians
- Researchers and academics
- Health-conscious individuals interested in Ayurveda (Global)
- Anyone curious about traditional Indian medicine

### 1.4 The Charaka Samhita Structure

The book contains 8 Sthanas (sections) with 120 chapters total:

| #  | Sthana (Section)     | Chapters | Focus Area                          |
|----|----------------------|----------|--------------------------------------|
| 1  | Sutrasthana          | 30       | General principles of Ayurveda       |
| 2  | Nidanasthana         | 8        | Pathology & disease diagnosis        |
| 3  | Vimanasthana         | 8        | Specific determination & training    |
| 4  | Sharirasthana        | 8        | Anatomy & human body                 |
| 5  | Indriyasthana        | 12       | Sensory organs & prognosis           |
| 6  | Chikitsasthana       | 30       | Therapeutics & treatment             |
| 7  | Kalpasthana          | 12       | Pharmaceutics & formulations         |
| 8  | Siddhisthana         | 12       | Success in treatment & Panchakarma   |

---

## 2. Architecture & Tech Stack

### 2.1 System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         USER (Browser)                          │
│                   Any language, any device                       │
└──────────────────────────┬──────────────────────────────────────┘
                           │ HTTPS
┌──────────────────────────▼──────────────────────────────────────┐
│                      NGINX (Reverse Proxy)                      │
│               SSL Termination (Let's Encrypt)                   │
│          Port 80/443 → frontend:3000 / api:8000                 │
└──────────┬───────────────────────────────────┬──────────────────┘
           │                                   │
┌──────────▼──────────┐             ┌──────────▼──────────────────┐
│   NEXT.JS FRONTEND  │             │     FASTAPI BACKEND         │
│   (Port 3000)       │  API calls  │     (Port 8000)             │
│                     │────────────→│                             │
│ • Chat Interface    │             │ • LangChain RAG Pipeline    │
│ • Explore/Browse    │             │ • Query Processing          │
│ • Auth Pages        │             │ • Vector Search (pgvector)  │
│ • History/Favorites │             │ • LLM Orchestration         │
│ • Language Selector │             │ • Auth (JWT)                │
│ • Mobile Responsive │             │ • Rate Limiting             │
└─────────────────────┘             └──────────┬──────────────────┘
                                               │
                          ┌────────────────────┼────────────────────┐
                          │                    │                    │
               ┌──────────▼──────┐  ┌──────────▼─────┐  ┌─────────▼────────┐
               │  POSTGRESQL     │  │  OPENAI API    │  │  GOOGLE GEMINI   │
               │  + pgvector     │  │  (Primary)     │  │  (Fallback)      │
               │                 │  │                │  │                  │
               │ • Chunk vectors │  │ • GPT-4o       │  │ • Gemini Flash   │
               │ • Metadata      │  │ • Embeddings   │  │                  │
               │ • Users         │  │   (large)      │  │                  │
               │ • Chat history  │  │                │  │                  │
               │ • Favorites     │  │                │  │                  │
               └─────────────────┘  └────────────────┘  └──────────────────┘
```

### 2.2 Complete Tech Stack

| Layer              | Technology                              | Version   |
|--------------------|-----------------------------------------|-----------|
| **Server**         | Hetzner VPS, 8GB RAM, Ubuntu 22.04/24.04 | -        |
| **Frontend**       | Next.js + React + Tailwind CSS          | Next 14+  |
| **Backend**        | FastAPI (Python)                        | 0.100+    |
| **RAG Framework**  | LangChain                               | Latest    |
| **Database**       | PostgreSQL + pgvector                   | PG 16+    |
| **ORM**            | SQLAlchemy + Alembic (migrations)       | 2.0+      |
| **Primary LLM**    | OpenAI GPT-4o                           | Latest    |
| **Fallback LLM**   | Google Gemini 1.5 Flash                 | Latest    |
| **Embeddings**     | OpenAI text-embedding-3-large (3072d)   | Latest    |
| **Auth**           | JWT (PyJWT + bcrypt)                    | -         |
| **Scraping**       | Scrapy + Playwright (fallback)          | Latest    |
| **Web Server**     | Nginx                                   | Latest    |
| **SSL**            | Let's Encrypt (Certbot)                 | -         |
| **Process Manager**| systemd (backend) + PM2 (frontend)      | -         |

### 2.3 Data Flow — What Happens When a User Asks a Question

```
Step 1: User types "What does Charaka say about insomnia?" (in any language)
    │
Step 2: Frontend sends POST /api/v1/chat with { message, session_id, language }
    │
Step 3: Backend receives query
    │   ├── Detect language (e.g., Hindi, English, Tamil)
    │   └── If not English → translate to English internally using LLM
    │
Step 4: Embed the English query using OpenAI text-embedding-3-large
    │   └── Returns a 3072-dimension vector
    │
Step 5: Search PostgreSQL pgvector for top 8 most similar chunks
    │   └── SQL: SELECT * FROM chunks ORDER BY embedding <=> query_vector LIMIT 8
    │
Step 6: Re-rank results, keep top 5 most relevant
    │
Step 7: Build LLM prompt:
    │   ├── System prompt (with rules, citations, language instruction)
    │   ├── Retrieved chunks (English + Sanskrit + metadata)
    │   └── User's original question
    │
Step 8: Call OpenAI GPT-4o
    │   ├── Success → proceed
    │   └── Failure → fallback to Google Gemini
    │
Step 9: LLM generates answer in user's language with citations
    │
Step 10: Backend returns response to frontend
    │   ├── Answer text
    │   ├── Citations (sthana, chapter, verse)
    │   ├── Sanskrit shlokas
    │   └── Source metadata
    │
Step 11: Frontend renders the response
    │   ├── Answer in message bubble
    │   ├── Shloka cards (expandable)
    │   ├── Citation badges (clickable → links to explore mode)
    │   └── Disclaimer footer
    │
Step 12: If user is logged in → save to chat_history table
```

---

## 3. Phase 1 — Data Collection (Scraping)

**Duration:** 4-5 days
**Dependency:** None
**Output:** Raw JSON files with English + Sanskrit text for all 120 chapters

### 3.1 Source 1: WisdomLib (English Translation)

**URL:** https://www.wisdomlib.org/hinduism/book/charaka-samhita-english
**What we get:** Complete English translation, chapter by chapter, all 8 Sthanas

#### 3.1.1 Scraper Design (Scrapy Spider)

```
wisdomlib_spider.py

1. Start at the index page listing all chapters
2. Extract all chapter URLs (120 chapters across 8 Sthanas)
3. For each chapter URL:
   a. Follow the link
   b. Extract:
      - Sthana name (from breadcrumb or URL pattern)
      - Chapter number
      - Chapter title (English)
      - All verse/paragraph text on the page
      - Verse numbers (if marked in the HTML)
   c. Handle pagination (some chapters span multiple pages)
   d. Save as structured JSON
4. Rate limiting: 2-3 second delay between requests
5. Respect robots.txt
6. User-Agent: Set a descriptive, honest UA string
```

#### 3.1.2 Expected URL Pattern

```
Base: https://www.wisdomlib.org/hinduism/book/charaka-samhita-english

Chapters follow pattern like:
/d/doc627511.html  → Sutrasthana Chapter 1
/d/doc627512.html  → Sutrasthana Chapter 2
... etc.
```

#### 3.1.3 Output Format (per chapter)

```json
{
  "source": "wisdomlib",
  "sthana": "Sutrasthana",
  "sthana_number": 1,
  "chapter_number": 1,
  "chapter_title": "The Quest for Longevity (Dirgha-jivita)",
  "url": "https://www.wisdomlib.org/hinduism/book/charaka-samhita-english/d/doc627511.html",
  "scraped_at": "2026-09-18T10:30:00Z",
  "content": [
    {
      "verse_number": "1",
      "text": "Now we shall expound the chapter on 'The quest for longevity'. Thus said Lord Atreya."
    },
    {
      "verse_number": "2",
      "text": "When the sages were practicing austerities for the sake of longevity..."
    }
  ],
  "total_verses": 150,
  "word_count": 5200
}
```

#### 3.1.4 Edge Cases to Handle

- Some chapters have sub-sections within a single page
- Some verse numbers may be missing or use different formats (1.1 vs 1 vs I)
- Commentary text mixed with translation — need to separate
- HTML formatting varies between chapters (tables, lists, blockquotes)
- Multi-page chapters need pagination handling
- Some pages may have footnotes that should be captured separately

### 3.2 Source 2: CarakaSamhitaOnline (Sanskrit + English)

**URL:** https://www.carakasamhitaonline.com/
**What we get:** Sanskrit shlokas in Devanagari + English translation + Commentary

#### 3.2.1 Scraper Design

```
carakaonline_spider.py

1. This is a MediaWiki site — chapter URLs follow wiki naming
2. Start at main page, find chapter index
3. For each chapter:
   a. Navigate to the chapter wiki page
   b. Extract:
      - Sanskrit text blocks (Devanagari)
      - English translation blocks
      - Shloka numbering
      - Commentary (Chakrapani's Ayurveda Dipika) if present
      - Keywords/topics mentioned
   c. Map Sanskrit shlokas to their English translations
4. Rate limiting: 3 second delay (wiki sites are slower)
5. MediaWiki API may be available — try API first, scrape HTML as fallback
```

#### 3.2.2 Expected URL Pattern

```
Base: https://www.carakasamhitaonline.com/index.php?title=

Chapters like:
Deerghanjiviteeya_Adhyaya          → Sutrasthana Ch 1
Apamarga_Tanduliya_Adhyaya         → Sutrasthana Ch 2
... etc. (chapter names in transliterated Sanskrit)
```

#### 3.2.3 Output Format (per chapter)

```json
{
  "source": "carakasamhitaonline",
  "sthana": "Sutrasthana",
  "sthana_number": 1,
  "chapter_number": 1,
  "chapter_title_sanskrit": "Deerghanjiviteeya Adhyaya",
  "chapter_title_english": "Quest for Longevity",
  "url": "https://www.carakasamhitaonline.com/index.php?title=Deerghanjiviteeya_Adhyaya",
  "scraped_at": "2026-09-18T12:00:00Z",
  "shlokas": [
    {
      "shloka_number": "1",
      "sanskrit": "अथातो दीर्घञ्जीवितीयमध्यायं व्याख्यास्यामः ||१||",
      "transliteration": "athāto dīrghañjīvitīyam adhyāyaṃ vyākhyāsyāmaḥ",
      "english": "Now we shall expound the chapter on longevity.",
      "commentary": "Chakrapani explains that the word 'atha' signifies an auspicious beginning..."
    },
    {
      "shloka_number": "2",
      "sanskrit": "...",
      "transliteration": "...",
      "english": "...",
      "commentary": "..."
    }
  ],
  "total_shlokas": 150
}
```

#### 3.2.4 Edge Cases to Handle

- Wiki pages may have inconsistent formatting
- Some chapters may be incomplete or under development
- Sanskrit text may use different Unicode encodings
- Commentary may be in a separate section or interleaved
- Some shlokas may have multiple translations or interpretations
- Tables with drug formulations need special parsing

### 3.3 Source 3: NIIMH e-Caraka (Verification)

**URL:** https://niimh.nic.in/ebooks/ecaraka/
**Purpose:** Cross-verify Sanskrit text accuracy (NOT primary scraping source)

Use this manually or with a lightweight script to spot-check:
- Compare 10-20 random shlokas from our scraped data against NIIMH
- Verify verse numbering matches
- Check for any missing chapters

### 3.4 Source 4: Internet Archive PDF (Backup Only)

**URL:** https://archive.org/details/CharakaSamhitaTextWithEnglishTanslationP.V.Sharma
**Purpose:** Fallback if WisdomLib or CarakaSamhitaOnline are inaccessible

Only use if primary sources fail. The PDF requires:
- Download FULL TEXT or EPUB format (not PDF)
- Heavy OCR cleanup
- Manual chapter boundary detection
- Page header/footer removal

### 3.5 Scraping Verification Checklist

After scraping is complete, verify:

```
□ All 8 Sthanas scraped
□ All 120 chapters present
□ Chapter count per Sthana matches expected:
    □ Sutrasthana: 30 chapters
    □ Nidanasthana: 8 chapters
    □ Vimanasthana: 8 chapters
    □ Sharirasthana: 8 chapters
    □ Indriyasthana: 12 chapters
    □ Chikitsasthana: 30 chapters
    □ Kalpasthana: 12 chapters
    □ Siddhisthana: 12 chapters
□ No empty chapters (all have content)
□ Sanskrit text present for at least 90% of shlokas
□ English text present for 100% of chapters
□ No HTML artifacts in text
□ Unicode normalized for Devanagari
□ Verse numbers are sequential and consistent
□ Total word count is reasonable (300K-500K words expected)
```

### 3.6 Scrapy Project Configuration

```python
# settings.py key configurations
BOT_NAME = "charaka_scraper"
ROBOTSTXT_OBEY = True
DOWNLOAD_DELAY = 3                    # 3 seconds between requests
CONCURRENT_REQUESTS = 1               # One at a time (polite)
AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 2
AUTOTHROTTLE_MAX_DELAY = 10
USER_AGENT = "CharakaSamhitaRAGBot/1.0 (+educational-project)"

FEEDS = {
    "data/raw/wisdomlib/%(name)s.json": {
        "format": "json",
        "encoding": "utf-8",
    }
}

ITEM_PIPELINES = {
    "charaka_scraper.pipelines.CleanTextPipeline": 100,
    "charaka_scraper.pipelines.ValidateDataPipeline": 200,
    "charaka_scraper.pipelines.SaveJsonPipeline": 300,
}
```

### 3.7 Phase 1 Deliverables

```
data/
├── raw/
│   ├── wisdomlib/
│   │   ├── sutrasthana_ch01.json
│   │   ├── sutrasthana_ch02.json
│   │   ├── ... (30 files)
│   │   ├── nidanasthana_ch01.json
│   │   ├── ... (8 files)
│   │   └── siddhisthana_ch12.json    ← Total: 120 JSON files
│   │
│   └── carakaonline/
│       ├── sutrasthana_ch01.json
│       ├── sutrasthana_ch02.json
│       ├── ... (30 files)
│       └── siddhisthana_ch12.json    ← Total: 120 JSON files
│
└── scraping_report.json              ← Summary of what was scraped
```

---

## 4. Phase 2 — Data Processing & Chunking

**Duration:** 3-4 days
**Dependency:** Phase 1 complete
**Output:** Final chunked JSON ready for embedding

### 4.1 Step 1: Clean the Scraped Data

#### 4.1.1 Text Cleaning Pipeline

```python
# clean.py — operations in order

1. Remove HTML tags and entities (&amp; → &, &nbsp; → space, etc.)
2. Remove navigation text, breadcrumbs, sidebar content
3. Remove footnote markers ([1], [2], etc.) but keep footnote text
4. Normalize whitespace (multiple spaces → single, strip leading/trailing)
5. Normalize Unicode for Devanagari (NFC normalization)
6. Fix common OCR/encoding issues:
   - 'ś' vs 'sh' standardization
   - Devanagari conjunct character fixes
   - Smart quotes → straight quotes
7. Remove page numbers and running headers (if from PDF fallback)
8. Standardize verse number format: "X.Y" (e.g., "1.15" not "I.xv" or "15")
9. Trim empty lines and normalize paragraph breaks
10. Validate: no chunk should be empty after cleaning
```

#### 4.1.2 Sanskrit Text Specific Cleaning

```
- Ensure consistent Devanagari encoding (UTF-8, NFC normalized)
- Fix broken aksharas (characters split across HTML elements)
- Standardize danda (।) and double danda (॥) usage
- Remove verse-end markers if duplicated
- Preserve anusvara (ं) and visarga (ः) correctly
- Validate: every Sanskrit block should be valid Devanagari
```

### 4.2 Step 2: Merge Both Sources

#### 4.2.1 Merging Strategy

```
For each of the 120 chapters:
  1. Load WisdomLib JSON (English translation)
  2. Load CarakaSamhitaOnline JSON (Sanskrit + English + Commentary)
  3. Match verses by shloka number
  4. Create merged record:
     - English: prefer CarakaSamhitaOnline if both have it (more scholarly)
     - Sanskrit: from CarakaSamhitaOnline
     - Commentary: from CarakaSamhitaOnline if available
     - If verse exists in one source but not the other: keep it, mark source
  5. Log all mismatches and unmatched verses
```

#### 4.2.2 Merge Output Format (per chapter)

```json
{
  "sthana": "Sutrasthana",
  "sthana_number": 1,
  "chapter_number": 1,
  "chapter_title_english": "The Quest for Longevity",
  "chapter_title_sanskrit": "Deerghanjiviteeya Adhyaya",
  "total_verses": 150,
  "verses": [
    {
      "verse_number": "1.1",
      "sanskrit": "अथातो दीर्घञ्जीवितीयमध्यायं व्याख्यास्यामः ||१||",
      "transliteration": "athāto dīrghañjīvitīyam adhyāyaṃ vyākhyāsyāmaḥ",
      "english": "Now we shall expound the chapter on longevity.",
      "commentary": "Chakrapani explains...",
      "english_source": "carakasamhitaonline",
      "sanskrit_source": "carakasamhitaonline"
    }
  ],
  "merge_stats": {
    "matched_verses": 148,
    "wisdomlib_only": 2,
    "carakaonline_only": 0,
    "conflicts": 1
  }
}
```

#### 4.2.3 Conflict Resolution Rules

| Situation | Resolution |
|-----------|------------|
| Both have English, text differs | Prefer CarakaSamhitaOnline (more scholarly), keep both |
| Only WisdomLib has English | Use WisdomLib |
| Only CarakaSamhitaOnline has English | Use CarakaSamhitaOnline |
| Verse numbering differs | Prefer CarakaSamhitaOnline numbering |
| Sanskrit missing from CarakaSamhitaOnline | Try NIIMH e-Caraka as fallback |
| Commentary available | Always include (valuable context) |

### 4.3 Step 3: Chunking

#### 4.3.1 Chunking Configuration

```python
CHUNKING_CONFIG = {
    "verses_per_chunk": 4,          # Group 3-5 verses (target 4)
    "overlap_verses": 1,            # 1 verse overlap between chunks
    "max_chunk_words": 500,         # Hard upper limit
    "min_chunk_words": 50,          # Don't create tiny chunks
    "split_on_topic_change": True,  # Break at topic boundaries
    "include_chapter_context": True # Add chapter title to each chunk
}
```

#### 4.3.2 Chunking Algorithm

```
For each chapter:
  1. Load merged verses
  2. Group verses into initial chunks of 4:
     [v1-v4], [v4-v8], [v8-v12], ...  (1 verse overlap)
  3. Check word count:
     - If chunk > 500 words → split at nearest verse boundary
     - If chunk < 50 words → merge with adjacent chunk
  4. Topic boundary detection:
     - If verse N and verse N+1 discuss clearly different topics
       (e.g., diet → herbs), break the chunk here even if < 4 verses
     - Use LLM to detect topic changes (batch process, cheap with GPT-4o-mini)
  5. Add context prefix to each chunk:
     "Charaka Samhita, {Sthana}, Chapter {N}: {Title} — Verses {X}-{Y}"
  6. Generate chunk_id: "{sthana}_ch{N}_v{X}-{Y}"
```

#### 4.3.3 Chunk Output Format

```json
{
  "chunk_id": "sutrasthana_ch01_v001-004",
  "sthana": "Sutrasthana",
  "sthana_number": 1,
  "chapter_number": 1,
  "chapter_title": "The Quest for Longevity",
  "verse_range": "1-4",
  "verse_start": 1,
  "verse_end": 4,

  "english_text": "Charaka Samhita, Sutrasthana, Chapter 1: The Quest for Longevity — Verses 1-4.\n\nNow we shall expound the chapter on longevity. Thus said Lord Atreya. When the sages were practicing austerities...",

  "sanskrit_text": "अथातो दीर्घञ्जीवितीयमध्यायं व्याख्यास्यामः ||१||\n...",

  "commentary": "Chakrapani explains that...",

  "topic_tags": ["longevity", "origin of ayurveda", "sages", "atreya"],

  "source": "charaka_samhita",
  "word_count": 280,
  "language": "english"
}
```

### 4.4 Step 4: Auto-Tag Topics

Use GPT-4o-mini (cheap, batch mode at 50% discount) to tag each chunk:

```python
# tag_topics.py

TAGGING_PROMPT = """
Analyze this Ayurvedic text from the Charaka Samhita and return a JSON array
of 3-8 topic tags. Use standard Ayurvedic terminology.

Categories to consider:
- Dosha: vata, pitta, kapha, tridosha
- Body systems: digestive, respiratory, nervous, circulatory, reproductive
- Treatments: diet, herbs, panchakarma, lifestyle, yoga, meditation
- Diseases: fever, diarrhea, skin diseases, respiratory disorders, etc.
- Concepts: rasa, dhatu, mala, agni, ojas, srotas, prakriti
- Herbs/drugs: ashwagandha, guduchi, haritaki, amalaki, etc.
- Chapters: dinacharya, ritucharya, rasayana, vajikarana

Text: {chunk_english_text}

Return ONLY a JSON array of lowercase tags. Example: ["vata", "digestive", "herbs", "ginger"]
"""
```

### 4.5 Phase 2 Deliverables

```
data/
├── processed/
│   ├── merged/
│   │   ├── sutrasthana_ch01_merged.json
│   │   ├── ... (120 files)
│   │   └── siddhisthana_ch12_merged.json
│   │
│   ├── chunks/
│   │   └── all_chunks.json           ← All chunks in one file
│   │
│   └── reports/
│       ├── merge_report.json          ← Merge stats and conflicts
│       ├── chunk_stats.json           ← Chunk count, size distribution
│       └── topic_tags_summary.json    ← Tag frequency distribution
```

**Expected numbers:**
- Total chapters: 120
- Total verses: ~8,000 - 12,000
- Total chunks: ~2,000 - 3,000 (at 4 verses per chunk)
- Average chunk size: ~200-400 words

---

## 5. Phase 3 — Embedding & Database Setup

**Duration:** 2 days
**Dependency:** Phase 2 complete
**Output:** PostgreSQL database with all chunks embedded and searchable

### 5.1 PostgreSQL + pgvector Setup on Hetzner VPS

#### 5.1.1 Installation

```bash
# Install PostgreSQL 16
sudo apt update
sudo apt install postgresql-16 postgresql-contrib-16

# Install pgvector extension
sudo apt install postgresql-16-pgvector

# Enable extension in database
sudo -u postgres psql -c "CREATE DATABASE charaka_db;"
sudo -u postgres psql -d charaka_db -c "CREATE EXTENSION vector;"
```

#### 5.1.2 Database Configuration (for 8GB RAM VPS)

```ini
# /etc/postgresql/16/main/postgresql.conf

shared_buffers = 2GB              # 25% of RAM
effective_cache_size = 6GB        # 75% of RAM
maintenance_work_mem = 512MB
work_mem = 64MB
max_connections = 100

# pgvector specific
ivfflat_probes = 10               # Higher = more accurate, slower
```

### 5.2 Complete Database Schema

```sql
-- Enable pgvector
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================
-- CHUNKS TABLE (Core knowledge base)
-- ============================================
CREATE TABLE chunks (
    id              SERIAL PRIMARY KEY,
    chunk_id        VARCHAR(100) UNIQUE NOT NULL,

    -- Source identification
    source          VARCHAR(50) NOT NULL DEFAULT 'charaka_samhita',
    source_version  VARCHAR(20) DEFAULT 'v1.0',

    -- Location in the text
    sthana          VARCHAR(50) NOT NULL,
    sthana_number   INTEGER NOT NULL,
    chapter_number  INTEGER NOT NULL,
    chapter_title   VARCHAR(200),
    verse_range     VARCHAR(50),
    verse_start     INTEGER,
    verse_end       INTEGER,

    -- Content
    english_text    TEXT NOT NULL,
    sanskrit_text   TEXT,
    commentary      TEXT,
    topic_tags      TEXT[],

    -- Embedding vector (OpenAI large = 3072 dimensions)
    embedding       vector(3072),

    -- Metadata
    word_count      INTEGER,
    language        VARCHAR(10) DEFAULT 'english',
    source_url      TEXT,
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW()
);

-- Vector similarity search index (IVFFlat — good balance of speed/accuracy)
CREATE INDEX idx_chunks_embedding ON chunks
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- Metadata indexes for filtered search
CREATE INDEX idx_chunks_source ON chunks(source);
CREATE INDEX idx_chunks_sthana ON chunks(sthana);
CREATE INDEX idx_chunks_chapter ON chunks(sthana, chapter_number);
CREATE INDEX idx_chunks_tags ON chunks USING GIN(topic_tags);

-- ============================================
-- USERS TABLE
-- ============================================
CREATE TABLE users (
    id              SERIAL PRIMARY KEY,
    user_uuid       UUID DEFAULT uuid_generate_v4() UNIQUE NOT NULL,
    email           VARCHAR(255) UNIQUE NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    display_name    VARCHAR(100),
    preferred_lang  VARCHAR(10) DEFAULT 'en',
    is_active       BOOLEAN DEFAULT TRUE,
    created_at      TIMESTAMP DEFAULT NOW(),
    last_login      TIMESTAMP
);

CREATE INDEX idx_users_email ON users(email);

-- ============================================
-- CHAT SESSIONS TABLE
-- ============================================
CREATE TABLE chat_sessions (
    id              SERIAL PRIMARY KEY,
    session_uuid    UUID DEFAULT uuid_generate_v4() UNIQUE NOT NULL,
    user_id         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    title           VARCHAR(200),         -- Auto-generated from first message
    language        VARCHAR(10) DEFAULT 'en',
    is_anonymous    BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_sessions_user ON chat_sessions(user_id);

-- ============================================
-- CHAT MESSAGES TABLE
-- ============================================
CREATE TABLE chat_messages (
    id              SERIAL PRIMARY KEY,
    session_id      INTEGER REFERENCES chat_sessions(id) ON DELETE CASCADE,
    role            VARCHAR(10) NOT NULL CHECK (role IN ('user', 'assistant')),
    content         TEXT NOT NULL,
    language        VARCHAR(10),

    -- For assistant messages: which chunks were used
    cited_chunk_ids INTEGER[],
    model_used      VARCHAR(50),          -- 'gpt-4o' or 'gemini-1.5-flash'
    tokens_used     INTEGER,

    created_at      TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_messages_session ON chat_messages(session_id);

-- ============================================
-- FAVORITES TABLE
-- ============================================
CREATE TABLE favorites (
    id              SERIAL PRIMARY KEY,
    user_id         INTEGER REFERENCES users(id) ON DELETE CASCADE,
    favorite_type   VARCHAR(20) NOT NULL CHECK (favorite_type IN ('chunk', 'message')),
    chunk_id        INTEGER REFERENCES chunks(id) ON DELETE CASCADE,
    message_id      INTEGER REFERENCES chat_messages(id) ON DELETE CASCADE,
    note            TEXT,
    created_at      TIMESTAMP DEFAULT NOW(),

    CONSTRAINT fav_has_target CHECK (
        (chunk_id IS NOT NULL AND message_id IS NULL) OR
        (chunk_id IS NULL AND message_id IS NOT NULL)
    )
);

CREATE INDEX idx_favorites_user ON favorites(user_id);

-- ============================================
-- QUERY LOGS TABLE (for analytics, optional)
-- ============================================
CREATE TABLE query_logs (
    id              SERIAL PRIMARY KEY,
    query_text      TEXT NOT NULL,
    query_language  VARCHAR(10),
    translated_query TEXT,
    chunks_retrieved INTEGER[],
    response_time_ms INTEGER,
    model_used      VARCHAR(50),
    user_id         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at      TIMESTAMP DEFAULT NOW()
);
```

### 5.3 Embedding Generation

#### 5.3.1 Embedding Script

```python
# embed.py — pseudocode

import openai
from tqdm import tqdm

EMBEDDING_MODEL = "text-embedding-3-large"
BATCH_SIZE = 100  # OpenAI allows up to 2048 inputs per request

def generate_embeddings(chunks: list[dict]) -> list[dict]:
    """Embed all chunks using OpenAI text-embedding-3-large."""

    for batch in batched(chunks, BATCH_SIZE):
        texts = [chunk["english_text"] for chunk in batch]

        response = openai.embeddings.create(
            model=EMBEDDING_MODEL,
            input=texts
        )

        for chunk, embedding_data in zip(batch, response.data):
            chunk["embedding"] = embedding_data.embedding  # 3072-dim vector

    return chunks
```

#### 5.3.2 Cost Estimate

```
Estimated total tokens: ~700,000 tokens (full Charaka Samhita)
Model: text-embedding-3-large at $0.13 per 1M tokens
Cost: 0.7 × $0.13 = $0.091

Total one-time embedding cost: ~$0.10
```

### 5.4 Data Ingestion

```python
# ingest.py — pseudocode

def ingest_chunks_to_db(chunks: list[dict]):
    """Insert all chunks with embeddings into PostgreSQL."""

    for chunk in chunks:
        db.execute("""
            INSERT INTO chunks
                (chunk_id, source, sthana, sthana_number, chapter_number,
                 chapter_title, verse_range, verse_start, verse_end,
                 english_text, sanskrit_text, commentary, topic_tags,
                 embedding, word_count, source_url)
            VALUES
                (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                 %s::vector, %s, %s)
            ON CONFLICT (chunk_id) DO UPDATE SET
                english_text = EXCLUDED.english_text,
                embedding = EXCLUDED.embedding,
                updated_at = NOW()
        """, chunk_values)
```

### 5.5 Retrieval Test

After ingestion, run 10 test queries to validate:

```python
# test_retrieval.py

TEST_QUERIES = [
    "What are the characteristics of Vata dosha?",
    "How to treat indigestion according to Charaka?",
    "What is Dinacharya?",
    "Which herbs are recommended for Pitta imbalance?",
    "What does Charaka say about sleep?",
    "How is fever classified in Charaka Samhita?",
    "What is Rasayana therapy?",
    "Explain the concept of Agni in digestion",
    "What foods should be avoided in monsoon season?",
    "How does Charaka describe the Panchakarma process?"
]

# For each query:
# 1. Embed the query
# 2. Search top 5 chunks
# 3. Print chunk_id, verse_range, similarity score
# 4. Manually verify: are these the RIGHT chunks?
```

### 5.6 Phase 3 Deliverables

```
□ PostgreSQL installed and configured on Hetzner VPS
□ pgvector extension enabled
□ All tables created with indexes
□ All chunks embedded and ingested
□ Retrieval test passed (8/10 queries return correct chunks)
□ Backup of database taken
```

---

## 6. Phase 4 — RAG Backend (FastAPI + LangChain)

**Duration:** 5-6 days
**Dependency:** Phase 3 complete
**Output:** Working API serving RAG responses

### 6.1 FastAPI Project Structure

```
backend/
├── main.py                           # App entry point
├── config.py                         # Settings & env vars
├── requirements.txt
│
├── api/
│   ├── __init__.py
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── chat.py                   # POST /api/v1/chat
│   │   ├── search.py                # GET  /api/v1/search
│   │   ├── browse.py                # GET  /api/v1/browse
│   │   ├── auth.py                  # POST /api/v1/auth/*
│   │   ├── favorites.py            # GET/POST/DELETE /api/v1/favorites
│   │   ├── history.py              # GET  /api/v1/history
│   │   └── admin.py                 # POST /api/v1/admin/* (protected)
│   │
│   ├── middleware/
│   │   ├── auth.py                  # JWT validation middleware
│   │   ├── rate_limit.py            # Rate limiting (per IP / per user)
│   │   └── cors.py                  # CORS configuration
│   │
│   └── schemas/
│       ├── chat.py                  # Request/Response models
│       ├── user.py                  # User models
│       └── common.py                # Shared models
│
├── rag/
│   ├── __init__.py
│   ├── pipeline.py                  # Main RAG orchestration
│   ├── retriever.py                 # pgvector search
│   ├── generator.py                 # LLM call with fallback
│   ├── prompts.py                   # All prompt templates
│   ├── reranker.py                  # Cross-encoder reranking (optional)
│   └── language.py                  # Language detection + translation
│
├── db/
│   ├── __init__.py
│   ├── database.py                  # Async PostgreSQL connection pool
│   ├── models.py                    # SQLAlchemy ORM models
│   └── migrations/                  # Alembic migration files
│       ├── env.py
│       ├── alembic.ini
│       └── versions/
│
├── services/
│   ├── embedding.py                 # OpenAI embedding helper
│   ├── llm.py                       # GPT-4o + Gemini client
│   ├── auth_service.py              # Password hashing, JWT
│   └── analytics.py                 # Query logging
│
└── utils/
    ├── exceptions.py                # Custom exceptions
    └── helpers.py                   # Shared utilities
```

### 6.2 Configuration

```python
# config.py

from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://user:pass@localhost:5432/charaka_db"

    # OpenAI (Primary)
    OPENAI_API_KEY: str
    OPENAI_MODEL: str = "gpt-4o"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-large"
    EMBEDDING_DIMENSIONS: int = 3072

    # Google Gemini (Fallback)
    GEMINI_API_KEY: str
    GEMINI_MODEL: str = "gemini-1.5-flash"

    # LLM Settings
    LLM_TEMPERATURE: float = 0.1
    LLM_MAX_TOKENS: int = 1500
    LLM_TIMEOUT: int = 30

    # RAG Settings
    RETRIEVAL_TOP_K: int = 8
    RERANK_TOP_N: int = 5
    SIMILARITY_THRESHOLD: float = 0.3
    MAX_CONTEXT_TOKENS: int = 4000

    # Auth
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRY_HOURS: int = 24

    # Rate Limiting
    RATE_LIMIT_ANONYMOUS: int = 20      # queries per hour
    RATE_LIMIT_AUTHENTICATED: int = 100  # queries per hour

    class Config:
        env_file = ".env"
```

### 6.3 RAG Pipeline (Core Logic)

```python
# rag/pipeline.py — pseudocode

class CharakaRAGPipeline:

    async def answer(self, query: str, session_id: str, user_id: int = None) -> dict:
        """Main RAG pipeline — query → retrieve → generate → respond."""

        # Step 1: Detect language
        detected_lang = await self.language_service.detect(query)

        # Step 2: Translate to English if needed (for embedding search)
        english_query = query
        if detected_lang != "en":
            english_query = await self.language_service.translate_to_english(query)

        # Step 3: Embed the query
        query_embedding = await self.embedding_service.embed(english_query)

        # Step 4: Retrieve similar chunks from pgvector
        chunks = await self.retriever.search(
            query_embedding=query_embedding,
            top_k=settings.RETRIEVAL_TOP_K,
            threshold=settings.SIMILARITY_THRESHOLD
        )

        # Step 5: Build the prompt
        context = self.format_chunks_for_prompt(chunks)
        messages = self.prompts.build_chat_messages(
            system_prompt=self.prompts.SYSTEM_PROMPT,
            context=context,
            user_query=query,  # Original language
            chat_history=await self.get_recent_history(session_id, limit=5)
        )

        # Step 6: Call LLM (with fallback)
        response = await self.generator.generate(messages)

        # Step 7: Extract citations from response
        citations = self.extract_citations(response, chunks)

        # Step 8: Save to history (if authenticated)
        if user_id:
            await self.save_to_history(session_id, user_id, query, response, citations)

        # Step 9: Log the query
        await self.analytics.log_query(query, detected_lang, english_query, chunks, response)

        return {
            "answer": response.text,
            "language": detected_lang,
            "citations": citations,
            "sanskrit_shlokas": [c["sanskrit_text"] for c in chunks if c["sanskrit_text"]],
            "sources": [
                {
                    "sthana": c["sthana"],
                    "chapter": c["chapter_number"],
                    "chapter_title": c["chapter_title"],
                    "verses": c["verse_range"],
                    "similarity": c["similarity_score"]
                }
                for c in chunks[:5]
            ],
            "model_used": response.model,
            "session_id": session_id
        }
```

### 6.4 LLM Generator with Fallback

```python
# rag/generator.py — pseudocode

class LLMGenerator:

    async def generate(self, messages: list) -> LLMResponse:
        """Try GPT-4o first, fall back to Gemini on failure."""

        # Attempt 1: OpenAI GPT-4o
        try:
            response = await self.openai_client.chat.completions.create(
                model=settings.OPENAI_MODEL,
                messages=messages,
                temperature=settings.LLM_TEMPERATURE,
                max_tokens=settings.LLM_MAX_TOKENS,
                timeout=settings.LLM_TIMEOUT
            )
            return LLMResponse(
                text=response.choices[0].message.content,
                model="gpt-4o",
                tokens=response.usage.total_tokens
            )

        except (OpenAIError, Timeout) as e:
            logger.warning(f"GPT-4o failed: {e}. Falling back to Gemini.")

        # Attempt 2: Google Gemini
        try:
            response = await self.gemini_client.generate_content(
                contents=self.convert_to_gemini_format(messages),
                generation_config={
                    "temperature": settings.LLM_TEMPERATURE,
                    "max_output_tokens": settings.LLM_MAX_TOKENS
                }
            )
            return LLMResponse(
                text=response.text,
                model="gemini-1.5-flash",
                tokens=response.usage_metadata.total_token_count
            )

        except Exception as e:
            logger.error(f"Gemini also failed: {e}")
            raise LLMUnavailableError("Both LLM providers are unavailable.")
```

### 6.5 System Prompt

```python
# rag/prompts.py

SYSTEM_PROMPT = """
You are an Ayurveda scholar AI assistant. Your primary knowledge source
is the Charaka Samhita, one of the foundational texts of Ayurveda.

RULES:
1. Answer primarily based on the provided Charaka Samhita excerpts below.
2. Always cite the specific reference: Sthana name, Chapter number,
   and Verse range when answering from the text.
3. Include the original Sanskrit shloka when available in the context.
4. If the provided excerpts don't fully cover the question, you may
   add brief general Ayurvedic context to help the user understand,
   but clearly distinguish:
   - "According to Charaka Samhita..." (from the text)
   - "In general Ayurvedic understanding..." (general knowledge)
5. If the question is completely outside Ayurveda or medicine, politely
   say: "I am specialized in the Charaka Samhita and Ayurveda.
   I may not be the best source for this question."
6. Respond in the SAME LANGUAGE the user asked in.
7. Be respectful of the Ayurvedic tradition while being factually accurate.
8. End every health-related answer with:
   "⚠️ This information is from ancient Ayurvedic texts for educational
   purposes only. Please consult a qualified Ayurvedic practitioner
   for personal health advice."

FORMAT YOUR RESPONSE:
- Start with a clear, direct answer
- Include relevant Sanskrit shlokas in a separate section
- List specific citations at the end

CONTEXT FROM CHARAKA SAMHITA:
{context}
"""
```

### 6.6 API Endpoints Detail

#### 6.6.1 Chat Endpoint

```
POST /api/v1/chat

Request:
{
    "message": "What does Charaka say about insomnia?",
    "session_id": "uuid-optional",      // null for new session
    "language": "auto"                   // or "en", "hi", etc.
}

Response:
{
    "answer": "According to Charaka Samhita, insomnia (Anidra)...",
    "session_id": "uuid",
    "language": "en",
    "citations": [
        {
            "sthana": "Sutrasthana",
            "chapter": 21,
            "chapter_title": "Ashtauninditiya Adhyaya",
            "verses": "35-40",
            "sanskrit": "निद्रायत्तं सुखं दुःखं...",
            "relevance_score": 0.89
        }
    ],
    "model_used": "gpt-4o",
    "disclaimer": "⚠️ This information is from ancient Ayurvedic texts..."
}
```

#### 6.6.2 Search Endpoint

```
GET /api/v1/search?q=vata+dosha+treatment&sthana=Chikitsasthana&limit=10

Response:
{
    "results": [
        {
            "chunk_id": "chikitsasthana_ch28_v015-018",
            "sthana": "Chikitsasthana",
            "chapter": 28,
            "verses": "15-18",
            "english_text": "...",
            "sanskrit_text": "...",
            "similarity_score": 0.91,
            "topic_tags": ["vata", "treatment", "oil therapy"]
        }
    ],
    "total_results": 10,
    "query": "vata dosha treatment"
}
```

#### 6.6.3 Browse Endpoint

```
GET /api/v1/browse
→ Returns list of all 8 Sthanas with chapter counts

GET /api/v1/browse/sutrasthana
→ Returns list of 30 chapters in Sutrasthana

GET /api/v1/browse/sutrasthana/1
→ Returns all verses of Sutrasthana Chapter 1

GET /api/v1/browse/sutrasthana/1?verse=5
→ Returns specific verse with context
```

### 6.7 Streaming Response

```python
# For chat streaming (better UX — text appears word by word)

@router.post("/api/v1/chat/stream")
async def chat_stream(request: ChatRequest):
    async def generate():
        async for chunk in rag_pipeline.answer_stream(request.message):
            yield f"data: {json.dumps(chunk)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")
```

### 6.8 Rate Limiting

```python
# middleware/rate_limit.py

RATE_LIMITS = {
    "anonymous": {
        "queries_per_hour": 20,
        "queries_per_day": 50
    },
    "authenticated": {
        "queries_per_hour": 100,
        "queries_per_day": 500
    }
}
```

### 6.9 Phase 4 Deliverables

```
□ FastAPI app running on port 8000
□ POST /api/v1/chat returns grounded answers
□ POST /api/v1/chat/stream returns streaming responses
□ GET /api/v1/search returns relevant chunks
□ GET /api/v1/browse returns chapter structure
□ GPT-4o → Gemini fallback working
□ Rate limiting active
□ Query logging to database
□ 10 test queries all return correct, cited answers
```

---

## 7. Phase 5 — Multilingual Support

**Duration:** 1-2 days
**Dependency:** Phase 4 complete

### 7.1 Language Detection

```python
# rag/language.py

import langdetect

SUPPORTED_DISPLAY_NAMES = {
    "en": "English", "hi": "Hindi", "mr": "Marathi",
    "gu": "Gujarati", "ta": "Tamil", "te": "Telugu",
    "bn": "Bengali", "kn": "Kannada", "ml": "Malayalam",
    "pa": "Punjabi", "es": "Spanish", "fr": "French",
    "de": "German", "ja": "Japanese", "zh": "Chinese",
    # ... any language the LLM supports
}

async def detect_language(text: str) -> str:
    """Detect the language of user input."""
    try:
        detected = langdetect.detect(text)
        return detected if detected in SUPPORTED_DISPLAY_NAMES else "en"
    except:
        return "en"  # Default to English
```

### 7.2 Query Translation Pipeline

```
User query (any language)
    ↓
detect_language() → "hi" (Hindi)
    ↓
If not "en":
    translate_to_english(query) using GPT-4o-mini (cheap, fast)
    ↓
    English query used for embedding search
    ↓
Retrieved English chunks passed to GPT-4o
    ↓
System prompt says: "Respond in Hindi"
    ↓
Answer generated in Hindi with Sanskrit shlokas as-is
```

### 7.3 Translation Prompt

```python
TRANSLATION_PROMPT = """
Translate the following text to English. This is a question about
Ayurveda/traditional medicine. Preserve any Ayurvedic terms
(like dosha, Vata, Pitta, Kapha, Rasayana, etc.) in their original form.

Text: {user_query}

Translation:
"""
```

---

## 8. Phase 6 — Authentication & User Features

**Duration:** 2-3 days
**Dependency:** Phase 4 complete (can run parallel with Phase 5)

### 8.1 Authentication Flow

```
Registration:
  POST /api/v1/auth/register { email, password, display_name }
      → Hash password with bcrypt
      → Create user in DB
      → Return JWT token

Login:
  POST /api/v1/auth/login { email, password }
      → Verify password hash
      → Return JWT token (expires in 24h)

Protected routes:
  Header: Authorization: Bearer <jwt_token>
      → Middleware validates token
      → Injects user_id into request
```

### 8.2 JWT Token Structure

```json
{
  "sub": "user_uuid",
  "email": "user@example.com",
  "exp": 1726732800,
  "iat": 1726646400
}
```

### 8.3 Chat History Feature

```
- Each conversation gets a session_uuid
- Anonymous users: session stored in browser localStorage, no server history
- Logged-in users: all messages saved to chat_messages table
- Session title auto-generated from first user message using LLM:
    "What is Vata dosha?" → title: "Vata Dosha Overview"
- Users can view past sessions in /history page
- Users can continue previous conversations
```

### 8.4 Favorites Feature

```
- Logged-in users can "star" any:
  - Specific shloka/chunk (from explore mode)
  - Specific AI response (from chat)
- Optional note field for personal annotations
- Favorites page shows all starred items
- Can be organized by topic tags
```

---

## 9. Phase 7 — Frontend (Next.js + React)

**Duration:** 7-8 days
**Dependency:** Phase 4 complete (API must be working)

### 9.1 Pages & Routes

```
/                       → Landing page (hero + search bar + features)
/chat                   → Main chat interface
/chat/:sessionId        → Continue specific chat session
/explore                → Browse Charaka Samhita by chapter
/explore/:sthana        → Chapters in a specific Sthana
/explore/:sthana/:ch    → Full chapter content
/auth/login             → Login page
/auth/register          → Registration page
/history                → Chat history (auth required)
/favorites              → Saved items (auth required)
/about                  → About the project
```

### 9.2 Core Components

```
components/
├── layout/
│   ├── Navbar.tsx              → Logo, navigation, auth buttons, language picker
│   ├── Sidebar.tsx             → Chapter browser (explore mode)
│   └── Footer.tsx              → Disclaimer, links
│
├── chat/
│   ├── ChatWindow.tsx          → Main chat container
│   ├── MessageBubble.tsx       → Individual message (user or assistant)
│   ├── ChatInput.tsx           → Text input + send button
│   ├── StreamingText.tsx       → Typewriter effect for streaming
│   ├── ShlokaCard.tsx          → Expandable Sanskrit shloka display
│   ├── CitationBadge.tsx       → "Sutrasthana Ch.5 v.12-15" badge
│   ├── SourcePanel.tsx         → Slide-out panel showing retrieved sources
│   └── DisclaimerBanner.tsx    → Medical disclaimer footer
│
├── explore/
│   ├── SthanaList.tsx          → 8 Sthanas grid/list
│   ├── ChapterList.tsx         → Chapters within a Sthana
│   ├── VerseView.tsx           → Individual verse (Sanskrit + English)
│   └── ChapterReader.tsx       → Full chapter reading view
│
├── auth/
│   ├── LoginForm.tsx
│   ├── RegisterForm.tsx
│   └── AuthProvider.tsx        → Context provider for auth state
│
├── common/
│   ├── SearchBar.tsx           → Global search input
│   ├── LanguageSelector.tsx    → Dropdown for UI language
│   ├── LoadingSpinner.tsx
│   └── ErrorBoundary.tsx
│
└── landing/
    ├── Hero.tsx                → Main hero section with search
    ├── Features.tsx            → Feature cards
    └── SampleQuestions.tsx     → Clickable example questions
```

### 9.3 Key UI/UX Design Decisions

```
Color Palette:
  - Primary: Deep saffron/amber (Ayurvedic tradition)
  - Secondary: Forest green (herbs/nature)
  - Background: Warm off-white / cream
  - Text: Dark brown/charcoal
  - Accent: Gold (for citations and highlights)

Typography:
  - English text: Clean serif (like Merriweather or Lora)
  - Sanskrit (Devanagari): Noto Sans Devanagari
  - UI elements: Sans-serif (Inter or system)

Chat UI:
  - User messages: right-aligned, saffron bubble
  - Assistant messages: left-aligned, white card with subtle border
  - Sanskrit shlokas: collapsible card with golden left border
  - Citations: pill-shaped badges, clickable → jumps to explore mode
  - Streaming: text appears word by word with subtle animation

Mobile:
  - Full responsive (Tailwind breakpoints)
  - Chat input fixed at bottom
  - Explore mode: full-screen on mobile (no sidebar)
  - Swipe gestures for navigation
```

### 9.4 Chat Interface Wireframe

```
┌──────────────────────────────────────────────┐
│  🪷 Charaka Samhita AI    [Explore] [Login]  │
│  ─────────────────────────────────────────── │
│                                              │
│                                              │
│           Welcome! Ask me anything           │
│           about the Charaka Samhita          │
│                                              │
│     ┌─────────────────────────────────┐      │
│     │ "What is Vata dosha?"           │      │
│     │ "Treatment for indigestion"     │      │
│     │ "Explain Dinacharya"            │      │
│     └─────────────────────────────────┘      │
│                                              │
│                          ┌──────────────┐    │
│                          │ User message │    │
│                          └──────────────┘    │
│  ┌───────────────────────────────────────┐   │
│  │ 🪷 According to Charaka Samhita,     │   │
│  │ Vata dosha is characterized by...     │   │
│  │                                       │   │
│  │ 📜 Sanskrit:                          │   │
│  │ ┌─────────────────────────────────┐   │   │
│  │ │ रूक्षो लघुः शीतः खरः सूक्ष्मश्चलोऽनिलः │   │   │
│  │ └─────────────────────────────────┘   │   │
│  │                                       │   │
│  │ 📖 Sutrasthana Ch.1 v.12-15  ☆ Save  │   │
│  │                                       │   │
│  │ ⚠️ Educational purposes only...       │   │
│  └───────────────────────────────────────┘   │
│                                              │
│  ┌────────────────────────────────┐ [Send]   │
│  │ Ask about Ayurveda...         │           │
│  └────────────────────────────────┘          │
└──────────────────────────────────────────────┘
```

### 9.5 Explore Mode Wireframe

```
┌──────────────────────────────────────────────┐
│  🪷 Charaka Samhita AI    [Chat] [Login]     │
│  ─────────────────────────────────────────── │
│                                              │
│  ┌─── Sthanas ───┐  ┌──────────────────────┐│
│  │                │  │                      ││
│  │ ▶ Sutrasthana  │  │  Chapter 1:          ││
│  │   Nidanasthana │  │  The Quest for       ││
│  │   Vimanasthana │  │  Longevity           ││
│  │   Sharirasthana│  │                      ││
│  │   Indriyasthana│  │  Verse 1:            ││
│  │   Chikitsasthana  │  अथातो दीर्घ...       ││
│  │   Kalpasthana  │  │  "Now we shall       ││
│  │   Siddhisthana │  │   expound the        ││
│  │                │  │   chapter on          ││
│  │ ── Chapters ── │  │   longevity..."       ││
│  │  1. Quest for  │  │                      ││
│  │     Longevity  │  │  Verse 2:            ││
│  │  2. Seeds of   │  │  ...                 ││
│  │     Rough Chaff│  │                      ││
│  │  3. ...        │  │  [Ask AI about this] ││
│  │                │  │                      ││
│  └────────────────┘  └──────────────────────┘│
└──────────────────────────────────────────────┘
```

### 9.6 Phase 7 Deliverables

```
□ Landing page with hero, features, sample questions
□ Chat interface with streaming responses
□ Sanskrit shloka cards (expandable)
□ Citation badges linking to explore mode
□ Explore mode: Sthana → Chapter → Verse browsing
□ Login / Register pages
□ Chat history page (auth required)
□ Favorites page (auth required)
□ Language selector
□ Mobile responsive
□ Medical disclaimer on all health answers
□ Dark mode support (optional bonus)
```

---

## 10. Phase 8 — Testing & Quality Assurance

**Duration:** 3 days
**Dependency:** Phase 7 complete

### 10.1 Benchmark Test Set (50+ Questions)

```json
{
  "test_questions": [
    {
      "id": 1,
      "category": "dosha",
      "question": "What are the characteristics of Vata dosha?",
      "expected_sthana": "Sutrasthana",
      "expected_topics": ["vata", "dosha"],
      "language": "en"
    },
    {
      "id": 2,
      "category": "treatment",
      "question": "What does Charaka recommend for indigestion?",
      "expected_sthana": "Chikitsasthana",
      "expected_topics": ["digestion", "treatment"],
      "language": "en"
    },
    {
      "id": 3,
      "category": "hindi",
      "question": "वात दोष के लक्षण क्या हैं?",
      "expected_sthana": "Sutrasthana",
      "expected_topics": ["vata", "dosha"],
      "language": "hi"
    },
    {
      "id": 4,
      "category": "out_of_scope",
      "question": "What is the stock price of Apple?",
      "expected_behavior": "polite_refusal",
      "language": "en"
    }
  ]
}
```

### 10.2 Quality Metrics

| Metric                  | Target  | How to Measure                                |
|-------------------------|---------|-----------------------------------------------|
| Retrieval accuracy      | > 80%   | Are the right chunks retrieved? (manual check) |
| Answer faithfulness     | > 90%   | Does answer match retrieved context?           |
| Citation accuracy       | > 85%   | Are Sthana/Chapter/Verse references correct?   |
| Multilingual quality    | > 75%   | Is Hindi output natural and accurate?          |
| Refusal accuracy        | 100%    | Does agent refuse out-of-scope questions?      |
| Response time           | < 5s    | End-to-end latency                             |
| Streaming first token   | < 1s    | Time to first streamed word                    |

### 10.3 Testing Types

```
1. Unit Tests
   - Embedding generation
   - Vector search returns results
   - LLM fallback logic
   - Auth (JWT creation/validation)
   - Language detection

2. Integration Tests
   - Full RAG pipeline (query → retrieve → generate)
   - API endpoints return correct schema
   - Database reads/writes
   - Streaming responses

3. Manual QA
   - 50 benchmark questions
   - Cross-language testing (Hindi, Tamil, Marathi, etc.)
   - Edge cases (very long questions, special characters)
   - Mobile responsiveness
   - Auth flow (register, login, history, favorites)
```

---

## 11. Phase 9 — Deployment on Hetzner VPS

**Duration:** 2 days
**Dependency:** Phase 8 complete

### 11.1 Server Setup

```bash
# System setup
sudo apt update && sudo apt upgrade -y
sudo apt install nginx certbot python3-certbot-nginx -y

# Python environment
sudo apt install python3.11 python3.11-venv python3-pip -y
python3.11 -m venv /opt/charaka/venv
source /opt/charaka/venv/bin/activate

# Node.js (for Next.js)
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install nodejs -y
sudo npm install -g pm2

# PostgreSQL (already set up in Phase 3)
# Verify: sudo systemctl status postgresql
```

### 11.2 Nginx Configuration

```nginx
# /etc/nginx/sites-available/charaka

server {
    listen 80;
    server_name yourdomain.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name yourdomain.com;

    ssl_certificate /etc/letsencrypt/live/yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/yourdomain.com/privkey.pem;

    # Frontend (Next.js)
    location / {
        proxy_pass http://localhost:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_cache_bypass $http_upgrade;
    }

    # Backend API (FastAPI)
    location /api/ {
        proxy_pass http://localhost:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;

        # SSE streaming support
        proxy_set_header Connection '';
        proxy_buffering off;
        proxy_cache off;
        chunked_transfer_encoding on;
    }
}
```

### 11.3 Process Management

```bash
# FastAPI backend (systemd)
# /etc/systemd/system/charaka-api.service
[Unit]
Description=Charaka RAG API
After=network.target postgresql.service

[Service]
User=www-data
WorkingDirectory=/opt/charaka/backend
Environment="PATH=/opt/charaka/venv/bin"
EnvironmentFile=/opt/charaka/.env
ExecStart=/opt/charaka/venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
Restart=always

[Install]
WantedBy=multi-user.target

# Next.js frontend (PM2)
cd /opt/charaka/frontend
npm run build
pm2 start npm --name "charaka-frontend" -- start
pm2 save
pm2 startup
```

### 11.4 SSL Setup

```bash
sudo certbot --nginx -d yourdomain.com
# Auto-renewal is set up automatically by certbot
```

### 11.5 Deployment Script

```bash
#!/bin/bash
# scripts/deploy.sh

echo "=== Deploying Charaka RAG Agent ==="

# Pull latest code
cd /opt/charaka
git pull origin main

# Backend
cd backend
source /opt/charaka/venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
sudo systemctl restart charaka-api

# Frontend
cd ../frontend
npm install
npm run build
pm2 restart charaka-frontend

echo "=== Deployment complete ==="
```

### 11.6 Backup Strategy

```bash
# scripts/backup_db.sh — run daily via cron

#!/bin/bash
BACKUP_DIR="/opt/charaka/backups"
DATE=$(date +%Y%m%d_%H%M%S)
pg_dump charaka_db | gzip > "$BACKUP_DIR/charaka_db_$DATE.sql.gz"

# Keep only last 7 days
find $BACKUP_DIR -name "*.sql.gz" -mtime +7 -delete

# Crontab entry:
# 0 3 * * * /opt/charaka/scripts/backup_db.sh
```

---

## 12. Phase 10 — Future Enhancements & Content Updates

### 12.1 Adding New Content Sources

```python
# scripts/add_new_source.py

# Example: Adding Sushruta Samhita

1. Scrape/prepare the new text
2. Clean and chunk (same pipeline as Charaka)
3. Tag with source="sushruta_samhita"
4. Embed and ingest:

   python scripts/add_new_source.py \
       --input data/processed/sushruta_chunks.json \
       --source "sushruta_samhita" \
       --version "v1.0"

# The agent immediately starts using the new data
# No restart needed, no retraining
```

### 12.2 Future Content Roadmap

| Priority | Source                    | Type              | Effort |
|----------|---------------------------|-------------------|--------|
| 1        | Sushruta Samhita          | Full text          | 2 weeks|
| 2        | Ashtanga Hridayam         | Full text          | 2 weeks|
| 3        | Bhavaprakasha Nighantu    | Herb database      | 1 week |
| 4        | Dravyaguna textbooks      | Drug properties    | 1 week |
| 5        | Research papers (PubMed)  | Evidence-based     | Ongoing|
| 6        | Clinical notes            | Custom knowledge   | Ongoing|

### 12.3 Future Feature Ideas

```
- Admin panel for content management (upload, review, approve)
- Voice input/output (speak questions, hear answers)
- Image recognition (identify herbs from photos)
- Ayurvedic diet planner (based on Prakriti)
- Integration with Ayurvedic clinic management software
- Mobile app (React Native, sharing codebase with Next.js)
- API access for third-party developers
- Community features (discussions, Q&A forum)
- PDF export of chat conversations
- Comparative view (Charaka vs Sushruta on same topic)
```

---

## 13. Cost Estimation

### 13.1 One-Time Costs

| Item                              | Cost          |
|-----------------------------------|---------------|
| Embedding (full Charaka Samhita)  | ~$0.10        |
| Topic tagging (GPT-4o-mini batch) | ~$0.50        |
| Domain name (1 year)              | ~$12          |
| **Total one-time**                | **~$13**      |

### 13.2 Monthly Running Costs

| Item                              | Cost/Month    |
|-----------------------------------|---------------|
| Hetzner VPS (already have)        | ~€10-20       |
| OpenAI GPT-4o (1,000 queries)     | ~$11          |
| Gemini fallback (100 queries)     | ~$0.50        |
| SSL (Let's Encrypt)               | Free          |
| **Total monthly**                 | **~$15-25**   |

### 13.3 Cost at Scale

| Queries/Month | GPT-4o Cost | Gemini Fallback | Total     |
|---------------|-------------|-----------------|-----------|
| 1,000         | ~$11        | ~$0.50          | ~$15-25   |
| 5,000         | ~$55        | ~$2.50          | ~$65-80   |
| 10,000        | ~$110       | ~$5             | ~$125-140 |
| 50,000        | ~$550       | ~$25            | ~$585-600 |

At 50K+ queries/month, consider switching to GPT-4o-mini for routine questions
and reserving GPT-4o for complex queries only (hybrid approach).

---

## 14. Risk & Mitigation

| Risk                              | Likelihood | Impact | Mitigation                              |
|-----------------------------------|------------|--------|-----------------------------------------|
| WisdomLib blocks scraping         | Medium     | High   | Use Archive.org PDF as backup           |
| CarakaSamhitaOnline is incomplete | Medium     | Medium | WisdomLib has full English; Sanskrit partial OK |
| OpenAI API down                   | Low        | High   | Gemini fallback already built in        |
| Poor retrieval quality            | Medium     | High   | Reranking, query expansion, tune chunk size |
| Sanskrit text encoding issues     | High       | Low    | Unicode NFC normalization pipeline      |
| VPS runs out of memory            | Low        | Medium | PostgreSQL tuning, connection pooling   |
| LLM hallucination                 | Medium     | High   | Moderate strictness prompt, user feedback |
| Copyright concerns                | Low        | Medium | Use public domain/open access sources   |
| High API costs at scale           | Medium     | Medium | Switch to GPT-4o-mini for simple queries|
| User asks for medical diagnosis   | High       | High   | Disclaimer on every response, clear prompt rules |

---

## 15. File Structure Reference

```
charaka-rag-agent/
│
├── scrapers/                         # PHASE 1
│   ├── scrapy.cfg
│   ├── charaka_scraper/
│   │   ├── __init__.py
│   │   ├── items.py
│   │   ├── pipelines.py
│   │   ├── settings.py
│   │   └── spiders/
│   │       ├── __init__.py
│   │       ├── wisdomlib_spider.py
│   │       └── carakaonline_spider.py
│   ├── playwright_fallback.py
│   └── verify_scrape.py
│
├── processing/                       # PHASE 2
│   ├── clean.py
│   ├── merge.py
│   ├── chunk.py
│   ├── tag_topics.py
│   └── validate.py
│
├── embedding/                        # PHASE 3
│   ├── embed.py
│   ├── db_setup.sql
│   ├── ingest.py
│   └── test_retrieval.py
│
├── backend/                          # PHASE 4-6
│   ├── main.py
│   ├── config.py
│   ├── requirements.txt
│   ├── api/
│   │   ├── __init__.py
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── chat.py
│   │   │   ├── search.py
│   │   │   ├── browse.py
│   │   │   ├── auth.py
│   │   │   ├── favorites.py
│   │   │   ├── history.py
│   │   │   └── admin.py
│   │   ├── middleware/
│   │   │   ├── auth.py
│   │   │   ├── rate_limit.py
│   │   │   └── cors.py
│   │   └── schemas/
│   │       ├── chat.py
│   │       ├── user.py
│   │       └── common.py
│   ├── rag/
│   │   ├── __init__.py
│   │   ├── pipeline.py
│   │   ├── retriever.py
│   │   ├── generator.py
│   │   ├── prompts.py
│   │   ├── reranker.py
│   │   └── language.py
│   ├── db/
│   │   ├── __init__.py
│   │   ├── database.py
│   │   ├── models.py
│   │   └── migrations/
│   └── services/
│       ├── embedding.py
│       ├── llm.py
│       ├── auth_service.py
│       └── analytics.py
│
├── frontend/                         # PHASE 7
│   ├── package.json
│   ├── next.config.js
│   ├── tailwind.config.js
│   ├── tsconfig.json
│   ├── app/
│   │   ├── layout.tsx
│   │   ├── page.tsx
│   │   ├── chat/
│   │   │   └── page.tsx
│   │   ├── explore/
│   │   │   ├── page.tsx
│   │   │   └── [sthana]/
│   │   │       ├── page.tsx
│   │   │       └── [chapter]/
│   │   │           └── page.tsx
│   │   ├── auth/
│   │   │   ├── login/page.tsx
│   │   │   └── register/page.tsx
│   │   ├── history/
│   │   │   └── page.tsx
│   │   └── favorites/
│   │       └── page.tsx
│   ├── components/
│   │   ├── layout/
│   │   │   ├── Navbar.tsx
│   │   │   ├── Sidebar.tsx
│   │   │   └── Footer.tsx
│   │   ├── chat/
│   │   │   ├── ChatWindow.tsx
│   │   │   ├── MessageBubble.tsx
│   │   │   ├── ChatInput.tsx
│   │   │   ├── StreamingText.tsx
│   │   │   ├── ShlokaCard.tsx
│   │   │   ├── CitationBadge.tsx
│   │   │   ├── SourcePanel.tsx
│   │   │   └── DisclaimerBanner.tsx
│   │   ├── explore/
│   │   │   ├── SthanaList.tsx
│   │   │   ├── ChapterList.tsx
│   │   │   ├── VerseView.tsx
│   │   │   └── ChapterReader.tsx
│   │   ├── auth/
│   │   │   ├── LoginForm.tsx
│   │   │   ├── RegisterForm.tsx
│   │   │   └── AuthProvider.tsx
│   │   └── common/
│   │       ├── SearchBar.tsx
│   │       ├── LanguageSelector.tsx
│   │       ├── LoadingSpinner.tsx
│   │       └── ErrorBoundary.tsx
│   └── lib/
│       ├── api.ts
│       └── auth.ts
│
├── scripts/                          # MAINTENANCE
│   ├── add_new_source.py
│   ├── update_chunks.py
│   ├── backup_db.sh
│   └── deploy.sh
│
├── tests/                            # PHASE 8
│   ├── test_questions.json
│   ├── test_retrieval.py
│   ├── test_generation.py
│   ├── test_api.py
│   └── test_auth.py
│
├── data/                             # DATA
│   ├── raw/
│   │   ├── wisdomlib/
│   │   └── carakaonline/
│   ├── processed/
│   │   ├── merged/
│   │   └── chunks/
│   └── reports/
│
├── nginx/                            # DEPLOYMENT
│   └── charaka.conf
│
├── .env.example
├── .gitignore
├── project-plan.md                   # THIS FILE
├── decisions.md
└── README.md
```

---

## Implementation Timeline Summary

| Phase | Task                           | Duration  | Start After |
|-------|--------------------------------|-----------|-------------|
| 1     | Data Scraping                  | 4-5 days  | Day 1       |
| 2     | Processing & Chunking          | 3-4 days  | Phase 1     |
| 3     | Embedding & Database           | 2 days    | Phase 2     |
| 4     | RAG Backend (FastAPI)          | 5-6 days  | Phase 3     |
| 5     | Multilingual Support           | 1-2 days  | Phase 4     |
| 6     | Auth & User Features           | 2-3 days  | Phase 4     |
| 7     | Frontend (Next.js)             | 7-8 days  | Phase 4     |
| 8     | Testing & QA                   | 3 days    | Phase 7     |
| 9     | Deployment                     | 2 days    | Phase 8     |
| **Total** |                            | **~5 weeks** |          |

Note: Phases 5, 6, and 7 can run in parallel after Phase 4 is complete.

---

*This plan covers everything from scraping to deployment.*
*No decisions left to make — only implementation.*
*Let's build Phase 1.*
