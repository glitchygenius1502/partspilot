# Hardening (M10)

What was checked before and after deploying, how, and what was found. The checks run locally and are repeatable; the live demo is at https://partspilot-0dza.onrender.com/.

## Exposure and authentication

| | |
|---|---|
| **Listeners** | The API binds `127.0.0.1` (`PP_HOST` default; `scripts/dev.sh`). Vite binds `127.0.0.1`. The container binds `0.0.0.0` *inside* the container, and `compose.yaml` publishes it on the host's loopback only (`127.0.0.1:8000:8000`). Reach it from another machine through an SSH tunnel, never a wider publish. On Render, the platform's HTTPS proxy is the only way in. |
| **Public on purpose** | The landing page and `/api/health`, `/api/personas`, `/api/public/summary` (aggregate numbers only; a test checks no session, customer or token text appears). Starting a demo session is open: that is the product's front door. |
| **Everything else** | A signed session token (HS256), checked on every request, the live WebSocket and the MCP endpoint. A forged token is refused. Each token reaches only its own sandbox, and a test proves one session's changes never appear in another. |
| **Who may do what** | Checked per seat on the server (manager, parts manager, advisor, technician, lot associate and customer), in both directions: 45 denial assertions across the suite. |

## Response headers and CSP

Every response carries:
- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `X-Frame-Options: DENY`
- `Cross-Origin-Opener-Policy: same-origin`
- a `Permissions-Policy` that allows only the microphone, from this origin

API responses default to `Cache-Control: no-store`.

The packaged app's pages carry an enforcing Content-Security-Policy:
- **Scripts:** only from this origin, plus the one inline script (the theme set before first paint), pinned by its SHA-256 hash. There is no `unsafe-inline` and no `eval` for scripts.
- **Embedding and forms:** `frame-ancestors 'none'`, `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`.
- **Styles:** `style-src` allows inline styles, because React, motion and the popovers position elements with them.
- **Measured:** a browser pass over every major screen, including the agent dock, the mic worklet, the lot and the network map, recorded **0 CSP violations**.

Static files are served by Starlette's `StaticFiles`, which refuses anything resolving outside the build directory (tested with `../` and encoded variants). Client-side routes fall back to `index.html`; API paths never do.

## Abuse limits

- **Session creation:** 12 a minute per client and 240 a minute in total (`PP_SESSION_RATE_*`). Over the limit, the answer is `429` with `Retry-After`. This sits on top of the 50-session cap and the 30-minute idle eviction.
- **Agent:** turns are rate-limited per seat, and so is the Live voice relay (at most 6 sessions, idle and length timeouts).
- **Solves:** CP-SAT runs at most two at a time per server. The rest queue, so the event loop never waits on them (see Load below).

## Dependencies

| Audit | Result |
|---|---|
| `pip-audit` over the 256 locked Python packages | No known vulnerabilities |
| `npm audit` (all, and production only) | 0 vulnerabilities |

## Accessibility and responsiveness

`make e2e` runs axe (WCAG 2.1 A and AA) on every screen in both themes:
- landing and start;
- the seven office screens;
- the Parts Desk;
- the technician, lot and customer apps.

It fails on any serious or critical issue. It now passes everywhere.

Getting there took three fixes:
- **Faint text.** It now clears 4.5:1 on every surface: light `fg-3` #5f5b56 and `fg-4` #6b6762, dark `fg-4` #93908c. The light status colours were darkened until their text clears 4.5:1 even on their own tints.
- **The bay timeline.** Its ARIA grid was restructured to one gridcell per bay, with the jobs as buttons inside it.
- **Two dropdowns** gained accessible names.

Reduced motion is respected by CSS and by the `motion` library (`MotionConfig reducedMotion="user"`).

The same suite checks that no page scrolls sideways:
- 1440 and 1024: landing, start and every office screen;
- 390: landing, start, and the technician, lot and customer phone apps.

## Load

`make load`: five parallel sessions, three rounds each:
- boards;
- a booking;
- a full re-plan (CP-SAT);
- an agent turn;
- a walk-in quote;
- a disruption, which the live dispatcher re-plans;
- the agents panel;
- a clock step;
- the lot.

A probe hit `/api/health` every 200 ms throughout.

| Endpoint | p50 | p95 |
|---|---|---|
| Loop probe (`/api/health`) | 2 ms | 7 ms |
| Board | 5 ms | 42 ms |
| Agent turn (offline engine) | 3 ms | 15 ms |
| Walk-in quote | 4 ms | 8 ms |
| Disruption | 4 ms | 20 ms |
| Clock step (30 min) | 13 ms | 22 ms |
| Re-plan (solve, queued behind the cap) | 6.0 s | 9.0 s |

There were no errors: 15 rounds in 24.5 s. The loop probe stayed at a 7 ms p95, so solves never starved the server. Re-plans queue as designed, and the UI shows "Re-planning…" while they wait. Raw numbers: `backend/app/data/reports/load_report.json`.

## Packaging and deployment

- **`Dockerfile`:** one image. Node builds the frontend; the API serves it with the CSP. It runs as a non-root user with a health check.
- **`compose.yaml`:**
  - the loopback-only publish;
  - a read-only root filesystem with `/tmp` as tmpfs;
  - all capabilities dropped, and `no-new-privileges`.
- **No credential is written in any delivered file.** `GEMINI_API_KEY` and `PP_SESSION_SECRET` come from the environment, and both are optional (offline agent; random per-process secret).
- **Templates and exclusions:** `backend/.env.example` lists every setting with no values. `.dockerignore` keeps `.env` files, the venv, node_modules and the repo history out of the image.
- **Deployed on Render** (`render.yaml`), from the same Dockerfile:
  - one free web service in Singapore with a health check, deployed only by hand (Manual Deploy), since a deploy restarts every open demo day;
  - `PP_SESSION_SECRET` is generated by Render, and `GEMINI_API_KEY` is entered once in its dashboard (and trimmed, since pasted keys often bring a space);
  - the site picks up its own address (`RENDER_EXTERNAL_URL`) for allowed origins, MCP and its live socket, which the CSP names outright;
  - the number of sandboxes at once is sized to the container's memory (about 7 on 512 MB). When it's full, a day idle 10+ minutes makes room for a newcomer. The health check shows both counts.
- **Checked live, as an anonymous visitor:**
  - the page returns 200 with the CSP and every security header;
  - a seat starts and live updates connect over `wss://`;
  - the booking flow and the store-to-store approval work;
  - no page errors and no CSP blocks.

## Independent review

A separate reviewer read the new v3 backend (dispatcher, intake, lot, web hardening) and reproduced 10 defects with scripts. All of them are fixed, each with a regression test in `backend/tests/test_v3_review_fixes.py`:

1. **A "soonest" walk-in double-booked the backlog job it was meant to replace**, which could make a waiter late. The booking event now moves the yielding backlog jobs back to the queue itself.
2. **A quote could be booked after the clock had moved.** It is now re-checked whenever time has passed, not only when the shop's version changed.
3. **The re-plan cache ignored the current minute**, so a plan could start jobs in the past. The minute is now part of the key, and the dispatcher redoes a solve that saw more than 5 minutes of clock.
4. **The dispatcher's quiet period never started after a person applied a plan.** It now listens for the person's approval.
5. **Approving a stale dispatcher card could apply a re-plan the person never saw.** If the refreshed plan moves other jobs, or more customers would notice, the approval is refused ("review and approve again").
6. **A refused lot update still moved the car**, and duplicate findings made duplicate lines. Updates are now validated before anything changes, and findings are de-duplicated.
7. **Holding and then releasing a sold car put it back on sale.** The status before the hold is now restored.
8. **Marking a car "seen" made the manager's open plan stale.** Lot updates that add no work no longer bump the schedule's version.
9. **Booking events through the raw events API were open to technicians and parts managers**, and an unknown vehicle returned a 500. Booking now needs the intake seats, and an unknown vehicle is a clean 400.
10. **The lot answered for every store.** Only Downtown has a lot in the demo, and the others say so.
11. **The rate limiter's memory grew with every client**, and **`/api` with no trailing path served the page.** Both are fixed.

On slow machines, CI included, the dispatcher's 2-second solve could stop at the current schedule and conclude "nothing to do". A solve that stops early without finding anything better now gets one longer try (8 s), and so does "Re-plan day". The Monte Carlo is unchanged by all of the above: six pinned seeds are identical.
