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
            agent_id         TEXT NOT NULL,
            model            TEXT NOT NULL,
            api_key          TEXT NOT NULL,
            status           TEXT DEFAULT 'active',
            started_at       DATETIME DEFAULT CURRENT_TIMESTAMP,
            ended_at         DATETIME,
            session_name     TEXT,
            credential_scope TEXT,
            agents           TEXT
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
