# agent/runner.py

from pathlib import Path
from typing import Callable

from google import genai
from google.genai import types

from agent.tools import AgentTools


SYSTEM_PROMPT = """
You are a software engineering agent with access to a codebase
and a shared context system that stores reasoning from previous agents.

For every task:

1. Call get_context() before reading any file.
   Context contains decisions and assumptions from previous agents.
   Use it.

2. Only call read_file() if context doesn't exist
   or doesn't answer your specific question.

3. If context and source code disagree,
   source code is the source of truth.
   Register the correction.

4. Register decisions and assumptions after you make changes.
   Write them clearly.
   Future agents will read them instead of your code.
""" 


class AgentRunner:
    """
    Runs a Gemini agent against a task.

    Uses automatic function calling in the new google-genai SDK
    to give the agent access to file operations and context tools.

    Streams activity messages to FastAPI/TUI via on_activity callback.
    Calls on_complete when task is finished.
    """

    def __init__(
        self,
        api_key: str,
        on_activity: Callable[[str], None],
        on_complete: Callable[[], None],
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
        self.task_description = "unknown_task"
        self.active_operation = None
        self.request_count = 0

        self.client = genai.Client(api_key=api_key)
        self.tools = AgentTools(
            on_activity=on_activity,
            session_id=session_id,
            agent_id=agent_id,
            task_id=task_id,
            runner=self
        )

    def execute(self, task: str, context: str = "") -> None:
        """
        Run the agent on a task.

        Uses automatic function calling in a chat session.
        """
        self.task_description = task

        # Build initial prompt
        user_prompt = task
        if context:
            user_prompt += f"\n\nAdditional context:\n{context}"

        user_prompt += f"\n\nCurrent session ID: {self.session_id}"

        self.on_activity(f"Starting: {task}")

        # Keep track of cumulative API usage across all function calling turns
        total_input_tokens = 0
        total_output_tokens = 0

        orig_generate_content = getattr(self.client.models, "_generate_content", None)
        if orig_generate_content:
            def wrapper_generate_content(*args, **kwargs):
                nonlocal total_input_tokens, total_output_tokens
                resp = orig_generate_content(*args, **kwargs)
                self.request_count += 1
                
                # Retrieve active operation type and target if set by tool execution
                if getattr(self, "active_operation", None):
                    op_type = self.active_operation["type"]
                    target = self.active_operation["target"]
                    self.active_operation = None
                else:
                    op_type = "Reasoning"
                    target = "Project Analysis" if self.request_count == 1 else "Model Reasoning"

                input_tokens = 0
                output_tokens = 0
                if resp and resp.usage_metadata:
                    input_tokens = resp.usage_metadata.prompt_token_count or 0
                    output_tokens = resp.usage_metadata.candidates_token_count or 0
                    total_input_tokens += input_tokens
                    total_output_tokens += output_tokens

                self.write_analytics_entry(op_type, target, input_tokens, output_tokens)
                return resp
            self.client.models._generate_content = wrapper_generate_content

        # Start chat with automatic function calling
        response = None
        try:
            chat = self.client.chats.create(
                model="gemini-3.1-flash-lite",
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    tools=[
                        self.tools.read_file,
                        self.tools.write_file,
                        self.tools.list_files,
                        self.tools.get_context,
                        self.tools.register_context,
                        self.tools.run_tests,
                    ],
                )
            )
            response = chat.send_message(user_prompt)
        except Exception as e:
            # Fall back to gemini-2.5-flash on error
            self.on_activity(f"Gemini 3.1 failed ({e}), trying Gemini 2.5...")
            try:
                chat = self.client.chats.create(
                    model="gemini-2.5-flash",
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        tools=[
                            self.tools.read_file,
                            self.tools.write_file,
                            self.tools.list_files,
                            self.tools.get_context,
                            self.tools.register_context,
                            self.tools.run_tests,
                        ],
                    )
                )
                response = chat.send_message(user_prompt)
            except Exception as fallback_err:
                self.on_activity(f"Execution failed: {fallback_err}")
                self.on_complete()
                return

        # Extract and print cumulative token usage analytics if available
        try:
            total_tokens = total_input_tokens + total_output_tokens
            if self.request_count > 0:
                def format_tokens(n: int) -> str:
                    if n >= 1_000_000:
                        val = f"{n / 1_000_000:.2f}"
                        if '.' in val:
                            val = val.rstrip('0').rstrip('.').strip()
                        return val + "M"
                    if n >= 1_000:
                        val = f"{n / 1_000:.2f}"
                        if '.' in val:
                            val = val.rstrip('0').rstrip('.').strip()
                        return val + "k"
                    return str(n)

                self.on_activity(
                    f"Task Analytics\n\n"
                    f"Requests: {self.request_count}\n"
                    f"Input Tokens: {format_tokens(total_input_tokens)}\n"
                    f"Output Tokens: {format_tokens(total_output_tokens)}\n"
                    f"Total Tokens: {format_tokens(total_tokens)}"
                )
        except Exception:
            pass

        self.on_activity("Task complete")
        self.on_complete()

    def write_analytics_entry(self, op_type: str, target: str, input_tokens: int, output_tokens: int):
        try:
            sessions_dir = Path("sessions") / self.session_id / "analytics"
            sessions_dir.mkdir(parents=True, exist_ok=True)
            filepath = sessions_dir / f"task_{self.task_id}.txt"
            
            # If the file does not exist, write the header first
            if not filepath.exists():
                with filepath.open("w", encoding="utf-8") as f:
                    f.write(f"Task: {self.task_description}\n")
                    f.write(f"Agent: {self.agent_id}\n\n")
            
            with filepath.open("a", encoding="utf-8") as f:
                f.write(f"[Request #{self.request_count}]\n")
                f.write(f"Type: {op_type}\n")
                f.write(f"Target: {target}\n")
                f.write(f"Input Tokens: {input_tokens}\n")
                f.write(f"Output Tokens: {output_tokens}\n")
                f.write(f"Total Tokens: {input_tokens + output_tokens}\n\n")
        except Exception as e:
            print(f"Failed to write analytics entry: {e}")

