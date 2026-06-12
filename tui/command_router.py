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
        {"command": "/session", "description": "Manage SCTX sessions"},
        {"command": "/session start", "description": "Start a new SCTX session"},
        {"command": "/session current", "description": "Show active session information"},
        {"command": "/session pause", "description": "Pause the active session"},
        {"command": "/session resume", "description": "Open session selection view to resume a paused session"},
        {"command": "/session list", "description": "List all sessions and their status"},
        {"command": "/session end", "description": "[red]End the current session (PERMANENT)[/red]"},
        {"command": "/agent", "description": "Manage SCTX agents"},
        {"command": "/agent list", "description": "List all registered agents and statuses"},
        {"command": "/agent status", "description": "Show status details for an agent"},
        {"command": "/agent set", "description": "Configure default agent ID"},
        {"command": "/agent switch", "description": "Switch the active session agent"},
        {"command": "/agent add", "description": "Create a session-scoped agent"},
        {"command": "/model", "description": "Configure LLM model settings"},
        {"command": "/model list", "description": "List supported models"},
        {"command": "/model set", "description": "Set the active model"},
        {"command": "/key set", "description": "Set API key for the configured model"},
        {"command": "/api_key set", "description": "Set API key for the configured model"},
        {"command": "/configure", "description": "Open LLM provider and API configuration"},
        {"command": "/configure provider add", "description": "Add a custom LLM provider/model"},
        {"command": "/configure key set", "description": "Set/update API key for a provider"},
        {"command": "/configure model set", "description": "Select default model"},
        {"command": "/context", "description": "Show context facts/assumptions/decisions for a file"},
        {"command": "/analytics", "description": "Show last task token analytics"},
        {"command": "/task", "description": "Open task assignment dialog or assign directly"},
        {"command": "/back", "description": "Return to previous screen"},
        {"command": "/help", "description": "Show help message"},
        {"command": "/quit", "description": "Exit the application"},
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
