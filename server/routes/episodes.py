from fastapi import APIRouter, HTTPException, Query
from server.database import get_connection
from typing import List, Optional
from server.models import EpisodeCreateRequest
import json

router = APIRouter(prefix="/episodes", tags=["episodes"])

@router.get("")
def list_episodes(session_id: str = Query(..., description="The session ID to filter episodes by")):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT id, session_id, agent_id, event_type, file_path, content, created_at
            FROM events
            WHERE session_id = ? AND event_type = 'episode'
            ORDER BY created_at ASC
        """, (session_id,))
        rows = cursor.fetchall()
        
        results = []
        for row in rows:
            try:
                parsed_content = json.loads(row[5])
            except Exception:
                parsed_content = {"summary": row[5], "detail": "", "type": "unknown"}
            
            results.append({
                "id": row[0],
                "session_id": row[1],
                "agent_id": row[2],
                "event_type": row[3],
                "file_path": row[4],
                "content": parsed_content,
                "created_at": row[6]
            })
        return results
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@router.get("/{episode_id}")
def get_episode(episode_id: str):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT id, session_id, agent_id, event_type, file_path, content, created_at
            FROM events
            WHERE id = ? AND event_type = 'episode'
        """, (episode_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Episode {episode_id} not found")
        
        try:
            parsed_content = json.loads(row[5])
        except Exception:
            parsed_content = {"summary": row[5], "detail": "", "type": "unknown"}
            
        return {
            "id": row[0],
            "session_id": row[1],
            "agent_id": row[2],
            "event_type": row[3],
            "file_path": row[4],
            "content": parsed_content,
            "created_at": row[6]
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@router.post("")
def create_episode(req: EpisodeCreateRequest):
    from server.database import register_episode
    try:
        event_id = register_episode(
            session_id=req.session_id,
            agent_id=req.agent_id,
            type=req.type,
            summary=req.summary,
            detail=req.detail,
            task_id=req.task_id
        )
        return {"id": event_id}
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
