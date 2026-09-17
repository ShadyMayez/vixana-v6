import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional
import sqlite3

from backend.memory.memory_db import get_connection, initialize_db
from backend.memory.embedder import VixanaEmbedder, build_dataset_fingerprint_text

logger = logging.getLogger("VixanaMemoryManager")

class VixanaMemoryManager:
    """Manages persistent cross-run memory, embedding retrieval, and FIFO capacity pruning."""
    def __init__(self, db_path: Optional[str] = None, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.db_path = db_path
        self.embedder = VixanaEmbedder(model_name)
        # Ensure schema is initialized
        conn = get_connection(self.db_path)
        try:
            initialize_db(conn)
        finally:
            conn.close()

    def save_run(
        self,
        run_id: str,
        dataset_name: str,
        task_type: str,
        schema_version: str,
        rows: int,
        cols: int,
        class_ratio: float,
        missing_ratio: float,
        num_numeric: int,
        num_categorical: int,
        dominant_issue: str,
        feasibility_warning: bool,
        hypotheses: List[Dict[str, Any]],
        status: str = "completed"
    ) -> None:
        """Persist a Vixana run's fingerprint, vector embedding, and hypothesis attempt history."""
        # 1. Build text fingerprint
        fingerprint_text = build_dataset_fingerprint_text(
            rows=rows, cols=cols, task_type=task_type,
            class_ratio=class_ratio, missing_ratio=missing_ratio,
            num_numeric=num_numeric, num_categorical=num_categorical,
            dominant_issue=dominant_issue
        )
        
        # 2. Embed fingerprint (SentenceTransformer)
        embedding = self.embedder.embed_text(fingerprint_text)
        
        from datetime import timezone
        timestamp = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
        conn = get_connection(self.db_path)
        try:
            with conn:
                # Insert run metadata
                conn.execute("""
                    INSERT OR REPLACE INTO runs (
                        run_id, timestamp, dataset_name, task_type, schema_version,
                        fingerprint_text, rows, cols, feasibility_warning, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    run_id, timestamp, dataset_name, task_type, schema_version,
                    fingerprint_text, rows, cols, 1 if feasibility_warning else 0, status
                ))
                
                # Insert embedding to virtual vector table (sqlite-vec vec0 does not support OR REPLACE)
                if embedding is not None:
                    emb_bytes = embedding.tobytes()
                    conn.execute("DELETE FROM vec_runs WHERE run_id = ?", (run_id,))
                    conn.execute("""
                        INSERT INTO vec_runs (run_id, embedding)
                        VALUES (?, ?)
                    """, (run_id, emb_bytes))
                
                # Clear existing hypotheses history for this run_id before re-inserting
                conn.execute("DELETE FROM hypotheses_history WHERE run_id = ?", (run_id,))
                
                # Insert child hypotheses history
                for h in hypotheses:
                    # Supporting both raw hypotheses and simplified dict structures
                    plan = h.get("action_plan") or h.get("data_instructions") or h.get("model_instructions") or {}
                    action_plan_json = json.dumps(plan)
                    
                    is_paused = h.get("is_paused", 0)
                    pause_reason = h.get("pause_reason")
                    requires_review = h.get("requires_review", 0)
                    requires_review_reasons = h.get("requires_review_reasons")
                    if isinstance(requires_review_reasons, list):
                        requires_review_reasons = ",".join(requires_review_reasons)
                    
                    conn.execute("""
                        INSERT INTO hypotheses_history (
                            run_id, iteration, action_plan_json, val_score, val_std, holdout_confirmed, failure_mode,
                            requires_review, requires_review_reasons, pydantic_retry_count, auditor_conflict_count,
                            is_paused, pause_reason
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        run_id,
                        h.get("iteration", 1),
                        action_plan_json,
                        h.get("val_score"),
                        h.get("val_std"),
                        h.get("holdout_confirmed"),
                        h.get("failure_mode"),
                        1 if requires_review else 0,
                        requires_review_reasons,
                        h.get("pydantic_retry_count", 0),
                        h.get("auditor_conflict_count", 0),
                        1 if is_paused else 0,
                        pause_reason
                    ))
                
                # 3. Enforce capacity bounds (1000 runs cap via FIFO)
                self._prune_excess_runs(conn, max_runs=1000)
        except Exception as exc:
            logger.error("[VixanaMemoryManager] Failed to save run %s to memory DB: %s", run_id, exc)
        finally:
            conn.close()

    def retrieve_similar_runs(
        self,
        rows: int,
        cols: int,
        task_type: str,
        class_ratio: float,
        missing_ratio: float,
        num_numeric: int,
        num_categorical: int,
        dominant_issue: str,
        schema_version: str,
        limit: int = 5
    ) -> List[Dict[str, Any]]:
        """Retrieve similar past runs matching target schema version and task type.
        
        Uses sqlite-vec cosine distance (distance <= 0.35, representing similarity >= 0.65).
        Falls back to metadata size proximity search if embeddings fail.
        """
        # 1. Build text fingerprint
        fingerprint_text = build_dataset_fingerprint_text(
            rows=rows, cols=cols, task_type=task_type,
            class_ratio=class_ratio, missing_ratio=missing_ratio,
            num_numeric=num_numeric, num_categorical=num_categorical,
            dominant_issue=dominant_issue
        )
        
        # 2. Embed fingerprint
        embedding = self.embedder.embed_text(fingerprint_text)
        
        conn = get_connection(self.db_path)
        try:
            matched_runs = []
            if embedding is not None:
                # Query using sqlite-vec cosine distance. Distance range: [0, 2].
                emb_bytes = embedding.tobytes()
                cursor = conn.execute("""
                    SELECT 
                        r.run_id, r.dataset_name, r.task_type, r.rows, r.cols, r.feasibility_warning, v.distance
                    FROM vec_runs v
                    JOIN runs r ON v.run_id = r.run_id
                    WHERE v.embedding MATCH ? 
                      AND v.k = 10
                      AND r.schema_version = ?
                      AND r.task_type = ?
                      AND v.distance <= 0.35
                    ORDER BY v.distance ASC
                """, (emb_bytes, schema_version, task_type))
                matched_runs = cursor.fetchall()
            
            # Fallback to closest metadata when no matching embedding search exists
            if not matched_runs:
                cursor = conn.execute("""
                    SELECT 
                        run_id, dataset_name, task_type, rows, cols, feasibility_warning,
                        (abs(rows - ?) + abs(cols - ?)) as diff
                    FROM runs
                    WHERE schema_version = ? AND task_type = ?
                    ORDER BY diff ASC
                    LIMIT ?
                """, (rows, cols, schema_version, task_type, limit))
                matched_runs = [(r[0], r[1], r[2], r[3], r[4], r[5], 0.0) for r in cursor.fetchall()]
            
            results = []
            for run_id, dataset_name, _, r_rows, r_cols, feas_warn, dist in matched_runs[:limit]:
                # Load child hypotheses
                hyp_cursor = conn.execute("""
                    SELECT iteration, action_plan_json, val_score, val_std, holdout_confirmed, failure_mode
                    FROM hypotheses_history
                    WHERE run_id = ?
                    ORDER BY iteration ASC
                """, (run_id,))
                
                hypotheses = []
                for iter_num, action_plan_json, val_score, val_std, holdout_conf, fail_mode in hyp_cursor.fetchall():
                    hypotheses.append({
                        "iteration": iter_num,
                        "action_plan": json.loads(action_plan_json),
                        "val_score": val_score,
                        "val_std": val_std,
                        # Pre-V-4 booleans have no criterion/receipt provenance
                        # and are therefore legacy, not confirmation evidence.
                        "holdout_confirmed": None,
                        "confirmation_status": "LEGACY_UNATTRIBUTABLE" if holdout_conf is not None else "NOT_EVALUATED",
                        "failure_mode": fail_mode
                    })
                    
                results.append({
                    "run_id": run_id,
                    "dataset_name": dataset_name,
                    "rows": r_rows,
                    "cols": r_cols,
                    "distance": dist,
                    "feasibility_warning": bool(feas_warn),
                    "hypotheses": hypotheses
                })
            return results
        finally:
            conn.close()

    def get_leading_indicators(self, window_size: int = 20) -> dict:
        """
        Query the database to extract rolling rates and statistics for agent monitoring.
        Returns a dict of metrics averaged over the last `window_size` runs/hypotheses.
        """
        conn = get_connection(self.db_path)
        try:
            # Get last N hypotheses from completed or failed runs
            rows = conn.execute("""
                SELECT h.requires_review, h.pydantic_retry_count, h.auditor_conflict_count, 
                       h.holdout_confirmed, h.failure_mode, r.run_id
                FROM hypotheses_history h
                JOIN runs r ON h.run_id = r.run_id
                WHERE r.status NOT IN ('paused_for_review', 'running')
                ORDER BY r.timestamp DESC, h.iteration DESC
                LIMIT ?
            """, (window_size,)).fetchall()
            
            if not rows:
                return {
                    "total_samples": 0,
                    "review_rate": 0.0,
                    "avg_pydantic_retries": 0.0,
                    "avg_auditor_conflicts": 0.0,
                    "holdout_mismatch_rate": 0.0
                }
                
            total_samples = len(rows)
            reviews = sum(1 for r in rows if r[0])
            pydantic_retries = sum(r[1] for r in rows if r[1] is not None)
            auditor_conflicts = sum(r[2] for r in rows if r[2] is not None)
            mismatches = sum(1 for r in rows if r[4] == "cv_holdout_mismatch")
            
            return {
                "total_samples": total_samples,
                "review_rate": float(reviews / total_samples),
                "avg_pydantic_retries": float(pydantic_retries / total_samples),
                "avg_auditor_conflicts": float(auditor_conflicts / total_samples),
                "holdout_mismatch_rate": float(mismatches / total_samples)
            }
        except Exception as exc:
            logger.warning("[VixanaMemoryManager] Failed to query leading indicators: %s", exc)
            return {}
        finally:
            conn.close()

    def _prune_excess_runs(self, conn: sqlite3.Connection, max_runs: int = 1000) -> None:
        """FIFO pruning: deletes oldest runs from runs and vec_runs if capacity is breached."""
        count = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        if count > max_runs:
            excess = count - max_runs
            oldest_runs = conn.execute(
                "SELECT run_id FROM runs ORDER BY timestamp ASC LIMIT ?", (excess,)
            ).fetchall()
            oldest_ids = [r[0] for r in oldest_runs]
            
            for r_id in oldest_ids:
                # Cascades to hypotheses_history due to ON DELETE CASCADE
                conn.execute("DELETE FROM runs WHERE run_id = ?", (r_id,))
                # Manually delete from vec_runs virtual table (no foreign key support)
                conn.execute("DELETE FROM vec_runs WHERE run_id = ?", (r_id,))
            logger.info("[VixanaMemoryManager] Pruned %d excess runs from history.", len(oldest_ids))

def aggregate_memories(retrieved_runs: List[Dict[str, Any]]) -> List[str]:
    """Compile retrieved matching attempts into a list of structured facts for LLM injection."""
    if not retrieved_runs:
        return []
        
    facts = []
    action_stats = {}
    feasibility_count = 0
    total_runs = len(retrieved_runs)
    
    for run in retrieved_runs:
        if run.get("feasibility_warning"):
            feasibility_count += 1
            
        for h in run.get("hypotheses", []):
            plan = h.get("action_plan") or {}
            confirmed = (
                h.get("confirmation_status") == "CONFIRMED"
                and bool(h.get("confirmation_receipt"))
            )
            fail_mode = h.get("failure_mode")
            
            actions_to_check = []
            if "balancing" in plan and plan["balancing"] != "none":
                actions_to_check.append(f"balancing={plan['balancing']}")
            if "scaling" in plan and plan["scaling"] != "none":
                actions_to_check.append(f"scaling={plan['scaling']}")
            if "augmentation" in plan and plan["augmentation"] != "none":
                actions_to_check.append(f"augmentation={plan['augmentation']}")
            if "feature_engineering" in plan and plan["feature_engineering"]:
                for fe in plan["feature_engineering"]:
                    actions_to_check.append(f"feature_engineering={fe}")
            if "model_families" in plan:
                for mf in plan["model_families"]:
                    actions_to_check.append(f"model_family={mf}")
                    
            for act in actions_to_check:
                if act not in action_stats:
                    action_stats[act] = {"tries": 0, "confirmed_success": 0, "mismatches": 0}
                action_stats[act]["tries"] += 1
                if confirmed:
                    action_stats[act]["confirmed_success"] += 1
                if fail_mode == "cv_holdout_mismatch":
                    action_stats[act]["mismatches"] += 1

    if feasibility_count > 0:
        facts.append(
            f"A similar historical dataset was flagged with a statistical feasibility ceiling warning "
            f"in {feasibility_count} of {total_runs} matches."
        )
        
    for act, stats in action_stats.items():
        tries = stats["tries"]
        success = stats["confirmed_success"]
        mismatches = stats["mismatches"]
        
        if mismatches > 0:
            pct = (mismatches / tries) * 100
            facts.append(
                f"Action '{act}' failed holdout validation due to cv_holdout_mismatch "
                f"in {mismatches} of {tries} similar historical attempts ({pct:.1f}%)."
            )
        elif success == tries:
            facts.append(
                f"Action '{act}' successfully met holdout validation target "
                f"in all {tries} similar historical attempts."
            )
        elif success > 0:
            pct = (success / tries) * 100
            facts.append(
                f"Action '{act}' successfully met holdout validation target "
                f"in {success} of {tries} similar historical attempts ({pct:.1f}%)."
            )
            
    return facts
