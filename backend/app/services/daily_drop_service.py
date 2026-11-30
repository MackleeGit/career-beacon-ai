"""
Daily Focus Drop Service
------------------------
Implements the Brilliant/Wordle Daily Drop model:
1. Each active learner receives a targeted 3-lesson drop per 24 hours focused on their highest skill gap.
2. Controlled 1-Shot Re-Roll per day (mulligan): Allows shuffling to secondary deficit once, then locks.
3. Daily Streak counter and completion habit loop.
4. Strict skill relevance verification (no cross-domain collisions, verified adapters).
"""

import os
import json
import uuid
import logging
import asyncio
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from app.core.database import supabase_client
from app.services.recommendation_service import (
    RecommendationService,
    _is_adapter_compatible_with_career,
    _lesson_matches_career,
    _source_quality_multiplier,
    _cosine_similarity
)
from app.services.content_service import classify_source_adapter, hydrate_micro_content_row, is_lesson_rejected

logger = logging.getLogger("career_beacon.daily_drop_service")

DAILY_DROP_SIZE = 3
RESERVE_DROP_SIZE = 3


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _today_str() -> str:
    return _now_utc().strftime("%Y-%m-%d")


class DailyDropService:
    def __init__(self):
        self.rec_service = RecommendationService()
        self._user_locks: Dict[str, asyncio.Lock] = {}

    def _get_user_lock(self, user_id: str) -> asyncio.Lock:
        lock = self._user_locks.get(user_id)
        if lock is None:
            lock = asyncio.Lock()
            self._user_locks[user_id] = lock
        return lock

    # -------------------------------------------------------------------------
    # 0. Supabase Persistence Helpers
    # -------------------------------------------------------------------------

    def _get_sprint_record(self, user_id: str, sprint_date: str) -> Optional[Dict[str, Any]]:
        try:
            res = (
                supabase_client.table("daily_drops")
                .select("payload")
                .eq("user_id", user_id)
                .eq("drop_date", sprint_date)
                .limit(1)
                .execute()
            )
            if res.data and isinstance(res.data[0].get("payload"), dict):
                return res.data[0]["payload"]
        except Exception as e:
            logger.error(f"Supabase daily_drops read error: {e}")
        return None

    def _save_sprint_record(self, drop_record: Dict[str, Any]) -> None:
        user_id = drop_record.get("user_id")
        sprint_date = drop_record.get("sprint_date")
        if not user_id or not sprint_date:
            return

        supabase_client.table("daily_drops").upsert(
            {
                "user_id": user_id,
                "drop_date": sprint_date,
                "status": "completed" if drop_record.get("is_completed") else "in_progress",
                "payload": drop_record,
            },
            on_conflict="user_id,drop_date",
        ).execute()

    def _delete_sprint_record(self, user_id: str, sprint_date: str) -> None:
        supabase_client.table("daily_drops").delete().eq("user_id", user_id).eq("drop_date", sprint_date).execute()

    # -------------------------------------------------------------------------
    # 1. Streak Management
    # -------------------------------------------------------------------------

    def get_streak_info(self, user_id: str) -> Dict[str, Any]:
        """Returns the user's current streak, longest streak, and last active date."""
        user_streak = None
        try:
            res = supabase_client.table("user_streaks").select("*").eq("user_id", user_id).limit(1).execute()
            if res.data:
                row = res.data[0]
                raw_last = row.get("last_activity_date")
                user_streak = {
                    "user_id": user_id,
                    "current_streak": int(row.get("current_streak") or 0),
                    "longest_streak": int(row.get("longest_streak") or 0),
                    "last_active_date": str(raw_last)[:10] if raw_last else None,
                }
        except Exception as e:
            logger.error(f"Supabase user_streaks read error: {e}")

        if not user_streak:
            return {
                "user_id": user_id,
                "current_streak": 0,
                "longest_streak": 0,
                "last_active_date": None,
                "completed_today": False,
            }

        last_date = user_streak.get("last_active_date")
        today = _today_str()
        completed_today = (last_date == today)

        # Check if streak was broken (last active date was before yesterday)
        current = user_streak.get("current_streak", 0)
        if last_date and not completed_today:
            try:
                last_dt = datetime.strptime(str(last_date), "%Y-%m-%d").date()
                today_dt = datetime.strptime(today, "%Y-%m-%d").date()
                if (today_dt - last_dt).days > 1:
                    current = 0  # Streak broke
            except Exception:
                pass

        return {
            "user_id": user_id,
            "current_streak": current,
            "longest_streak": user_streak.get("longest_streak", 0),
            "last_active_date": last_date,
            "completed_today": completed_today,
        }

    def _increment_streak(self, user_id: str) -> Dict[str, Any]:
        """Increments streak when a learner passes all lessons in today's daily drop."""
        today = _today_str()
        yesterday = (_now_utc() - timedelta(days=1)).strftime("%Y-%m-%d")

        existing_info = self.get_streak_info(user_id)
        last_date = existing_info.get("last_active_date")
        if last_date == today:
            return existing_info

        if last_date == yesterday:
            new_current = int(existing_info.get("current_streak") or 0) + 1
        else:
            new_current = 1
        new_longest = max(int(existing_info.get("longest_streak") or 0), new_current)

        user_streak = {
            "user_id": user_id,
            "current_streak": new_current,
            "longest_streak": new_longest,
            "last_active_date": today,
            "completed_today": True,
        }

        supabase_client.table("user_streaks").upsert(
            {
                "user_id": user_id,
                "current_streak": new_current,
                "longest_streak": new_longest,
                "last_activity_date": today,
                "updated_at": _now_utc().isoformat(),
            },
            on_conflict="user_id",
        ).execute()
        return user_streak

    # -------------------------------------------------------------------------
    # 2. Strict Skill Relevance Verification
    # -------------------------------------------------------------------------

    def _verify_lesson_relevance(
        self,
        lesson: Dict[str, Any],
        skill_name: str,
        skill_id: str,
        career_title: str,
        onet_soc_code: Optional[str] = None,
    ) -> bool:
        """
        Guarantees the lesson is genuinely relevant to the targeted skill:
        1. Career adapter compatibility (no MDN in clinical, no PubMed in tech).
        2. Direct skill assignment (associated_skill_id == skill_id).
        3. Sufficient text substance and valid checkpoint quizzes.
        """
        if is_lesson_rejected(lesson):
            return False

        # 1. Adapter compatibility check
        if not _is_adapter_compatible_with_career(lesson, career_title, onet_soc_code=onet_soc_code):
            return False

        # 1B. Career & Domain Boundary check: Allow shared canonical skills across sibling careers in the same domain
        if not _lesson_matches_career(
            lesson, career_title, onet_soc_code=onet_soc_code, enrolled_skill_ids={skill_id}
        ):
            return False

        # 1C. Anti-Spurious Topical Gate: Reject ancient history/mythology lessons for modern workplace skills
        title_lower = (lesson.get("title") or "").lower()
        hist_flags = ("history of", "mythology", "dynasty", "ancient", "medieval", "century bc", "empire", "folklore")
        if any(h in title_lower for h in hist_flags) and not any(k in skill_name.lower() for k in ("history", "ancient", "myth")):
            return False

        # 2. Associated skill binding
        if lesson.get("associated_skill_id") != skill_id:
            return False

        # 3. Quizzes completeness check (must have at least 1 verified question)
        quizzes = lesson.get("quizzes")
        if isinstance(quizzes, str):
            try:
                quizzes = json.loads(quizzes)
            except Exception:
                quizzes = []
        if not isinstance(quizzes, list) or len(quizzes) == 0:
            content_dict = lesson.get("content")
            if isinstance(content_dict, dict) and content_dict.get("quizzes"):
                quizzes = content_dict.get("quizzes")
            elif isinstance(content_dict, str):
                try:
                    c_parsed = json.loads(content_dict)
                    quizzes = c_parsed.get("quizzes", [])
                except Exception:
                    quizzes = []

        if not quizzes or len(quizzes) == 0:
            return False

        return True

    # -------------------------------------------------------------------------
    # 3. Daily Drop Retrieval and Curation
    # -------------------------------------------------------------------------

    async def get_or_create_daily_drop(self, user_id: str) -> Dict[str, Any]:
        """
        Returns today's Daily Drop. If not pre-computed, curates it and records impressions.
        """
        async with self._get_user_lock(user_id):
            return await self._get_or_create_daily_drop_unlocked(user_id)

    async def _get_or_create_daily_drop_unlocked(self, user_id: str) -> Dict[str, Any]:
        today = _today_str()
        existing = self._get_sprint_record(user_id, today)

        if existing and existing.get("target_skill_id") and existing.get("lesson_ids"):
            hydrated = await self._hydrate_drop(existing, user_id)
            lessons = hydrated.get("lessons") or []
            if lessons:
                prof_res = supabase_client.table("profiles").select("target_career_id").eq("id", user_id).execute()
                cid = prof_res.data[0]["target_career_id"] if prof_res.data else None
                career_obj = self.rec_service.get_cached_career(cid) if cid else {}
                c_title = career_obj.get("title", "")
                c_soc = career_obj.get("onet_soc_code")
                usk_res = supabase_client.table("user_skills").select("skill_id").eq("user_id", user_id).execute()
                user_skill_ids = {r["skill_id"] for r in (usk_res.data or []) if r.get("skill_id")}
                valid_lessons = [
                    l for l in lessons
                    if _lesson_matches_career(
                        l,
                        c_title,
                        onet_soc_code=c_soc,
                        enrolled_skill_ids=user_skill_ids,
                    )
                ]
                if valid_lessons:
                    hydrated["lessons"] = valid_lessons
                    hydrated["total_count"] = len(valid_lessons)
                    return hydrated

            self._delete_sprint_record(user_id, today)

        new_drop = await self._curate_daily_drop(user_id=user_id, sprint_date=today, priority_index=0)
        if new_drop.get("target_skill_id") and len(new_drop.get("lesson_ids", [])) > 0:
            self._save_sprint_record(new_drop)
            self.rec_service.history_service.record_impressions(user_id, new_drop.get("lesson_ids", []))
        return await self._hydrate_drop(new_drop, user_id)

    async def trigger_daily_worker(self, user_id: str, force_fresh: bool = True) -> Dict[str, Any]:
        """
        Debug & On-Demand Daily Update Worker:
        Clears today's cached sprint for the user, resets the daily reroll lock (`rerolls_used = 0`),
        runs the multi-skill ingestion & ranking pipeline, and returns the hydrated drop.
        """
        async with self._get_user_lock(user_id):
            today = _today_str()
            old_sprint = self._get_sprint_record(user_id, today)
            prev_ids = list(old_sprint.get("active_lesson_ids", [])) if old_sprint else []

            self._delete_sprint_record(user_id, today)

            new_drop = await self._curate_daily_drop(
                user_id=user_id,
                sprint_date=today,
                priority_index=0,
                excluded_ids=prev_ids if not force_fresh else [],
                rerolls_used=0,
                force_worker_topup=force_fresh,
            )
            if new_drop.get("target_skill_id") and len(new_drop.get("lesson_ids", [])) > 0:
                self._save_sprint_record(new_drop)
                self.rec_service.history_service.record_impressions(user_id, new_drop.get("lesson_ids", []))
            return await self._hydrate_drop(new_drop, user_id)

    async def reroll_daily_drop(self, user_id: str) -> Dict[str, Any]:
        """
        Shuffles today's drop to the reserve lessons (1-shot free reroll).
        If the pre-cached reserve set is short, tops up from secondary priority skills.
        Raises ValueError if re-roll was already used today.
        """
        today = _today_str()
        existing = self._get_sprint_record(user_id, today)

        if existing is None:
            drop = await self.get_or_create_daily_drop(user_id)
            return drop

        if existing.get("rerolls_used", 0) >= 1:
            raise ValueError("You have already used your daily shuffle. Complete today's drop to unlock tomorrow's sprint.")

        active_ids = list(existing.get("active_lesson_ids") or existing.get("lesson_ids") or [])
        reserve_ids = [lid for lid in existing.get("reserve_lesson_ids", []) if lid not in active_ids]

        # If reserve pool is smaller than DAILY_DROP_SIZE, curate a fresh second set excluding the first set
        if len(reserve_ids) < DAILY_DROP_SIZE:
            second_drop = await self._curate_daily_drop(
                user_id=user_id,
                sprint_date=today,
                priority_index=1,
                excluded_ids=active_ids,
                rerolls_used=1,
            )
            for lid in second_drop.get("active_lesson_ids", []):
                if lid not in reserve_ids and lid not in active_ids:
                    reserve_ids.append(lid)
                    if len(reserve_ids) >= DAILY_DROP_SIZE:
                        break
            if second_drop.get("target_skill_name"):
                existing["target_skill_name"] = second_drop["target_skill_name"]
                existing["target_skill_id"] = second_drop.get("target_skill_id")
                existing["focus_skill_names"] = second_drop.get("focus_skill_names", [])

        # If still fewer than DAILY_DROP_SIZE, find any compatible domain lessons in reservoir excluding active_ids
        if len(reserve_ids) < DAILY_DROP_SIZE:
            prof_res = supabase_client.table("profiles").select("target_career_id").eq("id", user_id).execute()
            cid = prof_res.data[0]["target_career_id"] if prof_res.data else None
            career_obj = self.rec_service.get_cached_career(cid) if cid else {}
            c_title = career_obj.get("title", "")
            c_soc = career_obj.get("onet_soc_code")

            all_res = supabase_client.table("micro_content").select("*").order("source_trust_score", desc=True).limit(60).execute()
            for cand in (all_res.data or []):
                cand_id = cand.get("id")
                if not cand_id or cand_id in active_ids or cand_id in reserve_ids:
                    continue
                if _lesson_matches_career(cand, c_title, onet_soc_code=c_soc):
                    reserve_ids.append(cand_id)
                    if len(reserve_ids) >= DAILY_DROP_SIZE:
                        break

        if not reserve_ids:
            raise ValueError("No additional reserve lessons are currently available for this domain.")

        existing["active_lesson_ids"] = reserve_ids[:DAILY_DROP_SIZE]
        existing["lesson_ids"] = reserve_ids[:DAILY_DROP_SIZE]
        self.rec_service.history_service.record_impressions(user_id, existing["lesson_ids"])

        existing["rerolls_used"] = 1
        existing["passed_lesson_ids"] = []
        existing["is_completed"] = False

        self._save_sprint_record(existing)
        return await self._hydrate_drop(existing, user_id)

    async def record_lesson_passed(self, user_id: str, lesson_id: str) -> Dict[str, Any]:
        """
        Marks a lesson passed in today's drop and checks for sprint completion.
        """
        today = _today_str()
        drop = self._get_sprint_record(user_id, today)

        if not drop:
            return {"status": "ignored", "reason": "No active drop for today"}

        lesson_ids = drop.get("lesson_ids") or drop.get("active_lesson_ids") or []
        passed_set = set(drop.get("passed_lesson_ids", []))
        if lesson_id in lesson_ids:
            passed_set.add(lesson_id)
            drop["passed_lesson_ids"] = list(passed_set)

        is_now_completed = bool(lesson_ids) and all(lid in passed_set for lid in lesson_ids)
        was_completed = drop.get("is_completed", False)

        if is_now_completed and not was_completed:
            drop["is_completed"] = True
            streak_info = self._increment_streak(user_id)
        else:
            streak_info = self.get_streak_info(user_id)

        self._save_sprint_record(drop)
        return {
            "status": "success",
            "is_completed": drop.get("is_completed", False),
            "passed_count": len(drop["passed_lesson_ids"]),
            "total_count": len(lesson_ids),
            "streak": streak_info,
        }

    # -------------------------------------------------------------------------
    # 4. Internal Helpers
    # -------------------------------------------------------------------------

    async def _curate_daily_drop(
        self,
        user_id: str,
        sprint_date: str,
        priority_index: int = 0,
        excluded_ids: Optional[List[str]] = None,
        rerolls_used: int = 0,
        force_worker_topup: bool = False,
    ) -> Dict[str, Any]:
        """
        Synthesizes and ranks 5 primary + 5 reserve verified lessons interleaved across
        the learner's top priority skill gaps, adjusted for proficiency and learning history.
        """
        excluded = set(excluded_ids or [])

        # 1. Fetch user target career
        prof_res = supabase_client.table("profiles").select("target_career_id").eq("id", user_id).execute()
        career_id = prof_res.data[0]["target_career_id"] if prof_res.data else None
        if not career_id:
            return {
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "sprint_date": sprint_date,
                "target_skill_id": None,
                "target_skill_name": "General Career Foundations",
                "focus_skill_names": [],
                "lesson_ids": [],
                "passed_lesson_ids": [],
                "rerolls_used": rerolls_used,
                "is_completed": False,
                "created_at": _now_utc().isoformat(),
            }

        career = self.rec_service.get_cached_career(career_id)
        career_title = career.get("title", "Target Career")
        onet_soc_code = career.get("onet_soc_code")
        career_skills_map = self.rec_service.get_cached_career_skills(career_id)

        # 2. Fetch user's enrolled skills
        user_skills_res = supabase_client.table("user_skills").select(
            "skill_id, proficiency, skills(id, name, category)"
        ).eq("user_id", user_id).execute()

        skills = []
        for row in (user_skills_res.data or []):
            sk = row.get("skills")
            if sk:
                meta = career_skills_map.get(sk["id"], {})
                prof = int(row.get("proficiency", 20))
                essential = meta.get("importance") == "essential"
                tier = meta.get("tier") or 3
                skills.append({
                    "id": sk["id"],
                    "name": sk["name"],
                    "category": sk.get("category", "Technical"),
                    "proficiency": prof,
                    "essential": essential,
                    "tier": tier,
                })

        # Self-healing: ONLY auto-enroll when the learner has 0 skills in user_skills
        # (never override skills explicitly chosen/unchecked by the learner during onboarding).
        enrolled_ids = {s["id"] for s in skills}
        missing_essential_ids = []
        if not enrolled_ids and career_skills_map:
            missing_essential_ids = [
                sid for sid, meta in career_skills_map.items()
                if meta.get("importance") == "essential"
            ]
            if not missing_essential_ids:
                sorted_career_skills = sorted(
                    career_skills_map.items(),
                    key=lambda pair: pair[1].get("importance_score") or 0.0,
                    reverse=True
                )
                missing_essential_ids = [sid for sid, _ in sorted_career_skills[:5]]

        if missing_essential_ids:
            try:
                all_skills_map = self.rec_service.get_cached_all_skills()
                auto_inserts = []
                for sid in missing_essential_ids:
                    sk = all_skills_map.get(sid)
                    if sk:
                        skills.append({
                            "id": sid,
                            "name": sk.get("name", "Core Skill"),
                            "category": sk.get("category", "Technical"),
                            "proficiency": 20,
                            "essential": True,
                            "tier": career_skills_map.get(sid, {}).get("tier") or 1,
                        })
                        auto_inserts.append({"user_id": user_id, "skill_id": sid, "proficiency": 20})
                if auto_inserts:
                    supabase_client.table("user_skills").insert(auto_inserts).execute()
            except Exception as e:
                logger.warning(f"Auto-backfill essential skills in daily drop notice: {e}")

        # 2B. Adaptive Daily Rotation & Multi-Skill Priority Ordering
        recent_focused_skill_ids = []
        try:
            past_res = (
                supabase_client.table("daily_drops")
                .select("drop_date, payload")
                .eq("user_id", user_id)
                .order("drop_date", desc=True)
                .limit(5)
                .execute()
            )
            recent_focused_skill_ids = [
                (row.get("payload") or {}).get("target_skill_id")
                for row in (past_res.data or [])
                if isinstance(row.get("payload"), dict) and row["payload"].get("target_skill_id")
            ]
        except Exception as e:
            logger.debug(f"Could not fetch past sprints for rotation: {e}")

        def rotation_priority(s):
            recency_penalty = 0
            if s["id"] in recent_focused_skill_ids:
                recency_index = recent_focused_skill_ids.index(s["id"])
                recency_penalty = max(10, 100 - (recency_index * 20))
            mastery_penalty = 50 if s["proficiency"] >= 80 else 0
            return (recency_penalty, not s["essential"], s["tier"], mastery_penalty, s["proficiency"])

        skills.sort(key=rotation_priority)
        if priority_index > 0 and len(skills) > 1:
            skills = skills[priority_index:] + skills[:priority_index]

        focus_skills = skills[:5] if skills else []
        target_skill = focus_skills[0] if focus_skills else None
        target_skill_id = target_skill["id"] if target_skill else None
        target_skill_name = target_skill["name"] if target_skill else "Core Competency"
        focus_skill_ids = [s["id"] for s in focus_skills if s.get("id")]
        skill_by_id = {s["id"]: s for s in skills if s.get("id")}

        # 3. Fetch existing verified candidate lessons across the learner's focus skills
        passed_lesson_ids = self.rec_service.history_service.get_passed_lesson_ids(user_id)
        candidates = []
        seen_cand_ids = set()
        if focus_skill_ids:
            table_res = supabase_client.table("micro_content").select("*").in_(
                "associated_skill_id", focus_skill_ids
            ).limit(60).execute()

            for item in (table_res.data or []):
                lid = item.get("id")
                sid = item.get("associated_skill_id")
                sk_obj = skill_by_id.get(sid)
                if not lid or lid in excluded or lid in seen_cand_ids or not sk_obj:
                    continue
                # Never re-serve a lesson the learner has already passed
                if lid in passed_lesson_ids:
                    continue
                if self._verify_lesson_relevance(item, sk_obj["name"], sid, career_title, onet_soc_code=onet_soc_code):
                    candidates.append(item)
                    seen_cand_ids.add(lid)

        # 3A-2. Multi-Competency Career Reservoir Top-up FIRST: check all remaining enrolled career skills in Supabase
        # before incurring live web/LLM ingestion latency.
        target_pool_size = (DAILY_DROP_SIZE + RESERVE_DROP_SIZE) if force_worker_topup else DAILY_DROP_SIZE
        if len(candidates) < (DAILY_DROP_SIZE + RESERVE_DROP_SIZE):
            other_skill_ids = [s["id"] for s in skills if s.get("id") and s["id"] not in focus_skill_ids]
            if other_skill_ids:
                other_res = supabase_client.table("micro_content").select("*").in_(
                    "associated_skill_id", other_skill_ids
                ).order("source_trust_score", desc=True).limit(30).execute()
                all_skills_map = self.rec_service.get_cached_all_skills()
                for item in (other_res.data or []):
                    lid = item.get("id")
                    sid = item.get("associated_skill_id")
                    sk_obj = skill_by_id.get(sid) or all_skills_map.get(sid)
                    if not lid or lid in excluded or lid in seen_cand_ids or not sk_obj:
                        continue
                    if lid in passed_lesson_ids:
                        continue
                    if not self._verify_lesson_relevance(item, sk_obj.get("name", ""), sid, career_title, onet_soc_code=onet_soc_code):
                        continue
                    candidates.append(item)
                    seen_cand_ids.add(lid)
                    if len(candidates) >= (DAILY_DROP_SIZE + RESERVE_DROP_SIZE):
                        break

        # 3B. Multi-Source Worker / Ingestion Acceleration (ONLY if Supabase reservoir lacks enough career-skill lessons)
        if len(candidates) < target_pool_size and focus_skills:
            by_skill_count: Dict[str, int] = {}
            for c in candidates:
                sid = c.get("associated_skill_id")
                by_skill_count[sid] = by_skill_count.get(sid, 0) + 1

            # Domain-strict adapter mapping (zero cross-domain contamination)
            from app.services.recommendation_service import resolve_career_domain_standard
            user_domain = resolve_career_domain_standard(career_title, onet_soc_code)
            if user_domain == "tech":
                non_video_adapters = ["structured_tutorial", "owasp", "open_textbook", "mdn", "arxiv"]
            elif user_domain in ("healthcare", "science"):
                non_video_adapters = ["clinical_science", "open_textbook", "structured_tutorial"]
            elif user_domain in ("business_finance", "business_admin"):
                non_video_adapters = ["finance", "structured_tutorial", "open_textbook"]
            elif user_domain == "engineering":
                non_video_adapters = ["structured_tutorial", "open_textbook", "arxiv", "osha"]
            else:
                non_video_adapters = ["structured_tutorial", "open_textbook"]

            gen_specs = []
            max_jit = 3 if len(candidates) < DAILY_DROP_SIZE else 2
            # Prioritize covering distinct missing focus skills (1 each first) before doubling up
            for idx, sk in enumerate(focus_skills):
                sid = sk["id"]
                have = by_skill_count.get(sid, 0)
                if have < 1:
                    pref = non_video_adapters if idx % 2 == 0 else (["youtube"] + non_video_adapters)
                    gen_specs.append((sk, pref))
                    if len(gen_specs) >= max_jit:
                        break
            if len(gen_specs) < max_jit:
                for idx, sk in enumerate(focus_skills):
                    sid = sk["id"]
                    have = by_skill_count.get(sid, 0) + sum(1 for g_sk, _ in gen_specs if g_sk["id"] == sid)
                    want = 2 if idx < 3 else 1
                    for slot in range(max(0, want - have)):
                        pref = (["youtube"] + non_video_adapters) if (idx + slot) % 2 == 0 else non_video_adapters
                        gen_specs.append((sk, pref))
                        if len(gen_specs) >= max_jit:
                            break
                    if len(gen_specs) >= max_jit:
                        break

            sem = asyncio.Semaphore(3)
            is_cold_career = len(candidates) < DAILY_DROP_SIZE
            jit_timeout = 24.0 if (is_cold_career or force_worker_topup) else 12.0

            async def _gen_one(sk_item: Dict[str, Any], pref_adapters: List[str]):
                async with sem:
                    try:
                        sname = sk_item["name"]
                        fast_subtopic_plan = {
                            "subtopic_focus": f"{sname} — Core Architecture & Operational Practice",
                            "target_difficulty": 2 if int(sk_item.get("proficiency", 20)) < 50 else 3,
                            "search_query": sname,
                            "preferred_adapters": pref_adapters,
                            "educational_regard_criteria": f"Must teach concrete technical mechanisms, standards, or workflows for {sname} in {career_title}.",
                            "planner_source": "jit_direct",
                        }
                        return await asyncio.wait_for(
                            self.rec_service.content_service.generate_dynamic_lesson_for_skill(
                                skill_id=sk_item["id"],
                                skill_name=sname,
                                category=sk_item.get("category", "Core"),
                                career_title=career_title,
                                target_proficiency=sk_item.get("proficiency", 20),
                                career_skill_context=career_skills_map.get(sk_item["id"], {}),
                                preferred_adapters=pref_adapters,
                                onet_soc_code=onet_soc_code,
                                subtopic_plan=fast_subtopic_plan,
                            ),
                            timeout=jit_timeout,
                        )
                    except Exception as e:
                        logger.warning(f"Daily Drop worker ingestion notice for {sk_item.get('name')}: {e}")
                        return None

            if gen_specs:
                gen_results = await asyncio.gather(*(_gen_one(sk, pr) for sk, pr in gen_specs), return_exceptions=True)
                for res_lesson in gen_results:
                    if isinstance(res_lesson, dict) and res_lesson.get("id"):
                        lid = res_lesson["id"]
                        sid = res_lesson.get("associated_skill_id")
                        sk_obj = skill_by_id.get(sid) or target_skill
                        if lid not in seen_cand_ids and sk_obj:
                            if self._verify_lesson_relevance(res_lesson, sk_obj["name"], sid, career_title, onet_soc_code=onet_soc_code):
                                candidates.append(res_lesson)
                                seen_cand_ids.add(lid)

        # 3C. Soft Exclusion Fallback if pool is still sparse (< DAILY_DROP_SIZE)
        if len(candidates) < DAILY_DROP_SIZE and excluded and focus_skill_ids:
            table_res = supabase_client.table("micro_content").select("*").in_(
                "associated_skill_id", focus_skill_ids
            ).limit(40).execute()
            for item in (table_res.data or []):
                lid = item.get("id")
                sid = item.get("associated_skill_id")
                sk_obj = skill_by_id.get(sid)
                if not lid or lid in seen_cand_ids or not sk_obj:
                    continue
                if lid in passed_lesson_ids:
                    continue
                if self._verify_lesson_relevance(item, sk_obj["name"], sid, career_title, onet_soc_code=onet_soc_code):
                    candidates.append(item)
                    seen_cand_ids.add(lid)
                    if len(candidates) >= (DAILY_DROP_SIZE + RESERVE_DROP_SIZE):
                        break

        # 3C-3. Sibling Career In Same Cognitive Field: Vector-Ranked Graceful Fallback (never blind trust-score sorting)
        if len(candidates) < (DAILY_DROP_SIZE + RESERVE_DROP_SIZE):
            from app.services.recommendation_service import resolve_career_domain_standard
            user_domain = resolve_career_domain_standard(career_title, onet_soc_code)
            all_skills_map = self.rec_service.get_cached_all_skills()

            # Compute semantic query vectors for the learner's target career and enrolled focus skills
            fallback_queries = [f"Career: {career_title}. Core skills: {', '.join(s['name'] for s in focus_skills[:4])}."]
            for s in focus_skills[:4]:
                fallback_queries.append(f"Lesson: {s['name']}. Target Skill: {s['name']}. Career: {career_title}.")
            try:
                fallback_q_vecs = await self.rec_service.embedding_service.get_embeddings_batch(fallback_queries)
            except Exception:
                fallback_q_vecs = []

            # 1) Query pgvector RPC match_micro_content for the semantically closest lessons in the reservoir
            rpc_rows: List[Dict[str, Any]] = []
            if fallback_q_vecs:
                try:
                    rpc_res = supabase_client.rpc(
                        "match_micro_content",
                        {
                            "query_embedding": fallback_q_vecs[0],
                            "match_threshold": 0.45,
                            "match_count": 60,
                        },
                    ).execute()
                    if rpc_res.data:
                        rpc_ids = [r["id"] for r in rpc_res.data if r.get("id")]
                        if rpc_ids:
                            full_res = supabase_client.table("micro_content").select("*").in_("id", rpc_ids).execute()
                            rpc_rows = full_res.data or []
                except Exception:
                    rpc_rows = []

            # Also pull reservoir rows (total reservoir is ~250 lessons) so domain-specific lessons aren't missed
            if len(rpc_rows) < 200:
                seen_r_ids = {r.get("id") for r in rpc_rows}
                field_res = supabase_client.table("micro_content").select("*").order("source_trust_score", desc=True).limit(300).execute()
                for r in (field_res.data or []):
                    if r.get("id") not in seen_r_ids:
                        rpc_rows.append(r)
                        seen_r_ids.add(r.get("id"))

            scored_fallbacks: List[tuple] = []
            enrolled_set = set(s["id"] for s in skills)
            med_flags = ("vital signs", "pharmacology", "nclex", "nursing", "patient care", "specimen collection", "clinical diagnosis", "dosages", "hospital")

            for item in rpc_rows:
                lid = item.get("id")
                sid = item.get("associated_skill_id")
                if not lid or lid in seen_cand_ids or lid in excluded:
                    continue
                if lid in passed_lesson_ids:
                    continue
                if not _is_adapter_compatible_with_career(item, career_title, onet_soc_code=onet_soc_code):
                    continue
                if not _lesson_matches_career(item, career_title, onet_soc_code=onet_soc_code, enrolled_skill_ids=enrolled_set):
                    continue
                title_lower = (item.get("title") or "").lower()
                url_lower = (item.get("source_url") or "").lower()
                if user_domain != "healthcare" and any(m in title_lower or m in url_lower for m in med_flags):
                    continue

                item_emb = item.get("embedding")
                best_vec_sim = 0.0
                if fallback_q_vecs and item_emb:
                    for qv in fallback_q_vecs:
                        sim = _cosine_similarity(qv, item_emb)
                        if sim is not None and sim > best_vec_sim:
                            best_vec_sim = float(sim)
                item["similarity"] = best_vec_sim if best_vec_sim > 0 else 0.60
                is_enrolled = 1 if sid in enrolled_set else 0
                scored_fallbacks.append((is_enrolled, best_vec_sim, float(item.get("source_trust_score") or 0.8), item))

            # Sort enrolled-skill matches first, then strict semantic relevance!
            scored_fallbacks.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)

            # Tier 1: Strong semantic match (>= 0.58 cosine similarity)
            for _, sim_val, _, item in scored_fallbacks:
                if sim_val < 0.58 and len(candidates) >= DAILY_DROP_SIZE:
                    break
                if sim_val >= 0.58:
                    candidates.append(item)
                    seen_cand_ids.add(item["id"])
                    if len(candidates) >= (DAILY_DROP_SIZE + RESERVE_DROP_SIZE):
                        break

            # Tier 2: Graceful guarantee so user is NEVER left with < 3 lessons in their drop,
            # taking the highest-similarity same-field lessons available.
            if len(candidates) < DAILY_DROP_SIZE:
                for _, sim_val, _, item in scored_fallbacks:
                    if item["id"] in seen_cand_ids:
                        continue
                    candidates.append(item)
                    seen_cand_ids.add(item["id"])
                    if len(candidates) >= DAILY_DROP_SIZE:
                        break

            # Tier 3: Ultimate safety net — only if the learner's exact field had fewer than 3 lessons in the reservoir,
            # pick the semantically closest compatible lessons (never nuclear/medical cross-contamination).
            if len(candidates) < DAILY_DROP_SIZE and rpc_rows:
                adj_scored: List[tuple] = []
                for item in rpc_rows:
                    lid = item.get("id")
                    if not lid or lid in seen_cand_ids or lid in excluded:
                        continue
                    if lid in passed_lesson_ids:
                        continue
                    if not _is_adapter_compatible_with_career(item, career_title, onet_soc_code=onet_soc_code):
                        continue
                    if not _lesson_matches_career(item, career_title, onet_soc_code=onet_soc_code, enrolled_skill_ids=enrolled_set):
                        continue
                    title_lower = (item.get("title") or "").lower()
                    url_lower = (item.get("source_url") or "").lower()
                    if user_domain != "healthcare" and any(m in title_lower or m in url_lower for m in med_flags):
                        continue
                    item_emb = item.get("embedding")
                    best_vec_sim = 0.0
                    if fallback_q_vecs and item_emb:
                        for qv in fallback_q_vecs:
                            sim = _cosine_similarity(qv, item_emb)
                            if sim is not None and sim > best_vec_sim:
                                best_vec_sim = float(sim)
                    item["similarity"] = best_vec_sim if best_vec_sim > 0 else 0.55
                    adj_scored.append((best_vec_sim, float(item.get("source_trust_score") or 0.8), item))
                adj_scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
                for sim_val, _, item in adj_scored:
                    if item["id"] in seen_cand_ids:
                        continue
                    candidates.append(item)
                    seen_cand_ids.add(item["id"])
                    if len(candidates) >= DAILY_DROP_SIZE:
                        break

        # 3D. Stage 2 Hybrid RRF + Proficiency Difficulty Fit + History Cooldown Re-Ranking
        if len(candidates) > 1 and focus_skills:
            try:
                all_skills_map = self.rec_service.get_cached_all_skills()
                for item in candidates:
                    if not item.get("skill_name"):
                        sid = item.get("associated_skill_id")
                        item["skill_name"] = (all_skills_map.get(sid) or skill_by_id.get(sid) or {}).get("name", "")

                per_skill_queries = [
                    f"Lesson: {s['name']}. Target Skill: {s['name']} ({s.get('category') or 'Core'}). Career: {career_title}."
                    for s in focus_skills
                ]
                skill_vecs = await self.rec_service.embedding_service.get_embeddings_batch(per_skill_queries)
                skill_vec_map = {s["id"]: v for s, v in zip(focus_skills, skill_vecs)}

                for item in candidates:
                    sid = item.get("associated_skill_id")
                    q_v = skill_vec_map.get(sid) or (skill_vecs[0] if skill_vecs else None)
                    sim = _cosine_similarity(q_v, item.get("embedding")) if q_v else None
                    item["similarity"] = float(sim) if sim is not None else 0.72

                frontier_q = f"Curriculum and practical instructional concepts for {career_title}."
                candidates = self.rec_service._apply_reciprocal_rank_fusion(
                    candidates, frontier_q, [s["name"] for s in focus_skills]
                )
                user_activity_map = self.rec_service.history_service.get_user_activity_map(user_id)

                def _daily_drop_rank_score(item: Dict[str, Any]) -> float:
                    base_sim = float(item.get("hybrid_score") or item.get("similarity") or 0.72)
                    sid = item.get("associated_skill_id")
                    sk_obj = skill_by_id.get(sid) or target_skill or {}
                    s_prof = int(sk_obj.get("proficiency", 20))
                    expected_diff = max(1, min(5, round(s_prof / 22.0) + 1))
                    item_diff = int(item.get("difficulty_level") or 2)
                    if item_diff > (expected_diff + 1):
                        diff_mult = max(0.45, 1.0 - 0.25 * (item_diff - expected_diff))
                    elif item_diff <= expected_diff:
                        diff_mult = 1.08
                    else:
                        diff_mult = 1.0

                    src_mult = _source_quality_multiplier(item, career_title)

                    # History cooldown: penalize lessons seen on previous days that were ignored
                    act = user_activity_map.get(item.get("id"), {})
                    times_rec = int(act.get("times_recommended") or 0)
                    opened = bool(act.get("opened_at"))
                    if opened:
                        act_mult = 1.10  # Boost in-progress lessons opened by learner
                    elif times_rec >= 1:
                        act_mult = max(0.50, 0.82 ** min(times_rec, 4))
                    else:
                        act_mult = 1.05  # Fresh unseen lesson bonus

                    enrolled_mult = 1.65 if sid in enrolled_ids else 0.55
                    return base_sim * diff_mult * src_mult * act_mult * enrolled_mult

                candidates.sort(key=_daily_drop_rank_score, reverse=True)
            except Exception as rank_err:
                logger.debug(f"Daily drop candidate ranking fallback: {rank_err}")

        # 3E. Interleaved Multi-Skill & Source-Diverse Partitioning (3 Active + 3 Reserve)
        # Prevent any single skill from monopolizing active slots (1 per skill when multiple skills exist)
        active_candidates: List[Dict[str, Any]] = []
        reserve_candidates: List[Dict[str, Any]] = []
        skill_counts_active: Dict[str, int] = {}
        max_per_skill = 1 if len({c.get("associated_skill_id") for c in candidates}) >= 3 else 2

        for cand in candidates:
            sid = cand.get("associated_skill_id")
            if len(active_candidates) < DAILY_DROP_SIZE and skill_counts_active.get(sid, 0) < max_per_skill:
                active_candidates.append(cand)
                skill_counts_active[sid] = skill_counts_active.get(sid, 0) + 1
            else:
                reserve_candidates.append(cand)

        # If active_candidates still has < DAILY_DROP_SIZE, top up from reserve_candidates
        while len(active_candidates) < DAILY_DROP_SIZE and reserve_candidates:
            active_candidates.append(reserve_candidates.pop(0))

        reserve_candidates = reserve_candidates[:RESERVE_DROP_SIZE]
        active_lesson_ids = [c["id"] for c in active_candidates]
        reserve_lesson_ids = [c["id"] for c in reserve_candidates]
        active_skill_names = []
        for c in active_candidates:
            sname = (skill_by_id.get(c.get("associated_skill_id")) or {}).get("name")
            if sname and sname not in active_skill_names:
                active_skill_names.append(sname)

        return {
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "sprint_date": sprint_date,
            "target_skill_id": target_skill_id,
            "target_skill_name": target_skill_name,
            "focus_skill_names": active_skill_names or ([target_skill_name] if target_skill_name else []),
            "active_lesson_ids": active_lesson_ids,
            "reserve_lesson_ids": reserve_lesson_ids,
            "lesson_ids": active_lesson_ids,
            "passed_lesson_ids": [],
            "rerolls_used": rerolls_used,
            "is_completed": False,
            "created_at": _now_utc().isoformat(),
        }

    async def _hydrate_drop(self, drop: Dict[str, Any], user_id: str) -> Dict[str, Any]:
        """Fetches full lesson details for the IDs in the daily drop using unified JSON + column hydration."""
        lesson_ids = drop.get("active_lesson_ids") or drop.get("lesson_ids", [])
        lessons = []

        if lesson_ids:
            res = supabase_client.table("micro_content").select("*").in_("id", lesson_ids).execute()
            lesson_map = {item["id"]: item for item in (res.data or [])}
            all_skills_map = self.rec_service.get_cached_all_skills()

            passed_set = set(drop.get("passed_lesson_ids", []))
            for lid in lesson_ids:
                raw = lesson_map.get(lid)
                if not raw:
                    continue
                hydrated_item = hydrate_micro_content_row(
                    raw,
                    all_skills_map=all_skills_map,
                    fallback_skill_name=drop.get("target_skill_name") or "Core Skill",
                    passed_set=passed_set,
                )
                lessons.append(hydrated_item)

        streak_info = self.get_streak_info(user_id)
        now = _now_utc()
        tomorrow = datetime(now.year, now.month, now.day, tzinfo=timezone.utc) + timedelta(days=1)
        seconds_until_next = int((tomorrow - now).total_seconds())

        focus_names = drop.get("focus_skill_names") or []
        if not focus_names and lessons:
            for l in lessons:
                if l.get("skill_name") and l["skill_name"] not in focus_names:
                    focus_names.append(l["skill_name"])

        return {
            "id": drop.get("id"),
            "sprint_date": drop.get("sprint_date"),
            "target_skill_id": drop.get("target_skill_id"),
            "target_skill_name": drop.get("target_skill_name"),
            "focus_skill_names": focus_names,
            "lessons": lessons,
            "reserve_count": len(drop.get("reserve_lesson_ids", [])),
            "passed_count": len(drop.get("passed_lesson_ids", [])),
            "total_count": len(lessons),
            "is_completed": drop.get("is_completed", False),
            "rerolls_used": drop.get("rerolls_used", 0),
            "can_reroll": drop.get("rerolls_used", 0) < 1 and not drop.get("is_completed", False),
            "streak": streak_info,
            "seconds_until_next_drop": seconds_until_next,
        }

