# Архитектура

## Обзор

```
                       ┌──────────────────────────────────────────────┐
  Пользователь ──────► │  FastAPI (app):  UI (Jinja2)  +  JSON API    │
                       └──────────────┬───────────────────────────────┘
                                      │ создаёт content_items + processing_jobs
                                      ▼
                       ┌──────────────────────────────┐
                       │ PostgreSQL + pgvector        │◄──── единственный источник
                       │ (SQLite fallback для dev/CI) │      состояния (нет Redis)
                       └──────────────┬───────────────┘
                                      │ FOR UPDATE SKIP LOCKED
                                      ▼
                       ┌──────────────────────────────────────────────┐
                       │ Worker (отдельный процесс, масштабируется)   │
                       │ acquire_text → segment → summarize → extract │
                       │ → embed → signals   |  ideas → critic → rank │
                       └──────────────┬───────────────────────────────┘
                                      ▼
                       ┌──────────────────────────────┐
                       │ Провайдеры AI (абстракция)   │
                       │ OpenAI | Anthropic | mock    │
                       └──────────────────────────────┘
```

Три процесса: **app** (HTTP), **worker** (тяжёлые задачи), **db**. Всё состояние —
в базе; очередь задач — таблица `processing_jobs` (идемпотентные задачи, ретраи,
`SKIP LOCKED` позволяет запускать несколько worker'ов параллельно).

## Пайплайн обработки материала

Единственный этап, зависящий от типа источника — `acquire_text`. Всё после — общее
(требование spec §16: видео ↔ статья ↔ заметка связываются в одной памяти).

| Этап | Видео | Статья | Заметка/файл |
|---|---|---|---|
| acquire_text | субтитры → auto-субтитры → whisper | HTTP → trafilatura + HTML-снапшот | нормализация текста |
| segment | группировка титров, **таймкоды** | абзацы, **якоря `pN`** | абзацы, якоря |
| summarize | конспект + расширенный разбор (LLM, версионируемый промпт) | | |
| extract | 19 типов объектов; stance (автор/факт/интерпретация модели) | | |
| embed | embeddings сегментов и знаний (pgvector) | | |
| signals | кластеризация проблем/трендов между источниками | | |

Каждый этап отмечается на job-строке (`stage`), ошибки записываются на материал
честным русским сообщением. Повторный запуск (`reprocess`) очищает производные
данные и проходит пайплайн заново — идемпотентно.

## Уровни памяти (spec §7)

- **Raw**: `transcripts` (raw + cleaned), `web_snapshots` (HTML + markdown), метаданные.
- **Semantic**: `segments` (+embeddings), `claims` (+embeddings, типы, темы, сущности).
- **Episodic**: `processing_jobs`, `model_runs`, `reports`, `conversations/messages`.
- **Strategic**: `user_preferences` (режим, интересы, навыки, бюджет, регион, лимит расходов).
- **Граф связей (MVP-подмножество)**: `signal_evidence` (SOURCE_SUPPORTS_SIGNAL),
  `claims.segment_id` (CLAIM_ANCHORED_IN_SOURCE), `startup_ideas.data.source_signals`
  (IDEA_DERIVED_FROM_SIGNAL). Полноценные `entities`/`topic_links` — в роадмапе.

## Модель данных (реализованные таблицы)

| Таблица | Назначение | Ключевые поля / индексы |
|---|---|---|
| `users` | единственный пользователь MVP | email unique |
| `user_preferences` | strategic memory | mode, interests, skills, лимит $ |
| `content_items` | центральная сущность любого материала | kind, canonical_url (дедуп, index), status, trust_level, summary/analysis |
| `web_snapshots` | сырой HTML + markdown статьи | FK→content_items, CASCADE |
| `transcripts` | полный текст: субтитры/whisper/extracted/raw | kind, raw_text, cleaned_text |
| `segments` | смысловые блоки | idx, start_sec/end_sec (видео), anchor (текст), embedding VECTOR, FTS-index (GIN, 'simple') |
| `claims` | извлечённые знания | type (19 значений), stance, verification_status, topic (index), embedding, FTS-index |
| `signals` | агрегированные сигналы | topic_slug (index), source_count, evidence_count, confidence |
| `signal_evidence` | связь сигнал↔знание | FK CASCADE в обе стороны |
| `startup_ideas` | идеи (полная структура §10.1 в `data` JSON) | decision, critique JSON |
| `startup_scores` | история оценок (одна строка = один пересчёт) | total, low/high, breakdown, penalties |
| `conversations`/`messages` | чат | citations JSON у сообщений |
| `processing_jobs` | очередь | status (index), attempts, stage |
| `model_runs` | каждый AI-вызов | provider, model, tokens, cost_usd, prompt_version |
| `reports` | отчёты | content_md, data JSON |

Удаление материала каскадно удаляет производные (snapshot, transcript, segments,
claims → evidence). Сигналы пересчитываются, а не удаляются.

Vector-колонки объявлены через TypeDecorator: `VECTOR(n)` на PostgreSQL,
JSON-текст на SQLite (косинус в Python) — поэтому юнит-тесты и лёгкий dev-режим
не требуют Postgres, а прод использует настоящие индексы pgvector.

## Поиск

Hybrid: (1) косинусная близость pgvector `<=>` по сегментам и знаниям,
(2) полнотекстовый `to_tsvector('simple')` (без стемминга — работает для ru/en/et),
(3) слияние Reciprocal Rank Fusion. Каждый хит несёт локатор: таймкод `mm:ss`
для видео или якорь `pN` для текста — он же попадает в цитаты чата.

## AI-слой

- `providers/base.py` — абстракция + таблица цен + матрица «режим × этап → модель»
  (economy: всё дешёвой моделью; balanced: дешёвая для извлечения, умная для синтеза;
  deep: всё умной).
- `providers/structured.py` — все структурированные ответы валидируются Pydantic-схемой
  (`aischemas.py`), при ошибке — ограниченный retry с текстом ошибки (макс. 2).
- `prompts/registry.py` — версионируемые промпты; версия пишется в `model_runs`.
- `ai.py` — типизированные функции (summarize/extract/ideas/critique/score/chat/report),
  каждая записывает вызовы в `model_runs` (наблюдаемость + расходы).
- Mock-провайдер — детерминированные эвристики для тестов/офлайна, всегда помечен
  `[mock]` и баннером в UI. Никогда не выдаётся за реальный анализ.

## Scoring (spec §11)

LLM выставляет только суб-оценки 0–10 и штрафы; итог 0–100 считает
детерминированный `scoring.py`: `Σ(вес × суб/10) − штрафы (кап 30)`,
диапазон `±(1−evidence_quality)×18`. Вердикт критика `kill` дополнительно
ограничивает итог 35 баллами. Решение: ≥75 строить, ≥55 проверить, ≥40 наблюдать,
иначе отклонить. Всё покрыто юнит-тестами.

## Наблюдаемость

Структурированные логи (uvicorn + worker), `model_runs` как трассировка AI-вызовов
(этап, промпт-версия, токены, стоимость, latency, ok), статусы задач в UI,
`/api/costs` и страница настроек с разбивкой расходов по этапам.
