import json
import asyncio
from datetime import datetime
from typing import List, Set, Optional
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from server.database import get_connection
from server.models import ActivityLogResponse

router = APIRouter(prefix="/activity", tags=["activity"])

# Set of active client queues for SSE broadcasting
active_queues: Set[asyncio.Queue] = set()

def broadcast_activity_message(message: str, loop: asyncio.AbstractEventLoop):
    """
    Broadcast an activity message to all active SSE subscribers.
    Thread-safe; can be called from background worker threads.
    """
    timestamp = datetime.utcnow().isoformat()
    data = {
        "message": message,
        "timestamp": timestamp
    }
    
    def run_broadcast():
        for q in list(active_queues):
            try:
                q.put_nowait(data)
            except Exception:
                pass

    loop.call_soon_threadsafe(run_broadcast)

@router.get("/stream")
async def activity_stream():
    """
    Server-Sent Events endpoint streaming real-time activity updates.
    """
    queue = asyncio.Queue()
    active_queues.add(queue)

    async def stream_generator():
        try:
            while True:
                data = await queue.get()
                yield f"data: {json.dumps(data)}\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            active_queues.remove(queue)

    return StreamingResponse(stream_generator(), media_type="text/event-stream")

@router.get("", response_model=List[ActivityLogResponse])
def get_activity_log(
    agent_id: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=1000)
):
    """
    Fetch the list of historical persisted activity log records.
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if agent_id:
            cursor.execute("""
                SELECT id, agent_id, message, timestamp 
                FROM activity 
                WHERE agent_id = ? 
                ORDER BY timestamp DESC 
                LIMIT ?
            """, (agent_id, limit))
        else:
            cursor.execute("""
                SELECT id, agent_id, message, timestamp 
                FROM activity 
                ORDER BY timestamp DESC 
                LIMIT ?
            """, (limit,))
            
        rows = cursor.fetchall()
        # Parse records, converting SQLite ISO-formatted string dates to datetime objects
        return [
            ActivityLogResponse(
                id=row[0],
                agent_id=row[1],
                message=row[2],
                timestamp=datetime.fromisoformat(row[3])
            )
            for row in rows
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()
