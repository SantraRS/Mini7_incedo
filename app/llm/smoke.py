"""Minimal live structured-output check for the configured LLM."""

from pydantic import BaseModel

from app.llm.adapter import structured


class SmokeResult(BaseModel):
    status: str


def main() -> None:
    result = structured(
        [{"role": "user", "content": 'Return the JSON object {"status":"ready"}.'}],
        SmokeResult,
    )
    print(result.model_dump_json())


if __name__ == "__main__":
    main()
