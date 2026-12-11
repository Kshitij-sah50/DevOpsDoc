(() => {
  "use strict";

  const CHECK_TIMEOUT_MS = 5000;
  const AUTO_REFRESH_MS = 10000;
  const SVG_NS = "http://www.w3.org/2000/svg";

  const elements = {
    appName: document.getElementById("app-name"),
    appVersion: document.getElementById("app-version"),
    appTagline: document.getElementById("app-tagline"),
    overallBadge: document.getElementById("overall-badge"),
    overallBadgeText: document.getElementById("overall-badge-text"),
    themeToggleBtn: document.getElementById("theme-toggle-btn"),
    autoRefreshBtn: document.getElementById("auto-refresh-btn"),
    refreshBtn: document.getElementById("refresh-btn"),
    refreshBtnText: document.getElementById("refresh-btn-text"),
    alertBanner: document.getElementById("alert-banner"),
    alertTitle: document.getElementById("alert-title"),
    alertMessage: document.getElementById("alert-message"),
    toastBanner: document.getElementById("toast-banner"),

    tabButtons: document.querySelectorAll(".tab-btn"),
    tabPanels: document.querySelectorAll(".tab-panel"),
    tabServicesBadge: document.getElementById("tab-services-badge"),
    tabDeploymentsBadge: document.getElementById("tab-deployments-badge"),
    tabLogsBadge: document.getElementById("tab-logs-badge"),

    healthStatus: document.getElementById("health-status"),
    healthSummary: document.getElementById("health-summary"),
    servicesSummaryVal: document.getElementById("services-summary-val"),
    servicesSummarySub: document.getElementById("services-summary-sub"),
    uptimePctVal: document.getElementById("uptime-pct-val"),
    latencyText: document.getElementById("latency-text"),
    uptimeValue: document.getElementById("uptime-value"),
    lastCheckedSub: document.getElementById("last-checked-sub"),
    latencyRangePill: document.getElementById("latency-range-pill"),
    latencyChartSvg: document.getElementById("latency-chart-svg"),
    chartEmptyState: document.getElementById("chart-empty-state"),
    statusBreakdownBar: document.getElementById("status-breakdown-bar"),
    statusBreakdownLegend: document.getElementById("status-breakdown-legend"),
    overviewServicesGrid: document.getElementById("overview-services-grid"),
    totalChecksText: document.getElementById("total-checks-text"),
    historyTableBody: document.getElementById("history-table-body"),

    telemetryCpuCores: document.getElementById("telemetry-cpu-cores"),
    telemetryMemText: document.getElementById("telemetry-mem-text"),
    telemetryMemBar: document.getElementById("telemetry-mem-bar"),
    telemetryRssText: document.getElementById("telemetry-rss-text"),
    telemetryDiskText: document.getElementById("telemetry-disk-text"),
    telemetryDiskBar: document.getElementById("telemetry-disk-bar"),
    telemetryDiskSub: document.getElementById("telemetry-disk-sub"),
    telemetryCpuText: document.getElementById("telemetry-cpu-text"),
    telemetryCpuBar: document.getElementById("telemetry-cpu-bar"),
    telemetryLoadText: document.getElementById("telemetry-load-text"),

    componentChecksList: document.getElementById("component-checks-list"),
    runtimeModePill: document.getElementById("runtime-mode-pill"),
    metaEnv: document.getElementById("meta-env"),
    metaContainerized: document.getElementById("meta-containerized"),
    metaHostname: document.getElementById("meta-hostname"),
    metaOs: document.getElementById("meta-os"),
    metaVersions: document.getElementById("meta-versions"),
    metaPort: document.getElementById("meta-port"),

    checkAllServicesBtn: document.getElementById("check-all-services-btn"),
    serviceSearchInput: document.getElementById("service-search-input"),
    serviceStatusFilter: document.getElementById("service-status-filter"),
    servicesListContainer: document.getElementById("services-list-container"),
    fillSamplePresetBtn: document.getElementById("fill-sample-preset-btn"),
    addServiceForm: document.getElementById("add-service-form"),

    deploymentsTableBody: document.getElementById("deployments-table-body"),
    addDeploymentForm: document.getElementById("add-deployment-form"),

    clearHistoryBtn: document.getElementById("clear-history-btn"),
    settingsForm: document.getElementById("settings-form"),
    cfgLatencyWarn: document.getElementById("cfg-latency-warn"),
    cfgProbeTimeout: document.getElementById("cfg-probe-timeout"),
    logLevelFilters: document.getElementById("log-level-filters"),
    logsTableBody: document.getElementById("logs-table-body"),
  };

  let autoRefreshTimer = null;
  let toastTimer = null;
  let cachedServices = [];
  let cachedLogs = [];
  let activeLogLevel = "ALL";
  let lastSettingsSynced = false;

  function showToast(message) {
    elements.toastBanner.textContent = message;
    elements.toastBanner.classList.remove("hidden");
    if (toastTimer) {
      window.clearTimeout(toastTimer);
    }
    toastTimer = window.setTimeout(() => {
      elements.toastBanner.classList.add("hidden");
    }, 3200);
  }

  function applySavedTheme() {
    const saved = window.localStorage.getItem("devopsdock-theme") || "dark";
    if (saved === "light") {
      document.documentElement.setAttribute("data-theme", "light");
      elements.themeToggleBtn.textContent = "Dark Mode";
    } else {
      document.documentElement.removeAttribute("data-theme");
      elements.themeToggleBtn.textContent = "Light Mode";
    }
  }

  function toggleTheme() {
    const isLight = document.documentElement.getAttribute("data-theme") === "light";
    const next = isLight ? "dark" : "light";
    window.localStorage.setItem("devopsdock-theme", next);
    applySavedTheme();
  }

  function switchTab(tabName) {
    elements.tabButtons.forEach((btn) => {
      const selected = btn.dataset.tab === tabName;
      btn.classList.toggle("active", selected);
      btn.setAttribute("aria-selected", String(selected));
    });
    elements.tabPanels.forEach((panel) => {
      panel.classList.toggle("active", panel.id === `tab-${tabName}`);
    });
  }

  function formatStatusLabel(value) {
    if (!value) return "--";
    return value
      .split("_")
      .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
      .join(" ");
  }

  function formatLocalTime(isoString) {
    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) {
      return isoString || "--";
    }
    return parsed.toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }

  function formatLocalDateTime(isoString) {
    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) {
      return isoString || "--";
    }
    return parsed.toLocaleString();
  }

  function badgeClass(status) {
    const lower = String(status || "").toLowerCase();
    if (["healthy", "running", "deployed", "info"].includes(lower)) return "badge-healthy";
    if (["offline", "error", "failed"].includes(lower)) return "badge-offline";
    return "badge-degraded";
  }

  function setStatusPill(status) {
    elements.overallBadge.classList.remove(
      "status-healthy",
      "status-degraded",
      "status-offline",
      "status-checking"
    );
    if (status === "healthy") {
      elements.overallBadge.classList.add("status-healthy");
      elements.overallBadgeText.textContent = "Healthy";
    } else if (status === "degraded") {
      elements.overallBadge.classList.add("status-degraded");
      elements.overallBadgeText.textContent = "Degraded";
    } else if (status === "offline") {
      elements.overallBadge.classList.add("status-offline");
      elements.overallBadgeText.textContent = "Offline";
    } else {
      elements.overallBadge.classList.add("status-checking");
      elements.overallBadgeText.textContent = "Checking...";
    }
  }

  function setStatValueClass(element, status) {
    element.classList.remove("text-healthy", "text-degraded", "text-offline");
    if (status === "healthy") element.classList.add("text-healthy");
    else if (status === "degraded") element.classList.add("text-degraded");
    else if (status === "offline") element.classList.add("text-offline");
  }

  function setMeter(barEl, percent) {
    const clamped = Math.max(0, Math.min(100, percent || 0));
    barEl.style.width = `${clamped}%`;
    barEl.classList.remove("warn", "danger");
    if (clamped >= 85) barEl.classList.add("danger");
    else if (clamped >= 70) barEl.classList.add("warn");
  }

  function renderTelemetry(t) {
    elements.telemetryCpuCores.textContent = `${t.cpu_cores} Cores`;

    if (t.memory_usage_percent !== null && t.memory_total_mb !== null) {
      elements.telemetryMemText.textContent = `${t.memory_used_mb.toFixed(0)} / ${t.memory_total_mb.toFixed(0)} MB (${t.memory_usage_percent}%)`;
      setMeter(elements.telemetryMemBar, t.memory_usage_percent);
    } else {
      elements.telemetryMemText.textContent = "N/A";
      setMeter(elements.telemetryMemBar, 0);
    }
    elements.telemetryRssText.textContent =
      t.process_rss_mb !== null ? `Container process RSS: ${t.process_rss_mb} MB` : "Host process active";

    elements.telemetryDiskText.textContent = `${t.disk_used_gb} / ${t.disk_total_gb} GB (${t.disk_usage_percent}%)`;
    setMeter(elements.telemetryDiskBar, t.disk_usage_percent);
    elements.telemetryDiskSub.textContent = `Free space: ${t.disk_free_gb} GB`;

    if (t.cpu_usage_percent !== null) {
      elements.telemetryCpuText.textContent = `${t.cpu_usage_percent}%`;
      setMeter(elements.telemetryCpuBar, t.cpu_usage_percent);
    } else {
      elements.telemetryCpuText.textContent = `${t.cpu_cores} logical CPUs`;
      setMeter(elements.telemetryCpuBar, 15);
    }
    elements.telemetryLoadText.textContent =
      t.load_average_1m !== null ? `Load Avg (1m): ${t.load_average_1m}` : "Windows host runtime";
  }

  function renderLatencyChart(analytics, warnThresholdMs) {
    const series = analytics.latency_series || [];
    const svg = elements.latencyChartSvg;
    svg.replaceChildren();

    elements.latencyRangePill.textContent = `Min ${analytics.min_latency_ms} / Max ${analytics.max_latency_ms} ms`;

    if (series.length === 0) {
      elements.chartEmptyState.classList.remove("hidden");
    } else {
      elements.chartEmptyState.classList.add("hidden");
      const width = 640;
      const height = 210;
      const padLeft = 42;
      const padRight = 16;
      const padTop = 18;
      const padBottom = 26;
      const plotW = width - padLeft - padRight;
      const plotH = height - padTop - padBottom;

      const maxPoint = Math.max(...series.map((p) => p.response_time_ms), 10);
      const yMax = Math.max(maxPoint * 1.2, Math.min(warnThresholdMs * 1.15, maxPoint * 2 + 50));

      // Horizontal grid lines
      [0, 0.5, 1].forEach((ratio) => {
        const y = padTop + plotH * (1 - ratio);
        const line = document.createElementNS(SVG_NS, "line");
        line.setAttribute("x1", String(padLeft));
        line.setAttribute("x2", String(width - padRight));
        line.setAttribute("y1", y.toFixed(1));
        line.setAttribute("y2", y.toFixed(1));
        line.setAttribute("stroke", "#334155");
        line.setAttribute("stroke-opacity", "0.45");
        line.setAttribute("stroke-dasharray", "3 3");
        svg.appendChild(line);

        const label = document.createElementNS(SVG_NS, "text");
        label.setAttribute("x", String(padLeft - 6));
        label.setAttribute("y", String(y + 4));
        label.setAttribute("text-anchor", "end");
        label.setAttribute("fill", "#94a3b8");
        label.setAttribute("font-size", "10");
        label.textContent = `${Math.round(yMax * ratio)}`;
        svg.appendChild(label);
      });

      // Warning threshold dashed line if within visible Y scale
      if (warnThresholdMs <= yMax) {
        const warnY = padTop + plotH * (1 - warnThresholdMs / yMax);
        const warnLine = document.createElementNS(SVG_NS, "line");
        warnLine.setAttribute("x1", String(padLeft));
        warnLine.setAttribute("x2", String(width - padRight));
        warnLine.setAttribute("y1", warnY.toFixed(1));
        warnLine.setAttribute("y2", warnY.toFixed(1));
        warnLine.setAttribute("stroke", "#f59e0b");
        warnLine.setAttribute("stroke-width", "1.2");
        warnLine.setAttribute("stroke-dasharray", "5 4");
        svg.appendChild(warnLine);
      }

      const coords = series.map((pt, idx) => {
        const x =
          series.length === 1
            ? padLeft + plotW / 2
            : padLeft + (idx / (series.length - 1)) * plotW;
        const y = padTop + plotH * (1 - Math.min(pt.response_time_ms, yMax) / yMax);
        return { x, y, pt };
      });

      const linePoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
      const areaPathD =
        `M ${coords[0].x.toFixed(1)} ${(padTop + plotH).toFixed(1)} ` +
        coords.map((c) => `L ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(" ") +
        ` L ${coords[coords.length - 1].x.toFixed(1)} ${(padTop + plotH).toFixed(1)} Z`;

      const area = document.createElementNS(SVG_NS, "path");
      area.setAttribute("d", areaPathD);
      area.setAttribute("fill", "#38bdf8");
      area.setAttribute("fill-opacity", "0.14");
      svg.appendChild(area);

      const polyline = document.createElementNS(SVG_NS, "polyline");
      polyline.setAttribute("points", linePoints);
      polyline.setAttribute("fill", "none");
      polyline.setAttribute("stroke", "#38bdf8");
      polyline.setAttribute("stroke-width", "2.4");
      polyline.setAttribute("stroke-linejoin", "round");
      svg.appendChild(polyline);

      coords.forEach(({ x, y, pt }) => {
        const dot = document.createElementNS(SVG_NS, "circle");
        dot.setAttribute("cx", x.toFixed(1));
        dot.setAttribute("cy", y.toFixed(1));
        dot.setAttribute("r", "4");
        const color =
          pt.status === "healthy" ? "#22c55e" : pt.status === "degraded" ? "#f59e0b" : "#ef4444";
        dot.setAttribute("fill", color);
        dot.setAttribute("stroke", "#0f172a");
        dot.setAttribute("stroke-width", "1.5");

        const title = document.createElementNS(SVG_NS, "title");
        title.textContent = `${pt.service_name}: ${pt.response_time_ms.toFixed(2)} ms (${pt.status}) at ${formatLocalTime(pt.timestamp)}`;
        dot.appendChild(title);
        svg.appendChild(dot);
      });
    }

    // Status distribution bar
    elements.statusBreakdownBar.replaceChildren();
    elements.statusBreakdownLegend.replaceChildren();
    const total = Math.max(1, analytics.total_checks);
    [
      { key: "healthy", label: "Healthy", count: analytics.healthy_count },
      { key: "degraded", label: "Degraded", count: analytics.degraded_count },
      { key: "offline", label: "Offline", count: analytics.offline_count },
    ].forEach((seg) => {
      if (seg.count > 0) {
        const barSeg = document.createElement("div");
        barSeg.className = `breakdown-seg-${seg.key}`;
        barSeg.style.width = `${(seg.count / total) * 100}%`;
        elements.statusBreakdownBar.appendChild(barSeg);
      }
      const item = document.createElement("span");
      item.textContent = `${seg.label}: ${seg.count}`;
      elements.statusBreakdownLegend.appendChild(item);
    });
  }

  function renderComponentChecks(checks) {
    elements.componentChecksList.replaceChildren();
    if (!checks || checks.length === 0) {
      const li = document.createElement("li");
      li.className = "check-empty";
      li.textContent = "No component diagnostics available.";
      elements.componentChecksList.appendChild(li);
      return;
    }

    checks.forEach((check) => {
      const li = document.createElement("li");
      li.className = "check-item";

      const left = document.createElement("div");
      const title = document.createElement("div");
      title.className = "check-title";
      title.textContent = check.name
        .split("_")
        .map((p) => (p === "api" ? "API" : p === "sqlite" ? "SQLite" : formatStatusLabel(p)))
        .join(" ");

      const details = document.createElement("div");
      details.className = "check-details";
      details.textContent = check.details;
      left.appendChild(title);
      left.appendChild(details);

      const badge = document.createElement("span");
      badge.className = `check-badge ${badgeClass(check.status)}`;
      badge.textContent = formatStatusLabel(check.status);

      li.appendChild(left);
      li.appendChild(badge);
      elements.componentChecksList.appendChild(li);
    });
  }

  function renderOverviewServices(services) {
    elements.overviewServicesGrid.replaceChildren();
    services.forEach((svc) => {
      const card = document.createElement("div");
      card.className = "mini-service-card";

      const top = document.createElement("div");
      top.className = "service-card-top";
      const name = document.createElement("span");
      name.className = "service-card-name";
      name.textContent = svc.name;
      const badge = document.createElement("span");
      badge.className = `check-badge ${badgeClass(svc.last_status)}`;
      badge.textContent = formatStatusLabel(svc.last_status);
      top.appendChild(name);
      top.appendChild(badge);

      const url = document.createElement("div");
      url.className = "service-card-url mono";
      url.textContent = svc.url;

      const meta = document.createElement("div");
      meta.className = "service-card-meta";
      const lat = svc.last_latency_ms !== null ? `${svc.last_latency_ms.toFixed(1)} ms` : "--";
      meta.textContent = `Env: ${svc.environment} · Latency: ${lat}`;

      card.appendChild(top);
      card.appendChild(url);
      card.appendChild(meta);
      elements.overviewServicesGrid.appendChild(card);
    });
  }

  function renderServicesTab() {
    const query = elements.serviceSearchInput.value.trim().toLowerCase();
    const statusFilter = elements.serviceStatusFilter.value;

    const filtered = cachedServices.filter((svc) => {
      const matchesStatus = statusFilter === "ALL" || svc.last_status === statusFilter;
      const matchesQuery =
        !query ||
        svc.name.toLowerCase().includes(query) ||
        svc.url.toLowerCase().includes(query) ||
        svc.environment.toLowerCase().includes(query);
      return matchesStatus && matchesQuery;
    });

    elements.servicesListContainer.replaceChildren();
    if (filtered.length === 0) {
      const empty = document.createElement("div");
      empty.className = "table-empty";
      empty.textContent = "No services match the current filter.";
      elements.servicesListContainer.appendChild(empty);
      return;
    }

    filtered.forEach((svc) => {
      const card = document.createElement("div");
      card.className = "service-detail-card";

      const info = document.createElement("div");
      const top = document.createElement("div");
      top.className = "service-card-top";
      const name = document.createElement("span");
      name.className = "service-card-name";
      name.textContent = svc.name;

      const badge = document.createElement("span");
      badge.className = `check-badge ${badgeClass(svc.last_status)}`;
      badge.textContent = formatStatusLabel(svc.last_status);
      top.appendChild(name);
      top.appendChild(badge);

      const url = document.createElement("div");
      url.className = "service-card-url mono";
      url.textContent = svc.url;

      const meta = document.createElement("div");
      meta.className = "service-card-meta";
      const latency = svc.last_latency_ms !== null ? `${svc.last_latency_ms.toFixed(1)} ms` : "--";
      const code = svc.last_http_code !== null ? `HTTP ${svc.last_http_code}` : "No HTTP code";
      const checked = svc.last_checked_at ? formatLocalTime(svc.last_checked_at) : "Never";
      meta.textContent = `Env: ${svc.environment} · ${code} · Latency: ${latency} · Checked: ${checked}`;

      info.appendChild(top);
      info.appendChild(url);
      info.appendChild(meta);

      if (svc.last_error) {
        const err = document.createElement("div");
        err.className = "check-details";
        err.textContent = `Last note: ${svc.last_error}`;
        info.appendChild(err);
      }

      const actions = document.createElement("div");
      actions.className = "service-actions";

      const pingBtn = document.createElement("button");
      pingBtn.type = "button";
      pingBtn.className = "btn btn-secondary";
      pingBtn.textContent = "Ping Now";
      pingBtn.addEventListener("click", () => pingSingleService(svc.id));
      actions.appendChild(pingBtn);

      if (!svc.is_builtin) {
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn btn-danger-ghost";
        delBtn.textContent = "Remove";
        delBtn.addEventListener("click", () => deleteService(svc.id, svc.name));
        actions.appendChild(delBtn);
      }

      card.appendChild(info);
      card.appendChild(actions);
      elements.servicesListContainer.appendChild(card);
    });
  }

  function renderHistoryTable(checks) {
    elements.historyTableBody.replaceChildren();
    if (!checks || checks.length === 0) {
      const row = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 6;
      td.className = "table-empty";
      td.textContent = "No health checks recorded yet.";
      row.appendChild(td);
      elements.historyTableBody.appendChild(row);
      return;
    }

    checks.slice(0, 12).forEach((entry) => {
      const row = document.createElement("tr");

      const idTd = document.createElement("td");
      idTd.className = "mono";
      idTd.textContent = String(entry.id);

      const timeTd = document.createElement("td");
      timeTd.className = "mono";
      timeTd.title = entry.timestamp;
      timeTd.textContent = formatLocalTime(entry.timestamp);

      const svcTd = document.createElement("td");
      svcTd.textContent = entry.service_name;

      const statusTd = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = `check-badge ${badgeClass(entry.status)}`;
      badge.textContent = formatStatusLabel(entry.status);
      statusTd.appendChild(badge);

      const srcTd = document.createElement("td");
      srcTd.textContent = entry.source;

      const latTd = document.createElement("td");
      latTd.className = "mono";
      latTd.textContent = `${entry.response_time_ms.toFixed(2)} ms`;

      row.append(idTd, timeTd, svcTd, statusTd, srcTd, latTd);
      elements.historyTableBody.appendChild(row);
    });
  }

  function renderDeploymentsTable(deployments) {
    elements.deploymentsTableBody.replaceChildren();
    elements.tabDeploymentsBadge.textContent = String(deployments.length);

    if (!deployments || deployments.length === 0) {
      const row = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 9;
      td.className = "table-empty";
      td.textContent = "No deployments recorded yet.";
      row.appendChild(td);
      elements.deploymentsTableBody.appendChild(row);
      return;
    }

    deployments.forEach((dep) => {
      const row = document.createElement("tr");

      const idTd = document.createElement("td");
      idTd.className = "mono";
      idTd.textContent = `#${dep.id}`;

      const timeTd = document.createElement("td");
      timeTd.className = "mono";
      timeTd.textContent = formatLocalDateTime(dep.deployed_at);

      const svcTd = document.createElement("td");
      svcTd.textContent = dep.service_name;

      const verTd = document.createElement("td");
      verTd.className = "mono";
      verTd.textContent = dep.version;

      const envTd = document.createElement("td");
      envTd.textContent = dep.environment;

      const imgTd = document.createElement("td");
      imgTd.className = "mono";
      imgTd.textContent = dep.image_tag;

      const stTd = document.createElement("td");
      const stBadge = document.createElement("span");
      stBadge.className = `check-badge ${badgeClass(dep.status)}`;
      stBadge.textContent = formatStatusLabel(dep.status);
      stTd.appendChild(stBadge);

      const notesTd = document.createElement("td");
      notesTd.textContent = dep.notes || "--";

      const actTd = document.createElement("td");
      const rbBtn = document.createElement("button");
      rbBtn.type = "button";
      rbBtn.className = "btn btn-ghost";
      rbBtn.textContent = "Rollback";
      rbBtn.addEventListener("click", () => rollbackDeployment(dep.id));
      actTd.appendChild(rbBtn);

      row.append(idTd, timeTd, svcTd, verTd, envTd, imgTd, stTd, notesTd, actTd);
      elements.deploymentsTableBody.appendChild(row);
    });
  }

  function renderLogsTable(logs) {
    cachedLogs = logs || [];
    const filtered =
      activeLogLevel === "ALL"
        ? cachedLogs
        : cachedLogs.filter((entry) => entry.level === activeLogLevel);

    elements.tabLogsBadge.textContent = String(cachedLogs.length);
    elements.logsTableBody.replaceChildren();

    if (filtered.length === 0) {
      const row = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 5;
      td.className = "table-empty";
      td.textContent = "No matching activity logs.";
      row.appendChild(td);
      elements.logsTableBody.appendChild(row);
      return;
    }

    filtered.forEach((entry) => {
      const row = document.createElement("tr");

      const timeTd = document.createElement("td");
      timeTd.className = "mono";
      timeTd.textContent = formatLocalDateTime(entry.timestamp);

      const lvlTd = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = `check-badge ${badgeClass(entry.level)}`;
      badge.textContent = entry.level;
      lvlTd.appendChild(badge);

      const catTd = document.createElement("td");
      catTd.textContent = entry.category;

      const svcTd = document.createElement("td");
      svcTd.textContent = entry.service_name;

      const msgTd = document.createElement("td");
      msgTd.textContent = entry.message;

      row.append(timeTd, lvlTd, catTd, svcTd, msgTd);
      elements.logsTableBody.appendChild(row);
    });
  }

  function renderDashboard(payload, roundTripMs) {
    const {
      health,
      deployment,
      telemetry,
      services,
      analytics,
      metrics,
      recent_deployments,
      recent_logs,
      settings,
    } = payload;

    elements.appName.textContent = health.app_name;
    elements.appVersion.textContent = `v${health.version}`;
    elements.appTagline.textContent = health.tagline;

    setStatusPill(health.status);
    elements.healthStatus.textContent = formatStatusLabel(health.status);
    setStatValueClass(elements.healthStatus, health.status);

    const healthyServices = services.filter((s) => s.last_status === "healthy").length;
    const offlineServices = services.filter((s) => s.last_status === "offline").length;
    const degradedServices = services.filter((s) => s.last_status === "degraded").length;

    if (offlineServices > 0 || degradedServices > 0) {
      elements.alertBanner.classList.remove("hidden");
      elements.alertTitle.textContent = offlineServices > 0 ? "Service Outage Alert:" : "Performance Warning:";
      elements.alertMessage.textContent = `${offlineServices} offline and ${degradedServices} degraded service(s). Check Services Monitor or Alerts & Logs.`;
    } else {
      elements.alertBanner.classList.add("hidden");
    }

    elements.healthSummary.textContent =
      health.status === "healthy"
        ? "All core and monitored services are healthy."
        : "One or more services require attention.";

    elements.servicesSummaryVal.textContent = `${healthyServices} / ${services.length} Healthy`;
    elements.servicesSummarySub.textContent = `${degradedServices} degraded · ${offlineServices} offline`;
    elements.tabServicesBadge.textContent = String(services.length);

    elements.uptimePctVal.textContent = `${analytics.uptime_percentage.toFixed(1)}%`;
    elements.latencyText.textContent = `Avg: ${analytics.avg_latency_ms.toFixed(1)} ms (UI round-trip ${roundTripMs.toFixed(0)} ms)`;

    elements.uptimeValue.textContent = health.uptime_human;
    elements.lastCheckedSub.textContent = `Last check: ${formatLocalTime(health.timestamp)}`;
    elements.totalChecksText.textContent = `Total: ${metrics.total_health_checks}`;

    cachedServices = services;
    renderLatencyChart(analytics, settings.latency_warn_ms);
    renderTelemetry(telemetry);
    renderComponentChecks(health.checks);
    renderOverviewServices(services);
    renderServicesTab();
    renderHistoryTable(metrics.recent_checks);
    renderDeploymentsTable(recent_deployments);
    renderLogsTable(recent_logs);

    elements.runtimeModePill.textContent = deployment.runtime_mode;
    elements.metaEnv.textContent = deployment.environment;
    elements.metaContainerized.textContent = deployment.containerized ? "Yes (Docker)" : "No (Host)";
    elements.metaHostname.textContent = deployment.hostname;
    elements.metaOs.textContent = deployment.os;
    elements.metaVersions.textContent = `Py ${deployment.python_version} / FastAPI ${deployment.fastapi_version}`;
    elements.metaPort.textContent = String(deployment.port);

    if (!lastSettingsSynced) {
      elements.cfgLatencyWarn.value = String(settings.latency_warn_ms);
      elements.cfgProbeTimeout.value = String(settings.probe_timeout_sec);
      lastSettingsSynced = true;
    }
  }

  function renderBackendOffline(errorMessage) {
    setStatusPill("offline");
    elements.alertBanner.classList.remove("hidden");
    elements.alertTitle.textContent = "Backend Unreachable:";
    elements.alertMessage.textContent = `Failed to connect to FastAPI backend (${errorMessage}). Ensure uvicorn or Docker Compose is running.`;

    elements.healthStatus.textContent = "Offline";
    setStatValueClass(elements.healthStatus, "offline");
    elements.healthSummary.textContent = "FastAPI backend did not respond.";
  }

  function setLoading(isLoading) {
    elements.refreshBtn.disabled = isLoading;
    elements.refreshBtn.classList.toggle("loading", isLoading);
    elements.refreshBtnText.textContent = isLoading ? "Checking..." : "Refresh All";
  }

  async function refreshStatus(source = "manual") {
    setLoading(true);
    const started = performance.now();
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), CHECK_TIMEOUT_MS);

    try {
      const resp = await fetch(`/api/status?source=${encodeURIComponent(source)}`, {
        cache: "no-store",
        signal: controller.signal,
      });
      const elapsed = performance.now() - started;
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const payload = await resp.json();
      renderDashboard(payload, elapsed);
    } catch (error) {
      const reason = error.name === "AbortError" ? "request timeout" : error.message || "network error";
      renderBackendOffline(reason);
    } finally {
      window.clearTimeout(timeoutId);
      setLoading(false);
    }
  }

  async function pingSingleService(serviceId) {
    const resp = await fetch(`/api/services/${serviceId}/check`, { method: "POST" });
    if (resp.ok) {
      const svc = await resp.json();
      showToast(`Probed ${svc.name}: ${svc.last_status} (${svc.last_latency_ms} ms)`);
      await refreshStatus("after-ping");
    }
  }

  async function deleteService(serviceId, name) {
    const resp = await fetch(`/api/services/${serviceId}`, { method: "DELETE" });
    if (resp.ok) {
      showToast(`Removed service "${name}".`);
      await refreshStatus("after-delete");
    }
  }

  async function rollbackDeployment(deploymentId) {
    const resp = await fetch(`/api/deployments/${deploymentId}/rollback`, { method: "POST" });
    if (resp.ok) {
      const rec = await resp.json();
      showToast(`Logged rollback to ${rec.version} (${rec.image_tag}).`);
      await refreshStatus("after-rollback");
    }
  }

  function toggleAutoRefresh() {
    if (autoRefreshTimer !== null) {
      window.clearInterval(autoRefreshTimer);
      autoRefreshTimer = null;
      elements.autoRefreshBtn.textContent = "Auto: Off";
      elements.autoRefreshBtn.classList.remove("active");
      elements.autoRefreshBtn.setAttribute("aria-pressed", "false");
      return;
    }

    autoRefreshTimer = window.setInterval(() => refreshStatus("auto-10s"), AUTO_REFRESH_MS);
    elements.autoRefreshBtn.textContent = "Auto: 10s";
    elements.autoRefreshBtn.classList.add("active");
    elements.autoRefreshBtn.setAttribute("aria-pressed", "true");
  }

  // Event Wiring
  elements.tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.querySelectorAll("[data-jump-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.jumpTab));
  });

  elements.themeToggleBtn.addEventListener("click", toggleTheme);
  elements.refreshBtn.addEventListener("click", () => refreshStatus("manual"));
  elements.autoRefreshBtn.addEventListener("click", toggleAutoRefresh);

  elements.checkAllServicesBtn.addEventListener("click", async () => {
    await fetch("/api/services/check-all", { method: "POST" });
    showToast("Completed health probes for all registered services.");
    await refreshStatus("check-all");
  });

  elements.serviceSearchInput.addEventListener("input", renderServicesTab);
  elements.serviceStatusFilter.addEventListener("change", renderServicesTab);

  elements.fillSamplePresetBtn.addEventListener("click", () => {
    document.getElementById("svc-name").value = "OrderFlow Local API";
    document.getElementById("svc-url").value = "http://127.0.0.1:8001/health";
    document.getElementById("svc-env").value = "local";
    document.getElementById("svc-status").value = "200";
    document.getElementById("svc-warn-ms").value = "250";
  });

  elements.addServiceForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      name: document.getElementById("svc-name").value.trim(),
      url: document.getElementById("svc-url").value.trim(),
      environment: document.getElementById("svc-env").value,
      expected_status: Number(document.getElementById("svc-status").value),
      latency_warn_ms: Number(document.getElementById("svc-warn-ms").value),
    };
    const resp = await fetch("/api/services", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({ detail: "Validation failed" }));
      showToast(`Error: ${err.detail || "Could not register service"}`);
      return;
    }
    const created = await resp.json();
    elements.addServiceForm.reset();
    document.getElementById("svc-status").value = "200";
    document.getElementById("svc-warn-ms").value = "250";
    showToast(`Added "${created.name}" (${created.last_status}).`);
    await refreshStatus("service-added");
  });

  elements.addDeploymentForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      service_name: document.getElementById("dep-service").value.trim(),
      version: document.getElementById("dep-version").value.trim(),
      environment: document.getElementById("dep-env").value,
      image_tag: document.getElementById("dep-image").value.trim(),
      commit_sha: document.getElementById("dep-commit").value.trim(),
      status: document.getElementById("dep-status").value,
      notes: document.getElementById("dep-notes").value.trim(),
    };
    const resp = await fetch("/api/deployments", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (resp.ok) {
      elements.addDeploymentForm.reset();
      document.getElementById("dep-service").value = "DevOpsDock";
      showToast(`Recorded deployment ${payload.version} for ${payload.service_name}.`);
      await refreshStatus("deployment-logged");
    }
  });

  elements.settingsForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      latency_warn_ms: Number(elements.cfgLatencyWarn.value),
      probe_timeout_sec: Number(elements.cfgProbeTimeout.value),
    };
    const resp = await fetch("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (resp.ok) {
      lastSettingsSynced = false;
      showToast("Monitoring alert thresholds updated.");
      await refreshStatus("settings-updated");
    }
  });

  elements.clearHistoryBtn.addEventListener("click", async () => {
    await fetch("/api/history", { method: "DELETE" });
    showToast("Cleared historical health-check log.");
    await refreshStatus("history-cleared");
  });

  elements.logLevelFilters.querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeLogLevel = btn.dataset.level;
      elements.logLevelFilters.querySelectorAll("button").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      renderLogsTable(cachedLogs);
    });
  });

  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const text = btn.dataset.copy || "";
      try {
        await navigator.clipboard.writeText(text);
        const old = btn.textContent;
        btn.textContent = "Copied!";
        window.setTimeout(() => {
          btn.textContent = old;
        }, 1400);
      } catch (_) {
        showToast("Clipboard unavailable — copy manually from code block.");
      }
    });
  });

  document.addEventListener("DOMContentLoaded", () => {
    applySavedTheme();
    refreshStatus("initial-load");
  });
})();
