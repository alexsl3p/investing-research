.PHONY: up down logs seed test test-unit test-integration lint dev worker

# Запуск всего проекта одной командой (нужен .env: cp .env.example .env)
up:
	docker compose up --build -d
	@echo "Открой http://localhost:8000 (пароль — APP_PASSWORD из .env)"

down:
	docker compose down

logs:
	docker compose logs -f app worker

seed:
	docker compose exec app python seed.py

# --- локальная разработка без Docker ---
dev:
	cd backend && DATABASE_URL=sqlite:///./data/app.db python -m uvicorn app.main:app --reload

worker:
	cd backend && DATABASE_URL=sqlite:///./data/app.db python -m app.worker

test: test-unit test-integration

test-unit:
	cd backend && python -m pytest tests/unit -q

# Интеграционные тесты требуют Postgres с pgvector:
#   docker compose up -d db   (или локальный Postgres)
test-integration:
	cd backend && DATABASE_URL=$${TEST_DATABASE_URL:-postgresql+psycopg2://agent:agent@localhost:5432/agent} \
		AI_PROVIDER=mock EMBEDDING_PROVIDER=mock EMBED_DIM=64 python -m pytest tests/integration -q

lint:
	cd backend && python -m compileall -q app migrations tests && echo "compile OK"
