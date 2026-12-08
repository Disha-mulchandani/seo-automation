"use strict";

const CATEGORY_ORDER = ["Technical SEO", "On-page SEO", "Content", "Links"];
const MAX_URL_LENGTH = 2048;

const CHECK_TITLES = {
  https: "HTTPS Security",
  viewport: "Mobile Viewport",
  canonical: "Canonical URL",
  robots_meta: "Robots Meta Directives",
  title: "Page Title",
  meta_description: "Meta Description",
  headings: "Headings & Structure",
  word_count: "Visible Text Word Count",
  paragraphs: "Paragraph Structure",
  images: "Images & Alt Text",
  links: "Internal & External Links",
  structured_data: "Structured Data (Schema.org)",
  open_graph: "Open Graph Metadata",
};

const dom = {
  healthPill: document.getElementById("health-pill"),
  auditForm: document.getElementById("audit-form"),
  urlInput: document.getElementById("url-input"),
  auditButton: document.getElementById("audit-button"),
  loadingBox: document.getElementById("loading-box"),
  errorBox: document.getElementById("error-box"),
  emptyStateCard: document.getElementById("empty-state-card"),
  resultsSection: document.getElementById("results-section"),

  scoreBadge: document.getElementById("score-badge"),
  scoreValue: document.getElementById("score-value"),
  scoreTierPill: document.getElementById("score-tier-pill"),
  finalUrlText: document.getElementById("final-url-text"),
  httpStatusPill: document.getElementById("http-status-pill"),
  auditTimestampPill: document.getElementById("audit-timestamp-pill"),
  auditIdPill: document.getElementById("audit-id-pill"),
  downloadPdfLink: document.getElementById("download-pdf-link"),
  compareSummary: document.getElementById("compare-summary"),

  categoryGrid: document.getElementById("category-grid"),
  criticalCountBadge: document.getElementById("critical-count-badge"),
  criticalList: document.getElementById("critical-list"),
  warningCountBadge: document.getElementById("warning-count-badge"),
  warningList: document.getElementById("warning-list"),
  passedCountBadge: document.getElementById("passed-count-badge"),
  passedList: document.getElementById("passed-list"),

  recommendationsCountBadge: document.getElementById("recommendations-count-badge"),
  recommendationsList: document.getElementById("recommendations-list"),
  detailedGrid: document.getElementById("detailed-grid"),

  refreshHistoryBtn: document.getElementById("refresh-history-btn"),
  comparePrevBtn: document.getElementById("compare-prev-btn"),
  historyStatus: document.getElementById("history-status"),
  historyList: document.getElementById("history-list"),
};

let activeAuditId = null;
let cachedHistoryItems = [];
let isRequestInFlight = false;

function createEl(tag, className = "", text = "") {
  const el = document.createElement(tag);
  if (className) {
    el.className = className;
  }
  if (text !== undefined && text !== null && text !== "") {
    el.textContent = String(text);
  }
  return el;
}

function getScoreTier(score) {
  if (score === null || score === undefined || Number.isNaN(Number(score))) {
    return { cls: "", label: "Not Scorable" };
  }
  const numeric = Number(score);
  if (numeric >= 80) {
    return { cls: "tier-good", label: "Strong" };
  }
  if (numeric >= 50) {
    return { cls: "tier-warn", label: "Needs Work" };
  }
  return { cls: "tier-bad", label: "Critical Gaps" };
}

function getSeverityBadgeClass(severity) {
  switch (severity) {
    case "CRITICAL":
      return "badge-critical";
    case "WARNING":
      return "badge-warning";
    case "INFO":
      return "badge-info";
    case "PASSED":
      return "badge-passed";
    default:
      return "badge-neutral";
  }
}

function formatTimestamp(isoString) {
  if (!isoString) {
    return "Timestamp unavailable";
  }
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) {
    return String(isoString);
  }
  return date.toLocaleString();
}

function formatExtractedValue(value) {
  if (value === null || value === undefined) {
    return "Not present";
  }
  if (value === "") {
    return "(Empty string)";
  }
  if (typeof value === "string") {
    return value;
  }
  if (Array.isArray(value)) {
    return value.length > 0 ? value.join(", ") : "None";
  }
  if (typeof value === "object") {
    try {
      return JSON.stringify(value);
    } catch {
      return String(value);
    }
  }
  return String(value);
}

/**
 * Validate user-entered URL client-side before sending to FastAPI.
 * Server-side security.py still enforces full SSRF and DNS verification.
 */
function validateInputUrl(rawValue) {
  const cleaned = typeof rawValue === "string" ? rawValue.trim() : "";
  if (!cleaned) {
    return { valid: false, error: "Please enter a website URL (for example, https://example.com)." };
  }
  if (cleaned.length > MAX_URL_LENGTH) {
    return { valid: false, error: `URL exceeds maximum length of ${MAX_URL_LENGTH} characters.` };
  }
  if (/\s/.test(cleaned)) {
    return { valid: false, error: "URL must not contain spaces." };
  }

  const disallowedPrefix = /^(javascript|data|vbscript|file|ftp|gopher|mailto|tel|blob|about):/i;
  if (!cleaned.includes("://") && disallowedPrefix.test(cleaned)) {
    return { valid: false, error: "Only http:// and https:// URLs are supported." };
  }

  const candidate = cleaned.includes("://") ? cleaned : `https://${cleaned}`;
  let parsed;
  try {
    parsed = new URL(candidate);
  } catch {
    return { valid: false, error: "Please enter a valid HTTP or HTTPS URL." };
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return { valid: false, error: "Only http:// and https:// URLs are supported." };
  }
  if (parsed.username || parsed.password) {
    return { valid: false, error: "URLs containing embedded credentials are not allowed." };
  }
  if (!parsed.hostname || (!parsed.hostname.includes(".") && !parsed.hostname.includes(":"))) {
    return { valid: false, error: "Please enter a valid domain name (for example, example.com)." };
  }

  return { valid: true, url: parsed.toString() };
}

function setLoading(isLoading) {
  isRequestInFlight = isLoading;
  dom.auditButton.disabled = isLoading;
  dom.urlInput.disabled = isLoading;
  dom.refreshHistoryBtn.disabled = isLoading;
  dom.auditForm.setAttribute("aria-busy", isLoading ? "true" : "false");
  dom.loadingBox.classList.toggle("hidden", !isLoading);
}

function showError(message) {
  dom.errorBox.textContent = message || "An unexpected error occurred.";
  dom.errorBox.classList.remove("hidden");
}

function clearError() {
  dom.errorBox.textContent = "";
  dom.errorBox.classList.add("hidden");
}

async function safeParseJson(response) {
  const rawText = await response.text();
  if (!rawText || !rawText.trim()) {
    return { ok: false, data: null, error: "Server returned an empty response." };
  }
  try {
    return { ok: true, data: JSON.parse(rawText), error: null };
  } catch {
    return { ok: false, data: null, error: "Server returned an invalid JSON response." };
  }
}

async function parseErrorResponse(response) {
  const parsed = await safeParseJson(response);
  if (parsed.ok && parsed.data) {
    if (typeof parsed.data.detail === "string") {
      return parsed.data.detail;
    }
    if (Array.isArray(parsed.data.detail) && parsed.data.detail[0]?.msg) {
      return parsed.data.detail[0].msg;
    }
  }
  return `Request failed with HTTP ${response.status}.`;
}

function mapReportStatusToSeverity(status) {
  switch (status) {
    case "pass":
      return "PASSED";
    case "warning":
      return "WARNING";
    case "fail":
      return "CRITICAL";
    case "info":
      return "INFO";
    default:
      return "NOT_CHECKED";
  }
}

/**
 * Normalize both POST /api/audit/detailed and GET /api/audit/{id} payloads
 * into a unified view model without fabricating missing fields.
 */
function normalizeAuditPayload(raw) {
  if (!raw || typeof raw !== "object") {
    return null;
  }

  if (raw.scoring && raw.report) {
    const checkScores = raw.scoring.check_scores || {};
    const reportChecks = raw.report.checks || {};
    const mergedChecks = {};

    const allIds = new Set([
      ...Object.keys(checkScores),
      ...Object.keys(reportChecks),
    ]);

    for (const checkId of allIds) {
      const scoreInfo = checkScores[checkId] || {};
      const reportInfo = reportChecks[checkId] || {};
      mergedChecks[checkId] = {
        check_id: checkId,
        title: reportInfo.title || CHECK_TITLES[checkId] || checkId,
        category: scoreInfo.category || "Supplemental",
        severity: scoreInfo.severity || mapReportStatusToSeverity(reportInfo.status),
        max_points: scoreInfo.max_points ?? null,
        earned_points: scoreInfo.earned_points ?? null,
        is_applicable: scoreInfo.is_applicable ?? false,
        exists: reportInfo.exists ?? false,
        value: reportInfo.value ?? null,
        metrics: reportInfo.metrics || scoreInfo.metrics || {},
        explanation: reportInfo.explanation || scoreInfo.reason || "",
        reason: scoreInfo.reason || reportInfo.explanation || "",
      };
    }

    return {
      status: raw.status || "complete",
      auditId: raw.audit_id || null,
      createdAt: raw.created_at || null,
      finalUrl: raw.final_url || raw.requested_url || "",
      statusCode: raw.status_code ?? null,
      overallScore: raw.scoring.overall_score ?? null,
      isScorable: Boolean(raw.scoring.is_scorable),
      categories: raw.scoring.categories || {},
      checks: mergedChecks,
      recommendations: Array.isArray(raw.recommendations) ? raw.recommendations : [],
    };
  }

  const storedChecks = raw.checks || {};
  const mergedStoredChecks = {};
  for (const [checkId, item] of Object.entries(storedChecks)) {
    mergedStoredChecks[checkId] = {
      check_id: checkId,
      title: item.title || CHECK_TITLES[checkId] || checkId,
      category: item.category || "General",
      severity: item.severity || "NOT_CHECKED",
      max_points: item.max_points ?? null,
      earned_points: item.earned_points ?? null,
      is_applicable: item.is_applicable ?? false,
      exists: item.exists ?? false,
      value: item.value ?? null,
      metrics: item.metrics || {},
      explanation: item.explanation || item.reason || "",
      reason: item.reason || item.explanation || "",
    };
  }

  return {
    status: raw.status || "complete",
    auditId: raw.id || null,
    createdAt: raw.created_at || null,
    finalUrl: raw.final_url || raw.requested_url || "",
    statusCode: raw.http_status_code ?? null,
    overallScore: raw.overall_score ?? null,
    isScorable: Boolean(raw.is_scorable),
    categories: raw.category_scores || {},
    checks: mergedStoredChecks,
    recommendations: Array.isArray(raw.recommendations) ? raw.recommendations : [],
  };
}

function validateNormalizedModel(model) {
  if (!model || !model.finalUrl) {
    return "Incomplete audit response: missing audited URL.";
  }
  if (
    Object.keys(model.categories).length === 0 ||
    Object.keys(model.checks).length === 0
  ) {
    return "Incomplete audit response: missing category scores or check results.";
  }
  return null;
}

function syncAuditQueryParam(auditId) {
  if (!auditId || typeof window.history?.replaceState !== "function") {
    return;
  }
  const url = new URL(window.location.href);
  url.searchParams.set("audit", auditId);
  window.history.replaceState({}, "", url.toString());
}

function renderOverview(model) {
  const displayScore =
    model.isScorable && model.overallScore !== null
      ? Math.round(Number(model.overallScore))
      : "--";
  const tier = getScoreTier(model.isScorable ? model.overallScore : null);

  dom.scoreBadge.className = `score-dial ${tier.cls}`.trim();
  dom.scoreValue.textContent = String(displayScore);
  dom.scoreTierPill.className = `tier-pill ${tier.cls}`.trim();
  dom.scoreTierPill.textContent = tier.label;

  dom.finalUrlText.textContent = model.finalUrl;
  dom.httpStatusPill.textContent =
    model.statusCode !== null ? `HTTP ${model.statusCode}` : "HTTP --";
  dom.auditTimestampPill.textContent = formatTimestamp(model.createdAt);
  dom.auditIdPill.textContent = model.auditId ? `ID: ${model.auditId}` : "Unsaved";
  if (model.auditId) {
    dom.downloadPdfLink.href = `/api/audit/${encodeURIComponent(model.auditId)}/pdf`;
    dom.downloadPdfLink.classList.remove("hidden");
  } else {
    dom.downloadPdfLink.href = "#";
    dom.downloadPdfLink.classList.add("hidden");
  }
  dom.compareSummary.classList.add("hidden");
  dom.compareSummary.textContent = "";
}

function renderCategories(categories) {
  dom.categoryGrid.replaceChildren();
  const names = CATEGORY_ORDER.filter((name) => Object.hasOwn(categories, name));
  for (const extra of Object.keys(categories)) {
    if (!names.includes(extra)) {
      names.push(extra);
    }
  }

  for (const name of names) {
    const cat = categories[name];
    const card = createEl("article", "category-card");
    card.appendChild(createEl("div", "category-title", name));

    const scorable = Boolean(cat.is_scorable) && cat.earned_points !== null;
    const maxPts = Number(cat.max_points ?? cat.weight ?? 0);
    const earnedPts = scorable ? Number(cat.earned_points) : 0;
    const pct = scorable && maxPts > 0 ? Math.min(100, Math.round((earnedPts / maxPts) * 100)) : 0;
    const tier = getScoreTier(scorable ? pct : null);

    const scoreText = scorable ? `${earnedPts} / ${maxPts}` : "N/A";
    card.appendChild(createEl("div", "category-score-line", scoreText));

    const track = createEl("div", "progress-track");
    const fill = createEl("div", `progress-fill ${tier.cls}`.trim());
    fill.style.width = `${pct}%`;
    track.appendChild(fill);
    card.appendChild(track);

    const subtext = scorable
      ? `${pct}% of category weight (${cat.raw_earned_points ?? earnedPts}/${cat.raw_applicable_max_points ?? maxPts} raw pts)`
      : "No applicable checks in this category";
    card.appendChild(createEl("div", "category-subtext", subtext));

    dom.categoryGrid.appendChild(card);
  }
}

function buildFindingElement(check) {
  const item = createEl("article", "finding-item");
  const top = createEl("div", "finding-top");
  top.appendChild(createEl("span", "finding-title", check.title));

  const badges = createEl("div", "finding-badges");
  badges.appendChild(
    createEl("span", `count-badge ${getSeverityBadgeClass(check.severity)}`, check.severity)
  );

  if (check.is_applicable && check.max_points !== null) {
    const ptsText =
      check.earned_points !== null
        ? `${check.earned_points} / ${check.max_points} pts`
        : `-- / ${check.max_points} pts`;
    badges.appendChild(createEl("span", "points-chip", ptsText));
  } else {
    badges.appendChild(createEl("span", "points-chip", "Not Applicable"));
  }

  top.appendChild(badges);
  item.appendChild(top);
  item.appendChild(createEl("p", "finding-desc", check.reason || check.explanation));
  return item;
}

function renderFindingsBySeverity(checks) {
  const checkList = Object.values(checks);
  const critical = checkList.filter((c) => c.severity === "CRITICAL");
  const warnings = checkList.filter(
    (c) => c.severity === "WARNING" || c.severity === "INFO" || c.severity === "NOT_CHECKED"
  );
  const passed = checkList.filter((c) => c.severity === "PASSED");

  dom.criticalCountBadge.textContent = String(critical.length);
  dom.warningCountBadge.textContent = String(warnings.length);
  dom.passedCountBadge.textContent = String(passed.length);

  dom.criticalList.replaceChildren();
  if (critical.length === 0) {
    dom.criticalList.appendChild(createEl("p", "empty-note", "No critical SEO issues detected."));
  } else {
    critical.forEach((c) => dom.criticalList.appendChild(buildFindingElement(c)));
  }

  dom.warningList.replaceChildren();
  if (warnings.length === 0) {
    dom.warningList.appendChild(createEl("p", "empty-note", "No warnings or advisories detected."));
  } else {
    warnings.forEach((c) => dom.warningList.appendChild(buildFindingElement(c)));
  }

  dom.passedList.replaceChildren();
  if (passed.length === 0) {
    dom.passedList.appendChild(createEl("p", "empty-note", "No passed checks recorded."));
  } else {
    passed.forEach((c) => dom.passedList.appendChild(buildFindingElement(c)));
  }
}

function renderRecommendations(recommendations) {
  dom.recommendationsList.replaceChildren();
  dom.recommendationsCountBadge.textContent = `${recommendations.length} item${recommendations.length === 1 ? "" : "s"}`;

  if (recommendations.length === 0) {
    const empty = createEl("p", "empty-note", "No remediation actions required based on checked signals.");
    dom.recommendationsList.appendChild(empty);
    return;
  }

  for (const rec of recommendations) {
    const li = createEl("li", "rec-item");
    const header = createEl("div", "rec-header");
    header.appendChild(createEl("span", "finding-title", rec.title || rec.check_id));

    const badges = createEl("div", "finding-badges");
    badges.appendChild(
      createEl("span", `count-badge ${getSeverityBadgeClass(rec.severity)}`, rec.severity)
    );
    if (rec.points_recoverable !== undefined && rec.points_recoverable !== null) {
      badges.appendChild(createEl("span", "points-chip", `+${rec.points_recoverable} pts potential`));
    }
    header.appendChild(badges);

    li.appendChild(header);
    li.appendChild(createEl("p", "rec-action", rec.action));
    if (rec.context_note) {
      li.appendChild(createEl("p", "rec-context", rec.context_note));
    }
    dom.recommendationsList.appendChild(li);
  }
}

function renderDetailedAnalysis(checks) {
  dom.detailedGrid.replaceChildren();
  const entries = Object.values(checks);

  for (const check of entries) {
    const card = createEl("article", "detail-card");
    const header = createEl("div", "detail-header");
    header.appendChild(createEl("span", "detail-title", check.title));
    header.appendChild(
      createEl("span", `count-badge ${getSeverityBadgeClass(check.severity)}`, check.severity)
    );
    card.appendChild(header);

    const valueBox = createEl("div", "detail-value-box");
    const valueLabel = check.exists ? "Extracted: " : "Element Exists: No · Value: ";
    valueBox.textContent = `${valueLabel}${formatExtractedValue(check.value)}`;
    card.appendChild(valueBox);

    if (check.metrics && typeof check.metrics === "object") {
      const metricEntries = Object.entries(check.metrics);
      if (metricEntries.length > 0) {
        const chips = createEl("div", "detail-metrics");
        for (const [k, v] of metricEntries) {
          const valStr = Array.isArray(v) ? v.join(", ") || "[]" : String(v);
          chips.appendChild(createEl("span", "metric-chip", `${k}: ${valStr}`));
        }
        card.appendChild(chips);
      }
    }

    card.appendChild(createEl("p", "detail-explanation", check.explanation || check.reason));
    dom.detailedGrid.appendChild(card);
  }
}

function renderDashboard(rawPayload) {
  const model = normalizeAuditPayload(rawPayload);
  const validationError = validateNormalizedModel(model);
  if (validationError) {
    showError(validationError);
    return false;
  }

  activeAuditId = model.auditId;
  syncAuditQueryParam(activeAuditId);

  renderOverview(model);
  renderCategories(model.categories);
  renderFindingsBySeverity(model.checks);
  renderRecommendations(model.recommendations);
  renderDetailedAnalysis(model.checks);

  dom.emptyStateCard.classList.add("hidden");
  dom.resultsSection.classList.remove("hidden");
  return true;
}

function renderHistory(items) {
  dom.historyList.replaceChildren();
  cachedHistoryItems = Array.isArray(items) ? items : [];

  const hasPreviousCandidate =
    Boolean(activeAuditId) && cachedHistoryItems.some((item) => item.id !== activeAuditId);
  dom.comparePrevBtn.classList.toggle("hidden", !hasPreviousCandidate);

  if (!Array.isArray(items) || items.length === 0) {
    dom.historyStatus.textContent = "No saved audits yet.";
    return;
  }

  dom.historyStatus.textContent = `Showing ${items.length} recent audit${items.length === 1 ? "" : "s"}`;

  for (const item of items) {
    const li = createEl("li");
    const btn = createEl("button", "history-item-btn");
    btn.type = "button";
    if (activeAuditId && item.id === activeAuditId) {
      btn.classList.add("active");
    }

    const top = createEl("div", "history-top");
    top.appendChild(createEl("span", "history-url", item.final_url || item.requested_url));

    const scoreStr =
      item.is_scorable && item.overall_score !== null && item.overall_score !== undefined
        ? `${Math.round(Number(item.overall_score))}/100`
        : "N/A";
    top.appendChild(createEl("span", "history-score", scoreStr));

    const meta = createEl(
      "div",
      "history-meta",
      `HTTP ${item.http_status_code} · ${item.recommendation_count} recs · ${formatTimestamp(item.created_at)}`
    );

    btn.appendChild(top);
    btn.appendChild(meta);
    btn.addEventListener("click", () => loadAuditById(item.id));
    li.appendChild(btn);
    dom.historyList.appendChild(li);
  }
}

async function checkApiHealth() {
  try {
    const res = await fetch("/api/health");
    const parsed = await safeParseJson(res);
    if (res.ok && parsed.ok && parsed.data?.status === "ok") {
      dom.healthPill.className = "health-pill health-ok";
      dom.healthPill.textContent = `API Ready · DB ${parsed.data.database}`;
      return;
    }
    dom.healthPill.className = "health-pill health-degraded";
    dom.healthPill.textContent = "API Degraded";
  } catch {
    dom.healthPill.className = "health-pill health-degraded";
    dom.healthPill.textContent = "API Unreachable";
  }
}

async function loadAuditHistory() {
  dom.historyStatus.textContent = "Loading recent audits...";
  try {
    const res = await fetch("/api/audits?limit=15");
    if (!res.ok) {
      dom.historyStatus.textContent = await parseErrorResponse(res);
      return;
    }
    const parsed = await safeParseJson(res);
    if (!parsed.ok) {
      dom.historyStatus.textContent = parsed.error;
      return;
    }
    renderHistory(parsed.data);
  } catch {
    dom.historyStatus.textContent = "Unable to load audit history.";
  }
}

async function loadAuditById(auditId) {
  if (isRequestInFlight || !auditId) {
    return;
  }

  clearError();
  setLoading(true);
  try {
    const res = await fetch(`/api/audit/${encodeURIComponent(auditId)}`);
    if (!res.ok) {
      showError(await parseErrorResponse(res));
      return;
    }
    const parsed = await safeParseJson(res);
    if (!parsed.ok) {
      showError(parsed.error);
      return;
    }
    if (renderDashboard(parsed.data)) {
      await loadAuditHistory();
    }
  } catch {
    showError("Unable to retrieve the selected audit from the server.");
  } finally {
    setLoading(false);
  }
}

async function handleAuditSubmit(event) {
  event.preventDefault();
  if (isRequestInFlight) {
    return;
  }

  clearError();
  const validation = validateInputUrl(dom.urlInput.value);
  if (!validation.valid) {
    showError(validation.error);
    return;
  }

  setLoading(true);
  try {
    const res = await fetch("/api/audit/detailed", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: validation.url }),
    });

    if (!res.ok) {
      showError(await parseErrorResponse(res));
      return;
    }

    const parsed = await safeParseJson(res);
    if (!parsed.ok) {
      showError(parsed.error);
      return;
    }

    if (renderDashboard(parsed.data)) {
      await loadAuditHistory();
    }
  } catch {
    showError("Network error while contacting the audit API. Ensure FastAPI is running.");
  } finally {
    setLoading(false);
  }
}

dom.auditForm.addEventListener("submit", handleAuditSubmit);
dom.refreshHistoryBtn.addEventListener("click", () => {
  if (!isRequestInFlight) {
    loadAuditHistory();
  }
});
dom.comparePrevBtn.addEventListener("click", async () => {
  if (isRequestInFlight || !activeAuditId) {
    return;
  }
  const previous = cachedHistoryItems.find((item) => item.id !== activeAuditId);
  if (!previous) {
    return;
  }
  try {
    const res = await fetch(
      `/api/audits/compare?baseline_id=${encodeURIComponent(previous.id)}&target_id=${encodeURIComponent(activeAuditId)}`
    );
    if (!res.ok) {
      showError(await parseErrorResponse(res));
      return;
    }
    const parsed = await safeParseJson(res);
    if (!parsed.ok) {
      showError(parsed.error);
      return;
    }
    const diff = parsed.data;
    const deltaStr =
      diff.overall_score_delta === null || diff.overall_score_delta === undefined
        ? "N/A"
        : `${diff.overall_score_delta >= 0 ? "+" : ""}${diff.overall_score_delta} pts`;
    dom.compareSummary.textContent =
      `Comparison vs ${diff.baseline_url}: Score delta ${deltaStr} · ` +
      `${diff.improved_checks.length} improved · ${diff.regressed_checks.length} regressed.`;
    dom.compareSummary.classList.remove("hidden");
  } catch {
    showError("Unable to compare selected audits.");
  }
});

document.addEventListener("DOMContentLoaded", () => {
  checkApiHealth();
  loadAuditHistory();

  const initialAuditId = new URLSearchParams(window.location.search).get("audit");
  if (initialAuditId) {
    loadAuditById(initialAuditId);
  }
});
