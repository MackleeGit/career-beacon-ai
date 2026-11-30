"""
Learning History Service:
Manages persistent learning history in Supabase across two dimensions:
  1. Assessment History (`assessment_attempts`):
     Every quiz attempt with answers, score, pass/fail, timestamp, and sequential attempt_number.
  2. Interaction & Activity (`user_content_activity`):
     Impressions, opening, completion, and repetition tracking for content deduplication.
"""

import logging
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from app.core.database import supabase_client

logger = logging.getLogger("career_beacon.learning_history_service")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class LearningHistoryService:
    # -------------------------------------------------------------------------
    # 1. Assessment Attempt History
    # -------------------------------------------------------------------------

    def get_attempts_for_lesson(self, user_id: str, lesson_id: str) -> List[Dict[str, Any]]:
        """Retrieves all historical assessment attempts for a user on a given lesson."""
        try:
            res = (
                supabase_client.table("assessment_attempts")
                .select("*")
                .eq("user_id", user_id)
                .eq("lesson_id", lesson_id)
                .order("attempt_number", desc=False)
                .execute()
            )
            return res.data or []
        except Exception as e:
            logger.error(f"Failed fetching assessment_attempts: {e}")
            return []

    def get_passed_lesson_ids(self, user_id: str) -> set:
        """Fetches all lesson IDs passed by the learner in one batch query (eliminates N+1 DB calls)."""
        try:
            res = (
                supabase_client.table("assessment_attempts")
                .select("lesson_id")
                .eq("user_id", user_id)
                .eq("passed", True)
                .execute()
            )
            return {row["lesson_id"] for row in (res.data or []) if row.get("lesson_id")}
        except Exception as e:
            logger.error(f"Failed fetching passed lesson IDs: {e}")
            return set()

    def has_passed_lesson(self, user_id: str, lesson_id: str) -> bool:
        """Returns True if the learner has ever passed this lesson in any historical attempt."""
        try:
            res = (
                supabase_client.table("assessment_attempts")
                .select("id")
                .eq("user_id", user_id)
                .eq("lesson_id", lesson_id)
                .eq("passed", True)
                .limit(1)
                .execute()
            )
            return bool(res.data and len(res.data) > 0)
        except Exception as e:
            logger.error(f"Failed checking passed lesson: {e}")
            return False

    def record_attempt(
        self,
        user_id: str,
        lesson_id: str,
        skill_id: Optional[str],
        answers: Dict[Any, str],
        score: int,
        total: int,
        percentage: float,
        passed: bool,
    ) -> Dict[str, Any]:
        """
        Durably records an assessment attempt in Supabase with attempt sequence number.
        Retakes append a new attempt rather than overwriting historical records.
        """
        existing = self.get_attempts_for_lesson(user_id, lesson_id)
        attempt_number = len(existing) + 1

        record = {
            "user_id": user_id,
            "lesson_id": lesson_id,
            "skill_id": skill_id,
            "attempt_number": attempt_number,
            "answers": {str(k): str(v) for k, v in answers.items()},
            "score": score,
            "total": total,
            "percentage": percentage,
            "passed": passed,
            "created_at": _now_iso(),
        }

        supabase_client.table("assessment_attempts").insert(record).execute()
        return record

    # -------------------------------------------------------------------------
    # 2. User Content Activity & Interaction Tracking
    # -------------------------------------------------------------------------

    def get_user_activity_map(self, user_id: str) -> Dict[str, Dict[str, Any]]:
        """Returns map of content_id -> activity details for the learner."""
        activity_map: Dict[str, Dict[str, Any]] = {}
        try:
            res = (
                supabase_client.table("user_content_activity")
                .select("*")
                .eq("user_id", user_id)
                .execute()
            )
            for row in (res.data or []):
                activity_map[row["content_id"]] = row
        except Exception as e:
            logger.error(f"Failed fetching user_content_activity: {e}")
        return activity_map

    def record_impressions(self, user_id: str, content_ids: List[str]) -> None:
        """
        Records that learning resources were displayed in the learner's recommendation feed.
        Increments times_recommended and updates last_seen_at.
        """
        if not content_ids:
            return

        now = _now_iso()
        for cid in content_ids:
            try:
                existing_res = (
                    supabase_client.table("user_content_activity")
                    .select("times_recommended")
                    .eq("user_id", user_id)
                    .eq("content_id", cid)
                    .execute()
                )
                if existing_res.data:
                    current_times = existing_res.data[0].get("times_recommended", 1)
                    supabase_client.table("user_content_activity").update({
                        "times_recommended": current_times + 1,
                        "last_seen_at": now,
                    }).eq("user_id", user_id).eq("content_id", cid).execute()
                else:
                    supabase_client.table("user_content_activity").insert({
                        "user_id": user_id,
                        "content_id": cid,
                        "first_seen_at": now,
                        "last_seen_at": now,
                        "times_recommended": 1,
                    }).execute()
            except Exception as e:
                logger.warning(f"Failed recording impression for {cid}: {e}")

    def record_content_open(self, user_id: str, content_id: str) -> None:
        """Records when a learner opens a learning resource."""
        now = _now_iso()
        try:
            res = (
                supabase_client.table("user_content_activity")
                .select("times_recommended")
                .eq("user_id", user_id)
                .eq("content_id", content_id)
                .execute()
            )
            if res.data:
                supabase_client.table("user_content_activity").update({
                    "opened_at": now,
                    "last_seen_at": now,
                }).eq("user_id", user_id).eq("content_id", content_id).execute()
            else:
                supabase_client.table("user_content_activity").insert({
                    "user_id": user_id,
                    "content_id": content_id,
                    "first_seen_at": now,
                    "last_seen_at": now,
                    "opened_at": now,
                    "times_recommended": 1,
                }).execute()
        except Exception as e:
            logger.warning(f"Failed recording content open for {content_id}: {e}")

    def record_content_completion(self, user_id: str, content_id: str) -> None:
        """Records when a learner marks a learning resource complete."""
        now = _now_iso()
        try:
            res = (
                supabase_client.table("user_content_activity")
                .select("times_recommended")
                .eq("user_id", user_id)
                .eq("content_id", content_id)
                .execute()
            )
            if res.data:
                supabase_client.table("user_content_activity").update({
                    "completed_at": now,
                    "last_seen_at": now,
                }).eq("user_id", user_id).eq("content_id", content_id).execute()
            else:
                supabase_client.table("user_content_activity").insert({
                    "user_id": user_id,
                    "content_id": content_id,
                    "first_seen_at": now,
                    "last_seen_at": now,
                    "completed_at": now,
                    "times_recommended": 1,
                }).execute()
        except Exception as e:
            logger.warning(f"Failed recording content completion for {content_id}: {e}")


learning_history_service = LearningHistoryService()
