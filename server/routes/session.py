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
    SessionAgent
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
def list_sessions(status: Optional[str] = None):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if status:
            cursor.execute("""
                SELECT session_id, agent_id, model, status, session_name, credential_scope, agents 
                FROM sessions 
                WHERE status = ?
                ORDER BY started_at DESC
            """, (status,))
        else:
            cursor.execute("""
                SELECT session_id, agent_id, model, status, session_name, credential_scope, agents 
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
                agent_id=row[1] or "",
                model=row[2] or "",
                status=row[3],
                session_name=row[4],
                credential_scope=row[5],
                agents=[SessionAgent(**a) for a in agents_data]
            ))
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
            SELECT session_id, agent_id, model, status, session_name, credential_scope, agents 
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
            SELECT session_id, agent_id, model, api_key, status, session_name, credential_scope, agents 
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
            SELECT session_id, agent_id, model, status, session_name, credential_scope, agents 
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
            SELECT session_id, agent_id, model, api_key, status, session_name, credential_scope, agents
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
            SELECT session_id, agent_id, model, api_key, status, session_name, credential_scope, agents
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
