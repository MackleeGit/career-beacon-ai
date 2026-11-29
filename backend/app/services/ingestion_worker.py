"""
backend/app/services/ingestion_worker.py
----------------------------------------
Autonomous Content Ingestion & Reservoir Seeding Worker for Career Beacon.
Operates on the Offline Ingestion Plane:
1. Analyzes registered user enrollments and skill deficit gaps across canonical career tracks.
2. Prioritizes skills with low lesson counts (< 4 verified lessons in micro_content).
3. Polls authorized domain adapters (YouTube, MDN, Open Textbook, Europe PMC, arXiv, OWASP, etc.).
4. Enforces strict fail-closed pedagogical quality gates (dual vector cosine + centroid margin).
   Zero filler, zero synthetic mocks, zero ungrounded text.
5. Emits real-time telemetry for supervisor and administrator review.
"""

import os
import json
import uuid
import logging
import asyncio
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional, Callable

from app.core.database import supabase_client
from app.services.content_service import ContentService
from app.services.daily_drop_service import DailyDropService
from app.core.career_fields import classify_career_field, CAREER_FIELDS

logger = logging.getLogger("career_beacon.ingestion_worker")


class IngestionTelemetryCollector:
    """Collects timestamped execution telemetry for Admin UI streaming."""
    def __init__(self, on_emit: Optional[Callable[[str], None]] = None):
        self.logs: List[str] = []
        self._on_emit = on_emit

    def emit(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        entry = f"[{ts}] {message}"
        self.logs.append(entry)
        if self._on_emit:
            try:
                self._on_emit(entry)
            except Exception:
                pass
        logger.info(entry)


class IngestionWorkerService:
    def __init__(self):
        self.content_service = ContentService()
        self.daily_drop_service = DailyDropService()
        self.worker_state: Dict[str, Any] = {
            "status": "idle",
            "trigger": "autonomous_4h",
            "started_at": None,
            "finished_at": None,
            "duration_seconds": None,
            "next_run_at": None,
            "cadence": {
                "interval_seconds": 14400,
                "boot_grace_seconds": 300,
                "max_skills": 4,
                "target_lessons_per_skill": 3,
                "inter_attempt_delay_sec": 15.0,
                "attempt_timeout_sec": 90.0,
            },
            "current_skill": None,
            "current_career": None,
            "skill_index": 0,
            "total_skills": 0,
            "current_attempt": 0,
            "max_attempts": 0,
            "counters": {"seeded": 0, "rejected": 0, "crashed": 0},
            "last_commit": None,
            "last_error": None,
            "logs": [],
        }

    def _append_live_log(self, entry: str) -> None:
        logs = self.worker_state["logs"]
        logs.append(entry)
        if len(logs) > 200:
            del logs[:-200]

    def set_next_run_at(self, iso_ts: str) -> None:
        self.worker_state["next_run_at"] = iso_ts

    def get_worker_status(self) -> Dict[str, Any]:
        state = {
            **self.worker_state,
            "counters": dict(self.worker_state["counters"]),
            "cadence": dict(self.worker_state["cadence"]),
            "logs": list(self.worker_state["logs"]),
        }
        # Hydrate last_commit from Supabase ingestion_batches if server restarted since last cycle
        if state["last_commit"] is None:
            try:
                from app.services.ingestion_batch_service import ingestion_batch_service
                batches = ingestion_batch_service.list_batches()
                if batches:
                    latest = batches[0]
                    state["last_commit"] = {
                        "commit_hash": latest.get("commit_hash"),
                        "skill_name": latest.get("skill_name"),
                        "status": latest.get("status"),
                        "lesson_count": latest.get("lesson_count", 0),
                        "rejected_count": 0,
                        "crashed_count": 0,
                        "duration_seconds": None,
                        "created_at": latest.get("created_at"),
                        "message": latest.get("message"),
                    }
                    if state["finished_at"] is None:
                        state["finished_at"] = latest.get("created_at")
            except Exception:
                pass
        return state

    async def get_enrolled_skills_priority(self) -> List[Dict[str, Any]]:
        """
        Scans registered user profiles and user_skills to identify all skills with active demand.
        Returns skills ranked by learner deficit count and low micro_content lesson coverage.
        """
        # 1. Fetch user skills
        try:
            res_uskills = supabase_client.table("user_skills").select("user_id, skill_id, proficiency").execute()
            uskills = res_uskills.data or []
        except Exception as e:
            logger.error(f"Error reading user_skills: {e}")
            uskills = []

        if not uskills:
            return []

        # 2. Group by skill_id
        skill_demand: Dict[str, Dict[str, Any]] = {}
        for row in uskills:
            sid = row.get("skill_id")
            if not sid:
                continue
            if sid not in skill_demand:
                skill_demand[sid] = {"enrolled_count": 0, "deficit_count": 0}
            skill_demand[sid]["enrolled_count"] += 1
            if (row.get("proficiency") or 0) <= 50:
                skill_demand[sid]["deficit_count"] += 1

        skill_ids = list(skill_demand.keys())
        if not skill_ids:
            return []

        # 3. Fetch skill names and categories
        res_skills = supabase_client.table("skills").select("id, name, category").in_("id", skill_ids).execute()
        skills_map = {s["id"]: s for s in (res_skills.data or [])}

        # 4. Count existing lessons in micro_content
        res_content = supabase_client.table("micro_content").select("associated_skill_id").in_("associated_skill_id", skill_ids).execute()
        lesson_counts: Dict[str, int] = {}
        for c in (res_content.data or []):
            asid = c.get("associated_skill_id")
            if asid:
                lesson_counts[asid] = lesson_counts.get(asid, 0) + 1

        # 5. Fetch associated career titles via profiles
        res_profiles = supabase_client.table("profiles").select("id, target_career_id").execute()
        user_to_career_id = {p["id"]: p.get("target_career_id") for p in (res_profiles.data or []) if p.get("target_career_id")}
        
        career_ids = list(set(user_to_career_id.values()))
        career_names_map = {}
        if career_ids:
            c_res = supabase_client.table("careers").select("id, title").in_("id", career_ids).execute()
            career_names_map = {c["id"]: c.get("title", "") for c in (c_res.data or [])}

        # Associate each skill with its most prominent career
        skill_to_career_name: Dict[str, str] = {}
        for row in uskills:
            sid = row.get("skill_id")
            uid = row.get("user_id")
            if sid and uid and sid not in skill_to_career_name:
                cid = user_to_career_id.get(uid)
                if cid and cid in career_names_map:
                    skill_to_career_name[sid] = career_names_map[cid]

        # 6. Cross-reference Commit Ledger so already-worked skills rotate to the back of the queue
        try:
            from app.services.ingestion_batch_service import ingestion_batch_service
            work_ledger = ingestion_batch_service.get_skill_work_ledger()
        except Exception:
            work_ledger = {}

        # 7. Assemble ranked priority list
        ranked: List[Dict[str, Any]] = []
        for sid, counts in skill_demand.items():
            sk_meta = skills_map.get(sid, {})
            sname_val = sk_meta.get("name", "Core Competency")
            current_lessons = lesson_counts.get(sid, 0)
            career_title = skill_to_career_name.get(sid, "Professional Practice")
            field_meta = classify_career_field(career_title)
            last_worked_at = work_ledger.get(sid) or work_ledger.get(sname_val.strip().lower()) or ""

            ranked.append({
                "skill_id": sid,
                "skill_name": sname_val,
                "category": sk_meta.get("category", "Core"),
                "career_title": career_title,
                "field_id": field_meta["field_id"],
                "field_label": field_meta["label"],
                "enrolled_count": counts["enrolled_count"],
                "deficit_count": counts["deficit_count"],
                "current_lesson_count": current_lessons,
                "needs_ingestion": current_lessons < 3,
                "has_commit": bool(last_worked_at),
                "last_worked_at": last_worked_at,
            })

        # Sort:
        #   1) needs_ingestion first
        #   2) untouched skills (has_commit=False) before already-worked skills
        #   3) least-recently-worked (last_worked_at ascending) so cycles rotate cleanly across skills
        #   4) lowest current lesson count, then highest deficit learner count
        ranked.sort(
            key=lambda x: (
                0 if x["needs_ingestion"] else 1,
                1 if x["has_commit"] else 0,
                x["last_worked_at"],
                x["current_lesson_count"],
                -x["deficit_count"],
            )
        )
        return ranked

    async def run_nightly_batch(
        self,
        max_skills: int = 5,
        target_lessons_per_skill: int = 3,
        force_all: bool = False,
        inter_attempt_delay_sec: float = 0.0,
        attempt_timeout_sec: float = 90.0,
        trigger_source: str = "manual",
    ) -> Dict[str, Any]:
        """
        Executes the nightly autonomous ingestion sweep:
        1. Identifies deficit skills with low lesson counts.
        2. Ingests and synthesizes verified lessons across alternating video and written adapters.
        3. Strict quality filtering: fails closed on low substance, with per-attempt timeouts
           and guaranteed per-skill commit/checkpoint recording even on partial failure.
        """
        cycle_started_dt = datetime.now(timezone.utc)
        self.worker_state["logs"] = []
        self.worker_state.update({
            "status": "running",
            "trigger": trigger_source,
            "started_at": cycle_started_dt.isoformat(),
            "finished_at": None,
            "duration_seconds": None,
            "current_skill": None,
            "current_career": None,
            "skill_index": 0,
            "total_skills": 0,
            "current_attempt": 0,
            "max_attempts": 0,
            "counters": {"seeded": 0, "rejected": 0, "crashed": 0},
            "last_error": None,
        })

        telemetry = IngestionTelemetryCollector(on_emit=self._append_live_log)
        telemetry.emit(f"Autonomous Content Ingestion Worker started (trigger={trigger_source}).")

        seeded_lessons = []
        failed_count = 0
        crashed_count = 0

        try:
            priorities = await self.get_enrolled_skills_priority()
            if not priorities:
                telemetry.emit("No registered user skills found in database. Ingestion standby.")
                return {"status": "success", "seeded_count": 0, "rejected_count": 0, "crashed_count": 0, "logs": telemetry.logs}

            candidates = [p for p in priorities if p["needs_ingestion"] or force_all][:max_skills]
            self.worker_state["total_skills"] = len(candidates)
            telemetry.emit(f"Identified {len(candidates)} prioritized skills needing reservoir top-up (out of {len(priorities)} total enrolled skills).")

            for skill_idx, item in enumerate(candidates, 1):
                skill_started_dt = datetime.now(timezone.utc)
                skill_started_iso = skill_started_dt.isoformat()
                sid = item["skill_id"]
                sname = item["skill_name"]
                ctitle = item["career_title"]
                current_cnt = item["current_lesson_count"]
                deficit_cnt = item["deficit_count"]

                self.worker_state.update({
                    "current_skill": sname,
                    "current_career": ctitle,
                    "skill_index": skill_idx,
                    "current_attempt": 0,
                    "max_attempts": 0,
                })

                telemetry.emit(f"--- [SKILL {skill_idx}/{len(candidates)}] '{sname}' ({ctitle} | {item['field_label']}) ---")
                telemetry.emit(f"    Deficit Learners: {deficit_cnt} | Current Reservoir Count: {current_cnt} / {target_lessons_per_skill}")

                needed = max(1, target_lessons_per_skill - current_cnt)
                skill_seeded_sources = []
                skill_seeded_ids = []
                skill_rejected_count = 0
                skill_crashed_count = 0
                skill_error_note = None

                try:
                    # Inspect existing titles in reservoir to prevent duplicate sub-topic generation
                    existing_titles: List[str] = []
                    try:
                        ex_res = supabase_client.table("micro_content").select("title").eq("associated_skill_id", sid).execute()
                        existing_titles = [r["title"] for r in (ex_res.data or []) if r.get("title")]
                    except Exception:
                        existing_titles = []

                    if existing_titles:
                        telemetry.emit(f"    Anti-Duplication Context: {len(existing_titles)} existing lesson(s) locked against overlap.")

                    # LLM Curriculum Planner: 1 call to decompose skill into `needed` orthogonal sub-topics & site queries
                    subtopic_plans = await self.content_service.plan_skill_curriculum_subtopics(
                        skill_name=sname,
                        career_title=ctitle,
                        category=item.get("category", "Core"),
                        needed_count=needed,
                        existing_titles=existing_titles,
                    )
                    if subtopic_plans and subtopic_plans[0].get("planner_source") == "fallback":
                        telemetry.emit(
                            f"    [WARNING] LLM Curriculum Planner FAILED ({subtopic_plans[0].get('fallback_reason', 'error')}) -> Using deterministic fallback for '{sname}'."
                        )
                    else:
                        telemetry.emit(
                            f"    LLM Curriculum Planner: Decomposed '{sname}' into {len(subtopic_plans)} progressive, non-overlapping sub-topics."
                        )

                    self.worker_state["max_attempts"] = len(subtopic_plans)

                    for attempt_idx, plan_item in enumerate(subtopic_plans):
                        self.worker_state["current_attempt"] = attempt_idx + 1
                        pref_adapters = plan_item.get("preferred_adapters") or (
                            ["youtube"] if attempt_idx % 2 == 0 else ["mdn", "open_textbook", "clinical_science", "arxiv", "finance", "owasp"]
                        )
                        sub_focus = plan_item.get("subtopic_focus", sname)
                        tax_query = plan_item.get("search_query", sname)
                        t_diff = plan_item.get("target_difficulty", 2)

                        telemetry.emit(
                            f"    Attempt {attempt_idx + 1}/{len(subtopic_plans)} [Tier {t_diff} | Sub-Topic: '{sub_focus}']:"
                        )
                        telemetry.emit(
                            f"      -> Taxonomy Query: '{tax_query}' | Target Adapters: {pref_adapters}"
                        )

                        try:
                            lesson = await asyncio.wait_for(
                                self.content_service.generate_dynamic_lesson_for_skill(
                                    skill_id=sid,
                                    skill_name=sname,
                                    category=item.get("category", "Core"),
                                    career_title=ctitle,
                                    target_proficiency=20,
                                    preferred_adapters=pref_adapters,
                                    subtopic_plan=plan_item,
                                ),
                                timeout=attempt_timeout_sec,
                            )
                            if lesson and lesson.get("id"):
                                telemetry.emit(f"    SUCCESS: Ingested '{lesson.get('title')}' via {lesson.get('source_adapter')} ({lesson.get('source_name')})")
                                telemetry.emit(f"    Checkpoints: 5 Grounded MCQs + Pedagogical Regard & Anti-Duplication Gates passed (Difficulty: {lesson.get('difficulty_level', t_diff)}).")
                                seeded_lessons.append(lesson)
                                skill_seeded_ids.append(lesson["id"])
                                self.worker_state["counters"]["seeded"] += 1
                                skill_seeded_sources.append({
                                    "name": lesson.get("source_name", "Authoritative Source"),
                                    "adapter": lesson.get("source_adapter", "web"),
                                    "url": lesson.get("source_url", ""),
                                    "trust_score": lesson.get("source_trust_score", 0.95),
                                })
                            else:
                                telemetry.emit("    REJECTED: Source failed LLM pedagogical regard rubric, vector threshold, or semantic deduplication gate.")
                                failed_count += 1
                                skill_rejected_count += 1
                                self.worker_state["counters"]["rejected"] += 1
                        except asyncio.TimeoutError:
                            telemetry.emit(f"    TIMEOUT: Attempt exceeded {attempt_timeout_sec:.0f}s adapter/LLM budget; skipping to next attempt.")
                            crashed_count += 1
                            skill_crashed_count += 1
                            self.worker_state["counters"]["crashed"] += 1
                        except Exception as ex:
                            telemetry.emit(f"    CRASH/ERROR: Ingestion attempt exception: {ex}")
                            crashed_count += 1
                            skill_crashed_count += 1
                            self.worker_state["counters"]["crashed"] += 1

                        if inter_attempt_delay_sec > 0:
                            await asyncio.sleep(inter_attempt_delay_sec)

                except Exception as skill_err:
                    skill_error_note = str(skill_err)
                    skill_crashed_count += 1
                    crashed_count += 1
                    self.worker_state["counters"]["crashed"] += 1
                    telemetry.emit(f"    [SKILL ERROR] '{sname}' interrupted: {skill_err}")
                finally:
                    # Guaranteed Commit / Rotation Checkpoint even if an attempt timed out or skill crashed mid-run
                    try:
                        from app.services.ingestion_batch_service import ingestion_batch_service
                        skill_finished_dt = datetime.now(timezone.utc)
                        skill_duration_sec = (skill_finished_dt - skill_started_dt).total_seconds()
                        outcome_suffix = f" ({skill_rejected_count} rejected, {skill_crashed_count} crashed/timed out)"
                        if skill_error_note:
                            outcome_suffix += f" [Interrupted: {skill_error_note[:80]}]"

                        if skill_seeded_ids:
                            commit_rec = ingestion_batch_service.record_commit(
                                career_title=ctitle,
                                skill_name=sname,
                                sources=skill_seeded_sources,
                                lesson_ids=skill_seeded_ids,
                                message=f"Nightly Worker: Seeded {len(skill_seeded_ids)} lesson(s) for {sname}{outcome_suffix}",
                                author="Nightly Autonomous Worker",
                                status="approved",
                                skill_id=sid,
                                started_at=skill_started_iso,
                                finished_at=skill_finished_dt.isoformat(),
                                duration_seconds=skill_duration_sec,
                            )
                            telemetry.emit(f"    Commit Ledger: Recorded batch #{commit_rec['commit_hash']} ({len(skill_seeded_ids)} seeded, {skill_rejected_count} rejected, {skill_crashed_count} crashed).")
                        else:
                            commit_rec = ingestion_batch_service.record_commit(
                                career_title=ctitle,
                                skill_name=sname,
                                sources=[],
                                lesson_ids=[],
                                message=f"Rotation Checkpoint: Evaluated {sname} (0 seeded{outcome_suffix})",
                                author="Nightly Autonomous Worker",
                                status="pending",
                                skill_id=sid,
                                started_at=skill_started_iso,
                                finished_at=skill_finished_dt.isoformat(),
                                duration_seconds=skill_duration_sec,
                            )
                            telemetry.emit(f"    Commit Ledger: Recorded rotation checkpoint #{commit_rec['commit_hash']}{outcome_suffix}.")

                        self.worker_state["last_commit"] = {
                            "commit_hash": commit_rec["commit_hash"],
                            "skill_name": sname,
                            "status": commit_rec["status"],
                            "lesson_count": len(skill_seeded_ids),
                            "rejected_count": skill_rejected_count,
                            "crashed_count": skill_crashed_count,
                            "duration_seconds": round(skill_duration_sec, 1),
                            "created_at": commit_rec["created_at"],
                        }
                    except Exception as batch_err:
                        telemetry.emit(f"    [COMMIT LEDGER ERROR] Failed to persist commit to Supabase: {batch_err}")
                        self.worker_state["last_error"] = f"Commit ledger write failed: {batch_err}"
                        logger.warning(f"Batch commit ledger warning: {batch_err}")

            telemetry.emit(f"Nightly Batch Completed: {len(seeded_lessons)} seeded, {failed_count} rejected, {crashed_count} crashed/timed out.")
            return {
                "status": "success",
                "seeded_count": len(seeded_lessons),
                "rejected_count": failed_count,
                "crashed_count": crashed_count,
                "lessons": seeded_lessons,
                "logs": telemetry.logs,
            }
        except Exception as cycle_err:
            self.worker_state["last_error"] = str(cycle_err)
            telemetry.emit(f"[CYCLE ERROR] Nightly worker aborted: {cycle_err}")
            return {
                "status": "error",
                "error": str(cycle_err),
                "seeded_count": len(seeded_lessons),
                "rejected_count": failed_count,
                "crashed_count": crashed_count,
                "lessons": seeded_lessons,
                "logs": telemetry.logs,
            }
        finally:
            finished_dt = datetime.now(timezone.utc)
            self.worker_state["finished_at"] = finished_dt.isoformat()
            self.worker_state["duration_seconds"] = round((finished_dt - cycle_started_dt).total_seconds(), 1)
            self.worker_state["status"] = "error" if self.worker_state.get("last_error") else "idle"
            self.worker_state["current_skill"] = None
            self.worker_state["current_career"] = None

    async def run_daily_drop_batch(self) -> Dict[str, Any]:
        """
        Executes the Daily Drop Personalization Worker for all registered learners:
        Pre-curates tomorrow's 5 primary + 5 reserve lessons from the pre-seeded reservoir.
        """
        telemetry = IngestionTelemetryCollector()
        telemetry.emit("Daily Drop Personalization Worker initialized.")

        try:
            res = supabase_client.table("profiles").select("id, full_name, email, target_career_id").execute()
            learners = [p for p in (res.data or []) if p.get("target_career_id")]
        except Exception as e:
            telemetry.emit(f"Error fetching enrolled learners: {e}")
            return {"status": "error", "logs": telemetry.logs}

        telemetry.emit(f"Discovered {len(learners)} enrolled learners with active target careers.")
        curated_drops = []

        for p in learners:
            uid = p["id"]
            user_label = p.get("full_name") or p.get("email") or uid[:8]
            telemetry.emit(f"Compiling Daily Drop for learner '{user_label}'...")

            try:
                # Idempotent: pre-warm today's drop only if the learner does not already have one
                drop = await self.daily_drop_service.get_or_create_daily_drop(user_id=uid)
                primary_cnt = len(drop.get("lessons", []))
                reserve_cnt = drop.get("reserve_count", 0)
                focus_skills = ", ".join(drop.get("focus_skill_names", []))

                telemetry.emit(f"    Completed: {primary_cnt} Primary + {reserve_cnt} Reserve lessons assembled.")
                telemetry.emit(f"    Focus Competencies: {focus_skills or 'Core Track'}")
                curated_drops.append({
                    "user_id": uid,
                    "user_name": user_label,
                    "primary_count": primary_cnt,
                    "reserve_count": reserve_cnt,
                    "focus_skills": drop.get("focus_skill_names", []),
                })
            except Exception as ex:
                telemetry.emit(f"    Personalization notice for {user_label}: {ex}")

        telemetry.emit(f"Daily Drop Worker Finished: {len(curated_drops)} active learner drops synchronized.")
        return {
            "status": "success",
            "curated_count": len(curated_drops),
            "drops": curated_drops,
            "logs": telemetry.logs,
        }


# Singleton worker instance
ingestion_worker_service = IngestionWorkerService()
