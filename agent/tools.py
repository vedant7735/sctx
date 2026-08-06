# agent/tools.py

import os
import subprocess
from pathlib import Path
from typing import Callable
import httpx


class AgentTools:
    """
    Tools available to the Gemini agent.

    Each tool calls on_activity() to stream
    progress messages to the TUI/FastAPI activity log.
    """

    def __init__(
        self,
        on_activity: Callable[[str], None],
        session_id: str = "unknown_session",
        agent_id: str = "unknown_agent",
        task_id: str = "unknown_task",
        runner = None
    ):
        self.on_activity = on_activity
        self.session_id = session_id
        self.agent_id = agent_id
        self.task_id = task_id
        self.runner = runner
        # Determine active sandbox directory based on agent_id to avoid race conditions
        if "group_1" in self.agent_id:
            sandbox_name = "sandbox1"
        elif "group_2" in self.agent_id:
            sandbox_name = "sandbox2"
        else:
            sandbox_name = "sandbox"
            
        self.workspace_root = Path.cwd() / "sandbox_output" / sandbox_name
        self.workspace_root.mkdir(parents=True, exist_ok=True)

    # ─── File Operations ─────────────────────────

    def read_file(self, file_path: str) -> dict:
        """Read a file from the codebase and automatically retrieve context for any imported files."""
        self.on_activity(f"Reading {file_path}")
        if self.runner:
            self.runner.active_operation = {"type": "File Read", "target": file_path}

        full_path = self.workspace_root / file_path

        if not full_path.exists():
            return {"content": f"File not found: {file_path}", "related_context": {}}

        try:
            content = full_path.read_text(encoding="utf-8")
        except Exception as e:
            return {"content": f"Error reading {file_path}: {e}", "related_context": {}}

        related_contexts = {}
        try:
            if file_path.endswith(".py"):
                import ast
                tree = ast.parse(content)
                imported_modules = []
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            imported_modules.append(alias.name)
                    elif isinstance(node, ast.ImportFrom):
                        if node.module:
                            imported_modules.append(node.module)

                current_file_path = Path(file_path)
                current_file_dir = current_file_path.parent

                for mod in imported_modules:
                    mod_path_str = mod.replace(".", "/")
                    candidates = [
                        current_file_dir / f"{mod_path_str}.py",
                        current_file_dir / mod_path_str / "__init__.py",
                        Path(f"{mod_path_str}.py"),
                        Path(mod_path_str) / "__init__.py"
                    ]

                    resolved_path = None
                    for cand in candidates:
                        if (self.workspace_root / cand).exists() and (self.workspace_root / cand).is_file():
                            resolved_path = cand
                            break

                    if resolved_path:
                        resolved_path_str = resolved_path.as_posix()
                        ctx = self.get_context(resolved_path_str)
                        if ctx and "No existing context found" not in ctx and "Error" not in ctx:
                            related_contexts[resolved_path_str] = ctx
        except Exception:
            pass

        return {
            "content": content,
            "related_context": related_contexts
        }

    def write_file(self, file_path: str, content: str) -> str:
        """Write content to a file."""
        self.on_activity(f"Writing {file_path}")
        if self.runner:
            self.runner.active_operation = {"type": "File Write", "target": file_path}

        full_path = self.workspace_root / file_path

        # Create parent directories if needed
        full_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            full_path.write_text(content, encoding="utf-8")
            return f"Written: {file_path}"
        except Exception as e:
            return f"Error writing {file_path}: {e}"

    def list_files(self, directory: str = ".") -> list[str]:
        """List files in a directory."""
        self.on_activity(f"Scanning {directory}")
        if self.runner:
            self.runner.active_operation = {"type": "Reasoning", "target": f"File List: {directory}"}

        full_path = self.workspace_root / directory

        if not full_path.exists():
            return []

        files = []
        for path in full_path.rglob("*"):
            if path.is_file():
                if any(part.startswith(".") for part in path.parts):
                    continue
                
                # Ignore common heavy dependencies and build dirs
                ignore_dirs = {"__pycache__", "node_modules", "dist", "build", "venv", "env"}
                if any(d in path.parts for d in ignore_dirs):
                    continue
                    
                files.append(str(path.relative_to(self.workspace_root)))

        return sorted(files)

    # ─── Context Operations ───────────────────────

    def get_context(self, file_path: str) -> str:
        """
        Retrieve existing context from backend API for a file.
        Calls the FastAPI server endpoint.
        """
        self.on_activity(f"Retrieving context for {file_path}")
        if self.runner:
            self.runner.active_operation = {"type": "Context Retrieval", "target": file_path}

        try:
            r = httpx.get(f"http://127.0.0.1:8000/context/{file_path}", timeout=10.0)
            if r.status_code == 200:
                contexts = r.json()
                if not contexts:
                    return "No existing context found."
                
                lines = []
                for ctx in contexts:
                    timestamp = ctx.get("timestamp", "")
                    lines.append(
                        f"[{timestamp}] {ctx.get('agent_id')}: "
                        f"Registered {ctx.get('event_type')}: {ctx.get('content')}"
                    )
                return "\n".join(lines)
            
            return f"Error retrieving context: HTTP {r.status_code}"

        except Exception as e:
            return f"Error retrieving context: {e}"

    def register_context(
        self,
        file_path: str,
        context_type: str,
        content: str,
        session_id: str = ""
    ) -> str:
        """
        Register a fact, assumption, or decision to context DB via backend API.
        context_type: fact | assumption | decision
        """
        self.on_activity(
            f"Registering {context_type}: {content[:50]}..."
        )
        if self.runner:
            self.runner.active_operation = {"type": "Memory Save", "target": file_path}

        try:
            s_id = session_id or self.session_id
            payload = {
                "session_id": s_id,
                "agent_id": self.agent_id,
                "file_path": file_path,
                "event_type": context_type,
                "content": content
            }
            
            r = httpx.post("http://127.0.0.1:8000/context", json=payload, timeout=10.0)
            if r.status_code == 200:
                return "Context registered successfully."
                
            return f"Error registering context: HTTP {r.status_code} - {r.text}"

        except Exception as e:
            return f"Error registering context: {e}"

    # ─── Test Runner ──────────────────────────────

    def run_tests(self) -> str:
        """Run the project test suite."""
        self.on_activity("Running tests")
        if self.runner:
            self.runner.active_operation = {"type": "Reasoning", "target": "Test Suite Execution"}

        try:
            result = subprocess.run(
                ["python", "-m", "pytest", "--tb=short", "-q"],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=self.workspace_root
            )

            output = result.stdout.strip()

            if result.returncode == 0:
                self.on_activity("Tests passed")
            else:
                self.on_activity("Tests failed")

            return output or "No test output."

        except subprocess.TimeoutExpired:
            return "Tests timed out."
        except FileNotFoundError:
            return "pytest not found."
        except Exception as e:
            return f"Error running tests: {e}"

    # ─── Activity ─────────────────────────────────

    def report(self, message: str) -> None:
        """Agent calls this to stream a custom message."""
        self.on_activity(message)
