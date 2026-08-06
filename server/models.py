from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime


# ─── Session Models ───────────────────────────────────

class SessionAgent(BaseModel):
    agent_id: str
    provider: str
    model: str

class SessionStartRequest(BaseModel):
    model: str
    api_key: str
    save_to_env: Optional[bool] = False
    agent_name: Optional[str] = None
    session_name: Optional[str] = None
    credential_scope: Optional[str] = None
    agents: Optional[List[SessionAgent]] = None

class SessionResponse(BaseModel):
    session_id: str
    parent_id: Optional[str] = None
    agent_id: str
    model: str
    status: str
    session_name: Optional[str] = None
    credential_scope: Optional[str] = None
    agents: Optional[List[SessionAgent]] = None

class SessionEndRequest(BaseModel):
    session_id: str

class SessionPauseRequest(BaseModel):
    session_id: str

class SessionResumeRequest(BaseModel):
    session_id: str
    api_key: Optional[str] = None

class SessionBranchRequest(BaseModel):
    parent_id: str
    session_name: Optional[str] = None

class SessionAgentUpdateRequest(BaseModel):
    agent_id: str
    model: Optional[str] = None

class SessionAgentCreateRequest(BaseModel):
    agent_id: str
    provider: str
    model: str



# ─── Agent Models ────────────────────────────────────

class AgentResponse(BaseModel):
    agent_id: str
    model: str
    status: str
    current_task: Optional[str] = None
    api_key: Optional[str] = None
    credential_scope: Optional[str] = None

class AgentCreateRequest(BaseModel):
    agent_id: str
    model: str
    api_key: Optional[str] = None
    credential_scope: Optional[str] = "persistent"

class AgentUpdateRequest(BaseModel):
    new_agent_id: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = None
    credential_scope: Optional[str] = None


# ─── Task Models ─────────────────────────────────────

class TaskCreateRequest(BaseModel):
    agent_id: Optional[str] = None
    description: str
    context: Optional[str] = None

class TaskResponse(BaseModel):
    task_id: str
    status: str

class TaskDetailResponse(BaseModel):
    task_id: str
    agent_id: str
    description: str
    context: Optional[str] = None
    status: str
    created_at: datetime


# ─── Context/Event Models ─────────────────────────────

class ContextRegisterRequest(BaseModel):
    session_id: str
    agent_id: str
    file_path: str
    event_type: str  # e.g., 'fact', 'assumption', 'decision'
    content: str

class ContextRegisterResponse(BaseModel):
    id: str

class ContextItemResponse(BaseModel):
    id: str
    event_type: str
    content: str
    agent_id: str
    timestamp: datetime


class EpisodeCreateRequest(BaseModel):
    session_id: str
    agent_id: str
    type: str
    summary: str
    detail: str
    task_id: Optional[str] = None


# ─── Activity Models ──────────────────────────────────

class ActivityLogResponse(BaseModel):
    id: str
    agent_id: str
    message: str
    timestamp: datetime


# ─── Configuration Models ─────────────────────────────

class SessionConfigResponse(BaseModel):
    swarm_max_workers: int
    swarm_strategy: str

class SessionConfigRequest(BaseModel):
    swarm_max_workers: Optional[int] = None
    swarm_strategy: Optional[str] = None
