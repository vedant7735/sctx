# tui/command_router.py

from dataclasses import dataclass, field
import shlex

@dataclass
class ParsedCommand:
    verb: str
    args: list[str] = field(default_factory=list)
    raw: str = ""

class CommandRouter:
    """
    Parses raw user command strings into structured ParsedCommand objects.
    """
    
    COMMANDS_METADATA = [
        {"command": "/session start", "category": "Session", "description": "Start a new SCTX session"},
        {"command": "/session resume", "category": "Session", "description": "Open session selection view to resume a paused session"},
        {"command": "/session pause", "category": "Session", "description": "Pause the active session"},
        {"command": "/session list", "category": "Session", "description": "List all sessions and their status"},
        {"command": "/session branch", "category": "Session", "description": "Branch from an existing session to fork the memory timeline"},
        {"command": "/session end", "category": "Session", "description": "[red]End the current session (PERMANENT)[/red]"},
        
        {"command": "/task", "category": "Task", "description": "Open task assignment dialog or assign directly"},
        {"command": "/task history", "category": "Task", "description": "List previous tasks completed in this session"},
        {"command": "/task status", "category": "Task", "description": "Inspect active task execution status"},
        {"command": "/task cancel", "category": "Task", "description": "Cancel a currently running task"},
        
        {"command": "/agent list", "category": "Agent", "description": "List all registered agents and statuses"},
        {"command": "/agent add", "category": "Agent", "description": "Create a session-scoped agent"},
        {"command": "/agent switch", "category": "Agent", "description": "Switch the active session agent"},
        {"command": "/agent swarm", "category": "Agent", "description": "Display the current swarm worker configuration"},
        {"command": "/agent swarm set", "category": "Agent", "description": "Configure the maximum number of worker agents"},
        
        {"command": "/episode list", "category": "Memory", "description": "List all high-signal episodes in this session"},
        {"command": "/episode view", "category": "Memory", "description": "View the details of a specific episode"},
        {"command": "/episode latest", "category": "Memory", "description": "Display the most recently recorded episode"},
        {"command": "/artifact list", "category": "Memory", "description": "List all generated artifacts"},
        {"command": "/artifact view", "category": "Memory", "description": "View the contents of a specific artifact"},
        {"command": "/align", "category": "Memory", "description": "Enter Memory Alignment mode"},
        
        {"command": "/analytics", "category": "Utility", "description": "Show last task token analytics"},
        {"command": "/log filter", "category": "Utility", "description": "Filter log by system, agent, task, error, episode, artifact"},
        {"command": "/log clear", "category": "Utility", "description": "Clear all messages from ActivityLog"},
        {"command": "/log all", "category": "Utility", "description": "Reset log filter and show all messages"},
        {"command": "/back", "category": "Utility", "description": "Return to previous screen or dismiss overlay"},
        {"command": "/help", "category": "Utility", "description": "Show help message"},
        {"command": "/quit", "category": "Utility", "description": "Exit the application"},
    ]

    @property
    def VALID_VERBS(self) -> set[str]:
        verbs = set()
        for item in self.COMMANDS_METADATA:
            cmd = item["command"]
            if cmd.startswith("/"):
                cmd = cmd[1:]
            tokens = cmd.split()
            if tokens:
                verbs.add(tokens[0])
        return verbs

    def parse(self, raw: str) -> ParsedCommand:
        raw_stripped = raw.strip()
        if not raw_stripped:
            return ParsedCommand(verb="")

        if raw_stripped.startswith("/"):
            # Slash-prefixed command
            cmd_text = raw_stripped[1:].strip()
            try:
                tokens = shlex.split(cmd_text)
            except Exception:
                tokens = cmd_text.split()

            if not tokens:
                return ParsedCommand(verb="", raw=raw_stripped)

            verb = tokens[0].lower()
            args = tokens[1:]

            if verb not in self.VALID_VERBS:
                return ParsedCommand(verb="unknown", args=tokens, raw=raw_stripped)

            return ParsedCommand(verb=verb, args=args, raw=raw_stripped)
        else:
            # Free-form task request
            return ParsedCommand(verb="freeform", args=[raw_stripped], raw=raw_stripped)

    def get_suggestions(self, typed: str) -> list[dict]:
        typed = typed.strip()
        if not typed.startswith("/"):
            return []

        matches = []
        for item in self.COMMANDS_METADATA:
            if item["command"].startswith(typed):
                matches.append(item)
        return matches
