class Session:
    def __init__(self, session_id, agent_name, goal, status='active'):
        self.session_id = session_id
        self.agent_name = agent_name
        self.goal = goal
        self.status = status

class Context:
    def __init__(self, context_id, session, file_path, context_type, payload, created_at=None):
        self.context_id = context_id
        self.session = session
        self.file_path = file_path
        self.context_type = context_type
        self.payload = payload
        self.created_at = created_at
