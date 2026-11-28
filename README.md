# PartsPilot

**Service Parts Shortage Resolver Agent for Tekion ARC.** Team Twix, Tek-Qubit: Women of Impact 2026 (Theme 1).

PartsPilot spots a missing part before the repair stalls, sources it across the dealer group and vendors, and re-plans the shop so no bay sits idle, with a human approving every decision that matters.

> Status: foundations (M0) complete. See [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) for scope and build order.

## Run it locally

Prerequisites: Node 20.19+, [uv](https://docs.astral.sh/uv/) (Python 3.12 is installed automatically).

```bash
make setup          # install backend + frontend dependencies (first time only)
cp backend/.env.example backend/.env   # then add your GEMINI_API_KEY
make dev            # backend on 127.0.0.1:8000, app on http://127.0.0.1:5173
```

Other commands: `make check` (lint, types, tests), `make gen-api` (regenerate TypeScript types from backend models), `make shots` (screenshots for visual QA, needs `make dev` running).

## Repository layout

| Path | What |
|---|---|
| `backend/` | FastAPI service: domain model, simulator, engines, agent |
| `frontend/` | React + TypeScript app (Vite, Tailwind, shadcn/ui primitives) |
| `docs/` | Implementation plan and ideation |
| `scripts/dev.sh` | Starts both servers together |
