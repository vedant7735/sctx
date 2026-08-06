import uuid
import asyncio
from datetime import datetime
from fastapi import APIRouter, HTTPException
from server.database import get_connection
from server.models import TaskCreateRequest, TaskResponse, TaskDetailResponse
from server.orchestrator import ExecutionOrchestrator

router = APIRouter(prefix="/tasks", tags=["tasks"])

@router.post("", response_model=TaskResponse)
async def create_task(req: TaskCreateRequest):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Check active session details
        if req.agent_id:
            cursor.execute("SELECT session_id, agent_id, api_key FROM sessions WHERE status = 'active' AND agent_id = ? LIMIT 1", (req.agent_id,))
        else:
            cursor.execute("SELECT session_id, agent_id, api_key FROM sessions WHERE status = 'active' LIMIT 1")
        session_row = cursor.fetchone()
        if not session_row:
            raise HTTPException(status_code=400, detail=f"No active session found{' for agent ' + req.agent_id if req.agent_id else ''}. Start a session first.")
        
        session_id = session_row[0]
        agent_id = session_row[1]
        api_key = session_row[2]

        # Check if the active session's agent is busy (i.e. has any running tasks)
        cursor.execute("SELECT task_id FROM tasks WHERE agent_id = ? AND status = 'active' LIMIT 1", (agent_id,))
        active_task_row = cursor.fetchone()
        if active_task_row:
            raise HTTPException(status_code=400, detail=f"Agent '{agent_id}' is already executing a task.")

        # Generate task ID
        task_id = f"task_{uuid.uuid4().hex[:6]}"
        now = datetime.utcnow().isoformat()

        # Insert new active task
        cursor.execute("""
            INSERT INTO tasks (task_id, agent_id, description, context, status, created_at)
            VALUES (?, ?, ?, ?, 'active', ?)
        """, (task_id, agent_id, req.description, req.context, now))

        conn.commit()

        # Execute the AgentRunner in a background thread
        loop = asyncio.get_running_loop()

        def on_activity(message: str):
            # Persist activity log inside background thread
            try:
                db_conn = get_connection()
                db_cursor = db_conn.cursor()
                act_id = f"act_{uuid.uuid4().hex[:6]}"
                act_now = datetime.utcnow().isoformat()
                db_cursor.execute("""
                    INSERT INTO activity (id, agent_id, task_id, message, timestamp)
                    VALUES (?, ?, ?, ?, ?)
                """, (act_id, agent_id, task_id, message, act_now))
                db_conn.commit()
                db_conn.close()
            except Exception as ex:
                print(f"Error persisting activity log: {ex}")

            # Stream activity message to SSE subscribers
            from server.routes.activity import broadcast_activity_message
            broadcast_activity_message(message, loop)

        def on_complete(status: str = "completed"):
            # Update task status inside background thread
            try:
                db_conn = get_connection()
                db_cursor = db_conn.cursor()
                db_cursor.execute("UPDATE tasks SET status = ? WHERE task_id = ?", (status, task_id))
                db_conn.commit()
                db_conn.close()
            except Exception as ex:
                print(f"Error updating task status: {ex}")

            # Stream final task complete message
            from server.routes.activity import broadcast_activity_message
            msg = "Task complete" if status == "completed" else f"Task failed ({status})"
            broadcast_activity_message(msg, loop)

        orchestrator = ExecutionOrchestrator(
            api_key=api_key,
            on_activity=on_activity,
            on_complete=on_complete,
            session_id=session_id,
            agent_id=agent_id,
            task_id=task_id
        )

        # Run block in threadpool executor via asyncio.to_thread
        asyncio.create_task(
            asyncio.to_thread(orchestrator.execute, req.description, req.context or "")
        )

        return TaskResponse(task_id=task_id, status="started")

    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@router.get("/{task_id}", response_model=TaskDetailResponse)
def get_task(task_id: str):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT task_id, agent_id, description, context, status, created_at 
            FROM tasks 
            WHERE task_id = ?
        """, (task_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
            
        return TaskDetailResponse(
            task_id=row[0],
            agent_id=row[1],
            description=row[2],
            context=row[3],
            status=row[4],
            created_at=datetime.fromisoformat(row[5])
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()
