import os
import sqlite3
from datetime import date
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from verifier import run_full_analysis

DB_PATH = Path(__file__).resolve().parent / "truthpulse.db"
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
FREE_DAILY_LIMIT = 15
PRO_DAILY_LIMIT = 100

app = FastAPI(title="TruthPulse Live API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5500",
        "http://localhost:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS usage (
                client_key TEXT,
                day TEXT,
                count INTEGER,
                PRIMARY KEY (client_key, day)
            )"""
        )


init_db()


def get_client_key(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def is_pro_user(pro_code: str | None) -> bool:
    expected = os.getenv("PRO_ACCESS_CODE", "TRUTHPULSE-PRO").strip()
    return bool(pro_code and pro_code.strip() == expected)


def get_usage(client_key: str) -> int:
    today = date.today().isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT count FROM usage WHERE client_key = ? AND day = ?",
            (client_key, today),
        ).fetchone()
        return row[0] if row else 0


def increment_usage(client_key: str) -> int:
    today = date.today().isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """INSERT INTO usage (client_key, day, count) VALUES (?, ?, 1)
               ON CONFLICT(client_key, day) DO UPDATE SET count = count + 1""",
            (client_key, today),
        )
        row = conn.execute(
            "SELECT count FROM usage WHERE client_key = ? AND day = ?",
            (client_key, today),
        ).fetchone()
        return row[0]


class AnalyzeRequest(BaseModel):
    text: str


@app.get("/quota")
def quota_status(request: Request, x_pro_code: str | None = Header(default=None)):
    pro = is_pro_user(x_pro_code)
    limit = PRO_DAILY_LIMIT if pro else FREE_DAILY_LIMIT
    used = get_usage(get_client_key(request))
    return {"plan": "pro" if pro else "free", "used": used, "limit": limit}


@app.post("/analyze")
async def analyze(
    req: AnalyzeRequest,
    request: Request,
    x_pro_code: str | None = Header(default=None),
):
    if not req.text or len(req.text.strip()) < 10:
        raise HTTPException(status_code=400, detail="Please enter at least 10 characters.")

    pro = is_pro_user(x_pro_code)
    limit = PRO_DAILY_LIMIT if pro else FREE_DAILY_LIMIT
    client_key = get_client_key(request)
    used = get_usage(client_key)

    if used >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"Daily limit reached ({used}/{limit}). Enter a Pro key or return tomorrow.",
        )

    result = await run_full_analysis(req.text)
    if result.get("from_cache"):
        new_used = used
    else:
        new_used = increment_usage(client_key)
    result["quota"] = {"plan": "pro" if pro else "free", "used": new_used, "limit": limit}
    return result


if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
