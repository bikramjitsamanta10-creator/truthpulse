import joblib
import json
import os
import re
import sqlite3
from pathlib import Path
import httpx
import numpy as np
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "truthpulse.db"
load_dotenv(dotenv_path=BASE_DIR / ".env", override=True)

MODEL = joblib.load(BASE_DIR / "fake_news_model.pkl")
VECTORIZER = joblib.load(BASE_DIR / "tfidf_vectorizer.pkl")
FEATURE_NAMES = VECTORIZER.get_feature_names_out()
WEIGHTS = getattr(MODEL, "coef_", None)
if WEIGHTS is not None:
    WEIGHTS = WEIGHTS[0]


def init_cache_table() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS analysis_cache (
                cache_key TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )


init_cache_table()


def normalize_cache_key(cleaned: str) -> str:
    return re.sub(r"\s+", " ", cleaned.lower()).strip()


def get_cached_result(cache_key: str) -> dict | None:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT payload_json FROM analysis_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
    if not row:
        return None
    data = json.loads(row[0])
    data["from_cache"] = True
    if "verification" in data:
        data["verification"]["source_mode"] = "cache"
    return data


def save_cached_result(cache_key: str, payload: dict) -> None:
    clean_copy = {k: v for k, v in payload.items() if k != "from_cache"}
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """INSERT OR REPLACE INTO analysis_cache (cache_key, payload_json, created_at)
               VALUES (?, ?, CURRENT_TIMESTAMP)""",
            (cache_key, json.dumps(clean_copy)),
        )


def clean_text(text: str) -> str:
    text = text.strip().strip('"').strip("'")
    text = re.sub(r"^[A-Z\s.,/()-]{2,40}\(Reuters\)\s*-\s*", "", text)
    return re.sub(r"\s+", " ", text).strip()


def analyze_style(cleaned: str) -> dict:
    vec = VECTORIZER.transform([cleaned])
    probs = MODEL.predict_proba(vec)[0]
    fake_prob = float(probs[0])
    real_prob = float(probs[1])

    tfidf_scores = vec.toarray()[0]
    contributions = tfidf_scores * WEIGHTS
    present_idx = np.where(tfidf_scores > 0)[0]

    fake_signals, real_signals = [], []
    for idx in present_idx:
        score = float(contributions[idx])
        term = str(FEATURE_NAMES[idx])
        if score < 0:
            fake_signals.append((term, round(abs(score), 3)))
        elif score > 0:
            real_signals.append((term, round(score, 3)))

    fake_signals.sort(key=lambda x: x[1], reverse=True)
    real_signals.sort(key=lambda x: x[1], reverse=True)

    is_sensational = fake_prob >= real_prob
    return {
        "style_verdict": "SENSATIONAL FRAMING" if is_sensational else "NEUTRAL / WIRE STYLE",
        "fake_probability": round(fake_prob * 100, 1),
        "real_probability": round(real_prob * 100, 1),
        "fake_triggers": [t[0] for t in fake_signals[:6]],
        "real_triggers": [t[0] for t in real_signals[:6]],
    }


async def check_fact_check_api(query: str) -> list:
    api_key = (
        os.getenv("FACT_CHECK_API_KEY", "").strip()
        or os.getenv("GEMINI_API_KEY", "").strip()
    )
    if not api_key:
        return []

    url = "https://factchecktools.googleapis.com/v1alpha1/claims:search"
    params = {"query": query[:200], "key": api_key, "pageSize": 3}

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.get(url, params=params)
            if res.status_code != 200:
                return []
            results = []
            for claim in res.json().get("claims", []):
                for review in claim.get("claimReview", [])[:1]:
                    results.append({
                        "publisher": review.get("publisher", {}).get("name", "Fact Checker"),
                        "rating": review.get("textualRating", "Reviewed"),
                        "title": review.get("title", claim.get("text", ""))[:120],
                        "url": review.get("url", ""),
                    })
            return results
    except Exception:
        return []


async def verify_with_gemini(text: str, fact_checks: list) -> dict:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        if fact_checks:
            return {
                "fact_verdict": fact_checks[0]["rating"].upper(),
                "summary": f"Matched existing fact-check by {fact_checks[0]['publisher']}: {fact_checks[0]['rating']}.",
                "sources": fact_checks[:3],
                "source_mode": "fact_check_api",
            }
        return {
            "fact_verdict": "UNVERIFIED",
            "summary": "No matching fact-check found. Add GEMINI_API_KEY in .env to enable live Google Search claim verification.",
            "sources": [],
            "source_mode": "style_only",
        }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={api_key}"
    prompt = (
        "You are a strict news verification engine. Evaluate the claim below carefully.\n"
        f"Claim: \"{text[:1000]}\"\n"
        "Start your very first line with exactly one label: VERDICT: SUPPORTED, VERDICT: CONTRADICTED, VERDICT: MISLEADING, or VERDICT: UNVERIFIED.\n"
        "If the claim requires live breaking news or post-cutoff events you cannot confirm, use VERDICT: UNVERIFIED.\n"
        "On the next line, write a concise 2-sentence factual explanation."
    )
    grounded_payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "tools": [{"google_search": {}}],
    }
    standard_payload = {
        "contents": [{"parts": [{"text": prompt}]}],
    }

    try:
        used_grounding = True
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.post(url, json=grounded_payload)
            if res.status_code == 429:
                used_grounding = False
                res = await client.post(url, json=standard_payload)

            if res.status_code == 429:
                raise RuntimeError("quota_exhausted")
            if res.status_code != 200:
                print("GEMINI RESPONSE BODY:", res.text[:500])
                raise RuntimeError(f"api_error_{res.status_code}")

            candidate = res.json()["candidates"][0]
            raw_text = candidate["content"]["parts"][0]["text"].strip()

            verdict = "UNVERIFIED"
            lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
            if lines and lines[0].upper().startswith("VERDICT:"):
                verdict = lines[0].split(":", 1)[1].strip().upper()
                summary = " ".join(lines[1:]) or raw_text
            else:
                summary = raw_text

            grounding_sources = []
            chunks = candidate.get("groundingMetadata", {}).get("groundingChunks", [])
            for ch in chunks:
                web = ch.get("web", {})
                if web.get("uri"):
                    grounding_sources.append({
                        "publisher": web.get("title", "Web Source"),
                        "title": web.get("title", web["uri"]),
                        "url": web["uri"],
                    })

            merged = fact_checks + grounding_sources
            return {
                "fact_verdict": verdict,
                "summary": summary,
                "sources": merged[:4],
                "source_mode": "live_grounding" if used_grounding else "ai_knowledge_only",
            }
    except Exception as exc:
        reason = str(exc)
        if fact_checks:
            return {
                "fact_verdict": fact_checks[0]["rating"].upper(),
                "summary": f"Matched fact-check by {fact_checks[0]['publisher']} ({fact_checks[0]['rating']}). Live AI search skipped ({reason}).",
                "sources": fact_checks[:3],
                "source_mode": "fact_check_api",
            }
        note = (
            "Live AI search rate-limited (429) and no published fact-check matched."
            if reason == "quota_exhausted"
            else f"Live AI search unavailable ({reason}) and no published fact-check matched."
        )
        return {
            "fact_verdict": "UNVERIFIED",
            "summary": f"{note} Review the NLP framing signals below.",
            "sources": [],
            "source_mode": "fallback_style_only",
        }


async def run_full_analysis(raw_text: str) -> dict:
    cleaned = clean_text(raw_text)
    cache_key = normalize_cache_key(cleaned)

    cached = get_cached_result(cache_key)
    if cached:
        return cached

    style = analyze_style(cleaned)
    fact_checks = await check_fact_check_api(cleaned)
    verification = await verify_with_gemini(cleaned, fact_checks)

    result = {
        "cleaned_text": cleaned[:240],
        "style": style,
        "verification": verification,
        "from_cache": False,
    }
    if verification.get("source_mode") in {"live_grounding", "ai_knowledge_only", "fact_check_api"}:
        save_cached_result(cache_key, result)

    return result