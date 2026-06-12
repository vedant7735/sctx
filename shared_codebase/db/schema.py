import sqlite3
from .connection import get_connection

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("PRAGMA table_info(contexts)")
        columns = [col[1] for col in cursor.fetchall()]
        if columns and "context_type" not in columns:
            cursor.execute("DROP TABLE contexts")
    except sqlite3.OperationalError:
        pass

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS contexts(
            context_id TEXT PRIMARY KEY,
            session_id TEXT,
            file_path TEXT,
            context_type TEXT,
            payload TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions(
            session_id TEXT PRIMARY KEY,
            agent_name TEXT,
            goal TEXT,
            is_active INTEGER DEFAULT 0,
            agents TEXT
        )
    """)
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN status TEXT DEFAULT 'active'")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE sessions ADD COLUMN agents TEXT")
    except sqlite3.OperationalError:
        pass
    conn.commit()
    conn.close()
