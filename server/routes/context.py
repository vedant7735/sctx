import uuid
from datetime import datetime
from typing import List
from fastapi import APIRouter, HTTPException
from server.database import get_connection
from server.models import ContextRegisterRequest, ContextRegisterResponse, ContextItemResponse

router = APIRouter(prefix="/context", tags=["context"])

@router.post("", response_model=ContextRegisterResponse)
def register_context(req: ContextRegisterRequest):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        event_id = f"evt_{uuid.uuid4().hex[:6]}"
        now = datetime.utcnow().isoformat()
        
        cursor.execute("""
            INSERT INTO events (id, session_id, agent_id, event_type, file_path, content, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (event_id, req.session_id, req.agent_id, req.event_type, req.file_path, req.content, now))
        
        conn.commit()
        return ContextRegisterResponse(id=event_id)
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@router.get("/{file_path:path}", response_model=List[ContextItemResponse])
def get_file_context(file_path: str):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT id, event_type, content, agent_id, created_at 
            FROM events 
            WHERE file_path = ?
            ORDER BY created_at ASC
        """, (file_path,))
        rows = cursor.fetchall()
        return [
            ContextItemResponse(
                id=row[0],
                event_type=row[1],
                content=row[2],
                agent_id=row[3],
                timestamp=datetime.fromisoformat(row[4])
            )
            for row in rows
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()
