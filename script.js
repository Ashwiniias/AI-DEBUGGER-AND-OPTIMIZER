/**
 * script.js
 * CodeSentry frontend logic: Monaco editor setup, REST API communication
 * (via Fetch API against relative /api/* paths — no hardcoded localhost),
 * and rendering of analysis / optimization / fix results.
 */

(() => {
  "use strict";

  // ------------------------------------------------------------------
  // Constants
  // ------------------------------------------------------------------
  const API = {
    analyze: "/api/analyze",
    optimize: "/api/optimize",
    fix: "/api/fix",
    health: "/api/health",
  };

  const DEFAULT_CODE = `def calculate_average(numbers):
    total = 0
    for i in range(len(numbers)):
        total = total + numbers[i]
    return total / len(numbers)


result = calculate_average([10, 20, 30])
print(result)
`;

  // ------------------------------------------------------------------
  // State
  // ------------------------------------------------------------------
  let editor = null;
  let lastCorrectedCode = "";

  // ------------------------------------------------------------------
  // DOM references
  // ------------------------------------------------------------------
  const el = {
    themeToggle: document.getElementById("themeToggle"),
    iconMoon: document.getElementById("iconMoon"),
    iconSun: document.getElementById("iconSun"),
    languageSelect: document.getElementById("languageSelect"),

    apiStatusDot: document.getElementById("apiStatusDot"),
    apiStatusText: document.getElementById("apiStatusText"),

    btnAnalyze: document.getElementById("btnAnalyze"),
    btnOptimize: document.getElementById("btnOptimize"),
    btnFix: document.getElementById("btnFix"),
    btnUpload: document.getElementById("btnUpload"),
    btnDownload: document.getElementById("btnDownload"),
    btnClear: document.getElementById("btnClear"),
    btnApplyFix: document.getElementById("btnApplyFix"),
    fileInput: document.getElementById("fileInput"),

    loadingOverlay: document.getElementById("loadingOverlay"),
    loadingText: document.getElementById("loadingText"),

    qualityFill: document.getElementById("qualityFill"),
    qualityValue: document.getElementById("qualityValue"),
    lineCount: document.getElementById("lineCount"),
    cursorPos: document.getElementById("cursorPos"),

    countErrors: document.getElementById("countErrors"),
    countWarnings: document.getElementById("countWarnings"),
    countOptimizations: document.getElementById("countOptimizations"),

    errorsList: document.getElementById("errorsList"),
    warningsList: document.getElementById("warningsList"),
    optimizationsList: document.getElementById("optimizationsList"),
    correctedCodeView: document.getElementById("correctedCodeView"),

    tabs: document.querySelectorAll(".tab"),
    panels: document.querySelectorAll(".panel"),
  };

  // ------------------------------------------------------------------
  // Theme toggle
  // ------------------------------------------------------------------
  function initTheme() {
    const saved = localStorage.getItem("codesentry-theme");
    const theme = saved || "dark";
    applyTheme(theme);

    el.themeToggle.addEventListener("click", () => {
      const current = document.body.getAttribute("data-theme");
      const next = current === "dark" ? "light" : "dark";
      applyTheme(next);
      localStorage.setItem("codesentry-theme", next);
    });
  }

  function applyTheme(theme) {
    document.body.setAttribute("data-theme", theme);
    el.iconMoon.style.display = theme === "dark" ? "block" : "none";
    el.iconSun.style.display = theme === "dark" ? "none" : "block";
    if (editor && window.monaco) {
      monaco.editor.setTheme(theme === "dark" ? "vs-dark" : "vs");
    }
  }

  // ------------------------------------------------------------------
  // Monaco editor setup
  // ------------------------------------------------------------------
  function initEditor() {
    require.config({
      paths: { vs: "https://cdnjs.cloudflare.com/ajax/libs/monaco-editor/0.47.0/min/vs" },
    });

    require(["vs/editor/editor.main"], () => {
      const theme = document.body.getAttribute("data-theme") === "dark" ? "vs-dark" : "vs";
      editor = monaco.editor.create(document.getElementById("monacoEditor"), {
        value: DEFAULT_CODE,
        language: "python",
        theme,
        fontFamily: "'JetBrains Mono', monospace",
        fontSize: 14,
        minimap: { enabled: false },
        automaticLayout: true,
        scrollBeyondLastLine: false,
        padding: { top: 14 },
        renderLineHighlight: "line",
        tabSize: 4,
      });

      editor.onDidChangeCursorPosition((e) => {
        el.cursorPos.textContent = `Ln ${e.position.lineNumber}, Col ${e.position.column}`;
      });
      editor.onDidChangeModelContent(updateLineCount);
      updateLineCount();
    });
  }

  function updateLineCount() {
    if (!editor) return;
    const count = editor.getModel().getLineCount();
    el.lineCount.textContent = `${count} line${count === 1 ? "" : "s"}`;
  }

  function getCode() {
    return editor ? editor.getValue() : "";
  }

  function setCode(code) {
    if (editor) editor.setValue(code);
  }

  function revealLine(lineNumber) {
    if (!editor || !lineNumber) return;
    editor.revealLineInCenter(lineNumber);
    editor.setPosition({ lineNumber, column: 1 });
    editor.focus();
    editor.deltaDecorations(
      [],
      [
        {
          range: new monaco.Range(lineNumber, 1, lineNumber, 1),
          options: { isWholeLine: true, className: "flash-line" },
        },
      ]
    );
  }

  // ------------------------------------------------------------------
  // API helpers
  // ------------------------------------------------------------------
  async function callApi(path, body) {
    let response;
    try {
      response = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch (networkErr) {
      throw new ApiError(
        "Network error",
        "Could not reach the backend. Check your connection or the server status."
      );
    }

    let data;
    try {
      data = await response.json();
    } catch {
      throw new ApiError("Invalid response", "The server returned a non-JSON response.");
    }

    if (response.status === 422) {
      const detail = data.detail
        ? JSON.stringify(data.detail)
        : "The request did not pass validation.";
      throw new ApiError("Validation error", detail);
    }
    if (response.status === 400) {
      throw new ApiError(data.error || "Bad request", data.detail || "");
    }
    if (response.status >= 500) {
      throw new ApiError(
        data.error || "Server error",
        data.detail || "The server encountered an error while processing your code."
      );
    }
    if (!response.ok) {
      throw new ApiError(data.error || `HTTP ${response.status}`, data.detail || "");
    }

    return data;
  }

  class ApiError extends Error {
    constructor(title, detail) {
      super(title);
      this.title = title;
      this.detail = detail;
    }
  }

  async function checkHealth() {
    try {
      const res = await fetch(API.health);
      if (!res.ok) throw new Error("not ok");
      el.apiStatusDot.classList.add("online");
      el.apiStatusDot.classList.remove("offline");
      el.apiStatusText.textContent = "Backend connected";
    } catch {
      el.apiStatusDot.classList.add("offline");
      el.apiStatusDot.classList.remove("online");
      el.apiStatusText.textContent = "Backend unreachable — start the FastAPI server";
    }
  }

  // ------------------------------------------------------------------
  // Loading state
  // ------------------------------------------------------------------
  function setLoading(isLoading, label) {
    el.loadingOverlay.classList.toggle("hidden", !isLoading);
    if (label) el.loadingText.textContent = label;
    [el.btnAnalyze, el.btnOptimize, el.btnFix].forEach((b) => (b.disabled = isLoading));
  }

  // ------------------------------------------------------------------
  // Toast notifications
  // ------------------------------------------------------------------
  function toast(message, type = "info") {
    let node = document.querySelector(".toast");
    if (!node) {
      node = document.createElement("div");
      node.className = "toast";
      document.body.appendChild(node);
    }
    node.textContent = message;
    node.className = `toast show ${type}`;
    clearTimeout(node._timer);
    node._timer = setTimeout(() => node.classList.remove("show"), 3500);
  }

  // ------------------------------------------------------------------
  // Rendering
  // ------------------------------------------------------------------
  function severityClass(sev) {
    return `sev-${(sev || "info").toLowerCase()}`;
  }

  function renderIssueCard(issue) {
    const card = document.createElement("div");
    card.className = `issue-card ${severityClass(issue.severity)}`;
    const lineLabel = issue.line ? `Line ${issue.line}` : "—";

    card.innerHTML = `
      <div class="issue-head">
        <span class="issue-title">${escapeHtml(issue.message)}</span>
        <span class="issue-line">${lineLabel}</span>
      </div>
      <div class="issue-meta">
        <span class="pill ${severityClass(issue.severity)}">${escapeHtml(issue.severity)}</span>
        <span class="pill type-pill">${escapeHtml(issue.type)}</span>
      </div>
      <p class="issue-explain">${escapeHtml(issue.explanation)}</p>
      <div class="issue-suggest"><b>Suggestion:</b> ${escapeHtml(issue.suggestion)}</div>
    `;

    if (issue.line) {
      card.addEventListener("click", () => revealLine(issue.line));
    }
    return card;
  }

  function renderOptimizationCard(opt) {
    const card = document.createElement("div");
    card.className = "issue-card sev-info";
    const lineLabel = opt.line ? `Line ${opt.line}` : "—";

    card.innerHTML = `
      <div class="issue-head">
        <span class="issue-title">${escapeHtml(opt.title)}</span>
        <span class="issue-line">${lineLabel}</span>
      </div>
      <p class="issue-explain">${escapeHtml(opt.explanation)}</p>
      ${opt.after ? `<div class="opt-code">${escapeHtml(opt.after)}</div>` : ""}
    `;
    if (opt.line) {
      card.addEventListener("click", () => revealLine(opt.line));
    }
    return card;
  }

  function renderList(container, items, renderFn, emptyMessage) {
    container.innerHTML = "";
    if (!items || items.length === 0) {
      const p = document.createElement("p");
      p.className = "empty-state";
      p.textContent = emptyMessage;
      container.appendChild(p);
      return;
    }
    items.forEach((item) => container.appendChild(renderFn(item)));
  }

  function updateQualityScore(score) {
    const val = typeof score === "number" ? score : 0;
    el.qualityValue.textContent = val;
    el.qualityFill.style.width = `${val}%`;
  }

  function updateCounts(errors, warnings, optimizations) {
    el.countErrors.textContent = errors ? errors.length : 0;
    el.countWarnings.textContent = warnings ? warnings.length : 0;
    el.countOptimizations.textContent = optimizations ? optimizations.length : 0;
  }

  function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // ------------------------------------------------------------------
  // Tabs
  // ------------------------------------------------------------------
  function initTabs() {
    el.tabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        el.tabs.forEach((t) => t.classList.remove("active"));
        el.panels.forEach((p) => p.classList.remove("active"));
        tab.classList.add("active");
        document.getElementById(tab.dataset.panel).classList.add("active");
      });
    });
  }

  function switchToTab(panelId) {
    el.tabs.forEach((t) => t.classList.toggle("active", t.dataset.panel === panelId));
    el.panels.forEach((p) => p.classList.toggle("active", p.id === panelId));
  }

  // ------------------------------------------------------------------
  // Actions
  // ------------------------------------------------------------------
  async function handleAnalyze() {
    const code = getCode();
    if (!code || code.trim() === "") {
      toast("Editor is empty — write or upload some code first.", "error");
      return;
    }
    setLoading(true, "Analyzing code…");
    try {
      const data = await callApi(API.analyze, { code, language: el.languageSelect.value });
      renderList(el.errorsList, data.errors, renderIssueCard,
        "No syntax or critical errors found.");
      renderList(el.warningsList, data.warnings, renderIssueCard,
        "No logical risks or quality issues found.");
      renderList(el.optimizationsList, data.optimizations, renderOptimizationCard,
        "No optimization suggestions for this code yet.");
      updateCounts(data.errors, data.warnings, data.optimizations);
      updateQualityScore(data.quality_score);

      if (data.corrected_code) {
        lastCorrectedCode = data.corrected_code;
        el.correctedCodeView.textContent = data.corrected_code;
        el.btnApplyFix.disabled = false;
      }

      switchToTab(data.errors && data.errors.length ? "panelErrors" : "panelWarnings");
      toast(
        data.success ? "Analysis complete — no critical errors." : "Analysis complete — issues found.",
        data.success ? "success" : "info"
      );
    } catch (err) {
      handleApiError(err);
    } finally {
      setLoading(false);
    }
  }

  async function handleOptimize() {
    const code = getCode();
    if (!code || code.trim() === "") {
      toast("Editor is empty — write or upload some code first.", "error");
      return;
    }
    setLoading(true, "Finding optimizations…");
    try {
      const data = await callApi(API.optimize, { code, language: el.languageSelect.value });
      if (!data.success) {
        toast("Fix syntax errors before requesting optimizations.", "error");
        switchToTab("panelErrors");
        return;
      }
      renderList(el.optimizationsList, data.optimizations, renderOptimizationCard,
        "No optimization suggestions for this code.");
      updateCounts(null, null, data.optimizations);
      updateQualityScore(data.quality_score);
      switchToTab("panelOptimizations");
      toast(`Found ${data.optimizations.length} optimization suggestion(s).`, "success");
    } catch (err) {
      handleApiError(err);
    } finally {
      setLoading(false);
    }
  }

  async function handleFix() {
    const code = getCode();
    if (!code || code.trim() === "") {
      toast("Editor is empty — write or upload some code first.", "error");
      return;
    }
    setLoading(true, "Applying fixes…");
    try {
      const data = await callApi(API.fix, { code, language: el.languageSelect.value });
      lastCorrectedCode = data.corrected_code;
      el.correctedCodeView.textContent = data.corrected_code || "// No changes were made.";
      el.btnApplyFix.disabled = !data.corrected_code;
      renderList(el.errorsList, data.remaining_errors, renderIssueCard,
        "No remaining critical errors.");
      updateCounts(data.remaining_errors, [], []);
      updateQualityScore(data.quality_score);
      switchToTab("panelFixed");

      if (data.fixed) {
        toast(`Applied ${data.applied_fixes.length} automatic fix(es).`, "success");
      } else {
        toast("No automatic formatting fixes were needed.", "info");
      }
    } catch (err) {
      handleApiError(err);
    } finally {
      setLoading(false);
    }
  }

  function handleApiError(err) {
    if (err instanceof ApiError) {
      toast(`${err.title}${err.detail ? ": " + err.detail : ""}`, "error");
    } else {
      toast("Unexpected error. Please try again.", "error");
      console.error(err);
    }
  }

  function handleClear() {
    setCode("");
    renderList(el.errorsList, [], renderIssueCard, "Run Analyze to detect syntax and critical errors.");
    renderList(el.warningsList, [], renderIssueCard, "Logical risks and code-quality issues will appear here.");
    renderList(el.optimizationsList, [], renderOptimizationCard, "Run Optimize to see performance and style suggestions.");
    el.correctedCodeView.textContent = "// Run \"Fix Code\" to generate a corrected version.";
    el.btnApplyFix.disabled = true;
    updateCounts([], [], []);
    updateQualityScore(0);
  }

  function handleUploadClick() {
    el.fileInput.click();
  }

  function handleFileSelected(e) {
    const file = e.target.files[0];
    if (!file) return;
    if (!file.name.endsWith(".py") && file.type !== "text/plain") {
      toast("Please upload a .py or plain text file.", "error");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      setCode(reader.result);
      toast(`Loaded ${file.name}`, "success");
    };
    reader.onerror = () => toast("Could not read the selected file.", "error");
    reader.readAsText(file);
    e.target.value = "";
  }

  function handleDownload() {
    const code = getCode();
    if (!code) {
      toast("Nothing to download — the editor is empty.", "error");
      return;
    }
    const blob = new Blob([code], { type: "text/x-python" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "code.py";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function handleApplyFix() {
    if (!lastCorrectedCode) return;
    setCode(lastCorrectedCode);
    toast("Corrected code applied to editor.", "success");
    switchToTab("panelErrors");
  }

  // ------------------------------------------------------------------
  // Init
  // ------------------------------------------------------------------
  function init() {
    initTheme();
    initTabs();
    initEditor();
    checkHealth();

    el.btnAnalyze.addEventListener("click", handleAnalyze);
    el.btnOptimize.addEventListener("click", handleOptimize);
    el.btnFix.addEventListener("click", handleFix);
    el.btnClear.addEventListener("click", handleClear);
    el.btnUpload.addEventListener("click", handleUploadClick);
    el.fileInput.addEventListener("change", handleFileSelected);
    el.btnDownload.addEventListener("click", handleDownload);
    el.btnApplyFix.addEventListener("click", handleApplyFix);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
