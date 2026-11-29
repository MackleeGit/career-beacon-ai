"""
backend/app/services/ingestion_batch_service.py
------------------------------------------------
Git-Commit Style Ingestion Ledger Service:
Maintains audit trail of all ingestion instances (commits):
- Commit Hash (7-char hex)
- Source adapters, URLs, and trust scores
- Associated skill and career targets
- Status governance: Approved / Pending / Disapproved (Rejected)
- Lesson-level editing (title, overview, quizzes, skill alignment)
Dual-layer persistence: Supabase + durable local fallback.
"""

import json
import uuid
import hashlib
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

from app.core.database import supabase_client


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _generate_commit_hash(seed: str) -> str:
    h = hashlib.sha256(f"{seed}-{uuid.uuid4().hex}".encode("utf-8")).hexdigest()
    return h[:7]


class IngestionBatchService:
    def __init__(self):
        pass

    @staticmethod
    def _to_db_row(record: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": record["id"],
            "commit_hash": record["commit_hash"],
            "message": record.get("message") or "",
            "career_title": record.get("career_title"),
            "skill_name": record.get("skill_name"),
            "status": record.get("status") or "approved",
            "author": record.get("author") or "Admin / Ingestion Worker",
            "sources": record.get("sources") or [],
            "lesson_ids": record.get("lesson_ids") or [],
            "lesson_count": int(record.get("lesson_count") or 0),
            "quiz_count": int(record.get("quiz_count") or 0),
            "summary": record.get("summary") or "",
            "created_at": record.get("created_at") or _utc_now_iso(),
            "updated_at": record.get("updated_at") or record.get("created_at") or _utc_now_iso(),
        }

    def list_batches(self) -> List[Dict[str, Any]]:
        try:
            res = (
                supabase_client.table("ingestion_batches")
                .select("*")
                .order("created_at", desc=True)
                .execute()
            )
            return res.data or []
        except Exception as e:
            print(f"[ingestion-batch] Supabase list error: {e}")
            return []

    def get_batch(self, batch_id: str) -> Optional[Dict[str, Any]]:
        for b in self.list_batches():
            if b.get("id") == batch_id or b.get("commit_hash") == batch_id:
                return b
        return None

    def record_commit(
        self,
        career_title: str,
        skill_name: str,
        sources: List[Dict[str, Any]],
        lesson_ids: List[str],
        message: Optional[str] = None,
        author: str = "Admin / Ingestion Worker",
        status: str = "approved",
        skill_id: Optional[str] = None,
        started_at: Optional[str] = None,
        finished_at: Optional[str] = None,
        duration_seconds: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Creates a new git-commit style record for an ingestion sweep or live probe."""
        commit_hash = _generate_commit_hash(f"{career_title}-{skill_name}")
        batch_id = f"commit-{commit_hash}"
        commit_msg = message or f"Ingested {len(lesson_ids)} lesson(s) for {career_title} ({skill_name})"

        now_iso = finished_at or _utc_now_iso()
        timing_note = ""
        if started_at or duration_seconds is not None:
            parts = []
            if started_at:
                parts.append(f"Started {started_at[11:19]} UTC")
            parts.append(f"Finished {now_iso[11:19]} UTC")
            if duration_seconds is not None:
                parts.append(f"Duration {duration_seconds:.1f}s")
            timing_note = f" ({' · '.join(parts)})"

        record = {
            "id": batch_id,
            "commit_hash": commit_hash,
            "message": commit_msg,
            "career_title": career_title,
            "skill_id": skill_id,
            "skill_name": skill_name,
            "status": status,
            "author": author,
            "created_at": now_iso,
            "updated_at": now_iso,
            "sources": sources,
            "lesson_ids": lesson_ids,
            "lesson_count": len(lesson_ids),
            "quiz_count": len(lesson_ids) * 5,
            "summary": f"Autonomous ingestion sweep targeting {skill_name} across {len(sources)} verified sources.{timing_note}"
        }

        supabase_client.table("ingestion_batches").upsert(
            self._to_db_row(record),
            on_conflict="id",
        ).execute()
        return record

    def get_skill_work_ledger(self) -> Dict[str, str]:
        """
        Returns a mapping of normalized skill keys (`skill_id` and lowercase `skill_name`)
        to the ISO timestamp of their most recent ingestion commit, enabling round-robin
        skill rotation across scheduled worker cycles without repeating recently worked skills.
        """
        ledger: Dict[str, str] = {}
        for b in self.list_batches():
            ts = b.get("created_at") or ""
            sid = (b.get("skill_id") or "").strip()
            sname = (b.get("skill_name") or "").strip().lower()
            if sid and (sid not in ledger or ts > ledger[sid]):
                ledger[sid] = ts
            if sname and (sname not in ledger or ts > ledger[sname]):
                ledger[sname] = ts
        return ledger

    def set_batch_status(self, batch_id: str, new_status: str) -> Optional[Dict[str, Any]]:
        """Approve or reject an entire ingestion batch."""
        if new_status not in ("approved", "rejected", "pending"):
            raise ValueError("Status must be approved, rejected, or pending")

        now_iso = _utc_now_iso()
        target_batch: Optional[Dict[str, Any]] = None

        res = (
            supabase_client.table("ingestion_batches")
            .select("*")
            .or_(f"id.eq.{batch_id},commit_hash.eq.{batch_id}")
            .limit(1)
            .execute()
        )
        if res.data:
            target_batch = dict(res.data[0])
            target_batch["status"] = new_status
            target_batch["updated_at"] = now_iso
            supabase_client.table("ingestion_batches").update({
                "status": new_status,
                "updated_at": now_iso,
            }).eq("id", target_batch["id"]).execute()

        if target_batch is not None:

            # Cascade review_status to all associated lessons in micro_content
            lesson_ids = target_batch.get("lesson_ids", [])
            for lid in lesson_ids:
                try:
                    res = supabase_client.table("micro_content").select("content").eq("id", lid).execute()
                    if res.data:
                        raw_c = res.data[0].get("content")
                        c_dict = json.loads(raw_c) if isinstance(raw_c, str) else (raw_c or {})
                        c_dict["review_status"] = new_status
                        supabase_client.table("micro_content").update({
                            "content": json.dumps(c_dict)
                        }).eq("id", lid).execute()
                except Exception as cascade_err:
                    print(f"[ingestion-batch] Cascade error on lesson {lid}: {cascade_err}")

        return target_batch

    def edit_lesson(
        self,
        lesson_id: str,
        title: Optional[str] = None,
        summary: Optional[str] = None,
        concept_overview: Optional[str] = None,
        practice_scenario: Optional[str] = None,
        difficulty_level: Optional[int] = None,
        quizzes: Optional[List[Dict[str, Any]]] = None,
        associated_skill_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Allows administrator to edit an ingested lesson, its questions, or its skill link."""
        res = supabase_client.table("micro_content").select("*").eq("id", lesson_id).execute()
        if not res.data:
            raise ValueError(f"Lesson '{lesson_id}' not found in Supabase micro_content")

        row = res.data[0]
        raw_c = row.get("content")
        c_dict = json.loads(raw_c) if isinstance(raw_c, str) else (raw_c or {})

        update_fields: Dict[str, Any] = {"updated_at": _utc_now_iso()}

        if title is not None and title.strip():
            update_fields["title"] = title.strip()
            c_dict["title"] = title.strip()

        if summary is not None:
            clean_sum = summary.strip()
            update_fields["summary"] = clean_sum
            c_dict["summary"] = clean_sum
            c_dict["summary_bullets"] = [line.strip("-• ").strip() for line in clean_sum.splitlines() if line.strip()]

        if concept_overview is not None:
            c_dict["concept_overview"] = concept_overview.strip()

        if practice_scenario is not None:
            c_dict["practice_scenario"] = practice_scenario.strip()

        if difficulty_level is not None:
            update_fields["difficulty_level"] = int(difficulty_level)
            c_dict["difficulty_level"] = int(difficulty_level)

        if quizzes is not None:
            update_fields["quizzes"] = quizzes
            c_dict["quizzes"] = quizzes

        if associated_skill_id is not None:
            update_fields["associated_skill_id"] = associated_skill_id
            c_dict["associated_skill_id"] = associated_skill_id

        update_fields["content"] = json.dumps(c_dict)

        # Schema-resilient progressive update: drop optional columns if DB schema omits them
        attempt_fields = dict(update_fields)
        for _ in range(len(update_fields)):
            try:
                supabase_client.table("micro_content").update(attempt_fields).eq("id", lesson_id).execute()
                break
            except Exception as col_err:
                err_msg = str(col_err)
                dropped = False
                for col in list(attempt_fields.keys()):
                    if col != "content" and col in err_msg:
                        attempt_fields.pop(col, None)
                        dropped = True
                        break
                if not dropped:
                    if attempt_fields != {"content": update_fields["content"]}:
                        attempt_fields = {"content": update_fields["content"]}
                    else:
                        raise
        return {
            "status": "success",
            "lesson_id": lesson_id,
            "message": "Lesson content and checkpoint questions successfully updated.",
            "updated_fields": list(attempt_fields.keys()),
        }


ingestion_batch_service = IngestionBatchService()

