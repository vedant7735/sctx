import uuid
import json
from datetime import datetime
from typing import Optional, List
from fastapi import APIRouter, HTTPException
from server.database import get_connection
from tui.config import get_saved_key
from server.models import (
    SessionStartRequest,
    SessionResponse,
    SessionEndRequest,
    SessionPauseRequest,
    SessionResumeRequest,
    SessionAgentUpdateRequest,
    SessionAgentCreateRequest,
    SessionAgent,
    SessionBranchRequest,
    SessionConfigRequest,
    SessionConfigResponse
)

router = APIRouter(prefix="/session", tags=["session"])


def get_provider_from_model(model: str) -> str:
    """Helper to resolve provider name from a model string."""
    model_lower = model.lower()
    for p in ["gemini", "claude", "openai", "kimi"]:
        if p in model_lower:
            return p
    return "gemini"  # Default fallback


@router.post("/start", response_model=SessionResponse)
def start_session(req: SessionStartRequest):
    if "gemini" in req.model.lower():
        req.model = "gemini-3.1-flash-lite"
    if req.agents:
        for agent in req.agents:
            if "gemini" in agent.model.lower():
                agent.model = "gemini-3.1-flash-lite"

    if req.save_to_env:
        try:
            from tui.config import save_key, save_model
            save_key(req.model, req.api_key)
            save_model(req.model)
        except Exception as e:
            print(f"Failed to save key/model to .env: {e}")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        now = datetime.utcnow().isoformat()
        
        # Determine credential scope dynamically if not supplied
        scope = req.credential_scope
        if not scope:
            saved_key = get_saved_key(req.model)
            if saved_key == req.api_key or req.save_to_env:
                scope = "persistent"
            else:
                scope = "session"

        # Generate IDs
        session_id = f"{req.model}_{datetime.now().strftime('%Y%m%d')}_{uuid.uuid4().hex[:4]}"
        session_name = req.session_name if req.session_name else f"Session {datetime.now().strftime('%Y-%m-%d %H:%M')}"

        if req.agents:
            agent_id = req.agents[0].agent_id
            active_model = req.agents[0].model
            initial_agents = [a.dict() for a in req.agents]
        else:
            agent_id = req.agent_name if req.agent_name else f"{req.model}_001"
            active_model = req.model
            provider = get_provider_from_model(req.model)
            initial_agents = [{
                "agent_id": agent_id,
                "provider": provider,
                "model": req.model
            }]
        agents_json = json.dumps(initial_agents)

        # End any existing active sessions for this agent first
        cursor.execute("UPDATE sessions SET status = 'ended' WHERE status = 'active' AND agent_id = ?", (agent_id,))

        # Insert new active session
        cursor.execute("""
            INSERT INTO sessions (session_id, agent_id, model, api_key, status, started_at, session_name, credential_scope, agents)
            VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)
        """, (session_id, agent_id, active_model, req.api_key, now, session_name, scope, agents_json))

        conn.commit()
        return SessionResponse(
            session_id=session_id,
            agent_id=agent_id,
            model=active_model,
            status="active",
            session_name=session_name,
            credential_scope=scope,
            agents=[SessionAgent(**a) for a in initial_agents]
        )
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.post("/end")
def end_session(req: SessionEndRequest):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        now = datetime.utcnow().isoformat()
        
        # Permanently end the session: wipe roster, active agent, active model, and API key
        cursor.execute("""
            UPDATE sessions 
            SET status = 'ended', ended_at = ?, agents = NULL, agent_id = '', model = '', api_key = '' 
            WHERE session_id = ?
        """, (now, req.session_id))

        conn.commit()
        return {"status": "ended"}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.get("/list", response_model=List[SessionResponse])
def list_sessions(status: Optional[str] = None, tree: bool = False):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if status:
            cursor.execute("""
                SELECT session_id, agent_id, model, status, session_name, credential_scope, agents, parent_id 
                FROM sessions 
                WHERE status = ?
                ORDER BY started_at DESC
            """, (status,))
        else:
            cursor.execute("""
                SELECT session_id, agent_id, model, status, session_name, credential_scope, agents, parent_id 
                FROM sessions 
                ORDER BY started_at DESC
            """)
        rows = cursor.fetchall()
        results = []
        for row in rows:
            agents_data = None
            if row[6]:
                try:
                    agents_data = json.loads(row[6])
                except Exception:
                    pass
            if not agents_data:
                if row[1] or row[2]:
                    provider = get_provider_from_model(row[2])
                    agents_data = [{
                        "agent_id": row[1],
                        "provider": provider,
                        "model": row[2]
                      }]
                else:
                    agents_data = []
            results.append(SessionResponse(
                session_id=row[0],
                parent_id=row[7],
                agent_id=row[1] or "",
                model=row[2] or "",
                status=row[3],
                session_name=row[4],
                credential_scope=row[5],
                agents=[SessionAgent(**a) for a in agents_data]
            ))

        if tree:
            by_id = {s.session_id: s for s in results}
            children_map = {}
            for s in results:
                pid = s.parent_id
                children_map.setdefault(pid, []).append(s.session_id)
            roots = [s for s in results if not s.parent_id or s.parent_id not in by_id]
            dfs_sorted = []
            def dfs(node_id: str):
                dfs_sorted.append(by_id[node_id])
                for child_id in children_map.get(node_id, []):
                    dfs(child_id)
            for root in roots:
                dfs(root.session_id)
            return dfs_sorted

        return results
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.post("/pause", response_model=SessionResponse)
def pause_session(req: SessionPauseRequest):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT session_id, agent_id, model, status, session_name, credential_scope, agents, parent_id 
            FROM sessions 
            WHERE session_id = ?
        """, (req.session_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Session '{req.session_id}' not found.")
            
        if row[3] != "active":
            raise HTTPException(status_code=400, detail="Only active sessions can be paused.")
            
        cursor.execute("""
            UPDATE sessions 
            SET status = 'paused' 
            WHERE session_id = ?
        """, (req.session_id,))
        conn.commit()
        
        agents_data = []
        if row[6]:
            try:
                agents_data = json.loads(row[6])
            except Exception:
                pass
                
        return SessionResponse(
            session_id=row[0],
            parent_id=row[7],
            agent_id=row[1],
            model=row[2],
            status="paused",
            session_name=row[4],
            credential_scope=row[5],
            agents=[SessionAgent(**a) for a in agents_data]
        )
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.post("/resume", response_model=SessionResponse)
def resume_session(req: SessionResumeRequest):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT session_id, agent_id, model, api_key, status, session_name, credential_scope, agents, parent_id 
            FROM sessions 
            WHERE session_id = ?
        """, (req.session_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Session '{req.session_id}' not found.")
            
        status = row[4]
        if status != "paused":
            raise HTTPException(status_code=400, detail="Only paused sessions can be resumed.")
            
        agent_id = row[1]
        model = row[2]
        db_key = row[3]
        session_name = row[5]
        scope = row[6] or "session"
        parent_id = row[8]
        
        agents_data = None
        if row[7]:
            try:
                agents_data = json.loads(row[7])
            except Exception:
                pass
        
        if not agents_data:
            provider = get_provider_from_model(model)
            agents_data = [{
                "agent_id": agent_id,
                "provider": provider,
                "model": model
            }]
            cursor.execute("UPDATE sessions SET agents = ? WHERE session_id = ?", (json.dumps(agents_data), req.session_id))
        
        api_key = req.api_key if req.api_key else db_key
        if not api_key:
            api_key = get_saved_key(model)
            
        if not api_key:
            raise HTTPException(status_code=400, detail="API key is required to resume this session.")
            
        cursor.execute("""
            UPDATE sessions 
            SET status = 'active', api_key = ?, credential_scope = ? 
            WHERE session_id = ?
        """, (api_key, scope, req.session_id))
        
        conn.commit()
        return SessionResponse(
            session_id=req.session_id,
            parent_id=parent_id,
            agent_id=agent_id,
            model=model,
            status="active",
            session_name=session_name,
            credential_scope=scope,
            agents=[SessionAgent(**a) for a in agents_data]
        )
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.get("/current", response_model=Optional[SessionResponse])
def get_current_session():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT session_id, agent_id, model, status, session_name, credential_scope, agents, parent_id 
            FROM sessions 
            WHERE status = 'active' 
            ORDER BY started_at DESC
            LIMIT 1
        """)
        row = cursor.fetchone()
        if row:
            agents_data = None
            if row[6]:
                try:
                    agents_data = json.loads(row[6])
                except Exception:
                    pass
            if not agents_data:
                provider = get_provider_from_model(row[2])
                agents_data = [{
                    "agent_id": row[1],
                    "provider": provider,
                    "model": row[2]
                }]
            return SessionResponse(
                session_id=row[0],
                parent_id=row[7],
                agent_id=row[1],
                model=row[2],
                status=row[3],
                session_name=row[4],
                credential_scope=row[5],
                agents=[SessionAgent(**a) for a in agents_data]
            )
        return None
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.get("/env/{model}")
def get_env_key(model: str):
    try:
        from tui.config import get_saved_key
        key = get_saved_key(model)
        return {"saved_key": key}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/agent", response_model=SessionResponse)
def add_session_agent(req: SessionAgentCreateRequest):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT session_id, agent_id, model, api_key, status, session_name, credential_scope, agents, parent_id
            FROM sessions
            WHERE status = 'active'
            ORDER BY started_at DESC
            LIMIT 1
        """)
        session_row = cursor.fetchone()
        if not session_row:
            raise HTTPException(status_code=404, detail="No active session found.")
            
        session_id = session_row[0]
        session_name = session_row[5]
        parent_id = session_row[8]
        
        agents_data = []
        if session_row[7]:
            try:
                agents_data = json.loads(session_row[7])
            except Exception:
                pass
                
        if not agents_data:
            current_provider = get_provider_from_model(session_row[2])
            agents_data = [{
                "agent_id": session_row[1],
                "provider": current_provider,
                "model": session_row[2]
            }]
            
        # Prevent duplicate Agent IDs
        for a in agents_data:
            if a["agent_id"] == req.agent_id:
                raise HTTPException(status_code=400, detail=f"Agent '{req.agent_id}' already exists in the session roster.")
                
        # Resolve credentials for the new agent's provider
        provider = req.provider.lower()
        api_key = get_saved_key(provider)
        if not api_key:
            raise HTTPException(status_code=400, detail=f"API key is required for provider '{provider}'. Please configure it first.")
            
        scope = "persistent"
        
        # Append new agent to roster
        new_agent = {
            "agent_id": req.agent_id,
            "provider": provider,
            "model": req.model
        }
        agents_data.append(new_agent)
        agents_json = json.dumps(agents_data)
        
        # Update sessions table (adding to roster + auto-switching active agent)
        cursor.execute("""
            UPDATE sessions
            SET agent_id = ?, model = ?, api_key = ?, credential_scope = ?, agents = ?
            WHERE session_id = ?
        """, (req.agent_id, req.model, api_key, scope, agents_json, session_id))
        
        conn.commit()
        return SessionResponse(
            session_id=session_id,
            parent_id=parent_id,
            agent_id=req.agent_id,
            model=req.model,
            status="active",
            session_name=session_name,
            credential_scope=scope,
            agents=[SessionAgent(**a) for a in agents_data]
        )
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.put("/agent", response_model=SessionResponse)
def update_session_agent(req: SessionAgentUpdateRequest):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        # 1. Get the current active session
        cursor.execute("""
            SELECT session_id, agent_id, model, api_key, status, session_name, credential_scope, agents, parent_id
            FROM sessions
            WHERE status = 'active'
            ORDER BY started_at DESC
            LIMIT 1
        """)
        session_row = cursor.fetchone()
        if not session_row:
            raise HTTPException(status_code=404, detail="No active session found.")
            
        session_id = session_row[0]
        current_session_model = session_row[2]
        current_session_api_key = session_row[3]
        session_name = session_row[5]
        parent_id = session_row[8]
        
        # 2. Parse roster
        agents_data = []
        if session_row[7]:
            try:
                agents_data = json.loads(session_row[7])
            except Exception:
                pass
                
        if not agents_data:
            current_provider = get_provider_from_model(current_session_model)
            agents_data = [{
                "agent_id": session_row[1],
                "provider": current_provider,
                "model": current_session_model
            }]
            
        # 3. Verify requested agent exists in roster
        target_agent = None
        for a in agents_data:
            if a["agent_id"] == req.agent_id:
                target_agent = a
                break
                
        if not target_agent:
            # If the user passed model directly (legacy/direct support), allow it but we prefer matching agent ID in roster
            if req.model:
                provider = get_provider_from_model(req.model)
                target_agent = {
                    "agent_id": req.agent_id,
                    "provider": provider,
                    "model": req.model
                }
            else:
                raise HTTPException(status_code=400, detail=f"Agent '{req.agent_id}' does not exist in the active session's roster.")
                
        # 4. Resolve credentials
        provider = target_agent["provider"]
        model = target_agent["model"]
        
        current_provider = get_provider_from_model(current_session_model)
        api_key = None
        if provider == current_provider:
            api_key = current_session_api_key
        if not api_key:
            api_key = get_saved_key(provider)
            
        if not api_key:
            raise HTTPException(status_code=400, detail=f"API key is required for provider '{provider}'. Please configure it first.")
            
        new_scope = "persistent" if api_key == get_saved_key(provider) else "session"
        
        # 5. Update sessions table
        cursor.execute("""
            UPDATE sessions
            SET agent_id = ?, model = ?, api_key = ?, credential_scope = ?
            WHERE session_id = ?
        """, (req.agent_id, model, api_key, new_scope, session_id))
        
        conn.commit()
        return SessionResponse(
            session_id=session_id,
            parent_id=parent_id,
            agent_id=req.agent_id,
            model=model,
            status="active",
            session_name=session_name,
            credential_scope=new_scope,
            agents=[SessionAgent(**a) for a in agents_data]
        )
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.get("/{session_id}/analytics")
def get_session_analytics(session_id: str, task_id: Optional[str] = None):
    from pathlib import Path
    # Path to analytics directory
    analytics_dir = Path("sessions") / session_id / "analytics"
    if not analytics_dir.exists():
        raise HTTPException(status_code=404, detail="No analytics directory found for this session.")
        
    if task_id:
        file_path = analytics_dir / f"task_{task_id}.txt"
        if not file_path.exists():
            raise HTTPException(status_code=404, detail=f"No analytics found for task {task_id}.")
    else:
        # Fallback to the latest task file
        files = list(analytics_dir.glob("task_*.txt"))
        if not files:
            raise HTTPException(status_code=404, detail="No task analytics files found.")
        files.sort(key=lambda x: x.stat().st_mtime, reverse=True)
        file_path = files[0]
        
    try:
        content = file_path.read_text(encoding="utf-8")
        return {"content": content}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading analytics file: {e}")


@router.post("/branch", response_model=SessionResponse)
def branch_session(req: SessionBranchRequest):
    import shutil
    from pathlib import Path
    
    conn = get_connection()
    cursor = conn.cursor()
    try:
        now = datetime.utcnow().isoformat()
        
        # 1. Fetch parent session
        cursor.execute("""
            SELECT session_id, agent_id, model, api_key, status, session_name, credential_scope, agents
            FROM sessions
            WHERE session_id = ?
        """, (req.parent_id,))
        p_row = cursor.fetchone()
        if not p_row:
            raise HTTPException(status_code=404, detail=f"Parent session '{req.parent_id}' not found.")
            
        p_agent_id = p_row[1]
        p_model = p_row[2]
        p_api_key = p_row[3]
        p_session_name = p_row[5]
        p_scope = p_row[6]
        p_agents = p_row[7]
        
        # 2. Generate branch session parameters
        child_id = f"{p_model}_{datetime.now().strftime('%Y%m%d')}_{uuid.uuid4().hex[:4]}"
        child_name = req.session_name if req.session_name else f"Branch of {p_session_name}"
        
        # End any existing active sessions for this agent first
        cursor.execute("UPDATE sessions SET status = 'ended' WHERE status = 'active' AND agent_id = ?", (p_agent_id,))
        
        # Insert the branched session (starts in paused status)
        cursor.execute("""
            INSERT INTO sessions (session_id, parent_id, agent_id, model, api_key, status, started_at, session_name, credential_scope, agents)
            VALUES (?, ?, ?, ?, ?, 'paused', ?, ?, ?, ?)
        """, (child_id, req.parent_id, p_agent_id, p_model, p_api_key, now, child_name, p_scope, p_agents))
        
        # 3. Duplicate parent events/episodes to child session
        cursor.execute("""
            SELECT agent_id, event_type, file_path, content, created_at
            FROM events
            WHERE session_id = ?
        """, (req.parent_id,))
        events_rows = cursor.fetchall()
        for erow in events_rows:
            new_event_id = f"evt_{uuid.uuid4().hex[:6]}"
            cursor.execute("""
                INSERT INTO events (id, session_id, agent_id, event_type, file_path, content, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (new_event_id, child_id, erow[0], erow[1], erow[2], erow[3], erow[4]))
            
        # 4. Copy parent filesystem directory to child recursively
        p_dir = Path("sessions") / req.parent_id
        c_dir = Path("sessions") / child_id
        if p_dir.exists():
            shutil.copytree(p_dir, c_dir, dirs_exist_ok=True)
            
        conn.commit()
        
        agents_data = []
        if p_agents:
            try:
                agents_data = json.loads(p_agents)
            except Exception:
                pass
                
        return SessionResponse(
            session_id=child_id,
            parent_id=req.parent_id,
            agent_id=p_agent_id,
            model=p_model,
            status="paused",
            session_name=child_name,
            credential_scope=p_scope,
            agents=[SessionAgent(**a) for a in agents_data]
        )
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@router.get("/{session_id}/config", response_model=SessionConfigResponse)
def get_session_config(session_id: str):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT config FROM sessions WHERE session_id = ?", (session_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
        
        config_str = row[0]
        if config_str:
            try:
                config_data = json.loads(config_str)
                return SessionConfigResponse(
                    swarm_max_workers=config_data.get("swarm_max_workers", 4),
                    swarm_strategy=config_data.get("swarm_strategy", "sequential")
                )
            except Exception:
                pass
        
        # Return default config if column is empty or corrupt
        return SessionConfigResponse(swarm_max_workers=4, swarm_strategy="sequential")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@router.post("/{session_id}/config", response_model=SessionConfigResponse)
def update_session_config(session_id: str, req: SessionConfigRequest):
    # Validation
    if req.swarm_max_workers is not None and req.swarm_max_workers <= 0:
        raise HTTPException(status_code=400, detail="swarm_max_workers must be a positive integer.")
    if req.swarm_strategy is not None and req.swarm_strategy not in ("sequential", "parallel"):
        raise HTTPException(status_code=400, detail="swarm_strategy must be either 'sequential' or 'parallel'.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT config FROM sessions WHERE session_id = ?", (session_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
        
        config_str = row[0]
        config_data = {}
        if config_str:
            try:
                config_data = json.loads(config_str)
            except Exception:
                pass
        
        # Update config fields
        if req.swarm_max_workers is not None:
            config_data["swarm_max_workers"] = req.swarm_max_workers
        if req.swarm_strategy is not None:
            config_data["swarm_strategy"] = req.swarm_strategy
            
        # Defaults if not present
        config_data.setdefault("swarm_max_workers", 4)
        config_data.setdefault("swarm_strategy", "sequential")
        
        new_config_str = json.dumps(config_data)
        cursor.execute("UPDATE sessions SET config = ? WHERE session_id = ?", (new_config_str, session_id))
        conn.commit()
        
        return SessionConfigResponse(
            swarm_max_workers=config_data["swarm_max_workers"],
            swarm_strategy=config_data["swarm_strategy"]
        )
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()
