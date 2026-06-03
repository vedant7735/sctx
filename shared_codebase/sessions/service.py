import sqlite3
import uuid
from shared_codebase.db.connection import get_connection
from shared_codebase.models import Session

def start_session(agent_name, goal):
    conn = get_connection()
    cursor = conn.cursor()
    
    # Check if there is already an active session for this specific agent
    cursor.execute("SELECT session_id FROM sessions WHERE agent_name = ? AND status = 'active'", (agent_name,))
    row = cursor.fetchone()
    if row:
        conn.close()
        raise ValueError(f"Active session '{row[0]}' already exists for agent '{agent_name}'. Please pause or end it first.")

    cursor.execute("UPDATE sessions SET is_active = 0")
    session_id = f"{agent_name}_{uuid.uuid4().hex[:6]}"
    cursor.execute("""
        INSERT INTO sessions (session_id, agent_name, goal, is_active, status)
        VALUES (?, ?, ?, 1, 'active')
    """, (session_id, agent_name, goal))
    conn.commit()
    conn.close()
    return Session(session_id, agent_name, goal, 'active')

def get_active_session():
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT session_id, agent_name, goal, status FROM sessions WHERE is_active = 1 LIMIT 1")
    row = cursor.fetchone()
    conn.close()
    if row:
        return Session(row["session_id"], row["agent_name"], row["goal"], row["status"])
    return None

def resume_session(session_identifier=None):
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    if session_identifier:
        cursor.execute("""
            SELECT * FROM sessions 
            WHERE session_id = ? OR goal = ? OR agent_name = ?
            ORDER BY rowid DESC LIMIT 1
        """, (session_identifier, session_identifier, session_identifier))
        row = cursor.fetchone()
        if not row:
            conn.close()
            raise ValueError(f"Session '{session_identifier}' not found.")
    else:
        cursor.execute("SELECT * FROM sessions WHERE is_active = 1 AND status = 'paused' LIMIT 1")
        row = cursor.fetchone()
        if not row:
            cursor.execute("SELECT * FROM sessions WHERE status = 'paused' ORDER BY rowid DESC LIMIT 1")
            row = cursor.fetchone()
            if not row:
                conn.close()
                raise ValueError("No paused session found to resume.")
                
    session = Session(row["session_id"], row["agent_name"], row["goal"], row["status"])
    
    if session.status == 'active':
        # Make the active session the currently selected one (is_active = 1)
        cursor.execute("UPDATE sessions SET is_active = 0")
        cursor.execute("UPDATE sessions SET is_active = 1 WHERE session_id = ?", (session.session_id,))
        conn.commit()
        conn.close()
        return session
        
    # Check if this specific agent already has a different active session
    cursor.execute("SELECT session_id FROM sessions WHERE agent_name = ? AND status = 'active' AND session_id != ?", (session.agent_name, session.session_id))
    active_row = cursor.fetchone()
    if active_row:
        conn.close()
        raise ValueError(f"Active session '{active_row[0]}' already exists for agent '{session.agent_name}'. Please pause or end it first.")
        
    cursor.execute("UPDATE sessions SET is_active = 0")
    cursor.execute("UPDATE sessions SET status = 'active', is_active = 1 WHERE session_id = ?", (session.session_id,))
    conn.commit()
    conn.close()
    session.status = 'active'
    return session

def pause_session():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE sessions SET status = 'paused' WHERE is_active = 1")
    conn.commit()
    conn.close()

def end_session():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE sessions SET status = 'ended', is_active = 0 WHERE is_active = 1")
    conn.commit()
    conn.close()

def get_registered_agents():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT agent_name FROM sessions ORDER BY agent_name")
    rows = cursor.fetchall()
    conn.close()
    return [row[0] for row in rows]
