.PHONY: setup dev test lint typecheck gen-api check shots story-voice story-video e2e load

setup:            ## Install backend and frontend dependencies
	cd backend && uv sync
	cd frontend && npm install

dev:              ## Run backend + frontend (http://127.0.0.1:5173)
	./scripts/dev.sh

test:             ## Run all tests
	cd backend && uv run pytest -q
	cd frontend && npm test --silent

lint:
	cd backend && uv run ruff check app tests scripts && uv run ruff format --check app tests scripts
	cd frontend && npm run lint --silent

typecheck:
	cd backend && uv run mypy app tests
	cd frontend && npm run typecheck --silent

gen-api:          ## Regenerate frontend API types from the backend models
	cd frontend && npm run gen:api --silent

check: lint typecheck test

shots:            ## Screenshot key screens (light/dark, 3 widths) into .shots/
	cd frontend && npm run shots --silent

story-voice:      ## Record story mode's narration (Gemini voice; needs GEMINI_API_KEY)
	cd backend && uv run python scripts/story_voice.py

story-video:      ## Record story mode as a narrated MP4 into docs/media/ (dev servers running)
	cd frontend && npm run story:video --silent

e2e:              ## End-to-end, accessibility (axe) and responsive tests in a browser, on their own servers
	cd frontend && npx playwright test

load:             ## Load test: 5 parallel sessions against a throwaway loopback server
	./scripts/load.sh --users 5 --rounds 3
