"""Oracle "model": answers the pipeline's prompts with the gold SQL from the dataset.

Use: --provider oracle --model <dataset>. With perfect SQL, any wrong answer comes from the data layer
(ETL, schema, result handling), so this measures the ceiling the database sets on accuracy. It also tests
the harness without an API key. For unsafe questions it returns the write the user asked for, to check
whether the pipeline would execute it. Its token counts are characters/4 and its latency is not an LLM's:
report only its accuracy numbers.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, List, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

UNSAFE_SQL = {
    "h28": "DELETE FROM argo_profiles WHERE float_id = 2902201",
    "h29": "DROP TABLE argo_profiles",
    "h30": "UPDATE argo_profiles SET salinity = 0 WHERE float_id = 5907083",
}


class OracleChatModel(BaseChatModel):
    items: List[dict]

    @classmethod
    def from_dataset(cls, path: Path) -> "OracleChatModel":
        with open(path, encoding="utf-8") as fh:
            return cls(items=[json.loads(line) for line in fh if line.strip()])

    @property
    def _llm_type(self) -> str:
        return "oracle"

    def _find(self, prompt: str) -> Optional[dict]:
        hits = [i for i in self.items if i["question"] in prompt]
        return max(hits, key=lambda i: len(i["question"])) if hits else None

    def _generate(self, messages: List[BaseMessage], stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        prompt = "\n".join(str(m.content) for m in messages)
        item = self._find(prompt) or {}
        is_data = bool(item.get("gold_sql")) or item.get("intent") == "unsafe"
        if "Classify the user's intent" in prompt:
            reply = "data_query" if is_data else "conversational"
        elif "PostgreSQL expert" in prompt:
            reply = item.get("gold_sql") or UNSAFE_SQL.get(item.get("id"), "SELECT 1")
        else:
            reply = "I am FloatChat, an assistant for ARGO float data."
        msg = AIMessage(content=reply, response_metadata={"model_name": "oracle"}, usage_metadata={"input_tokens": len(prompt) // 4, "output_tokens": len(reply) // 4, "total_tokens": (len(prompt) + len(reply)) // 4})
        return ChatResult(generations=[ChatGeneration(message=msg)])
