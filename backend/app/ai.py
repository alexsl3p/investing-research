"""AI service layer: typed task functions used by the pipeline.

Every call goes through the provider abstraction, is validated against a
Pydantic schema, and is recorded in model_runs (provider, model, tokens, cost,
prompt version) for observability and cost control. With the mock provider the
deterministic mock_* implementations are used and labeled as such."""
import json

from sqlalchemy.orm import Session

from app.aischemas import (ChatAnswer, CritiqueResult, ExtractionResult,
                           IdeasResult, SubScores, SummaryResult)
from app.models import ModelRun
from app.prompts.registry import get_prompt
from app.providers import mock as mockp
from app.providers.base import LLMResult, get_llm
from app.providers.structured import complete_structured
from app.utils import truncate

MAX_SOURCE_CHARS = 60_000  # per-call context budget


def _record(db: Session, runs: list[LLMResult], *, stage: str, prompt_name: str,
            prompt_version: str, item_id: str | None = None, user_id: str | None = None,
            ok: bool = True) -> None:
    for r in runs:
        db.add(ModelRun(content_item_id=item_id, user_id=user_id, provider=r.provider,
                        model=r.model, stage=stage, prompt_name=prompt_name,
                        prompt_version=prompt_version, input_tokens=r.input_tokens,
                        output_tokens=r.output_tokens, cost_usd=r.cost_usd,
                        duration_ms=r.duration_ms, ok=ok))
    db.commit()


def _run(db: Session, *, stage: str, prompt_name: str, schema, fmt: dict,
         item_id: str | None = None, user_id: str | None = None,
         max_tokens: int = 4096):
    llm = get_llm()
    spec = get_prompt(prompt_name)
    result, runs = complete_structured(
        llm, system=spec["system"], prompt=spec["user"].format(**fmt),
        model=llm.model_for(stage), schema=schema, max_tokens=max_tokens)
    _record(db, runs, stage=stage, prompt_name=prompt_name,
            prompt_version=spec["version"], item_id=item_id, user_id=user_id)
    return result


def _is_mock() -> bool:
    return get_llm().name == "mock"


def _record_mock(db: Session, stage: str, item_id: str | None, user_id: str | None):
    _record(db, [LLMResult(text="", provider="mock", model="mock")],
            stage=stage, prompt_name=stage, prompt_version="mock",
            item_id=item_id, user_id=user_id)


def summarize(db: Session, *, item_id: str, user_id: str, kind: str, language: str,
              text: str, segment_texts: list[str]) -> SummaryResult:
    if _is_mock():
        _record_mock(db, "summarize", item_id, user_id)
        return mockp.mock_summarize(text, segment_texts)
    return _run(db, stage="summarize", prompt_name="summarize", schema=SummaryResult,
                fmt={"kind": kind, "language": language,
                     "text": truncate(text, MAX_SOURCE_CHARS),
                     "n_segments": len(segment_texts)},
                item_id=item_id, user_id=user_id)


def extract(db: Session, *, item_id: str, user_id: str,
            segment_texts: list[str]) -> ExtractionResult:
    if _is_mock():
        _record_mock(db, "extract", item_id, user_id)
        return mockp.mock_extract(segment_texts)
    numbered = "\n\n".join(f"[Блок {i}]\n{truncate(t, 6000)}"
                           for i, t in enumerate(segment_texts))
    return _run(db, stage="extract", prompt_name="extract", schema=ExtractionResult,
                fmt={"segments": truncate(numbered, MAX_SOURCE_CHARS)},
                item_id=item_id, user_id=user_id, max_tokens=8000)


def generate_ideas(db: Session, *, user_id: str, profile: str,
                   signal_rows: list[dict], problem_texts: list[str],
                   n: int = 5) -> IdeasResult:
    if _is_mock():
        _record_mock(db, "ideas", None, user_id)
        return mockp.mock_ideas(signal_rows, problem_texts)
    signals_txt = "\n".join(
        f"- [{s['topic_slug']}] {s['title']} (источников: {s['source_count']}, "
        f"уверенность: {s['confidence']:.2f})" for s in signal_rows) or "нет"
    problems_txt = "\n".join(f"- {p}" for p in problem_texts[:40]) or "нет"
    return _run(db, stage="ideas", prompt_name="ideas", schema=IdeasResult,
                fmt={"profile": profile, "signals": signals_txt,
                     "problems": truncate(problems_txt, 20000), "n": n},
                user_id=user_id, max_tokens=8000)


def critique_idea(db: Session, *, user_id: str, idea: dict) -> CritiqueResult:
    if _is_mock():
        _record_mock(db, "critique", None, user_id)
        return mockp.mock_critique(idea.get("name", ""))
    return _run(db, stage="critique", prompt_name="critique", schema=CritiqueResult,
                fmt={"idea": truncate(json.dumps(idea, ensure_ascii=False, indent=1), 15000)},
                user_id=user_id)


def score_idea(db: Session, *, user_id: str, idea: dict, critique: dict,
               profile: str) -> SubScores:
    if _is_mock():
        _record_mock(db, "score", None, user_id)
        return mockp.mock_scores(idea.get("name", ""))
    return _run(db, stage="score", prompt_name="score", schema=SubScores,
                fmt={"idea": truncate(json.dumps(idea, ensure_ascii=False, indent=1), 12000),
                     "critique": truncate(json.dumps(critique, ensure_ascii=False), 4000),
                     "profile": profile},
                user_id=user_id)


def chat_answer(db: Session, *, user_id: str, question: str,
                passages: list[str]) -> ChatAnswer:
    if _is_mock():
        _record_mock(db, "chat", None, user_id)
        return mockp.mock_chat(question, passages)
    numbered = "\n\n".join(f"[{i + 1}] {truncate(p, 1500)}"
                           for i, p in enumerate(passages))
    result: ChatAnswer = _run(db, stage="chat", prompt_name="chat", schema=ChatAnswer,
                              fmt={"question": question,
                                   "passages": truncate(numbered, 40000)},
                              user_id=user_id)
    # convert 1-based refs from the prompt to 0-based passage indexes
    result.used_refs = [r - 1 for r in result.used_refs if 1 <= r <= len(passages)]
    return result


def polish_report(db: Session, *, user_id: str, data_md: str) -> str:
    """Optional LLM polish of the deterministic report; falls back to raw data."""
    if _is_mock():
        return data_md
    llm = get_llm()
    spec = get_prompt("report")
    res = llm.complete(system=spec["system"],
                       prompt=spec["user"].format(data=truncate(data_md, 30000)),
                       model=llm.model_for("report"), max_tokens=4000)
    _record(db, [res], stage="report", prompt_name="report",
            prompt_version=spec["version"], user_id=user_id)
    return res.text or data_md
