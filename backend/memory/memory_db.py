import sqlite3
from pathlib import Path
import sqlite_vec

def get_db_path() -> Path:
    """Return the global Vixana memory database path."""
    return Path("~/.vixana/memory.db").expanduser()

def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection, enable foreign keys, and load the sqlite-vec extension."""
    if db_path is None:
        db_path = get_db_path()
    else:
        db_path = Path(db_path).expanduser()
        
    db_path.parent.mkdir(parents=True, exist_ok=True)
    
    conn = sqlite3.connect(str(db_path))
    # Enforce foreign key constraints (ON DELETE CASCADE)
    conn.execute("PRAGMA foreign_keys = ON;")
    # Load sqlite-vec extension
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    return conn

def initialize_db(conn: sqlite3.Connection) -> None:
    """Initialize the semantic search database tables and virtual vector index.
    
    LIMITATION NOTE ON SCHEMA EVOLUTION:
    This migration runner is strictly additive. It safely adds new nullable columns
    using conditional ALTER TABLE statements. Retyping, renaming, or deleting columns
    is NOT supported here and requires an offline script or database recreation.
    """
    # 1. runs metadata table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY,
            timestamp TEXT NOT NULL,
            dataset_name TEXT,
            task_type TEXT NOT NULL,
            schema_version TEXT NOT NULL,
            fingerprint_text TEXT NOT NULL,
            rows INTEGER,
            cols INTEGER,
            feasibility_warning INTEGER DEFAULT 0,
            status TEXT DEFAULT 'completed'
        )
    """)
    
    # 2. hypotheses history (actions/outcomes) table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hypotheses_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            iteration INTEGER NOT NULL,
            action_plan_json TEXT NOT NULL,
            val_score REAL,
            val_std REAL,
            holdout_confirmed INTEGER DEFAULT 0,
            failure_mode TEXT,
            requires_review INTEGER DEFAULT 0,
            requires_review_reasons TEXT,
            pydantic_retry_count INTEGER DEFAULT 0,
            auditor_conflict_count INTEGER DEFAULT 0,
            is_paused INTEGER DEFAULT 0,
            pause_reason TEXT,
            FOREIGN KEY(run_id) REFERENCES runs(run_id) ON DELETE CASCADE
        )
    """)
    
    # 3. sqlite-vec virtual table for embedding similarity search (cosine distance)
    conn.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS vec_runs USING vec0(
            run_id TEXT PRIMARY KEY,
            embedding float[384] distance_metric=cosine
        )
    """)
    conn.commit()
    
    # === Schema Migrations Safety Net ===
    cursor = conn.cursor()
    
    # Check runs table columns
    cursor.execute("PRAGMA table_info(runs)")
    runs_cols = {row[1] for row in cursor.fetchall()}
    
    runs_migrations = {
        "feasibility_warning": "ALTER TABLE runs ADD COLUMN feasibility_warning INTEGER DEFAULT 0",
        "status": "ALTER TABLE runs ADD COLUMN status TEXT DEFAULT 'completed'",
    }
    
    for col, alter_sql in runs_migrations.items():
        if col not in runs_cols:
            try:
                conn.execute(alter_sql)
                conn.commit()
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise
                
    # Check hypotheses_history table columns
    cursor.execute("PRAGMA table_info(hypotheses_history)")
    hist_cols = {row[1] for row in cursor.fetchall()}
    
    migrations = {
        "requires_review": "ALTER TABLE hypotheses_history ADD COLUMN requires_review INTEGER DEFAULT 0",
        "requires_review_reasons": "ALTER TABLE hypotheses_history ADD COLUMN requires_review_reasons TEXT",
        "pydantic_retry_count": "ALTER TABLE hypotheses_history ADD COLUMN pydantic_retry_count INTEGER DEFAULT 0",
        "auditor_conflict_count": "ALTER TABLE hypotheses_history ADD COLUMN auditor_conflict_count INTEGER DEFAULT 0",
        "is_paused": "ALTER TABLE hypotheses_history ADD COLUMN is_paused INTEGER DEFAULT 0",
        "pause_reason": "ALTER TABLE hypotheses_history ADD COLUMN pause_reason TEXT",
    }

    for col, alter_sql in migrations.items():
        if col not in hist_cols:
            try:
                conn.execute(alter_sql)
                conn.commit()
            except sqlite3.OperationalError as exc:
                # If column was already added concurrently (duplicate column name), ignore the error.
                if "duplicate column name" not in str(exc).lower():
                    raise

    # Fix H9: backfill existing rows where holdout was never evaluated but was
    # incorrectly marked as confirmed=1 due to the old DEFAULT 1 value.
    # Safe condition: val_score IS NULL means no scoring was done → not confirmed.
    try:
        conn.execute("""
            UPDATE hypotheses_history
            SET holdout_confirmed = 0
            WHERE holdout_confirmed = 1
              AND val_score IS NULL
        """)
        conn.commit()
    except Exception:
        pass
