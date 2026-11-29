# Career Beacon: A Semantic Vector and Hybrid Reciprocal Rank Fusion System for Competency-Based Micro-Learning Recommendation and Mentorship Matching

> **Final Research Title:** Career Beacon: A Semantic Vector and Hybrid Reciprocal Rank Fusion System for Competency-Based Micro-Learning Recommendation and Mentorship Matching  
> **Student:** Gitonga Macklee Nderitu (168000)  
> **Degree:** Bachelor of Science in Informatics and Computer Science (ICS 4B)  
> **Course:** ICS Project II — Capstone Project  
> **Supervisor:** Dr. Tiberias Tabulu — School of Computing & Engineering Sciences, Strathmore University  
> **Live Production Client:** [https://careerbeacon.netlify.app](https://careerbeacon.netlify.app)  
> **Cloud API Target:** Render ASGI FastAPI Production Service (`render.yaml`)  

---

## 1. Project Overview & Architecture

**Career Beacon** is an AI-powered competency-based micro-learning recommendation and semantic mentorship matching platform designed to eliminate curriculum fragmentation and bridge vocational skill gaps. Rather than relying on static course catalogs or ungrounded generative chat, Career Beacon unifies four core learner/mentor modules and an Administrative Governance Command Center powered by 384-dimensional dense vector retrieval (`all-MiniLM-L6-v2`), standardized occupational taxonomies (O\*NET 28.0 / ESCO), Hybrid Reciprocal Rank Fusion (RRF), multi-source instructional ingestion, and human-by-exception governance.

```
┌────────────────────────────────────────────────────────────────────────┐
│               PRESENTATION TIER (React 19 + Vite SPA)                  │
│  Diagnostic Onboarding • Analytical Skill Graph • Daily Focus Drop     │
│  5-Question Checkpoint Modal • Connected Mentors, DMs & 1:1 Sessions   │
│  Mentor Pulse Feed • Semantic Q&A Hub • Admin Governance Console       │
└───────────────────────────────┬────────────────────────────────────────┘
                                │ HTTPS REST + Supabase Auth JWT (ES256/HS256)
                                ▼
┌────────────────────────────────────────────────────────────────────────┐
│            APPLICATION & ORCHESTRATION TIER (FastAPI ASGI)             │
│  Cryptographic JWT Middleware (JWKS + Secret) • Role-Based Access      │
│  FastEmbed ONNX Vector Inference (all-MiniLM-L6-v2, 384-d)             │
│  12-Adapter Instructional Ingestion Engine & LLM Pedagogical Judge     │
│  Two-Stage Hybrid RRF Re-Ranker • Two-Stage Anti-Desperation Matcher   │
│  Multi-Provider LLM Failover (Groq gpt-oss-120b → Gemini Flash Models) │
└───────────────────────────────┬────────────────────────────────────────┘
                                │ Supabase Service Client + Dual-Layer Fallback
                                ▼
┌────────────────────────────────────────────────────────────────────────┐
│           DATA PERSISTENCE & VECTOR TIER (Supabase PostgreSQL 15)      │
│  pgvector 384-dim Vector Indexes • O*NET / ESCO Career & Skill Graph   │
│  Micro-Content Reservoir • Daily Drops & Streaks • Assessment History  │
│  Ingestion Commit Ledger • Moderation Flags • Mentors, Q&A & Bookings  │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Core Functional Modules

### Module 1: Diagnostic Onboarding & Baseline Skill Calibration
* **7-Field Career Explorer & Dual-Vector Semantic Search:** Embeds free-text career queries into 384-dimensional vectors via `all-MiniLM-L6-v2` (FastEmbed ONNX) and scores them against canonical O\*NET 28.0 / ESCO occupations using dual semantic vectors (`title_vector` and `skills_vector`), alongside an interactive 7-field catalog browser (`/api/onboarding/fields`).
* **Dual-Threshold Decision Gate & Novel Career Induction:** High-confidence matches ($\ge 0.85$) resolve directly; intermediate matches ($0.75 - 0.84$) present a disambiguation candidate grid; and uncatalogued frontier occupations ($< 0.75$) trigger AI competency induction quarantined in `pending_careers` (`review_status: 'unreviewed'`) for administrator governance.
* **Required Behavioral Competency Calibration:** Enforces explicit learner self-assessment across all included competencies before proceeding (`null` initial state with save guard), using four calibrated tiers: **Not Yet (0%)**, **Novice (20%)**, **Intermediate (50%)**, and **Advanced (80%)**, reserving **100%** for quiz-verified mastery. Includes non-blocking stacked 4-second undo notifications for skill customization.

### Module 2: Learner Analytical Dashboard & Adaptive Skill Graph
* **Career Readiness Meter:** Computes aggregate career readiness weighted across essential and optional competency pillars.
* **Competency Deficit Prioritization:** Ranks active skill gaps by importance tier, proficiency deficit, and DAG prerequisite dependencies (`skill_dependencies`) to drive Daily Drop targeting.
* **Account & Identity Integrations:** Supports profile management, connected Google/LinkedIn/GitHub identity metadata, and full onboarding reset/recalibration (`/api/onboarding/reset`).

### Module 3: Daily Focus Drop Engine, Hybrid RRF Re-Ranker & Multi-Source Ingestion
* **3-Lesson Daily Focus Drop & Habit Loop:** Curates 3 targeted primary micro-lessons + 3 reserve lessons per day (`daily_drops`) interleaved across the learner's highest-priority skill gaps, paired with a daily streak counter (`user_streaks`) and a 1-shot daily shuffle (`reroll`).
* **Two-Stage Hybrid Reciprocal Rank Fusion (RRF):** Combines Stage 1 vector candidate retrieval across enrolled career skills with Stage 2 RRF (`_apply_reciprocal_rank_fusion` blending dense cosine similarity and sparse lexical rank), modulated by cognitive difficulty fit (`difficulty_level` 1–5 vs. learner proficiency), source authority weights, and impression cooldown (`user_content_activity`).
* **12 Live Instructional Source Adapters:** Polls authoritative domain sources without personal blog noise:
  1. `osha` — U.S. eCFR Title 29 Occupational Safety Standards & Wikibooks Engineering Manuals (`0.97`)
  2. `ecfr` — U.S. Code of Federal Regulations REST API (`ecfr.gov`, `0.97`)
  3. `owasp` — OWASP CheatSheetSeries GitHub Markdown Index with vector matching (`0.96`)
  4. `mdn` — MDN Web Docs Official Search API (`developer.mozilla.org`, `0.95`)
  5. `clinical_science` — Europe PMC REST API (`fullTextXML`), NCBI Bookshelf / StatPearls & PubMed (`0.95`)
  6. `youtube` — YouTube Data API v3 Educational Lectures & Transcript Extraction (`0.94`)
  7. `finance` — Wikibooks Corporate Finance / Financial Accounting & eCFR Titles 12/17 (`0.93`)
  8. `structured_tutorial` — Wikibooks Technical Guides & Wikiversity Courseware Search APIs (`0.92`)
  9. `arxiv` — arXiv Open-Access Technical & Quantitative Literature Atom API (`0.91`)
  10. `open_textbook` — Wikibooks & Wikiversity Open Textbooks with cross-domain semantic verification (`0.90`)
  11. `openalex` — OpenAlex Peer-Reviewed Works & Book Chapters API (`0.86`)
  12. `wikipedia` — Wikipedia REST API Multi-Section Extracts (strict last-resort fallback, `0.60`)
* **Pedagogical Judge, Anti-Duplication & 5-Question Mastery Checkpoints:** An LLM Curriculum Planner & Pedagogical Judge audits source substance, checks semantic deduplication ($< 0.90$ cosine similarity against existing skill lessons), synthesizes a self-contained mini-lesson (`concept_overview`, `practice_scenario`, `summary_bullets`), and generates 5 grounded MCQs with server-side grading (`>= 60%` pass threshold) and difficulty-gated proficiency gains.

### Module 4: Two-Stage Semantic Mentorship Ecosystem
* **Two-Stage Anti-Desperation Semantic Matcher:**
  * *Stage 1:* Enforces hard availability and mentee capacity constraints (`active_mentees_count < max_mentees`).
  * *Stage 2:* Computes a composite semantic & skill-gap alignment score:
    $$\text{MatchScore} = 0.55 \cdot \text{CosineSim}(v_{\text{learner}}, v_{\text{mentor}}) + 0.30 \cdot \text{GapOverlapRatio} + 0.15 \cdot \text{DomainBonus}$$
    Enforces a strict $0.45$ anti-desperation floor so learners are never matched with irrelevant advisors.
* **Separated Mentorship Workspaces:**
  * **Mentors Directory:** Distinct **Connected Mentors** quick-action cards (with direct chat & session booking) and **Find Mentor** discovery grid.
  * **Direct Messages:** Dedicated real-time messaging tab with a connected-mentor switcher, unread indicators, and learner skill-gap context snapshots.
  * **1:1 Sessions:** Dedicated session manager separating **Upcoming & Confirmed Sessions** from **Previous & Cancelled Sessions**, with conflict-free 45-minute slot booking, Jitsi Meet video rooms, Google Calendar deep-links, and RFC 5545 `.ics` downloads with 24h and 15m `VALARM` reminders.
  * **Q&A Knowledge Base & Mentor Pulse Feed:** Community Q&A with semantic preflight duplicate detection (`/api/mentor/questions/preflight`) and a LinkedIn-style Mentor Pulse micro-publishing feed.
* **Post-Session Skill Endorsements:** Mentors can endorse a learner's competency upon session completion, granting a $+15\%$ `mentor_verified` proficiency boost in `user_skills`.

### Module 5: Administrative Governance Command Center
* **System Health & Activity Overview:** Real-time telemetry across registered learners, mentors, 1-on-1 sessions, active connections, Q&A volume, and unreviewed career inductions.
* **Career Taxonomy Governance Desk:** Review, approve (with automatic dual-vector embedding into `careers`), or reject AI-induced occupations.
* **Mentor Credential Verification:** Audit advisor profiles and toggle Verified Mentor badges (`mentors.is_verified`).
* **Safety & Content Moderation:** Durable moderation queue (`flagged_items`) handling learner-flagged Pulse posts, Q&A items, DMs, and irrelevant-marked recommendations (quarantining rejected lessons via `review_status = 'rejected'`).
* **Switchable Content Ingestion & Commit Batch Inspector:**
  * **Workers & Telemetry:** Trigger the **Nightly Multi-Skill Ingestion Worker**, **Daily Drop Personalization Worker**, or **Single-Skill Live Ingestion Probe** with a real-time telemetry console.
  * **Commit Batches:** Clickable Git-commit style audit ledger (`ingestion_batches`) displaying per-batch stats, seeded lessons, calibrated source trust scores, and one-click batch approval/disapproval cascading to `micro_content`.
  * **Enrolled Skills & Seeded Lessons:** Inspect skill deficit demand across learners and edit ingested lesson prose, difficulty, and MCQ checkpoints in-place.

---

## 3. Technology Stack

| Layer | Technology | Operational Role |
|---|---|---|
| **Backend Runtime** | Python 3.11 / 3.12 + FastAPI + Uvicorn | Asynchronous ASGI REST API with cryptographic JWT middleware |
| **Frontend SPA** | React 19 + Vite 8 + Custom CSS Design System | Responsive desktop/mobile SPA with theme switching & PWA service worker (`sw.js`) |
| **Database & Vector Store** | Supabase PostgreSQL 15 + `pgvector` | Relational persistence, vector similarity RPCs, and dual-layer JSON resilience |
| **Neural Embeddings** | FastEmbed ONNX (`BAAI/bge-small` / `all-MiniLM-L6-v2`) | Local 384-dimensional CPU vector inference |
| **LLM Inference** | Groq (`openai/gpt-oss-120b`) + Google Gemini (`gemini-flash-lite-latest`, `gemini-3-flash-preview`, `gemini-2.5-flash`) | Multi-provider automatic failover with exponential backoff |
| **External HTTP Client** | HTTPX (Async) + `youtube-transcript-api` | Asynchronous polling across 12 educational and regulatory source adapters |
| **Video & Calendar** | Jitsi Meet + RFC 5545 iCalendar (`.ics`) | Zero-install browser video rooms and standard calendar invitations |
| **Cloud Deployment** | Netlify (Frontend CDN) + Render (Backend Web Service) | Continuous deployment from GitHub (`netlify.toml`, `render.yaml`) |

---

## 4. Directory Layout

```
career-mentor/
├── backend/
│   ├── app/
│   │   ├── core/                        # Config, Supabase client, 7-field career definitions
│   │   ├── middleware/                  # Supabase JWT verification (ES256 JWKS + HS256)
│   │   ├── models/                      # Pydantic request/response schemas
│   │   ├── routers/                     # API routers (learner_onboarding, recommendations, mentor, admin)
│   │   ├── services/
│   │   │   ├── ai_service.py            # Multi-provider Groq -> Gemini failover service
│   │   │   ├── content_service.py       # 12-adapter ingestion pipeline, LLM judge & MCQ synthesizer
│   │   │   ├── daily_drop_service.py    # 3-lesson Daily Focus Drop, RRF ranking, streaks & rerolls
│   │   │   ├── embedding_service.py     # FastEmbed 384-d vector inference & in-memory cache
│   │   │   ├── ingestion_batch_service.py # Git-commit style batch ledger & lesson editor
│   │   │   ├── ingestion_worker.py      # Nightly multi-skill ingestion & daily drop batch workers
│   │   │   ├── learning_history_service.py # Quiz attempt history & content activity tracking
│   │   │   ├── mentorship_service.py    # 2-stage semantic mentor matcher, DMs, sessions, Pulse & Q&A
│   │   │   └── recommendation_service.py # Two-stage hybrid RRF recommendation & quiz grading engine
│   │   ├── workers/                     # Standalone CLI daily drop worker entrypoint
│   │   └── main.py                      # FastAPI entrypoint, CORS, keep-alive & maintenance loops
│   ├── data/                            # Seed fixtures and local dual-layer fallback stores
│   ├── migrations/                      # SQL migrations (learning_history, production_ecosystem, ingestion_batches, moderation_flags)
│   ├── scripts/                         # Taxonomy seeding and maintenance utilities
│   ├── tests/                           # Pytest unit, contract, security, and integration suites
│   └── requirements.txt
├── frontend/
│   ├── public/                          # Static assets and service worker (sw.js)
│   ├── src/
│   │   ├── components/                  # NotificationBell, Toast, Skeleton, ThemeSelector, ErrorBoundary, Icons
│   │   ├── lib/                         # Fetch API client (api.js) and Supabase auth client
│   │   ├── pages/                       # Landing, Login, LearnerOnboarding, Dashboard, Recommendations,
│   │   │                                # LearnerMentorship, MentorOnboarding, MentorDashboard, AdminPortal
│   │   ├── App.jsx                      # Role-based routing & session hydration
│   │   └── index.css                    # Responsive design system & theme tokens
│   └── package.json
├── management/                          # Thesis chapters, SQL schema snapshots, and presentation runbook
├── netlify.toml
└── render.yaml
```

---

## 5. Core API Endpoints

### System Health & Public Routes
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Service status and API version metadata |
| `GET` | `/health` | Uptime health check endpoint |
| `GET` | `/api/onboarding/fields` | Public 7-field occupational catalog explorer |

### Learner Onboarding & Skill Graph (`/api/onboarding`)
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/onboarding/career-search` | Dual-vector semantic career matching with O\*NET catalog or LLM induction |
| `GET` | `/api/onboarding/career/{career_id}` | Fetch career metadata and normalized essential/optional competencies |
| `POST` | `/api/onboarding/save-skills` | Commit learner skill proficiencies (`user_skills`) and pre-warm Daily Drop |
| `GET` | `/api/onboarding/status/{user_id}` | Fetch learner onboarding status, target career, and skill proficiencies |
| `POST` | `/api/onboarding/reset` | Reset learner career, skills, connections, and sessions for recalibration |

### Recommendations & Daily Focus Drop (`/api/recommendations`)
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/recommendations/daily-drop/current` | Retrieve or curate today's 3-lesson Daily Focus Drop and streak status |
| `POST` | `/api/recommendations/daily-drop/reroll` | One-shot daily shuffle to reserve lessons |
| `POST` | `/api/recommendations/daily-drop/trigger-worker` | Force fresh Daily Drop curation and reset daily shuffle lock |
| `GET` | `/api/recommendations/{user_id}` | Paginated hybrid RRF recommendation feed |
| `GET` | `/api/recommendations/library/completed` | Archive of passed lessons and checkpoint history |
| `POST` | `/api/recommendations/submit-quiz` | Server-side 5-question quiz grading, proficiency increment, and streak update |
| `POST` | `/api/recommendations/activity/open` | Log lesson open event in `user_content_activity` |
| `POST` | `/api/recommendations/activity/complete` | Log lesson completion event in `user_content_activity` |
| `POST` | `/api/recommendations/feedback` | Record lesson feedback and forward `irrelevant` flags to Admin Moderation |

### Mentorship Ecosystem (`/api/mentor`)
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/mentor/onboarding` | Register or update mentor profile, expertise skills, and availability |
| `GET` | `/api/mentor/profile/me` | Retrieve authenticated mentor profile and mentee capacity |
| `PATCH` | `/api/mentor/profile/me` | Update mentor bio, headline, domain, or availability |
| `GET` | `/api/mentor/matches` | Two-Stage Anti-Desperation semantic mentor matching |
| `GET` | `/api/mentor/connections` | List learner or mentor connections |
| `POST` | `/api/mentor/connections/request` | Send connection request with initial message and skill-gap snapshot |
| `POST` | `/api/mentor/connections/{id}/respond` | Accept or decline a pending connection request |
| `GET` | `/api/mentor/messages/{connection_id}` | Fetch direct message history for an accepted connection |
| `POST` | `/api/mentor/messages` | Send direct message between connected learner and mentor |
| `POST` | `/api/mentor/messages/{connection_id}/read` | Mark connection messages as read |
| `GET` | `/api/mentor/{mentor_id}/slots` | Generate conflict-free 45-minute booking slots |
| `POST` | `/api/mentor/sessions/book` | Book 1:1 session with Jitsi link and Google Calendar deep-link |
| `GET` | `/api/mentor/sessions` | List upcoming, completed, and cancelled 1:1 sessions |
| `POST` | `/api/mentor/sessions/{id}/cancel` | Cancel a scheduled session and release slot |
| `POST` | `/api/mentor/sessions/{id}/complete` | Complete session and optionally endorse a learner skill ($+15\%$) |
| `GET` | `/api/mentor/sessions/{id}/calendar.ics` | Download RFC 5545 `.ics` calendar invite with 24h & 15m `VALARM`s |
| `GET` | `/api/mentor/pulse` | Fetch Mentor Pulse industry feed |
| `POST` | `/api/mentor/pulse` | Publish a Mentor Pulse post |
| `POST` | `/api/mentor/pulse/{post_id}/like` | Toggle like on a Mentor Pulse post |
| `GET` | `/api/mentor/questions/preflight` | Semantic duplicate check against answered Q&A items |
| `GET` | `/api/mentor/questions` | List Q&A discussions with search and skill filters |
| `POST` | `/api/mentor/questions` | Post a new learner question to matched mentors |
| `POST` | `/api/mentor/questions/{id}/answer` | Post a verified mentor answer |
| `POST` | `/api/mentor/questions/{qid}/answers/{aid}/upvote` | Toggle upvote on a mentor answer |

### Administrative Governance Command Center (`/api/admin`)
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/admin/stats` | System-wide learner, mentor, session, connection, Q&A, and taxonomy KPIs |
| `GET` | `/api/admin/careers/pending` | List unreviewed AI-induced career trajectories and attached skills |
| `POST` | `/api/admin/careers/{career_id}/review` | Approve (and embed) or reject a pending career taxonomy |
| `GET` | `/api/admin/mentors` | List all registered mentors and verification status |
| `POST` | `/api/admin/mentors/{mentor_id}/verify` | Grant or revoke Verified Mentor badge (`is_verified`) |
| `GET` | `/api/admin/moderation/flagged` | List pending content moderation reports (`flagged_items`) |
| `POST` | `/api/admin/moderation/flag` | Submit a user flag report for a Pulse post, message, question, or answer |
| `POST` | `/api/admin/moderation/action` | Dismiss report or remove flagged content / reject flagged recommendation |
| `GET` | `/api/admin/ingestion/overview` | Reservoir lesson totals, stocked skills, and source adapter breakdown |
| `GET` | `/api/admin/ingestion/lessons` | List hydrated lessons in `micro_content` |
| `PUT` | `/api/admin/ingestion/lessons/{lesson_id}` | Edit an ingested lesson's title, summary, overview, scenario, difficulty, or quizzes |
| `GET` | `/api/admin/ingestion/priorities` | Rank enrolled skills by learner deficit demand and reservoir coverage |
| `GET` | `/api/admin/ingestion/batches` | List Git-commit style ingestion batches (`ingestion_batches`) |
| `GET` | `/api/admin/ingestion/batches/{batch_id}` | Fetch detail for a specific ingestion commit batch |
| `POST` | `/api/admin/ingestion/batches/{batch_id}/status` | Approve or disapprove an ingestion batch (cascading `review_status` to lessons) |
| `POST` | `/api/admin/ingestion/trigger` | Execute live single-skill ingestion probe with real-time telemetry logs |
| `POST` | `/api/admin/ingestion/run-nightly-batch` | Run multi-skill autonomous ingestion sweep across low-coverage skills |
| `POST` | `/api/admin/daily-drop/run-batch-worker` | Pre-curate Daily Focus Drops across all active enrolled learners |

---

## 6. Setup & Local Development

### Prerequisites
* Python 3.11 or 3.12+
* Node.js 20+ and npm
* Supabase project with `pgvector` enabled (schema in `management/database queries/current_schema.sql` and migrations in `backend/migrations/`)

### Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# Configure backend/.env:
# SUPABASE_URL=https://<project-ref>.supabase.co
# SUPABASE_KEY=<anon-key>
# SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
# GROQ_API_KEY=<groq-api-key>
# GEMINI_API_KEY=<gemini-api-key>
# YOUTUBE_API_KEY=<optional-youtube-v3-key>
# ENVIRONMENT=development

uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend Setup
```powershell
cd frontend
npm install

# Configure frontend/.env.local:
# VITE_SUPABASE_URL=https://<project-ref>.supabase.co
# VITE_SUPABASE_ANON_KEY=<anon-key>
# VITE_API_URL=http://localhost:8000

npm run dev
```

---

## 7. Verification & Defense Runbook
* **Live Demonstration Runbook:** `management/DEMO_PRESENTATION_SCRIPT.md`
* **Database Schema & Migrations:** `management/database queries/current_schema.sql` and `backend/migrations/`
* **Automated Test Suite:** `backend/tests/` (`pytest` suites covering JWT auth, onboarding contracts, content eligibility, and mentorship matching)
