"""Structured LLM output: lenient JSON parsing + schema validation + bounded retry."""
import json
import re

from pydantic import BaseModel, ValidationError

from app.providers.base import BaseLLM, LLMResult

MAX_RETRIES = 2


class StructuredError(Exception):
    pass


def parse_json_lenient(text: str) -> dict:
    """Parse JSON that may be wrapped in code fences or prose."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise


def complete_structured(llm: BaseLLM, *, system: str, prompt: str, model: str,
                        schema: type[BaseModel], max_tokens: int = 4096,
                        ) -> tuple[BaseModel, list[LLMResult]]:
    """Call the LLM, validate against schema; on failure retry with the error
    appended (bounded). Returns (validated, all_llm_results_for_cost_tracking)."""
    runs: list[LLMResult] = []
    last_err = ""
    current_prompt = prompt
    for _ in range(1 + MAX_RETRIES):
        res = llm.complete(system=system, prompt=current_prompt, model=model,
                           max_tokens=max_tokens, json_mode=True)
        runs.append(res)
        try:
            data = parse_json_lenient(res.text)
            return schema.model_validate(data), runs
        except (json.JSONDecodeError, ValidationError, ValueError) as e:
            last_err = str(e)[:500]
            current_prompt = (prompt + "\n\nПредыдущий ответ не прошёл валидацию схемы: "
                              f"{last_err}\nВерни строго один валидный JSON-объект по схеме.")
    raise StructuredError(f"LLM output failed schema validation after retries: {last_err}")
