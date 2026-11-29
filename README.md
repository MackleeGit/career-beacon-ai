# Career Beacon — Semantic Vector & Hybrid RRF Platform for Competency-Based Micro-Learning and Mentorship Matching

**Live Production App:** [https://careerbeacon.netlify.app](https://careerbeacon.netlify.app) · **Stack:** React 19 · FastAPI · FastEmbed ONNX (`all-MiniLM-L6-v2`) · Supabase PostgreSQL 15 (`pgvector` HNSW) · Groq & Gemini Failover

**Career Beacon** is a full-stack AI engineering platform that unifies **competency-based micro-learning recommendation** and **capacity-aware industry mentorship matching** on a **single shared, evolving occupational skill profile**. Anchored in the **O\*NET 29.0 / SOC taxonomy (`857` occupations across `7` canonical career fields)**, the system eliminates information overload, cold-start degradation, and ungrounded LLM hallucinations by coupling **offline source-grounded curriculum ingestion (`O(Skills)`)** with **zero-LLM real-time delivery (`O(1)`)**.

### Key Engineering & Empirical Highlights
* **92.0% Top-1 Recommendation Precision** via Two-Stage **Hybrid Reciprocal Rank Fusion (`RRF, k = 60`)** (improved from `68.0%` vector-only baseline).
* **0.897 F1-Score & 0.0% Cross-Domain Leakage** at a calibrated `0.55` cosine threshold enforced by a **7-Field Voronoi Centroid Firewall** and multi-field `domain_tags`.
* **80.5% Lower CPU Embedding Latency (`11.4 ms`)** using a singleton local ONNX `all-MiniLM-L6-v2` (`384-d`) engine with a 4,096-entry LRU cache and `pgvector` HNSW indexing.
* **Zero-LLM Online Delivery:** Lessons and 5-MCQ diagnostic checkpoints are synthesized offline *once per skill* from **10 modular domain adapters** (`MDN`, `OWASP`, `MS Learn`, `NCBI PubMed`, `arXiv`, `OpenAlex`, `CrossRef`, `eCFR`, `FedReg`, `YouTube` transcripts)—serving learner Daily Drops and grading quizzes server-side with **zero live LLM calls on user click**.

> **Capstone Attribution:** Designed and developed by **Gitonga Macklee Nderitu** (`B.Sc. Informatics & Computer Science`, Strathmore University · Supervisor: **Dr. Tiberias Tabulu**).

---

## 1. System Architecture

```
┌────────────────────────────────────────────────────────────────────────┐
│               PRESENTATION TIER (React 19 + Vite 8 SPA)                │
│  Diagnostic Onboarding • Analytical Skill Graph • Daily Focus Drop     │
│  5-Question Checkpoint Modal • Connected Mentors, DMs & 1:1 Sessions   │
│  Mentor Pulse Feed • Semantic Q&A Hub • Admin Command Center           │
└───────────────────────────────┬────────────────────────────────────────┘
                                │ HTTPS REST + Supabase Auth JWT (ES256/RS256 JWKS)
                                ▼
┌────────────────────────────────────────────────────────────────────────┐
│            APPLICATION & ORCHESTRATION TIER (FastAPI ASGI)             │
│  Cryptographic JWT Middleware (JWKS) • Role & Participant Access Guards│
│  FastEmbed ONNX Vector Inference (all-MiniLM-L6-v2, 384-d + LRU Cache) │
│  10-Adapter Modular Ingestion Engine, 3-Gate Filter & Commit Ledger    │
│  Two-Stage Hybrid RRF Re-Ranker • 7-Field Voronoi Mentor Matcher       │
│  Multi-Provider LLM Failover (Groq gpt-oss-120b → Gemini 2.0 Flash)    │
└───────────────────────────────┬────────────────────────────────────────┘
                                │ 100% Unified Supabase PostgreSQL Persistence
                                ▼
┌────────────────────────────────────────────────────────────────────────┐
│           DATA PERSISTENCE & VECTOR TIER (Supabase PostgreSQL 15)      │
│  pgvector 384-dim HNSW Indexes • O*NET 29.0 Career & Skill Graph       │
│  Micro-Content Reservoir • Daily Drops & Streaks • Assessment Attempts │
│  Ingestion Commit Ledger • Moderation Flags • Mentors, Q&A & Bookings  │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Core Functional Modules

### Module 1: Diagnostic Onboarding & 7-Field Career Taxonomy
* **7-Field Career Explorer & Dual-Vector Semantic Search:** Organizes `857` O\*NET 29.0 occupations into **7 unified career fields** (`tech`, `engineering`, `healthcare`, `science`, `finance`, `business_ops`, `trades_safety`). Embeds free-text career queries into `384-d` vectors and scores them against dual semantic vectors (`title_vector` and `skills_vector`).
* **Kinesthetic Scope Redirect & Quarantined AI Career Inducer:** Intercepts purely physical/athletic queries (e.g., *"Soccer Player"*) and redirects learners to analytical sports-science/supervisory counterparts. High-confidence catalog matches ($\ge 0.85$) resolve directly; intermediate matches ($0.75 - 0.84$) present a disambiguation grid; and uncatalogued emerging occupations ($< 0.75$) trigger LLM competency extraction quarantined as `review_status: 'unreviewed'` until administrator approval.
* **4-Tier Behavioral Competency Rubric & Skill Canonicalization:** Enforces baseline calibration across **Not Yet (0%)**, **Novice (20%)**, **Intermediate (50%)**, and **Advanced (80%)**—strictly reserving **100%** for quiz- or mentor-verified mastery. Custom skills are deduplicated at $\ge 0.82$ cosine similarity against the `956`-skill canonical graph.

### Module 2: Learner Analytical Dashboard & Adaptive Skill Graph
* **Shared Occupational Skill Profile:** Maintains a single evolving competency profile (`user_skills`) updated by both passed micro-learning quizzes and post-session mentor endorsements.
* **Competency Deficit Prioritization:** Ranks active skill gaps by essential career importance, proficiency deficit, and DAG prerequisite dependencies (`skill_dependencies`) to drive both Daily Drop curation and mentor matching.
* **Resilient Session & Account Lifecycle:** Parallelized boot hydration with network retry states, connected identity metadata, and guarded Danger Zone onboarding recalibration (`/api/onboarding/reset`).

### Module 3: Daily Focus Drop, Hybrid RRF Re-Ranker & 10-Adapter Ingestion Pipeline
* **Active-Reserve Daily Focus Drop:** Curates `3` primary micro-lessons + `3` reserve lessons every 24 hours (`daily_drops`) interleaved across the learner's top skill deficits, paired with daily streak tracking (`user_streaks`) and a **1-shot zero-duplicate daily shuffle** (`reroll`).
* **Two-Stage Hybrid Reciprocal Rank Fusion (`RRF, k = 60`):** Combines fast enrolled-skill and `pgvector` candidate recall ($\ge 0.55$ cosine floor) with Stage 2 RRF blending dense semantic similarity and sparse lexical rank, modulated by cognitive difficulty fit (`difficulty_level` 1–5), source authority weights, and impression cooldown (`user_content_activity`).
* **10 Modular Instructional Source Adapters (`backend/app/services/adapters/`):** Polls authoritative domain APIs in concurrent 2-adapter waves (zero Wikipedia or personal blog noise):
  1. `ecfr` — U.S. Electronic Code of Federal Regulations REST API (`0.97`)
  2. `owasp` — OWASP CheatSheetSeries GitHub Security Index (`0.96`)
  3. `mdn` — MDN Web Docs Official Search API (`0.95`)
  4. `clinical_science` — Europe PMC (`fullTextXML`), NCBI Bookshelf / StatPearls & PubMed (`0.95`)
  5. `mslearn` — Microsoft Learn Official Technical Documentation Catalog API (`0.94`)
  6. `youtube` — YouTube Data API v3 Educational Lectures & Transcript Extraction (`0.94`)
  7. `fedreg` — U.S. Federal Register Regulatory & Policy Documents API (`0.93`)
  8. `arxiv` — arXiv Open-Access Technical & Quantitative Literature Atom API (`0.92`)
  9. `openalex` — OpenAlex Peer-Reviewed Scholarly Works API (`0.90`)
  10. `crossref` — CrossRef DOI Scholarly Metadata & Abstract API (`0.90`)
* **3-Gate Ingestion Filter & Cheat-Proof 5-MCQ Checkpoints:**
  * *Gate 1 (Substance & Hygiene):* Strips HTML boilerplate and requires $\ge 200$ characters of topical instructional text.
  * *Gate 2 (Vector Anti-Duplication & Multi-Field Tagging):* Rejects candidates with $\ge 0.90$ cosine overlap against existing skill lessons and assigns 1–3 canonical `domain_tags` for safe cross-occupation sharing.
  * *Gate 3 (Grounded Synthesis & Server-Side Grading):* Synthesizes `concept_overview`, `practice_scenario`, `summary_bullets`, and `5` grounded MCQs. Answer keys and explanations are stripped server-side before reaching the browser; passing ($\ge 60\%$) grants $+10\%$ to $+12\%$ proficiency bounded by difficulty ceilings (`50/70/85/95/100`) and blocks repeat-pass farming.

### Module 4: Two-Stage Semantic Mentorship Ecosystem
* **Mentor Onboarding & Rich Profile Persistence:** Advisors calibrate their primary career field, headline, bio, $0.82$-deduplicated `expertise_skills`, `available_days`, `weekly_hours`, and `max_mentees` capacity in `public.mentors`, vetted via Admin **Gold Verified** badges.
* **Two-Stage Anti-Desperation Semantic Matcher:**
  * *Stage 1:* Enforces mentee capacity (`active_mentees_count < max_mentees`) and a **7-Field Voronoi Centroid Firewall** blocking cross-field leakage.
  * *Stage 2:* Computes a composite semantic & skill-gap alignment score:
    $$\text{MatchScore} = 0.30 \cdot \text{DomainCosine} + 0.30 \cdot \text{SkillsCosine} + 0.25 \cdot \text{SkillGapOverlap} + 0.15 \cdot \text{TierCentroidAlignment}$$
    Enforces a strict $0.45$ **Anti-Desperation Gate** so learners are never force-matched with low-relevance advisors.
* **Connect, Communicate & Meet Workspaces:**
  * **Connections & Notifications:** Goal-anchored connection requests with live `5s` Notification Bell alerts.
  * **Direct Messaging, Pulse & Q&A:** Participant-authenticated DMs (`2s` tab-gated polling) with 1-click moderation reporting, a **Mentor Pulse** micro-publishing feed, and a community **Q&A Knowledge Base** with semantic duplicate preflight checks.
  * **1:1 Video Sessions & Skill Endorsements:** Conflict-free 45-minute slot booking, **Jitsi Meet** video rooms, Google Calendar links, downloadable **RFC 5545 `.ics`** invites with `24h` and `15m` `VALARM` reminders, and post-session **$+15\%$ mentor skill endorsements**.

### Module 5: Administrative Governance Command Center
* **KPI System Health & Lazy-Loaded Workspaces:** Fast overview telemetry across users, careers, sessions, and connections with on-demand ingestion data loading.
* **Career Taxonomy & Mentor Verification Desk:** Approve (computing dual semantic vectors into `careers`) or reject quarantined AI-induced occupations; toggle Verified Mentor badges (`is_verified`).
* **Safety & Content Moderation:** Durable `flagged_items` queue handling user-reported DMs, Pulse posts, Q&As, and lessons (quarantining rejected lessons via `review_status = 'rejected'`).
* **Git-Style Commit Ledger & 2-Column Live Worker Monitor:**
  * **Autonomous Worker Monitor (`/api/admin/ingestion/worker-status`):** Full-width 2-column split panel displaying 4-hour schedule cadence, active skill/attempt progress, `seeded / rejected / crashed` counters, `90s` per-attempt timeouts, and a live `2s`-polled worker terminal.
  * **Commit Audit Ledger (`ingestion_batches`):** Tracks every ingestion run by 7-char `#hash`, timing/duration, and audited source URLs, with 1-click batch approval/disapproval cascading directly to `micro_content` and an in-place lesson/MCQ editor.

---

## 3. Technology Stack

| Layer | Technology | Operational Role |
|---|---|---|
| **Backend Runtime** | Python 3.11 / 3.12 + FastAPI + Uvicorn | Asynchronous ASGI REST API with cryptographic JWKS JWT middleware |
| **Frontend SPA** | React 19 + Vite 8 + Custom CSS Design System | Responsive desktop/mobile SPA with theme switching & PWA service worker (`sw.js`) |
| **Database & Vector Store** | Supabase PostgreSQL 15 + `pgvector` (HNSW) | Unified relational & 384-d vector persistence across all modules |
| **Neural Embeddings** | FastEmbed ONNX (`sentence-transformers/all-MiniLM-L6-v2`) | Local 384-dimensional CPU vector inference with 4,096-entry LRU cache |
| **LLM Inference** | Groq (`openai/gpt-oss-120b`) + Google Gemini (`gemini-2.0-flash`) | Multi-provider automatic failover with exponential backoff |
| **External HTTP Client** | HTTPX (Async) + `youtube-transcript-api` | Concurrent 2-adapter wave polling across 10 domain & regulatory APIs |
| **Video & Calendar** | Jitsi Meet + RFC 5545 iCalendar (`.ics`) | Zero-install browser video rooms and standard calendar invitations |
| **Cloud Deployment** | Netlify (Frontend CDN) + Render (Backend Web Service) | Continuous deployment from GitHub (`netlify.toml`, `render.yaml`) |

---

## 4. Directory Layout

```
career-mentor/
├── backend/
│   ├── app/
│   │   ├── core/                        # Config, Supabase client, 7-field career taxonomy (career_fields.py)
│   │   ├── middleware/                  # Supabase JWKS JWT verification (auth_middleware.py)
│   │   ├── models/                      # Pydantic request/response schemas
│   │   ├── routers/                     # API routers (learner_onboarding, recommendations, mentor, admin)
│   │   ├── services/
│   │   │   ├── adapters/                # 10 modular source adapters (tech, academic, regulatory, media)
│   │   │   ├── ai_service.py            # Multi-provider Groq -> Gemini failover service
│   │   │   ├── content_service.py       # 3-gate ingestion pipeline, LLM curriculum planner & MCQ judge
│   │   │   ├── daily_drop_service.py    # 3+3 Active-Reserve Daily Drop, streaks & 1-shot reroll
│   │   │   ├── embedding_service.py     # FastEmbed 384-d ONNX inference & LRU cache
│   │   │   ├── ingestion_batch_service.py # Git-commit style batch ledger & in-place lesson editor
│   │   │   ├── ingestion_worker.py      # 4h rotated ingestion worker, live telemetry & daily drop batch
│   │   │   ├── learning_history_service.py # Supabase quiz attempt history & content activity tracking
│   │   │   ├── mentorship_service.py    # 7-tier Voronoi mentor matcher, DMs, sessions, Pulse & Q&A
│   │   │   └── recommendation_service.py # Two-stage hybrid RRF recommendation & server-side quiz grader
│   │   ├── workers/                     # Standalone CLI daily drop worker entrypoint
│   │   └── main.py                      # FastAPI entrypoint, CORS, 600s keep-alive & 4h maintenance loop
│   ├── migrations/                      # Supabase PostgreSQL & pgvector schema migrations
│   ├── tests/                           # Pytest auth, contract, onboarding & vector engine suites
│   └── requirements.txt
├── frontend/
│   ├── public/                          # Static assets and service worker (sw.js)
│   ├── src/
│   │   ├── components/                  # NotificationBell, Toast, Skeleton, ThemeSelector, ErrorBoundary, Icons
│   │   ├── lib/                         # Fetch API client (api.js) and Supabase auth client
│   │   ├── pages/                       # Landing, Login, LearnerOnboarding, LearnerDashboard, Recommendations,
│   │   │                                # LearnerMentorship, MentorOnboarding, MentorDashboard, AdminPortal
│   │   ├── App.jsx                      # Role-based routing & parallelized session hydration
│   │   └── index.css                    # Editorial EdTech responsive design system & theme tokens
│   └── package.json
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
| `POST` | `/api/onboarding/career-search` | Dual-vector semantic career matching, kinesthetic redirect, or quarantined LLM induction |
| `GET` | `/api/onboarding/career/{career_id}` | Fetch career metadata and normalized essential/optional competencies |
| `POST` | `/api/onboarding/save-skills` | Commit learner skill proficiencies (`user_skills`) and pre-warm Daily Drop |
| `GET` | `/api/onboarding/status/{user_id}` | Fetch learner onboarding status, target career, and skill proficiencies |
| `POST` | `/api/onboarding/reset` | Reset learner career, skills, and daily drops for recalibration |

### Recommendations & Daily Focus Drop (`/api/recommendations`)
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/recommendations/daily-drop/current` | Retrieve or curate today's 3-lesson Daily Focus Drop (answer keys stripped) |
| `POST` | `/api/recommendations/daily-drop/reroll` | One-shot daily shuffle to non-overlapping reserve lessons |
| `POST` | `/api/recommendations/daily-drop/trigger-worker` | Force fresh Daily Drop curation and reset daily shuffle lock |
| `GET` | `/api/recommendations/{user_id}` | Paginated hybrid RRF recommendation feed |
| `GET` | `/api/recommendations/library/completed` | Archive of passed lessons and checkpoint history |
| `POST` | `/api/recommendations/submit-quiz` | Server-side 5-MCQ grading, difficulty-capped proficiency gain, and streak update |
| `POST` | `/api/recommendations/activity/open` | Log lesson open event in `user_content_activity` |
| `POST` | `/api/recommendations/activity/complete` | Log lesson completion event in `user_content_activity` |
| `POST` | `/api/recommendations/feedback` | Record lesson feedback and forward `irrelevant` flags to Admin Moderation |

### Mentorship Ecosystem (`/api/mentor`)
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/mentor/onboarding` | Register/update mentor profile, $0.82$-deduplicated skills, and availability |
| `GET` | `/api/mentor/profile/me` | Retrieve authenticated mentor profile and mentee capacity |
| `PATCH` | `/api/mentor/profile/me` | Update mentor bio, headline, domain, or availability |
| `GET` | `/api/mentor/matches` | Two-Stage 7-Field Voronoi & Anti-Desperation semantic mentor matching |
| `GET` | `/api/mentor/connections` | List learner or mentor connections |
| `POST` | `/api/mentor/connections/request` | Send connection request with initial message and skill-gap snapshot |
| `POST` | `/api/mentor/connections/{id}/respond` | Accept or decline a pending connection request |
| `GET` | `/api/mentor/messages/{connection_id}` | Fetch participant-verified direct message history |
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
| `GET` | `/api/admin/careers/pending` | List unreviewed AI-induced careers and batched competencies |
| `POST` | `/api/admin/careers/{career_id}/review` | Approve (computing dual semantic vectors) or reject a pending career |
| `GET` | `/api/admin/mentors` | List all registered mentors and verification status |
| `POST` | `/api/admin/mentors/{mentor_id}/verify` | Grant or revoke Gold Verified Mentor badge (`is_verified`) |
| `GET` | `/api/admin/moderation/flagged` | List pending content moderation reports (`flagged_items`) |
| `POST` | `/api/admin/moderation/flag` | Submit a user flag report for a DM, Pulse post, recommendation, question, or answer |
| `POST` | `/api/admin/moderation/action` | Dismiss report or remove flagged content / quarantine flagged recommendation |
| `GET` | `/api/admin/ingestion/worker-status` | Live 2-Column Autonomous Worker Monitor state, schedule, counters, and terminal logs |
| `GET` | `/api/admin/ingestion/overview` | Reservoir lesson totals, stocked skills, and source adapter breakdown |
| `GET` | `/api/admin/ingestion/lessons` | List hydrated lessons in `micro_content` |
| `PUT` | `/api/admin/ingestion/lessons/{lesson_id}` | Edit an ingested lesson's title, summary, overview, scenario, difficulty, or MCQs |
| `GET` | `/api/admin/ingestion/priorities` | Rank enrolled skills by learner deficit demand, `< 3` coverage, and commit rotation |
| `GET` | `/api/admin/ingestion/batches` | List Git-commit style ingestion batches (`ingestion_batches`) |
| `GET` | `/api/admin/ingestion/batches/{batch_id}` | Fetch detail for a specific ingestion commit batch |
| `POST` | `/api/admin/ingestion/batches/{batch_id}/status` | Approve or disapprove an ingestion batch (cascading `review_status` to lessons) |
| `POST` | `/api/admin/ingestion/trigger` | Execute live single-skill ingestion probe with real-time telemetry logs |
| `POST` | `/api/admin/ingestion/run-nightly-batch` | Run multi-skill autonomous ingestion sweep across low-coverage skills |
| `POST` | `/api/admin/daily-drop/run-batch-worker` | Synchronize Daily Focus Drops across all active enrolled learners |

---

## 6. Local Development Setup

### Prerequisites
* Python 3.11 or 3.12+
* Node.js 20+ and npm
* Supabase project with `pgvector` enabled (migrations in `backend/migrations/`)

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
