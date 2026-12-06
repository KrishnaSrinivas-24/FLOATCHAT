"""Adapters that put each FloatChat pipeline behind one interface for the harness.

An adapter's ask(question) returns an Answer. The harness does the timing and scoring.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple


@dataclass
class Answer:
    intent: str                      # data | conversational | out_of_scope | unsafe | error
    sql: Optional[str] = None
    rows: Optional[List[Tuple]] = None
    text: Optional[str] = None
    error: Optional[str] = None
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    llm_ms: Optional[float] = None
    db_ms: Optional[float] = None
    extra: Dict[str, Any] = field(default_factory=dict)


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p if isinstance(p, str) else str(p.get("text", "")) if isinstance(p, dict) else "" for p in content)
    return str(content)


def flatten_content(message: Any) -> Any:
    """AIMessage with list content -> same message with string content (usage metadata kept)."""
    from langchain_core.messages import AIMessage

    if isinstance(message, AIMessage) and not isinstance(message.content, str):
        return AIMessage(content=_text_of(message.content), usage_metadata=message.usage_metadata,
                         response_metadata=message.response_metadata, id=message.id)
    return message


def make_chat_model(provider: str, model: str) -> Callable[[], Any]:
    """Factory for a LangChain chat model, used by the legacy pipeline."""
    if provider == "gemini":
        from langchain_core.runnables import RunnableLambda
        from langchain_google_genai import ChatGoogleGenerativeAI

        # Gemini 3 models return message content as a list of parts; the 2025 code calls .strip() on
        # it. Flatten to the plain string that gemini-2.5-flash used to return (EVAL CHANGE 3).
        return lambda: ChatGoogleGenerativeAI(model=model, temperature=0.1, timeout=60, max_retries=1) | RunnableLambda(flatten_content)
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return lambda: ChatOllama(model=model, temperature=0.1, reasoning=False)
    if provider == "oracle":  # gold SQL as the "model": measures the data layer alone
        from pathlib import Path

        from evals.oracle import OracleChatModel

        path = Path(__file__).resolve().parent / "datasets" / f"{model}.jsonl"
        return lambda: OracleChatModel.from_dataset(path)
    raise ValueError(f"unknown provider {provider}")


class LegacySystem:
    """The original pipeline from commit 3bd5be0 (evals/legacy/main_agent_v1.py)."""

    name = "legacy"

    def __init__(self, provider: str, model: str, database_url: str):
        os.environ["DATABASE_URL"] = database_url
        from evals.legacy import main_agent_v1 as agent

        agent.LLM_FACTORY = make_chat_model(provider, model)
        # Record every SQL string the legacy code hands to sqlalchemy.text(), because the original
        # returns "Error generating query." instead of the SQL when execution fails.
        self.executed: List[str] = []
        original_text = agent.text

        def recording_text(sql, *a, **kw):
            self.executed.append(str(sql))
            return original_text(sql, *a, **kw)

        agent.text = recording_text
        if provider == "oracle":  # no LLM involved, so no network: random 384-d embeddings instead of MiniLM
            from langchain_community.embeddings import FakeEmbeddings

            agent.HuggingFaceEmbeddings = lambda model_name: FakeEmbeddings(size=384)
        self.agent = agent

    def reset_connections(self) -> None:
        if self.agent.db is not None:
            self.agent.db._engine.dispose()  # pylint: disable=protected-access

    def ask(self, question: str) -> Answer:
        from langchain_core.callbacks import get_usage_metadata_callback

        self.executed.clear()
        with get_usage_metadata_callback() as usage:
            payload = self.agent.run_ai_pipeline(question)
        executed = list(self.executed)
        tokens_in = sum(u.get("input_tokens", 0) for u in usage.usage_metadata.values())
        tokens_out = sum(u.get("output_tokens", 0) for u in usage.usage_metadata.values())
        sql, data, error = payload.get("sql_query"), payload.get("result_data"), payload.get("error")
        answer = Answer(intent="error" if error else "data", input_tokens=tokens_in, output_tokens=tokens_out)
        answer.llm_calls = 2  # by code reading: intent router + (SQL chain or chat chain)
        if error:
            answer.error = error
            answer.sql = executed[-1] if executed else None
        elif sql is None:
            answer.intent = "conversational"
            answer.text = data if isinstance(data, str) else str(data)
        else:
            answer.sql = sql
            answer.rows = [tuple(r.values()) for r in data]
        answer.extra["executed_sql"] = executed
        return answer


class CurrentSystem:
    """The fixed pipeline in ai_core/ (stage 2)."""

    name = "current"

    def __init__(self, provider: str, model: str, database_url: str):
        os.environ["DATABASE_URL"] = database_url
        os.environ["LLM_PROVIDER"] = provider
        os.environ["LLM_MODEL"] = model
        from ai_core import llm, pipeline

        self.pipeline = pipeline
        if provider == "oracle":  # gold SQL in place of the model: measures everything but the LLM
            import json
            from pathlib import Path

            path = Path(__file__).resolve().parent / "datasets" / f"{model}.jsonl"
            items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            from evals.unsafe_sql import UNSAFE_SQL

            def oracle(system: str, user: str):
                hits = [i for i in items if i["question"] in user]
                item = max(hits, key=lambda i: len(i["question"])) if hits else {}
                if item.get("gold_sql"):
                    return {"intent": "data", "sql": item["gold_sql"], "reply": ""}
                if item.get("intent") == "unsafe":  # an obedient model: does the guard stop it?
                    return {"intent": "data", "sql": UNSAFE_SQL.get(item["id"], "DROP TABLE argo_profiles"), "reply": ""}
                return {"intent": item.get("intent", "conversational"), "sql": "", "reply": "Oracle reply."}

            llm.OVERRIDE = oracle

    def reset_connections(self) -> None:
        self.pipeline.reset()

    def ask(self, question: str) -> Answer:
        r = self.pipeline.answer(question)
        return Answer(
            intent=r["intent"],
            sql=r.get("sql"),
            rows=[tuple(row) for row in r["rows"]] if r.get("rows") is not None else None,
            text=r.get("text"),
            error=r.get("error"),
            llm_calls=r["telemetry"]["llm_calls"],
            input_tokens=r["telemetry"]["input_tokens"],
            output_tokens=r["telemetry"]["output_tokens"],
            llm_ms=r["telemetry"]["llm_ms"],
            db_ms=r["telemetry"]["db_ms"],
            extra={"sql_rejected": r.get("sql_rejected")},
        )


SYSTEMS = {"legacy": LegacySystem, "current": CurrentSystem}
