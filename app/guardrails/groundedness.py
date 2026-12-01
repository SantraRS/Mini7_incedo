"""Optional LLM groundedness assessment, used only as a soft signal."""

from pathlib import Path
from typing import Any

from app.llm.adapter import structured
from app.schemas import Decision, GroundednessAssessment

PROMPT = Path(__file__).parents[1] / "agent" / "prompts" / "groundedness.md"


def assess_groundedness(
    decision: Decision,
    retrieved_chunks: list[dict[str, Any]],
    tool_results: list[dict[str, Any]],
) -> GroundednessAssessment:
    """Return the optional model signal for the already-verified rationale."""
    evidence = {
        "rationale": decision.rationale,
        "citations": decision.citations,
        "policy_chunks": retrieved_chunks,
        "tool_results": tool_results,
    }
    return structured(
        [
            {"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
            {"role": "user", "content": str(evidence)},
        ],
        GroundednessAssessment,
    )
