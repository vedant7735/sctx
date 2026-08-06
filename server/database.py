import os
import sqlite3

# Stored in the parent shared_codebase/ directory for compatibility
DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "shared_codebase",
    "context.db"
)

def get_connection():
    """Return a connection to the SQLite database."""
    return sqlite3.connect(DB_PATH)

def init_db():
    """Initialize SQLite database tables and indexes."""
    conn = get_connection()
    cursor = conn.cursor()

    # Create tables based on to_pivot.md specification
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            session_id       TEXT PRIMARY KEY,
            parent_id        TEXT,
            agent_id         TEXT NOT NULL,
            model            TEXT NOT NULL,
            api_key          TEXT NOT NULL,
            status           TEXT DEFAULT 'active',
            started_at       DATETIME DEFAULT CURRENT_TIMESTAMP,
            ended_at         DATETIME,
            session_name     TEXT,
            credential_scope TEXT,
            agents           TEXT,
            config           TEXT,
            FOREIGN KEY (parent_id) REFERENCES sessions(session_id)
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS agents (
            agent_id         TEXT PRIMARY KEY,
            model            TEXT NOT NULL,
            name             TEXT,
            status           TEXT DEFAULT 'idle',
            current_task     TEXT,
            api_key          TEXT,
            credential_scope TEXT,
            created_at       DATETIME DEFAULT CURRENT_TIMESTAMP
        );
    """)

    # Dynamic migrations for existing databases
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN parent_id TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN session_name TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN credential_scope TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE agents ADD COLUMN credential_scope TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN ended_at DATETIME")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN agent_id TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN model TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN api_key TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN started_at DATETIME DEFAULT CURRENT_TIMESTAMP")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN agents TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN config TEXT")
    except sqlite3.OperationalError:
        pass


    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            task_id      TEXT PRIMARY KEY,
            agent_id     TEXT NOT NULL,
            description  TEXT NOT NULL,
            context      TEXT,
            status       TEXT DEFAULT 'queued',
            created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS activity (
            id           TEXT PRIMARY KEY,
            agent_id     TEXT NOT NULL,
            task_id      TEXT,
            message      TEXT NOT NULL,
            timestamp    DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id           TEXT PRIMARY KEY,
            session_id   TEXT NOT NULL,
            agent_id     TEXT NOT NULL,
            event_type   TEXT NOT NULL,
            file_path    TEXT,
            content      TEXT NOT NULL,
            created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (session_id) REFERENCES sessions(session_id)
        );
    """)

    # Create Indexes
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_event_file ON events(file_path);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_event_type ON events(event_type);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_event_agent ON events(agent_id);")

    conn.commit()
    conn.close()

def register_episode(
    session_id: str,
    agent_id: str,
    type: str,
    summary: str,
    detail: str,
    task_id: str | None = None
) -> str:
    """
    Persists a high-signal continuity episode into the SCTX events database.
    Returns the generated event_id.
    """
    import uuid
    import json
    from datetime import datetime

    valid_types = {
        "architectural_pivot",
        "continuity_discovery",
        "interface_evolution",
        "constraint_discovered",
        "design_failure_lesson"
    }
    if type not in valid_types:
        raise ValueError(
            f"Invalid episode type '{type}'. Must be one of: {sorted(list(valid_types))}"
        )

    event_id = f"evt_{uuid.uuid4().hex[:6]}"
    now = datetime.utcnow().isoformat()

    content_data = {
        "type": type,
        "summary": summary,
        "detail": detail,
    }
    if task_id:
        content_data["task_id"] = task_id

    content_json = json.dumps(content_data)
    file_path = f"episode_{task_id}.json" if task_id else None

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO events (id, session_id, agent_id, event_type, file_path, content, created_at)
            VALUES (?, ?, ?, 'episode', ?, ?, ?)
        """, (event_id, session_id, agent_id, file_path, content_json, now))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return event_id

