# API

Интерактивная спецификация (OpenAPI): **`GET /docs`** на запущенном сервере.
Все схемы входа/выхода строго типизированы (`backend/app/schemas.py`).

Аутентификация: cookie-сессия после `POST /login`, либо `Authorization: Bearer <API_TOKEN>`
(если задан в .env). Без авторизации API отвечает 401.

## Материалы

| Метод | Путь | Описание |
|---|---|---|
| POST | `/api/items` | Универсальное добавление: `{input, kind?, title?, context?, process_embedded_links?}`. `input` — YouTube-URL, URL статьи или сырой текст; тип определяется автоматически, `kind` переопределяет. Ответ: материал, детекция, `duplicate`, `job_id`, `suggestions` (ссылки внутри текста). Ссылка на канал → 422 (роадмап). |
| POST | `/api/items/upload` | multipart-файл: PDF / .txt / .md / .docx |
| GET | `/api/items?kind=&status=&limit=&offset=` | список |
| GET | `/api/items/{id}` | детали: конспект, разбор, транскрипт, сегменты (с локаторами), знания, стоимость |
| GET | `/api/items/{id}/transcript` | raw + cleaned текст |
| POST | `/api/items/{id}/reprocess` | повторный анализ (идемпотентно) |

## Поиск и чат

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/search?q=&kind=&limit=` | hybrid search; каждый хит несёт `locator` (таймкод/якорь) |
| POST | `/api/chat` | `{question, conversation_id?}` → grounded-ответ + `citations[{item_id,title,kind,locator,quote}]` |

## Сигналы, идеи, отчёты

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/signals` | сигналы с source_count/confidence |
| POST | `/api/ideas/generate?n=5` | ставит фоновую задачу генерации (worker) → JobOut |
| GET | `/api/ideas` | идеи с последним score (отсортированы по рейтингу) |
| GET | `/api/ideas/{id}` | идея + критика + полная история рейтинга |
| POST | `/api/ideas/{id}/rescore` | синхронный пересчёт: критик → суб-оценки → детерминированный итог |
| GET | `/api/top3` | №1 лучший баланс, №2 быстрый MVP, №3 асимметричная ставка |
| POST | `/api/reports/generate?days=7` | построить отчёт |
| GET | `/api/reports` | история отчётов |

## Служебное

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/jobs?status=` , `/api/jobs/{id}` | статусы очереди |
| GET | `/api/costs` | расходы: сегодня/месяц, по этапам, по материалам, лимит |
| GET/PUT | `/api/settings` | режим (economy/balanced/deep), интересы, навыки, регион, бюджет, лимит |
| POST | `/api/channels`, `/api/subscriptions` | **501** — Этап 6 роадмапа (честная заглушка) |
| GET | `/health` | liveness (без авторизации) |

## Коды ошибок
- 401 — нет/невалидная сессия или токен
- 404 — чужой или несуществующий объект
- 413 — файл больше лимита
- 422 — невалидный вход, канал YouTube, превышен месячный лимит расходов
- 429 — rate limit (120 запросов/мин на IP)
- 501 — функциональность из роадмапа
