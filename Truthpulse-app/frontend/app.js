const API_BASE =
  window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost"
    ? "http://127.0.0.1:8000"
    : window.location.origin;

const claimInput = document.getElementById("claimInput");
const charCount = document.getElementById("charCount");
const analyzeBtn = document.getElementById("analyzeBtn");
const clearBtn = document.getElementById("clearBtn");
const statusBanner = document.getElementById("statusBanner");
const resultPanel = document.getElementById("resultPanel");
const resultBody = document.getElementById("resultBody");
const verdictPill = document.getElementById("verdictPill");
const sourceBadge = document.getElementById("sourceBadge");
const cleanedPreview = document.getElementById("cleanedPreview");
const summaryText = document.getElementById("summaryText");
const sourcesList = document.getElementById("sourcesList");
const styleVerdict = document.getElementById("styleVerdict");
const styleProbs = document.getElementById("styleProbs");
const fakeTriggers = document.getElementById("fakeTriggers");
const realTriggers = document.getElementById("realTriggers");
const planBadge = document.getElementById("planBadge");
const quotaText = document.getElementById("quotaText");
const quotaFill = document.getElementById("quotaFill");
const proKeyInput = document.getElementById("proKeyInput");
const applyProBtn = document.getElementById("applyProBtn");
const presetChips = document.querySelectorAll(".preset-chip");

function getProCode() {
  return localStorage.getItem("truthpulse_pro_code") || "";
}

function authHeaders() {
  const code = getProCode();
  const headers = { "Content-Type": "application/json" };
  if (code) headers["X-Pro-Code"] = code;
  return headers;
}

function updateQuotaUI(q) {
  if (!q) return;
  planBadge.textContent = q.plan === "pro" ? "PRO TIER" : "FREE TIER";
  quotaText.textContent = `${q.used} / ${q.limit} used`;
  const pct = Math.min(100, Math.round((q.used / Math.max(1, q.limit)) * 100));
  quotaFill.style.width = `${pct}%`;
}

function setStatus(msg, isError = false) {
  if (!msg) {
    statusBanner.classList.add("hidden");
    statusBanner.textContent = "";
    return;
  }
  statusBanner.textContent = msg;
  statusBanner.classList.toggle("error", isError);
  statusBanner.classList.remove("hidden");
}

function renderTriggerChips(container, terms) {
  container.innerHTML = "";
  if (!Array.isArray(terms) || terms.length === 0) {
    const empty = document.createElement("span");
    empty.className = "trigger-chip";
    empty.textContent = "none";
    container.appendChild(empty);
    return;
  }
  for (const term of terms) {
    const chip = document.createElement("span");
    chip.className = "trigger-chip";
    chip.textContent = term;
    container.appendChild(chip);
  }
}

function renderSources(sources) {
  sourcesList.innerHTML = "";
  if (!Array.isArray(sources) || sources.length === 0) {
    const li = document.createElement("li");
    li.textContent = "No external fact-check or grounding links returned.";
    sourcesList.appendChild(li);
    return;
  }

  for (const src of sources) {
    const li = document.createElement("li");
    const publisher = src.publisher || "Source";
    const title = src.title || src.url || "Reference";
    const ratingPart = src.rating ? ` [${src.rating}]` : "";

    const meta = document.createElement("div");
    meta.textContent = `${publisher}${ratingPart}`;
    li.appendChild(meta);

    if (src.url) {
      const link = document.createElement("a");
      link.href = src.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = title;
      li.appendChild(link);
    } else {
      const span = document.createElement("span");
      span.textContent = title;
      li.appendChild(span);
    }

    sourcesList.appendChild(li);
  }
}

function formatSourceMode(mode, fromCache) {
  if (fromCache || mode === "cache") return "CACHED (SQLITE)";
  if (mode === "live_grounding") return "LIVE SEARCH GROUNDING";
  if (mode === "fact_check_api") return "FACT CHECK API";
  if (mode === "ai_knowledge_only") return "AI KNOWLEDGE (NO WEB SEARCH)";
  return "STYLE SIGNAL ONLY";
}

function applyVerdictStyle(verdict) {
  verdictPill.classList.remove(
    "verdict-supported",
    "verdict-contradicted",
    "verdict-misleading",
    "verdict-unverified"
  );
  const v = (verdict || "").toUpperCase();
  if (v.includes("SUPPORT") || v.includes("TRUE")) {
    verdictPill.classList.add("verdict-supported");
  } else if (v.includes("CONTRADICT") || v.includes("FALSE")) {
    verdictPill.classList.add("verdict-contradicted");
  } else if (v.includes("MISLEAD")) {
    verdictPill.classList.add("verdict-misleading");
  } else {
    verdictPill.classList.add("verdict-unverified");
  }
}

function renderAnalysis(data) {
  const verification = data.verification || {};
  const style = data.style || {};
  const factVerdict = verification.fact_verdict || data.verdict || "UNVERIFIED";

  verdictPill.textContent = factVerdict;
  applyVerdictStyle(factVerdict);

  sourceBadge.textContent = `ORIGIN: ${formatSourceMode(
    verification.source_mode,
    Boolean(data.from_cache)
  )}`;

  cleanedPreview.textContent = data.cleaned_text ? `Normalized: "${data.cleaned_text}"` : "";
  summaryText.textContent = verification.summary || "No summary returned.";
  renderSources(verification.sources || []);

  styleVerdict.textContent = style.style_verdict || "FRAMING SIGNAL";
  if (typeof style.real_probability === "number" && typeof style.fake_probability === "number") {
    styleProbs.textContent = `Neutral ${style.real_probability}% · Sensational ${style.fake_probability}%`;
  } else {
    styleProbs.textContent = "";
  }

  renderTriggerChips(fakeTriggers, style.fake_triggers);
  renderTriggerChips(realTriggers, style.real_triggers);

  resultBody.textContent = JSON.stringify(data, null, 2);
  resultPanel.classList.remove("hidden");
}

async function refreshQuota() {
  try {
    const res = await fetch(`${API_BASE}/quota`, { headers: authHeaders() });
    if (res.ok) updateQuotaUI(await res.json());
  } catch {
    setStatus(`Backend unreachable at ${API_BASE} — check server status.`, true);
  }
}

claimInput.addEventListener("input", () => {
  charCount.textContent = `${claimInput.value.length} chars`;
});

presetChips.forEach((chip) => {
  chip.addEventListener("click", () => {
    claimInput.value = chip.dataset.claim || "";
    charCount.textContent = `${claimInput.value.length} chars`;
    setStatus("");
  });
});

clearBtn.addEventListener("click", () => {
  claimInput.value = "";
  charCount.textContent = "0 chars";
  setStatus("");
  resultPanel.classList.add("hidden");
});

applyProBtn.addEventListener("click", () => {
  localStorage.setItem("truthpulse_pro_code", proKeyInput.value.trim());
  refreshQuota();
});

analyzeBtn.addEventListener("click", async () => {
  const text = claimInput.value.trim();
  if (text.length < 10) {
    setStatus("Enter at least 10 characters to analyze.", true);
    return;
  }

  analyzeBtn.disabled = true;
  setStatus("Running cache check, fact-check lookup, live grounding, and style analysis...");
  resultPanel.classList.add("hidden");

  try {
    const res = await fetch(`${API_BASE}/analyze`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ text }),
    });
    const data = await res.json();

    if (!res.ok) {
      setStatus(data.detail || "Analysis request failed.", true);
      return;
    }

    if (data.quota) updateQuotaUI(data.quota);
    renderAnalysis(data);
    setStatus("");
  } catch (err) {
    setStatus(`Network error: ${err.message}`, true);
  } finally {
    analyzeBtn.disabled = false;
  }
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}

proKeyInput.value = getProCode();
refreshQuota();
