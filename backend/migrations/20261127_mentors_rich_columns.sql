-- ============================================================================
-- Migration: 20261127_mentors_rich_columns.sql
-- Adds structured availability, verification, and session topic columns
-- to public.mentors and public.mentor_sessions so mentorship_ecosystem.json
-- can be retired completely.
-- ============================================================================

ALTER TABLE public.mentors
    ADD COLUMN IF NOT EXISTS primary_domain TEXT,
    ADD COLUMN IF NOT EXISTS headline TEXT,
    ADD COLUMN IF NOT EXISTS expertise_skills JSONB DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS weekly_hours INT NOT NULL DEFAULT 4,
    ADD COLUMN IF NOT EXISTS max_mentees INT NOT NULL DEFAULT 5,
    ADD COLUMN IF NOT EXISTS available_days JSONB DEFAULT '["Tue","Thu"]'::jsonb,
    ADD COLUMN IF NOT EXISTS preferred_time_window TEXT DEFAULT 'Evening',
    ADD COLUMN IF NOT EXISTS is_verified BOOLEAN NOT NULL DEFAULT TRUE;

ALTER TABLE public.mentor_sessions
    ADD COLUMN IF NOT EXISTS topic TEXT,
    ADD COLUMN IF NOT EXISTS focus_skill TEXT,
    ADD COLUMN IF NOT EXISTS notes TEXT;
