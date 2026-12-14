# TruthPulse

TruthPulse is a Progressive Web App (PWA) and multi-stage claim verification tool that evaluates statements or headlines using fact-check lookup, live grounding, and framing-style telemetry, complete with tiered daily usage limits.

## Live Demo

- **Web App:** `https://truthpulse-dllf.onrender.com`

## Architecture & How It Works

- **Backend (`backend/api.py`):** Built with **FastAPI**, serving static frontend files from `../frontend` when present and exposing `/quota` and `/analyze` endpoints.
- **Verification Engine (`backend/verifier.py`):** Runs `run_full_analysis(text)` and returns verification results (including cache status via `from_cache`).
- **Frontend (`frontend/`):** Static web UI (including `app.js`) that sends API requests relative to `window.location.origin`, includes quick-test presets, and manages the optional Pro access code in `localStorage` via the `X-Pro-Code` header.
- **Usage & Quota Tracking (`sqlite3`):** Tracks daily request counts per client (`X-Forwarded-For` header with fallback to client host) in a local SQLite database (`backend/truthpulse.db`). Cached responses do not increment daily usage.

## Tiered Quotas & Pro Access (Prototype)

TruthPulse demonstrates a tiered rate-limit model:

- **Free Tier:** `15` requests per day per client key
- **Pro Tier:** `100` requests per day per client key (unlocked via `X-Pro-Code` matching `PRO_ACCESS_CODE`)

> **Hackathon / Prototype Note:** The Pro access code (`PRO_ACCESS_CODE`) is currently a prototype entitlement gate for demos and testing—no live payment processor or per-user key provisioning is wired up yet. In production, payments would be handled through a gateway (such as Stripe or Razorpay) with webhooks issuing or activating user/org access and persistent storage replacing ephemeral free-tier disk state.

## Environment Variables

Set these in your local environment or hosting platform (such as Render's **Environment** tab):

- `GEMINI_API_KEY` — API key used by the verification pipeline.
- `PRO_ACCESS_CODE` — Access code required to unlock the Pro daily quota (`100`/day). Leave unset or empty if no code should grant Pro access.

## Running Locally

1. **Install dependencies** (from your Python environment):
   ```bash
   pip install fastapi uvicorn pydantic
   ```
   *(Add any additional packages required by `verifier.py`.)*

2. **Set environment variables:**
   ```bash
   export GEMINI_API_KEY="your_api_key_here"
   export PRO_ACCESS_CODE="your_pro_code_here"
   ```

3. **Start the FastAPI server** (from `backend/`):
   ```bash
   uvicorn api:app --reload --host 127.0.0.1 --port 8000
   ```

## Deployment Notes (Render)

- Connected to GitHub for automatic deploys on push.
- On ephemeral free-tier instances, `truthpulse.db` resets across restarts/redeploys, and cold starts after idle periods may take ~50 seconds.
