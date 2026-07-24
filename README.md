# AI Content Intelligence & Startup Discovery Agent

Персональный AI-исследователь: превращает YouTube-видео, статьи, новости и заметки в
структурированную базу знаний, обнаруживает повторяющиеся сигналы и генерирует
конкретные стартап-идеи с объяснимым рейтингом и топ-3 рекомендациями.

**Понимание → проверяемые сигналы → конкретные возможности → дешёвые эксперименты.**

## Что умеет MVP

- **Универсальное поле ввода**: YouTube-ссылка, ссылка на статью/новость, сырой текст
  или файл (PDF/txt/md/docx) — тип определяется автоматически, с возможностью переопределить.
- **Видео**: метаданные, официальные/автоматические субтитры, fallback на Whisper-транскрибацию
  (при наличии `OPENAI_API_KEY` и ffmpeg); транскрипт с таймкодами.
- **Статьи**: извлечение чистого текста (trafilatura), метаданные, HTML-снапшот,
  дедупликация по canonical URL, честные сообщения при paywall/JS-only.
- **Заметки**: нормализация, пониженный уровень доверия, контекст пользователя.
- **Общий пайплайн**: смысловое разбиение (таймкоды/якоря абзацев) → конспект →
  извлечение знаний (факты, проблемы, прогнозы, тренды, сигналы — 19 типов) →
  embeddings → долговременная память.
- **Сигналы**: одна проблема в разных источниках схлопывается в сигнал;
  уверенность растёт с числом независимых источников.
- **Чат с памятью**: hybrid search (pgvector + полнотекстовый + RRF), grounded-ответы
  строго по базе, каждая цитата — со ссылкой на материал и таймкодом/якорем.
- **Стартап-идеи**: генерация из сигналов → агент-критик → детерминированный
  scoring 0–100 по 12 взвешенным критериям со штрафами и диапазоном неопределённости →
  топ-3 (лучший баланс / быстрый MVP / асимметричная ставка).
- **Отчёты**: новые материалы, сигналы, топ-3 с изменениями рейтинга, следующие шаги.
- **Контроль расходов**: каждый AI-вызов учитывается (модель, токены, $), лимит на месяц,
  режимы economy / balanced / deep.
- **Провайдеро-независимость**: OpenAI / Anthropic / mock через одну абстракцию.

## Быстрый старт (Docker, одна команда)

```bash
cp .env.example .env       # задайте APP_PASSWORD, SECRET_KEY и хотя бы один AI-ключ
make up                    # или: docker compose up --build -d
```

Откройте <http://localhost:8000>, войдите с паролем `APP_PASSWORD`.
Демо-данные: `make seed`.

> Без AI-ключей система работает в **mock-режиме**: весь пайплайн проходит,
> но анализ эвристический и явно помечен `[mock]` (баннер в UI). Это режим для
> тестов и знакомства с интерфейсом, не для реальных выводов.

## Локальный запуск без Docker

```bash
cd backend
pip install -r requirements.txt
python seed.py                                  # SQLite + демо-данные
make -C .. dev                                  # веб-сервер на :8000
make -C .. worker                               # в соседнем терминале — worker
```

## Тесты

```bash
make test-unit                 # 48 тестов: SQLite + mock-провайдер
make test-integration          # 5 тестов: PostgreSQL + pgvector (нужен запущенный PG)
```

CI (GitHub Actions) прогоняет оба набора на каждый push.

## Структура репозитория

```
backend/
  app/
    main.py            сборка FastAPI: API + UI + rate limit + миграции
    config.py          настройки из env (.env)
    db.py              engine, Vector-шим (pgvector ⇄ JSON для SQLite)
    models.py          SQLAlchemy-модели (см. ARCHITECTURE.md)
    auth.py            single-user auth: пароль + подписанная cookie / Bearer
    services.py        создание материалов: детект, дедуп, постановка задач
    ingest/            detect, youtube, article, note, files
    pipeline/          segment, stages(раннер), signals, ideas, report
    providers/         base(абстракция+цены), openai, anthropic, mock, structured
    prompts/           версионируемые промпты (registry)
    ai.py              типизированный AI-слой + учёт стоимости (model_runs)
    scoring.py         детерминированная scoring-модель 0–100
    search.py          hybrid search: вектор + FTS + RRF
    chatmem.py         grounded-чат с цитатами
    worker.py          обработчик очереди processing_jobs
    api/routes.py      JSON API (строгие схемы)
    web/routes.py      серверный UI (Jinja2, русский)
  migrations/          версионируемый раннер миграций
  tests/               unit (SQLite+mock) и integration (PG+pgvector)
  seed.py              демо-данные
docs/API.md            описание API (+ автогенерируемый /docs OpenAPI)
ARCHITECTURE.md  DECISIONS.md  ROADMAP.md  SECURITY.md  EVALUATION.md  COST_MODEL.md
```

## Документация

| Файл | Что внутри |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | архитектура, пайплайн, модель данных, память, поиск |
| [DECISIONS.md](DECISIONS.md) | принятые решения и их причины (ADR) |
| [ROADMAP.md](ROADMAP.md) | что не вошло в MVP и в каком порядке добавлять |
| [SECURITY.md](SECURITY.md) | модель угроз, prompt injection, секреты |
| [EVALUATION.md](EVALUATION.md) | как оценивать качество извлечения и идей |
| [COST_MODEL.md](COST_MODEL.md) | цены, режимы, прогноз расходов |
| [docs/API.md](docs/API.md) | эндпоинты API; интерактивно — `/docs` |

## Статус честности

- Тесты: 48 unit + 5 integration — **реально запускались и проходят** (см. CI).
- Whisper-транскрибация и реальный LLM-анализ требуют API-ключей — без них
  система честно сообщает об ограничении, ничего не имитируя молча.
- Каналы YouTube, RSS-подписки, headless-браузер, внешняя веб-верификация —
  **не в MVP**, API отвечает на них 501 со ссылкой на роадмап.
