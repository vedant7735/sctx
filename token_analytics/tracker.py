# token_analytics/tracker.py

from __future__ import annotations
from dataclasses import dataclass, asdict
from decimal import Decimal
from typing import List, Dict, Optional
import json
import time
from datetime import datetime, timezone


# ── Pricing table ────────────────────────────────────────────────────────────
# Prices in USD per 1,000,000 tokens.
# Source: https://ai.google.dev/pricing  (update before running)
#
# MODEL_NAME is the single place to change the model for the whole experiment.
MODEL_NAME = "gemini-3.1-flash-lite"

# Update: Pricing structure for gemini-3.1-flash-lite
MODEL_PRICING: Dict[str, Dict[str, Decimal]] = {
    "gemini-3.1-flash-lite": {
        "input":  Decimal("0.25"),
        "output": Decimal("1.50"),
    },
}


# ── Data model ───────────────────────────────────────────────────────────────
@dataclass
class TurnRecord:
    """One logged API call."""
    agent: str
    turn_index: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: str          # str to preserve Decimal precision in JSON
    latency_ms: int
    timestamp: str         # ISO-8601


# ── Tracker ──────────────────────────────────────────────────────────────────
class TokenTracker:
    """
    Precise, API-native token tracker.

    Usage
    -----
    tracker = TokenTracker(model="gpt-4o", workflow="pcr_agent", task_id="task_001")

    t0 = tracker.start_turn()
    response = client.chat.completions.create(...)
    tracker.log_turn(agent="planner", t0=t0, usage=response.usage)

    tracker.save("outputs/pcr_agent/task_001/token_report.json")
    """

    def __init__(self, model: str, workflow: str, task_id: str):
        if model not in MODEL_PRICING:
            raise ValueError(
                f"Unknown model '{model}'. Add it to MODEL_PRICING or check spelling."
            )
        self.model    = model
        self.workflow = workflow
        self.task_id  = task_id
        self._pricing = MODEL_PRICING[model]
        self._turns: List[TurnRecord] = []
        self._run_timestamp = datetime.now(timezone.utc).isoformat()

    # ── Turn lifecycle ────────────────────────────────────────────────────────

    def start_turn(self) -> float:
        """Call this immediately before the API request. Returns a start timestamp."""
        return time.monotonic()

    def log_turn(
        self,
        agent: str,
        t0: float,
        usage_metadata,             # response.usage_metadata from google-genai
        turn_index: Optional[int] = None,
    ) -> TurnRecord:
        """
        Log one completed API call.

        Parameters
        ----------
        agent          : label for this agent ("planner", "coder", "reviewer",
                         "single_agent")
        t0             : value returned by start_turn()
        usage_metadata : response.usage_metadata from the Gemini SDK
                         Fields used:
                           .prompt_token_count     -> prompt tokens
                           .response_token_count   -> completion tokens
                           .total_token_count      -> total (prompt + candidates)
        turn_index     : optional manual override; auto-increments per agent if None
        """
        latency_ms = int((time.monotonic() - t0) * 1000)

        # Read token counts directly from the API response — never estimate.
        # Gemini SDK field names differ from OpenAI; mapped here explicitly.
        prompt_tokens     = usage_metadata.prompt_token_count or 0
        completion_tokens = getattr(usage_metadata, "response_token_count", 0) or getattr(usage_metadata, "candidates_token_count", 0) or 0
        total_tokens      = usage_metadata.total_token_count or (prompt_tokens + completion_tokens)

        # Cost with Decimal precision
        cost = (
            (Decimal(prompt_tokens)     / Decimal(1_000_000)) * self._pricing["input"]
          + (Decimal(completion_tokens) / Decimal(1_000_000)) * self._pricing["output"]
        )

        # Auto-assign turn index per agent
        if turn_index is None:
            agent_turns = [t for t in self._turns if t.agent == agent]
            turn_index = len(agent_turns)

        record = TurnRecord(
            agent             = agent,
            turn_index        = turn_index,
            prompt_tokens     = prompt_tokens,
            completion_tokens = completion_tokens,
            total_tokens      = total_tokens,
            cost_usd          = str(round(cost, 8)),
            latency_ms        = latency_ms,
            timestamp         = datetime.now(timezone.utc).isoformat(),
        )
        self._turns.append(record)
        return record

    # ── Reporting ─────────────────────────────────────────────────────────────

    def report(self) -> dict:
        """Build the full JSON report."""
        by_agent: Dict[str, dict] = {}
        for t in self._turns:
            if t.agent not in by_agent:
                by_agent[t.agent] = {
                    "turns": 0,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "cost_usd": Decimal("0"),
                    "latency_ms": 0,
                }
            a = by_agent[t.agent]
            a["turns"]             += 1
            a["prompt_tokens"]     += t.prompt_tokens
            a["completion_tokens"] += t.completion_tokens
            a["total_tokens"]      += t.total_tokens
            a["cost_usd"]          += Decimal(t.cost_usd)
            a["latency_ms"]        += t.latency_ms

        # Serialize Decimal → str for JSON
        for a in by_agent.values():
            a["cost_usd"] = str(round(a["cost_usd"], 8))

        total_prompt     = sum(t.prompt_tokens     for t in self._turns)
        total_completion = sum(t.completion_tokens for t in self._turns)
        total_cost       = sum(Decimal(t.cost_usd) for t in self._turns)
        total_latency    = sum(t.latency_ms        for t in self._turns)

        return {
            "workflow":      self.workflow,
            "task_id":       self.task_id,
            "model":         self.model,
            "run_timestamp": self._run_timestamp,
            "summary": {
                "total_prompt_tokens":     total_prompt,
                "total_completion_tokens": total_completion,
                "total_tokens":            total_prompt + total_completion,
                "total_cost_usd":          str(round(total_cost, 8)),
                "total_turns":             len(self._turns),
                "total_latency_ms":        total_latency,
            },
            "by_agent": by_agent,
            "turns": [asdict(t) for t in self._turns],
        }

    def save(self, path: str) -> None:
        """Write the report to a JSON file."""
        import pathlib
        pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.report(), f, indent=2)
        print(f"  [tracker] Saved token report -> {path}")

    def print_summary(self) -> None:
        """Print a concise summary to stdout after a run."""
        r = self.report()
        s = r["summary"]
        print(f"\n  -- Token Summary ({self.workflow} / {self.task_id}) ----------")
        print(f"  Model    : {self.model}")
        print(f"  Turns    : {s['total_turns']}")
        print(f"  Prompt   : {s['total_prompt_tokens']:,} tokens")
        print(f"  Completion: {s['total_completion_tokens']:,} tokens")
        print(f"  Total    : {s['total_tokens']:,} tokens")
        print(f"  Cost     : ${s['total_cost_usd']}")
        print(f"  Latency  : {s['total_latency_ms']:,} ms")
        if r["by_agent"]:
            print("  By agent :")
            for agent, data in r["by_agent"].items():
                print(f"    {agent:<14} {data['total_tokens']:>6} tok  "
                      f"${data['cost_usd']}  {data['latency_ms']} ms")
        print()
