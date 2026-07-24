"""Deterministic mock provider.

Used ONLY for tests and offline demo (no API keys). Its output is heuristic,
clearly labeled with model="mock" everywhere, and must never be presented as
real AI analysis. The app UI shows a warning banner when the mock is active.
"""
import hashlib
import math
import re

from app.aischemas import (CRITERIA, ChatAnswer, CritiqueResult, ExtractedClaim,
                           ExtractionResult, IdeaSpec, IdeasResult, SubScores,
                           SummaryResult)
from app.config import settings
from app.providers.base import BaseEmbedder, BaseLLM, EmbedResult, LLMResult
from app.utils import approx_tokens, slugify, split_sentences

_PROBLEM_MARKERS = ["проблем", "сложно", "дорого", "не хватает", "нехватка", "боль",
                    "жалу", "дефицит", "узкое место", "pain", "problem", "difficult",
                    "expensive", "shortage", "bottleneck", "struggle", "lack of"]
_FORECAST_MARKERS = ["будет", "вырастет", "прогноз", "ожида", "станет", "к 202",
                     "к 203", "will ", "expect", "forecast", "predict", "by 202"]
_TREND_MARKERS = ["тренд", "растёт", "растет", "всё больше", "все больше", "trend",
                  "growing", "increasingly", "переходят", "adoption"]
_OPPORTUNITY_MARKERS = ["возможност", "ниша", "спрос", "opportunity", "niche", "demand"]


class MockLLM(BaseLLM):
    name = "mock"

    def complete(self, *, system: str, prompt: str, model: str = "mock",
                 max_tokens: int = 2048, json_mode: bool = False) -> LLMResult:
        # Generic completion is not used by the pipeline with the mock provider;
        # pipeline stages call the mock_* functions below directly (see app/ai.py).
        return LLMResult(text="[mock] Нет настроенного AI-провайдера. Добавьте API-ключ в .env.",
                         provider=self.name, model="mock",
                         input_tokens=approx_tokens(prompt), output_tokens=10)


class MockEmbedder(BaseEmbedder):
    """Bag-of-words hash embedding: deterministic, similar texts share dims."""
    name = "mock"
    model = "mock-embed"

    def embed(self, texts: list[str]) -> EmbedResult:
        dim = settings.embed_dim
        vectors = []
        for text in texts:
            vec = [0.0] * dim
            for word in re.findall(r"[a-zа-яё0-9]+", text.lower()):
                idx = int(hashlib.md5(word.encode()).hexdigest(), 16) % dim
                vec[idx] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return EmbedResult(vectors=vectors, provider=self.name, model=self.model,
                           input_tokens=sum(approx_tokens(t) for t in texts))


def _classify_sentence(s: str) -> str | None:
    low = s.lower()
    if any(m in low for m in _PROBLEM_MARKERS):
        return "problem"
    if any(m in low for m in _FORECAST_MARKERS):
        return "forecast"
    if any(m in low for m in _TREND_MARKERS):
        return "trend"
    if any(m in low for m in _OPPORTUNITY_MARKERS):
        return "opportunity"
    if re.search(r"\d+\s*(%|процент|million|млрд|млн|billion|\$)", low):
        return "metric"
    return None


def mock_summarize(text: str, segment_texts: list[str]) -> SummaryResult:
    sents = split_sentences(text)
    summary = " ".join(sents[:3])[:800] or text[:400]
    return SummaryResult(
        summary=f"[mock-конспект] {summary}",
        analysis=(f"[mock-анализ] Материал содержит ~{len(sents)} предложений, "
                  f"{len(segment_texts)} смысловых блоков. Для настоящего анализа "
                  "настройте AI-провайдера (OPENAI_API_KEY или ANTHROPIC_API_KEY)."),
        segment_titles=[" ".join(split_sentences(t)[:1])[:60] or f"Блок {i+1}"
                        for i, t in enumerate(segment_texts)],
    )


def mock_extract(segment_texts: list[str]) -> ExtractionResult:
    claims: list[ExtractedClaim] = []
    for idx, seg in enumerate(segment_texts):
        for s in split_sentences(seg):
            ctype = _classify_sentence(s)
            if not ctype or len(s) < 25:
                continue
            norm = re.sub(r"\s+", " ", s.strip().lower().rstrip(".!?…"))
            claims.append(ExtractedClaim(
                type=ctype, text=s.strip(), normalized_text=norm,
                topic=slugify(norm, max_words=4).replace("-", " "),
                stance="author_claim", confidence=0.4, segment_idx=idx))
    return ExtractionResult(claims=claims[:40])


def mock_ideas(signal_rows: list[dict], problem_texts: list[str]) -> IdeasResult:
    ideas = []
    seeds = signal_rows or [{"title": p[:80], "topic_slug": slugify(p)} for p in problem_texts[:5]]
    for i, sig in enumerate(seeds[:5]):
        title = sig.get("title", "нишевая проблема")
        ideas.append(IdeaSpec(
            name=f"[mock] Решение №{i + 1}: {title[:60]}",
            one_liner=f"Инструмент, закрывающий проблему: {title[:120]}",
            target_customer="Команды, столкнувшиеся с этой проблемой (по данным источников)",
            problem=title,
            proposed_solution="Специализированный SaaS/агент, автоматизирующий узкое место",
            mvp="Лендинг + ручной прототип на 5 пилотных клиентах",
            why_now="Сигнал повторяется в нескольких независимых источниках",
            next_actions=["Провести 5 интервью", "Собрать лендинг", "Проверить готовность платить"],
            source_signals=[sig.get("topic_slug", "")],
            project_type="micro-saas",
        ))
    return IdeasResult(ideas=ideas)


def mock_critique(idea_name: str) -> CritiqueResult:
    return CritiqueResult(
        verdict="weaken",
        problems=["[mock] Готовность платить не подтверждена интервью",
                  "[mock] Оценка конкурентов не проводилась по реальным данным"],
        what_must_be_true=["Проблема достаточно болезненна, чтобы за неё платили",
                           "Существующие решения действительно не закрывают нишу"],
        notes="Mock-критика: для реального анализа настройте AI-провайдера.")


def _stable_unit(name: str, salt: str) -> float:
    h = int(hashlib.md5(f"{salt}:{name}".encode()).hexdigest()[:8], 16)
    return (h % 1000) / 1000.0


def mock_scores(idea_name: str) -> SubScores:
    scores = {k: round(3.0 + 5.0 * _stable_unit(idea_name, k), 1) for k in CRITERIA}
    return SubScores(
        scores=scores,
        rationales={k: "[mock] эвристическая оценка без реальных данных" for k in CRITERIA},
        penalties=[],
        evidence_quality=0.2)


def mock_chat(question: str, passages: list[str]) -> ChatAnswer:
    if not passages:
        return ChatAnswer(answer="По базе знаний ничего не найдено по этому вопросу.", used_refs=[])
    body = "\n\n".join(f"[{i + 1}] {p[:400]}" for i, p in enumerate(passages[:3]))
    return ChatAnswer(
        answer=("[mock-ответ без LLM] Наиболее релевантные фрагменты базы знаний:\n\n" + body +
                "\n\nДля синтезированного ответа настройте AI-провайдера."),
        used_refs=list(range(min(3, len(passages)))))
