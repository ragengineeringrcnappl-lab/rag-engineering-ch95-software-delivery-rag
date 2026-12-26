"""Answer text. Claims and citations are built deterministically from evidence (see agents/answer_agent.py).

* Default (offline): the structured summary is returned as is.
* FF_AZURE_CHAT_ENABLED=true: an Azure OpenAI chat deployment rewrites only the one-paragraph summary,
  through LangChain. It is told to keep every label and every citation number. The model never adds
  claims: the verifier checks citations after generation, and the claims list is never rewritten.
"""

from __future__ import annotations

import os
from typing import Protocol

SYSTEM_PROMPT = (
    "You summarise engineering evidence for a software team. Use only the facts listed. Keep the words "
    "'verified', 'hypothesis' and 'missing evidence' exactly as given. Never call a hypothesis a cause. "
    "Keep citation numbers in square brackets. Write at most four sentences."
)


class Answerer(Protocol):
    model_id: str

    async def polish(self, question: str, summary: str, facts: list[str]) -> str | None: ...


class DeterministicAnswerer:
    model_id = "deterministic-evidence"

    async def polish(self, question: str, summary: str, facts: list[str]) -> str | None:
        return None


class AzureChatAnswerer:
    def __init__(self):
        from langchain_openai import AzureChatOpenAI

        endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
        api_key = os.getenv("AZURE_OPENAI_API_KEY")
        if not endpoint or not api_key:
            raise RuntimeError("FF_AZURE_CHAT_ENABLED requires AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY")
        self.model_id = os.getenv("AZURE_CHAT_DEPLOYMENT", "gpt-4o-mini")
        self._llm = AzureChatOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21"),
            azure_deployment=self.model_id,
            temperature=0,
        )

    async def polish(self, question: str, summary: str, facts: list[str]) -> str | None:
        from langchain_core.messages import HumanMessage, SystemMessage

        body = "\n".join(f"- {fact}" for fact in facts)
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=f"Question: {question}\n\nDraft summary: {summary}\n\nEvidence:\n{body}"),
        ]
        response = await self._llm.ainvoke(messages)
        return str(response.content)


def build_answerer(flags: dict[str, bool]) -> Answerer:
    if flags["azure_chat_enabled"]:
        return AzureChatAnswerer()
    return DeterministicAnswerer()
