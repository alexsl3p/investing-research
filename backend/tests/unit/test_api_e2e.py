"""End-to-end API scenario on SQLite with the mock provider (spec §24 e2e):
add note -> process -> summary/claims/anchors -> search -> chat with citations
-> ideas -> top-3 -> report -> costs -> settings."""
import pytest
from fastapi.testclient import TestClient

from app.worker import run_pending_once

NOTE_1 = """Заметка с конференции по AI-инфраструктуре.

Компаниям сложно находить качественные данные для обучения специализированных моделей. Об этом говорили три докладчика подряд.

Прогноз: к 2027 году рынок синтетических данных вырастет в несколько раз. Стоимость генерации при этом падает на десятки процентов.

Отдельная боль — валидация качества синтетики: нет стандартного инструмента проверки."""

NOTE_2 = """Выжимка из подкаста с CTO ритейл-компании.

Компаниям сложно находить качественные данные для обучения специализированных моделей. Свои данные грязные, разметка дорогая.

Тренд: всё больше команд переходят на дообучение открытых моделей."""


@pytest.fixture()
def client(db, user):
    from app.main import app
    with TestClient(app) as c:
        yield c


def _login(client):
    r = client.post("/login", data={"password": "test-password", "next": "/"},
                    follow_redirects=False)
    assert r.status_code == 302


def test_full_flow(db, user, client):
    # unauthenticated API access is rejected
    assert client.get("/api/items").status_code == 401
    _login(client)

    # 1. add two notes through the universal endpoint
    r = client.post("/api/items", json={"input": NOTE_1, "title": "Конференция"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["detection"]["kind"] == "note"
    assert body["job_id"]
    item_id = body["item"]["id"]

    r = client.post("/api/items", json={"input": NOTE_2, "title": "Подкаст"})
    assert r.status_code == 200

    # 2. worker processes both
    assert run_pending_once(db) == 2

    # 3. item is ready: summary, claims, segments with anchors
    r = client.get(f"/api/items/{item_id}")
    assert r.status_code == 200
    detail = r.json()
    assert detail["status"] == "ready"
    assert detail["summary"]
    assert detail["transcript_text"]
    assert detail["claims"], "no claims extracted"
    assert detail["segments"][0]["locator"] == "p0"
    problem_claims = [c for c in detail["claims"] if c["type"] == "problem"]
    assert problem_claims

    # 4. signals aggregated across the two notes
    r = client.get("/api/signals")
    signals = r.json()
    assert signals
    assert any(s["source_count"] >= 2 for s in signals)

    # 5. search returns hits with locators
    r = client.get("/api/search", params={"q": "данные для обучения моделей"})
    hits = r.json()
    assert hits
    assert any(h["locator"] for h in hits)

    # 6. chat answers with citations (grounded)
    r = client.post("/api/chat", json={"question": "Какие проблемы упоминаются чаще всего?"})
    assert r.status_code == 200
    chat = r.json()
    assert chat["answer"]
    assert chat["citations"], "chat answer must cite sources"
    assert chat["citations"][0]["item_id"]

    # 7. generate ideas via job, then rank
    r = client.post("/api/ideas/generate")
    assert r.status_code == 200
    assert run_pending_once(db) == 1
    r = client.get("/api/ideas")
    ideas = r.json()
    assert ideas, "no ideas generated"
    assert ideas[0]["score"] is not None
    assert 0 <= ideas[0]["score"]["total"] <= 100
    assert ideas[0]["critique"] is not None

    # 8. top-3 with distinct roles
    r = client.get("/api/top3")
    top = r.json()
    assert 1 <= len(top) <= 3
    roles = [t["role"] for t in top]
    assert roles[0] == "best_balance"
    assert len(set(roles)) == len(roles)

    # 9. report contains the top-3 section
    r = client.post("/api/reports/generate")
    assert r.status_code == 200
    assert "Топ-3" in r.json()["content_md"]

    # 10. costs tracked (mock = $0 but runs recorded)
    r = client.get("/api/costs")
    costs = r.json()
    assert costs["provider"] == "mock"
    assert "summarize" in costs["by_stage"]

    # 11. settings update
    r = client.put("/api/settings", json={"mode": "deep"})
    assert r.json()["mode"] == "deep"

    # 12. UI pages render
    for path in ("/", "/items", f"/items/{item_id}", "/signals", "/ideas",
                 "/chat", "/reports", "/settings"):
        assert client.get(path).status_code == 200, path

    # 13. reprocess is idempotent
    r = client.post(f"/api/items/{item_id}/reprocess")
    assert r.status_code == 200
    assert run_pending_once(db) == 1
    r = client.get(f"/api/items/{item_id}")
    assert r.json()["status"] == "ready"


def test_upload_txt_file(db, user, client):
    _login(client)
    content = ("Заметка из файла. Проблема: командам сложно синхронизировать данные "
               "между системами. Спрос на интеграции растёт.").encode()
    r = client.post("/api/items/upload",
                    files={"file": ("note.txt", content, "text/plain")})
    assert r.status_code == 200, r.text
    assert run_pending_once(db) == 1
    item_id = r.json()["item"]["id"]
    detail = client.get(f"/api/items/{item_id}").json()
    assert detail["status"] == "ready"


def test_channel_url_returns_422(db, user, client):
    _login(client)
    r = client.post("/api/items", json={"input": "https://www.youtube.com/@somechannel"})
    assert r.status_code == 422
    assert "роадмап" in r.json()["detail"].lower() or "канал" in r.json()["detail"].lower()


def test_kind_override_note(db, user, client):
    _login(client)
    r = client.post("/api/items", json={
        "input": "Цитата со ссылкой https://example.com/quoted — не обрабатывать как статью",
        "kind": "note"})
    assert r.status_code == 200
    assert r.json()["item"]["kind"] == "note"
