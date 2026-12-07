const form = document.getElementById("audit-form");
const urlInput = document.getElementById("url-input");
const auditButton = document.getElementById("audit-button");
const loadingBox = document.getElementById("loading-box");
const errorBox = document.getElementById("error-box");
const resultsSection = document.getElementById("results-section");

const scoreRing = document.getElementById("score-ring");
const scoreValue = document.getElementById("score-value");
const scoreLabel = document.getElementById("score-label");
const finalUrlEl = document.getElementById("final-url");
const httpStatusPill = document.getElementById("http-status-pill");
const issuesCountPill = document.getElementById("issues-count-pill");
const deductionsPill = document.getElementById("deductions-pill");

const metricsGrid = document.getElementById("metrics-grid");
const severitySummary = document.getElementById("severity-summary");
const issuesList = document.getElementById("issues-list");
const recommendationsList = document.getElementById("recommendations-list");

function setLoading(isLoading) {
  auditButton.disabled = isLoading;
  loadingBox.classList.toggle("hidden", !isLoading);
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.classList.remove("hidden");
  resultsSection.classList.add("hidden");
}

function clearError() {
  errorBox.textContent = "";
  errorBox.classList.add("hidden");
}

function getScoreTier(score) {
  if (score >= 80) {
    return { cls: "score-good", text: "Good" };
  }
  if (score >= 50) {
    return { cls: "score-medium", text: "Needs Improvement" };
  }
  return { cls: "score-poor", text: "Poor" };
}

function createMetricCard(label, value, detail, statusClass = "") {
  const card = document.createElement("div");
  card.className = "metric-card";

  const labelEl = document.createElement("div");
  labelEl.className = "metric-label";
  labelEl.textContent = label;

  const valueEl = document.createElement("div");
  valueEl.className = `metric-value ${statusClass}`.trim();
  valueEl.textContent = value;

  const detailEl = document.createElement("div");
  detailEl.className = "metric-detail";
  detailEl.textContent = detail;

  card.appendChild(labelEl);
  card.appendChild(valueEl);
  card.appendChild(detailEl);
  return card;
}

function renderMetrics(metrics) {
  metricsGrid.innerHTML = "";

  metricsGrid.appendChild(
    createMetricCard(
      "HTTPS",
      metrics.is_https ? "Enabled" : "Not HTTPS",
      metrics.is_https ? "Served securely over HTTPS" : "Page uses unencrypted HTTP",
      metrics.is_https ? "status-ok" : "status-bad"
    )
  );

  const titleStatus = !metrics.title
    ? "status-bad"
    : metrics.title_length >= 30 && metrics.title_length <= 60
      ? "status-ok"
      : "status-warn";
  metricsGrid.appendChild(
    createMetricCard(
      "Page Title",
      metrics.title ? `${metrics.title_length} chars` : "Missing",
      metrics.title || "No <title> tag found",
      titleStatus
    )
  );

  const descStatus = !metrics.meta_description
    ? "status-bad"
    : metrics.meta_description_length >= 70 && metrics.meta_description_length <= 160
      ? "status-ok"
      : "status-warn";
  metricsGrid.appendChild(
    createMetricCard(
      "Meta Description",
      metrics.meta_description ? `${metrics.meta_description_length} chars` : "Missing",
      metrics.meta_description || "No meta description found",
      descStatus
    )
  );

  const h1Status =
    metrics.h1_count === 1 ? "status-ok" : metrics.h1_count === 0 ? "status-bad" : "status-warn";
  metricsGrid.appendChild(
    createMetricCard(
      "H1 Headings",
      String(metrics.h1_count),
      metrics.h1_count === 1 ? "Optimal: 1 H1 tag" : "Recommended: exactly 1 H1 tag",
      h1Status
    )
  );

  const subheadingsTotal = metrics.h2_count + metrics.h3_count;
  metricsGrid.appendChild(
    createMetricCard(
      "H2 / H3 Headings",
      `${metrics.h2_count} H2 / ${metrics.h3_count} H3`,
      subheadingsTotal > 0 ? "Subheadings structure present" : "No H2 or H3 subheadings found",
      subheadingsTotal > 0 ? "status-ok" : "status-warn"
    )
  );

  const imgStatus = metrics.images_missing_alt === 0 ? "status-ok" : "status-warn";
  metricsGrid.appendChild(
    createMetricCard(
      "Images & Alt Text",
      `${metrics.total_images} total`,
      `${metrics.images_missing_alt} missing alt text`,
      imgStatus
    )
  );

  metricsGrid.appendChild(
    createMetricCard(
      "Links",
      `${metrics.internal_links} int / ${metrics.external_links} ext`,
      `${metrics.internal_links} internal, ${metrics.external_links} external`,
      metrics.internal_links > 0 ? "status-ok" : "status-warn"
    )
  );

  metricsGrid.appendChild(
    createMetricCard(
      "Canonical URL",
      metrics.canonical_url ? "Present" : "Missing",
      metrics.canonical_url || "No canonical link tag found",
      metrics.canonical_url ? "status-ok" : "status-warn"
    )
  );

  metricsGrid.appendChild(
    createMetricCard(
      "Mobile Viewport",
      metrics.has_viewport ? "Present" : "Missing",
      metrics.viewport_content || "No viewport meta tag found",
      metrics.has_viewport ? "status-ok" : "status-bad"
    )
  );

  metricsGrid.appendChild(
    createMetricCard(
      "Visible Word Count",
      `${metrics.word_count} words`,
      metrics.word_count >= 300 ? "Good content length (300+ words)" : "Low content length (< 300 words)",
      metrics.word_count >= 300 ? "status-ok" : "status-warn"
    )
  );
}

function renderIssues(issues) {
  issuesList.innerHTML = "";

  const counts = { High: 0, Medium: 0, Low: 0 };
  for (const issue of issues) {
    if (Object.prototype.hasOwnProperty.call(counts, issue.severity)) {
      counts[issue.severity] += 1;
    }
  }
  severitySummary.textContent = `${counts.High} High · ${counts.Medium} Medium · ${counts.Low} Low`;

  if (issues.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "No SEO issues detected across the checked signals.";
    issuesList.appendChild(empty);
    return;
  }

  for (const issue of issues) {
    const card = document.createElement("div");
    card.className = "issue-card";

    const header = document.createElement("div");
    header.className = "issue-header";

    const titleEl = document.createElement("span");
    titleEl.className = "issue-title";
    titleEl.textContent = issue.title;

    const badges = document.createElement("div");
    badges.className = "issue-badges";

    const severityBadge = document.createElement("span");
    severityBadge.className = `severity-badge severity-${issue.severity}`;
    severityBadge.textContent = issue.severity;

    const pointsBadge = document.createElement("span");
    pointsBadge.className = "points-badge";
    pointsBadge.textContent = `-${issue.points_deducted} pts`;

    badges.appendChild(severityBadge);
    badges.appendChild(pointsBadge);
    header.appendChild(titleEl);
    header.appendChild(badges);

    const descEl = document.createElement("p");
    descEl.className = "issue-desc";
    descEl.textContent = issue.description;

    card.appendChild(header);
    card.appendChild(descEl);
    issuesList.appendChild(card);
  }
}

function renderRecommendations(recommendations) {
  recommendationsList.innerHTML = "";

  if (recommendations.length === 0) {
    const item = document.createElement("div");
    item.className = "empty-state";
    item.textContent = "Great job! No fixes are needed based on the current checks.";
    recommendationsList.appendChild(item);
    return;
  }

  for (const text of recommendations) {
    const li = document.createElement("li");
    li.textContent = text;
    recommendationsList.appendChild(li);
  }
}

function renderAuditResult(data) {
  const tier = getScoreTier(data.score);
  scoreRing.className = `score-ring ${tier.cls}`;
  scoreValue.textContent = String(data.score);
  scoreLabel.className = `score-label ${tier.cls}`;
  scoreLabel.textContent = tier.text;

  finalUrlEl.textContent = data.final_url;
  httpStatusPill.textContent = `HTTP ${data.status_code}`;
  issuesCountPill.textContent = `${data.issues.length} Issue${data.issues.length === 1 ? "" : "s"}`;

  const totalDeductions = data.issues.reduce((sum, item) => sum + item.points_deducted, 0);
  deductionsPill.textContent = `${totalDeductions} Points Deducted`;

  renderMetrics(data.metrics);
  renderIssues(data.issues);
  renderRecommendations(data.recommendations);

  resultsSection.classList.remove("hidden");
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError();

  const rawUrl = urlInput.value.trim();
  if (!rawUrl) {
    showError("Please enter a website URL to audit.");
    return;
  }

  setLoading(true);
  try {
    const response = await fetch("/api/audit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: rawUrl }),
    });

    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof payload.detail === "string" ? payload.detail : "Audit request failed.";
      showError(detail);
      return;
    }

    renderAuditResult(payload);
  } catch (err) {
    showError("Unable to reach the audit server. Make sure FastAPI is running.");
  } finally {
    setLoading(false);
  }
});
