import sqlite3
import uuid
import json
from shared_codebase.db.connection import get_connection
from shared_codebase.models import Context
from shared_codebase.sessions.service import get_active_session

def save_context(context):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO contexts(context_id, session_id, file_path, context_type, payload)
        VALUES(?, ?, ?, ?, ?)
    """, (context.context_id, context.session.session_id, context.file_path, context.context_type, json.dumps(context.payload)))
    conn.commit()
    conn.close()

def get_context(file_path):
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("""
        SELECT c.context_id, c.session_id, c.file_path, c.context_type, c.payload, c.created_at,
               s.agent_name, s.goal
        FROM contexts c
        LEFT JOIN sessions s ON c.session_id = s.session_id
        WHERE c.file_path = ?
        ORDER BY c.created_at ASC
    """, (file_path,))
    rows = cursor.fetchall()
    conn.close()
    
    result = []
    for r in rows:
        d = dict(r)
        try:
            d["payload"] = json.loads(r["payload"])
        except (ValueError, TypeError):
            d["payload"] = {}
        result.append(d)
    return result

def list_files():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT file_path FROM contexts ORDER BY file_path")
    rows = cursor.fetchall()
    conn.close()
    return [row[0] for row in rows]

import os

def register_context(file_path, context_type, payload):
    active_session = get_active_session()
    if not active_session:
        raise ValueError("No active session found. Please start a session first using 'sctx session start'")
    if active_session.status != 'active':
        raise ValueError(f"Current session is {active_session.status}. Please resume or start a new session to register context.")
    
    context_id = f"ctx_{uuid.uuid4().hex[:6]}"
    context = Context(
        context_id=context_id,
        session=active_session,
        file_path=file_path,
        context_type=context_type,
        payload=payload
    )
    save_context(context)
    return context

def get_related_info(file_path):
    contexts = get_context(file_path)
    all_contents = []
    for r in contexts:
        content = r["payload"].get("content")
        if content:
            all_contents.append(content)
            
    unique_contents = list(dict.fromkeys(all_contents))
    all_files = list_files()
    
    related_files = []
    for other_file in all_files:
        if other_file == file_path:
            continue
        base_name = os.path.splitext(os.path.basename(other_file))[0]
        for content in unique_contents:
            if base_name.lower() in content.lower():
                related_files.append(other_file)
                break
                
    return {
        "file_path": file_path,
        "assumptions": unique_contents,
        "related_files": related_files
    }

def get_session_context_count(session_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM contexts WHERE session_id = ?", (session_id,))
    count = cursor.fetchone()[0]
    conn.close()
    return count
