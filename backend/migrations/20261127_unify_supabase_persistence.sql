-- ============================================================================
-- Migration: 20261127_unify_supabase_persistence.sql
-- Completes the Supabase schema so ALL ephemeral local JSON files
-- (assessment_attempts.json, user_content_activity.json,
--  ingestion_batches.json, mentorship_ecosystem.json) can be retired.
-- ============================================================================

-- 1. Align assessment_attempts with LearningHistoryService
ALTER TABLE public.assessment_attempts
    ADD COLUMN IF NOT EXISTS lesson_id UUID REFERENCES public.micro_content(id) ON DELETE CASCADE,
    ADD COLUMN IF NOT EXISTS attempt_number INT NOT NULL DEFAULT 1;

CREATE INDEX IF NOT EXISTS idx_assessment_attempts_user_lesson
    ON public.assessment_attempts (user_id, lesson_id, attempt_number);

-- 2. Align user_content_activity with LearningHistoryService
ALTER TABLE public.user_content_activity
    ADD COLUMN IF NOT EXISTS first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE INDEX IF NOT EXISTS idx_user_content_activity_user_last_seen
    ON public.user_content_activity (user_id, last_seen_at);

-- 3. Ingestion Commit Ledger (replaces ingestion_batches.json)
CREATE TABLE IF NOT EXISTS public.ingestion_batches (
    id TEXT PRIMARY KEY,
    commit_hash VARCHAR(16) NOT NULL UNIQUE,
    message TEXT NOT NULL,
    career_title TEXT,
    skill_name TEXT,
    status VARCHAR(32) NOT NULL DEFAULT 'approved',
    author TEXT DEFAULT 'Admin / Ingestion Worker',
    sources JSONB DEFAULT '[]'::jsonb,
    lesson_ids JSONB DEFAULT '[]'::jsonb,
    lesson_count INT DEFAULT 0,
    quiz_count INT DEFAULT 0,
    summary TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ingestion_batches_hash ON public.ingestion_batches(commit_hash);
CREATE INDEX IF NOT EXISTS idx_ingestion_batches_status ON public.ingestion_batches(status);

-- 4. Mentor Pulse Posts & Community Q&A (replaces mentorship_ecosystem.json)
CREATE TABLE IF NOT EXISTS public.pulse_posts (
    id TEXT PRIMARY KEY,
    author_id UUID,
    author_name TEXT NOT NULL,
    author_role TEXT,
    author_domain TEXT,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    tags JSONB DEFAULT '[]'::jsonb,
    likes_count INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.qa_questions (
    id TEXT PRIMARY KEY,
    learner_id UUID,
    learner_name TEXT NOT NULL,
    skill_tag TEXT,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    answers JSONB DEFAULT '[]'::jsonb,
    embedding JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
