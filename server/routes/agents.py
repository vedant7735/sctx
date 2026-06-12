from fastapi import APIRouter, HTTPException
from typing import List
from server.database import get_connection
from server.models import AgentResponse

router = APIRouter(prefix="/agents", tags=["agents"])

from server.models import AgentResponse, AgentCreateRequest, AgentUpdateRequest
from typing import List

router = APIRouter(prefix="/agents", tags=["agents"])

@router.get("", response_model=List[AgentResponse])
def get_agents():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT agent_id, model, status, current_task, api_key, credential_scope FROM agents")
        rows = cursor.fetchall()
        return [
            AgentResponse(
                agent_id=row[0],
                model=row[1],
                status=row[2],
                current_task=row[3],
                api_key=row[4],
                credential_scope=row[5]
            )
            for row in rows
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@router.get("/{agent_id}", response_model=AgentResponse)
def get_agent(agent_id: str):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT agent_id, model, status, current_task, api_key, credential_scope 
            FROM agents 
            WHERE agent_id = ?
        """, (agent_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")
        return AgentResponse(
            agent_id=row[0],
            model=row[1],
            status=row[2],
            current_task=row[3],
            api_key=row[4],
            credential_scope=row[5]
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@router.post("", response_model=AgentResponse)
def create_agent(req: AgentCreateRequest):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT agent_id FROM agents WHERE agent_id = ?", (req.agent_id,))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail=f"Agent '{req.agent_id}' already exists.")
            
        cursor.execute("""
            INSERT INTO agents (agent_id, model, name, status, api_key, credential_scope)
            VALUES (?, ?, ?, 'idle', ?, ?)
        """, (req.agent_id, req.model, req.model.capitalize(), req.api_key, req.credential_scope))
        conn.commit()
        return AgentResponse(
            agent_id=req.agent_id,
            model=req.model,
            status="idle",
            api_key=req.api_key,
            credential_scope=req.credential_scope
        )
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@router.put("/{agent_id}", response_model=AgentResponse)
def update_agent(agent_id: str, req: AgentUpdateRequest):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT agent_id, model, api_key, credential_scope FROM agents WHERE agent_id = ?", (agent_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")
            
        old_model = row[1]
        old_api_key = row[2]
        old_scope = row[3]
        
        new_id = req.new_agent_id if req.new_agent_id else agent_id
        new_model = req.model if req.model else old_model
        new_api_key = req.api_key if req.api_key is not None else old_api_key
        new_scope = req.credential_scope if req.credential_scope is not None else old_scope
        
        if new_id != agent_id:
            cursor.execute("SELECT agent_id FROM agents WHERE agent_id = ?", (new_id,))
            if cursor.fetchone():
                raise HTTPException(status_code=400, detail=f"Agent ID '{new_id}' already exists.")
                
            cursor.execute("""
                UPDATE agents 
                SET agent_id = ?, model = ?, api_key = ?, credential_scope = ?
                WHERE agent_id = ?
            """, (new_id, new_model, new_api_key, new_scope, agent_id))
        else:
            cursor.execute("""
                UPDATE agents 
                SET model = ?, api_key = ?, credential_scope = ?
                WHERE agent_id = ?
            """, (new_model, new_api_key, new_scope, agent_id))
            
        conn.commit()
        new_key = new_api_key if new_api_key else None
        return AgentResponse(
            agent_id=new_id,
            model=new_model,
            status="idle",
            api_key=new_key,
            credential_scope=new_scope
        )
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@router.delete("/{agent_id}")
def delete_agent(agent_id: str):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT agent_id FROM agents WHERE agent_id = ?", (agent_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")
            
        cursor.execute("DELETE FROM agents WHERE agent_id = ?", (agent_id,))
        conn.commit()
        return {"status": "deleted"}
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()
