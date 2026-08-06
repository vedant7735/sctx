import os
import sys
import shutil
import logging
import threading
from pathlib import Path
from typing import Callable


logger = logging.getLogger("orchestrator")

# Global map of thread ID -> activity callback for thread-safe activity capturing
_thread_callbacks = {}

class ThreadStdoutRedirector:
    _installed = False
    _orig_stdout = None

    @classmethod
    def install(cls):
        if not cls._installed:
            cls._orig_stdout = sys.stdout
            sys.stdout = cls()
            cls._installed = True

    def write(self, s):
        tid = threading.get_ident()
        if tid in _thread_callbacks:
            if s.strip():
                try:
                    _thread_callbacks[tid](s.strip())
                except Exception:
                    pass
        self._orig_stdout.write(s)

    def flush(self):
        self._orig_stdout.flush()


class ExecutionOrchestrator:
    def __init__(
        self,
        api_key: str,
        on_activity: Callable[[str], None],
        on_complete: Callable[[str], None],
        session_id: str = "unknown_session",
        agent_id: str = "unknown_agent",
        task_id: str = "unknown_task",
    ):
        self.api_key = api_key
        self.on_activity = on_activity
        self.on_complete = on_complete
        self.session_id = session_id
        self.agent_id = agent_id
        self.task_id = task_id

    def execute(self, task_description: str, context: str = "") -> None:
        # Install thread-safe stdout redirector
        ThreadStdoutRedirector.install()
        tid = threading.get_ident()
        _thread_callbacks[tid] = self.on_activity

        try:
            # Set Gemini API key in environment for the SDK used by PCR
            os.environ["GEMINI_API_KEY"] = self.api_key

            from pcr_agent.runner import PCRRunner
            from server.database import get_connection

            # Retrieve previous contracts and ADR from SQLite database, as well as the session model
            conn = get_connection()
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT content FROM events 
                WHERE session_id = ? AND file_path = 'contracts.json' 
                ORDER BY created_at DESC LIMIT 1
            """, (self.session_id,))
            row = cursor.fetchone()
            previous_contracts = row[0] if row else ""

            cursor.execute("""
                SELECT content FROM events 
                WHERE session_id = ? AND file_path = 'ADR.md' 
                ORDER BY created_at DESC LIMIT 1
            """, (self.session_id,))
            row = cursor.fetchone()
            previous_adr = row[0] if row else ""

            cursor.execute("""
                SELECT model FROM sessions 
                WHERE session_id = ?
            """, (self.session_id,))
            row = cursor.fetchone()
            session_model = row[0] if (row and row[0]) else "gemini-3.1-flash-lite"
            conn.close()

            # Output paths setup
            output_dir = Path("sessions") / self.session_id / "tasks" / self.task_id
            output_dir.mkdir(parents=True, exist_ok=True)

            # Sandbox-restricted list/read callbacks
            sandbox_output_dir = Path("sandbox_output")
            
            # Determine active sandbox directory based on agent_id to avoid race conditions
            if "group_1" in self.agent_id:
                sandbox_name = "sandbox1"
            elif "group_2" in self.agent_id:
                sandbox_name = "sandbox2"
            else:
                sandbox_name = "sandbox"
                
            sandbox_dir = sandbox_output_dir / sandbox_name
            
            # Clean up active sandbox has been disabled to preserve continuity for sequential tasks
            # if sandbox_dir.exists():
            #     shutil.rmtree(sandbox_dir)
            sandbox_dir.mkdir(parents=True, exist_ok=True)
            sandbox_output_dir.mkdir(parents=True, exist_ok=True)

            def list_files_func() -> list[str]:
                files = []
                for p in sandbox_dir.rglob("*"):
                    if p.is_file():
                        if any(part.startswith(".") for part in p.parts):
                            continue
                        ignore_dirs = {"__pycache__", "node_modules", "dist", "build", "venv", "env"}
                        if any(d in p.parts for d in ignore_dirs):
                            continue
                        name = p.name
                        if name.startswith("test_") or name.startswith("strict_test_") or name == "conftest.py":
                            continue
                        files.append(p.relative_to(sandbox_dir).as_posix())
                return sorted(files)

            def read_file_func(filepath: str) -> str:
                clean_path = filepath.strip().replace("\\", "/")
                filename = os.path.basename(clean_path)
                if filename.startswith("test_") or filename.startswith("strict_test_") or filename == "conftest.py":
                    return f"Error: Reading test files is blocked. If you need to create or overwrite this test file, write it directly."
                
                full_path = sandbox_dir / clean_path
                if not full_path.exists():
                    return f"Error: File '{clean_path}' not found. If this is a new file or needs implementation, please write the file directly."
                try:
                    return full_path.read_text(encoding="utf-8")
                except Exception as e:
                    return f"Error reading file: {e}"

            # Instantiate and run the validated PCR (Run D) loop
            self.on_activity(f"Executing PCR workflow (Planner -> Coder -> Reviewer) using model: {session_model}...")
            runner = PCRRunner(model=session_model)
            combined_context = f"{previous_adr}\n\n{context}".strip()
            runner.run_task(
                task_id=self.task_id,
                task_description=task_description,
                output_dir=output_dir,
                context=combined_context,
                previous_contracts=previous_contracts,
                list_files_func=list_files_func,
                read_file_func=read_file_func,
                baseline_dir=sandbox_dir,
                run_mode="run_d",
                validate=False
            )

            self.on_activity("PCR workflow execution succeeded.")
            
            # Sync files from output_dir/code/ to sandbox/ if the code folder exists
            code_dir = output_dir / "code"
            if code_dir.exists():
                self.on_activity("Syncing generated code to active sandbox...")
                for filepath in code_dir.rglob("*"):
                    if filepath.is_file():
                        rel_path = filepath.relative_to(code_dir)
                        dest_path = sandbox_dir / rel_path
                        
                        # Boundary check to prevent path traversal
                        resolved_dest = dest_path.resolve()
                        resolved_sandbox = sandbox_dir.resolve()
                        if resolved_dest.parts[:len(resolved_sandbox.parts)] == resolved_sandbox.parts:
                            dest_path.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(filepath, dest_path)

            # Move/copy code to the persistent task-wise sandbox_output folder for task continuity across SCTX runs
            if sandbox_dir.exists():
                import re
                
                # Check if the task description starts with a Markdown title (e.g., "# Task 001: In-Process Event Bus")
                title_match = re.match(r'^#\s*Task\s*\d+:\s*(.*)', task_description, re.IGNORECASE)
                if not title_match:
                    first_line = task_description.strip().split('\n')[0]
                    if first_line.startswith('#'):
                        title_match = re.match(r'^#+\s*(.*)', first_line)
                
                if title_match:
                    title_text = title_match.group(1).strip()
                    words = [w.lower() for w in re.findall(r'[a-zA-Z0-9]+', title_text) if len(w) > 2]
                    stopwords = {"task", "in", "process", "memory", "with", "for", "a", "an", "the"}
                    meaningful = [w for w in words if w not in stopwords]
                    folder_name = "_".join(meaningful) if meaningful else "task"
                else:
                    # Refined extraction fallback:
                    # 1. Try to find "called <name>" or "named <name>"
                    match = re.search(r'(?:called|named)\s+[`"\'\s]*([a-zA-Z_][a-zA-Z0-9_]*)', task_description, re.IGNORECASE)
                    if not match:
                        # 2. Try "<name> class" or "<name> function"
                        match = re.search(r'([a-zA-Z_][a-zA-Z0-9_]*)\s+(?:class|function)', task_description, re.IGNORECASE)
                    if not match:
                        # 3. Try "class <name>" or "function <name>" (ignoring helper words)
                        for m in re.finditer(r'(?:class|function)\s+[`"\'\s]*([a-zA-Z_][a-zA-Z0-9_]*)', task_description, re.IGNORECASE):
                            name = m.group(1)
                            if name.lower() not in ["called", "named", "with", "a", "an", "the", "to", "in", "for", "that"]:
                                match = m
                                break
                    
                    if match:
                        folder_name = match.group(1).lower()
                    else:
                        # Fallback to the first two meaningful words
                        words = [w.lower() for w in re.findall(r'[a-zA-Z0-9]+', task_description) if len(w) > 2]
                        stopwords = {"write", "python", "function", "class", "called", "named", "that", "returns", "their", "the", "and"}
                        meaningful = [w for w in words if w not in stopwords]
                        folder_name = "_".join(meaningful[:2]) if meaningful else "task"

                self.on_activity(f"Syncing active sandbox output to sandbox_output/{folder_name}...")
                for filepath in sandbox_dir.rglob("*"):
                    if filepath.is_file():
                        rel_path = filepath.relative_to(sandbox_dir)
                        dest_path = sandbox_output_dir / folder_name / rel_path
                        
                        # Boundary check to prevent path traversal
                        resolved_dest = dest_path.resolve()
                        resolved_sandbox_out = sandbox_output_dir.resolve()
                        if resolved_dest.parts[:len(resolved_sandbox_out.parts)] == resolved_sandbox_out.parts:
                            dest_path.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(filepath, dest_path)

            # Persist approved artifacts to events database
            self._persist_artifacts_to_db(output_dir)

            self.on_activity("Task complete")
            self.on_complete("completed")

        except Exception as e:
            self.on_activity(f"PCRRunner execution failed: {e}")
            logger.exception("PCRRunner execution failed")
            self.on_complete("failed")
        finally:
            _thread_callbacks.pop(tid, None)

    def _persist_artifacts_to_db(self, output_dir: Path) -> None:
        import uuid
        from datetime import datetime
        from server.database import get_connection

        conn = get_connection()
        cursor = conn.cursor()
        try:
            now = datetime.utcnow().isoformat()
            
            # 1. Persist ADR.md
            adr_path = output_dir / "ADR-final.md"
            if not adr_path.exists():
                adr_path = output_dir / "ADR.md"
            if adr_path.exists():
                content = adr_path.read_text(encoding="utf-8")
                event_id = f"evt_{uuid.uuid4().hex[:6]}"
                cursor.execute("""
                    INSERT INTO events (id, session_id, agent_id, event_type, file_path, content, created_at)
                    VALUES (?, ?, ?, 'decision', 'ADR.md', ?, ?)
                """, (event_id, self.session_id, self.agent_id, content, now))

            # 2. Persist contracts.json
            contracts_path = output_dir / "contracts.json"
            if contracts_path.exists():
                content = contracts_path.read_text(encoding="utf-8")
                event_id = f"evt_{uuid.uuid4().hex[:6]}"
                cursor.execute("""
                    INSERT INTO events (id, session_id, agent_id, event_type, file_path, content, created_at)
                    VALUES (?, ?, ?, 'fact', 'contracts.json', ?, ?)
                """, (event_id, self.session_id, self.agent_id, content, now))

            # 3. Persist traceability.json
            trace_path = output_dir / "traceability.json"
            if trace_path.exists():
                content = trace_path.read_text(encoding="utf-8")
                event_id = f"evt_{uuid.uuid4().hex[:6]}"
                cursor.execute("""
                    INSERT INTO events (id, session_id, agent_id, event_type, file_path, content, created_at)
                    VALUES (?, ?, ?, 'fact', 'traceability.json', ?, ?)
                """, (event_id, self.session_id, self.agent_id, content, now))

            conn.commit()
            self.on_activity("Workflow artifacts registered in context database.")
        except Exception as e:
            conn.rollback()
            logger.exception("Failed to persist workflow artifacts to SCTX DB")
            self.on_activity(f"Warning: Failed to save artifacts to context database: {e}")
        finally:
            conn.close()
