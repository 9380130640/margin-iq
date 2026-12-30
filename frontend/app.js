/* MarginIQ Client Application */

(() => {
  const { fmtINR, renderTrendChart, renderCategoryChart, renderOpportunityScatter, renderProfitCurveChart } =
    window.MarginCharts;

  const VIEW_META = {
    overview: {
      title: "Overview",
      subtitle: "Margin performance, risk signals, and profit lift opportunities",
    },
    queue: {
      title: "Approval Queue",
      subtitle: "Review, approve, override, or reject hybrid pricing recommendations",
    },
    catalog: {
      title: "Catalog & Market",
      subtitle: "Compare SKUs against costs, platform fees, stock cover, and competitors",
    },
    simulator: {
      title: "What-If Simulator",
      subtitle: "Stress-test selling prices along the demand elasticity curve before publishing",
    },
    audit: {
      title: "Audit Log",
      subtitle: "Traceable history of every approved or overridden price update",
    },
  };

  const SIGNAL_LABELS = {
    margin_floor: "Margin Floor",
    scarcity_lift: "Low-Stock Lift",
    clearance_markdown: "Clearance",
    competitor_undercut: "Undercut Defense",
    headroom_capture: "Headroom Lift",
    elasticity_opt: "Elasticity Opt.",
    optimal_hold: "Optimal Hold",
  };

  const STATUS_LABELS = {
    healthy: "Healthy",
    undercut: "Undercut",
    margin_risk: "Margin risk",
    low_stock: "Low stock",
    overstock: "Overstock",
  };

  const state = {
    activeView: "overview",
    strategy: "profit_max",
    recStatus: "pending",
    recSignal: "",
    catalogItems: [],
    recommendations: [],
    selectedSimProductId: null,
    simTimer: null,
    lastSimData: null,
  };

  const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  function escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function showToast(message, isError = false) {
    const container = $("#toast-container");
    const toast = document.createElement("div");
    toast.className = `toast${isError ? " is-error" : ""}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 3600);
  }

  function announce(message) {
    const status = $("#sr-status");
    if (status) status.textContent = message;
  }

  async function api(url, options = {}) {
    const res = await fetch(url, options);
    if (!res.ok) {
      let msg = `Request failed (${res.status})`;
      try {
        const body = await res.json();
        if (body.detail) msg = body.detail;
      } catch (_) {
        /* ignore */
      }
      throw new Error(msg);
    }
    return res.json();
  }

  /* Theme toggle following system-preserving two-state model */
  function initThemeToggle() {
    const meta = document.querySelector('meta[name="color-scheme"]');
    const btn = $("#theme-toggle-btn");
    const mql = window.matchMedia("(prefers-color-scheme: dark)");

    btn.addEventListener("click", () => {
      const sysScheme = mql.matches ? "dark" : "light";
      let stored = null;
      try {
        stored = localStorage.getItem("color-scheme");
      } catch (_) {
        stored = null;
      }
      const rendered = stored || sysScheme;
      const target = rendered === "dark" ? "light" : "dark";
      try {
        if (target === sysScheme) {
          localStorage.removeItem("color-scheme");
        } else {
          localStorage.setItem("color-scheme", target);
        }
      } catch (_) {
        /* ignore storage failure */
      }
      meta.content = target === sysScheme ? "light dark" : target;
    });

    window.addEventListener("storage", (ev) => {
      if (ev.key === "color-scheme") {
        meta.content = ev.newValue || "light dark";
      }
    });
  }

  /* Closedby="any" pointer fallback for Safari / older browsers */
  function initDialogFallbacks() {
    if (!("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (e, dialog) => {
        const r = dialog.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      for (const dialog of $$('dialog[closedby="any"]')) {
        let pressedOutside = false;
        dialog.addEventListener("pointerdown", (e) => {
          pressedOutside = outside(e, dialog);
        });
        dialog.addEventListener("pointerup", (e) => {
          if (pressedOutside && outside(e, dialog)) dialog.close();
        });
      }
    }
  }

  /* Navigation */
  function switchView(viewName) {
    if (!VIEW_META[viewName]) return;
    state.activeView = viewName;

    $$(".view").forEach((sec) => {
      const active = sec.id === `view-${viewName}`;
      sec.hidden = !active;
      sec.classList.toggle("is-active", active);
    });

    $$(".nav-item").forEach((btn) => {
      const active = btn.dataset.view === viewName;
      btn.classList.toggle("is-active", active);
      if (active) {
        btn.setAttribute("aria-current", "page");
      } else {
        btn.removeAttribute("aria-current");
      }
    });

    $("#page-title").textContent = VIEW_META[viewName].title;
    $("#page-subtitle").textContent = VIEW_META[viewName].subtitle;
    $("#sidebar").classList.remove("is-open");

    if (viewName === "overview") loadOverview();
    if (viewName === "queue") loadRecommendations();
    if (viewName === "catalog") loadCatalog();
    if (viewName === "simulator") loadSimulatorView();
    if (viewName === "audit") loadAuditLog();
  }

  /* Overview */
  async function loadOverview() {
    try {
      const data = await api("/api/overview");
      const k = data.kpis;
      $("#nav-pending-badge").textContent = String(k.pending_count);

      $("#overview-kpis").innerHTML = `
        <div class="kpi-card">
          <span class="kpi-label">30-Day Revenue</span>
          <span class="kpi-value">${fmtINR(k.revenue_30d)}</span>
          <span class="kpi-sub">${k.sku_count} active SKUs tracked</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">30-Day Gross Profit</span>
          <span class="kpi-value">${fmtINR(k.profit_30d)}</span>
          <span class="kpi-sub is-positive">${k.avg_margin_pct.toFixed(1)}% blended margin</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Pending Profit Lift</span>
          <span class="kpi-value text-positive">+${fmtINR(k.pending_profit_lift)}</span>
          <span class="kpi-sub">${k.pending_count} proposals awaiting review</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Pricing Risk Signals</span>
          <span class="kpi-value">${k.undercut_count + k.margin_risk_count}</span>
          <span class="kpi-sub">${k.undercut_count} undercut · ${k.low_stock_count} low stock · ${k.overstock_count} aging</span>
        </div>
      `;

      renderTrendChart($("#trend-chart"), data.daily_trend);
      renderCategoryChart($("#category-chart"), data.categories);
      renderOpportunityScatter($("#scatter-chart"), data.opportunities, (productId) => {
        state.selectedSimProductId = productId;
        switchView("simulator");
      });

      const topContainer = $("#overview-top-recs");
      if (!data.top_recommendations.length) {
        topContainer.innerHTML = `<div class="empty-state">Queue is clear. Run the pricing engine to refresh proposals.</div>`;
      } else {
        topContainer.innerHTML = data.top_recommendations
          .map((r) => {
            const lift = Number(r.expected_profit_delta);
            const cls = lift >= 0 ? "text-positive" : "text-warn";
            const sign = lift >= 0 ? "+" : "";
            return `
              <div class="mini-rec-row">
                <div>
                  <div class="mini-rec-name">${escapeHtml(r.name)}</div>
                  <div class="mini-rec-meta">${escapeHtml(r.sku)} · ${fmtINR(r.current_price)} → ${fmtINR(r.suggested_price)}</div>
                </div>
                <div class="mini-rec-lift ${cls}">${sign}${fmtINR(lift)}/mo</div>
              </div>
            `;
          })
          .join("");
      }
    } catch (err) {
      showToast(err.message, true);
    }
  }

  /* Approval Queue */
  async function loadRecommendations() {
    try {
      const qs = new URLSearchParams({ status: state.recStatus, signal: state.recSignal });
      const data = await api(`/api/recommendations?${qs.toString()}`);
      state.recommendations = data.items;
      const pendingCount = data.counts?.pending ?? 0;
      $("#nav-pending-badge").textContent = String(pendingCount);

      const posLift = data.items.reduce((sum, r) => sum + Math.max(0, Number(r.expected_profit_delta)), 0);
      const netLift = data.items.reduce((sum, r) => sum + Number(r.expected_profit_delta), 0);
      $("#queue-summary").innerHTML = `
        <span><strong>${data.total}</strong> recommendations shown</span>
        <span>Positive lift pool: <strong class="text-positive">+${fmtINR(posLift)}/mo</strong></span>
        <span>Net impact: <strong class="${netLift >= 0 ? "text-positive" : "text-warn"}">${netLift >= 0 ? "+" : ""}${fmtINR(netLift)}/mo</strong></span>
      `;

      const list = $("#queue-list");
      if (!data.items.length) {
        list.innerHTML = `<div class="empty-state">No recommendations match this filter. Try switching status or re-running the pricing engine.</div>`;
        return;
      }

      list.innerHTML = data.items
        .map((r) => {
          const lift = Number(r.expected_profit_delta);
          const pDeltaPct = ((r.suggested_price - r.current_price) / r.current_price) * 100;
          const mDelta = r.suggested_margin_pct - r.current_margin_pct;
          const confPct = Math.round(r.confidence * 100);
          const isPending = r.status === "pending";
          const signalText = SIGNAL_LABELS[r.signal_type] || r.signal_type;
          const statusClass = `badge-${r.status}`;

          return `
            <article class="rec-card">
              <div>
                <div class="rec-sku">${escapeHtml(r.sku)} · ${escapeHtml(r.category)}</div>
                <div class="rec-title">${escapeHtml(r.name)}</div>
                <span class="badge ${isPending ? "badge-info" : statusClass}">${escapeHtml(isPending ? signalText : r.status)}</span>
                <span class="badge badge-healthy">${confPct}% conf</span>
              </div>

              <div>
                <div class="metric-block-label">Price Move</div>
                <div class="metric-block-val">${fmtINR(r.current_price)} → ${fmtINR(r.suggested_price)}</div>
                <div class="metric-block-sub">${pDeltaPct >= 0 ? "+" : ""}${pDeltaPct.toFixed(1)}% · Floor ${fmtINR(r.min_allowed_price)}</div>
              </div>

              <div>
                <div class="metric-block-label">Margin Shift</div>
                <div class="metric-block-val">${r.current_margin_pct.toFixed(1)}% → ${r.suggested_margin_pct.toFixed(1)}%</div>
                <div class="metric-block-sub">${mDelta >= 0 ? "+" : ""}${mDelta.toFixed(1)} pts</div>
              </div>

              <div>
                <div class="metric-block-label">Est. 30d Profit</div>
                <div class="metric-block-val ${lift >= 0 ? "text-positive" : "text-warn"}">${lift >= 0 ? "+" : ""}${fmtINR(lift)}</div>
                <div class="metric-block-sub">e = ${Number(r.elasticity).toFixed(2)} (${escapeHtml(r.elasticity_source === "ols_sku" ? "OLS" : "Prior")})</div>
              </div>

              <div class="rec-actions">
                ${
                  isPending
                    ? `
                    <button type="button" class="btn btn-primary btn-sm" data-action="approve" data-id="${r.id}">Approve</button>
                    <button type="button" class="btn btn-secondary btn-sm" data-action="override" data-id="${r.id}">Override</button>
                    <button type="button" class="btn btn-danger-ghost btn-sm" data-action="reject" data-id="${r.id}">Reject</button>
                  `
                    : `<button type="button" class="btn btn-ghost btn-sm" data-action="simulate" data-product-id="${r.product_id}">Simulate</button>`
                }
              </div>

              <div class="rec-reason">
                <span>${escapeHtml(r.reason)}</span>
                <button type="button" class="btn btn-ghost btn-sm" data-action="simulate" data-product-id="${r.product_id}">Open curve</button>
              </div>
            </article>
          `;
        })
        .join("");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function decideRec(id, decision, overridePrice = null, note = null) {
    try {
      await api(`/api/recommendations/${id}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          decision,
          override_price: overridePrice,
          note: note || undefined,
        }),
      });
      showToast(`Recommendation ${decision}.`);
      loadRecommendations();
      loadOverviewBadge();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function loadOverviewBadge() {
    try {
      const data = await api("/api/overview");
      $("#nav-pending-badge").textContent = String(data.kpis.pending_count);
    } catch (_) {
      /* ignore */
    }
  }

  /* Sortable Catalog Table following Modern Web Guidance */
  function initSortableCatalogTable() {
    const table = $("#catalog-table");
    const tbody = $("#catalog-tbody");

    function reorder(rows) {
      for (const row of rows) {
        if (typeof tbody.moveBefore === "function") {
          tbody.moveBefore(row, null);
        } else {
          tbody.appendChild(row);
        }
      }
    }

    function sortBy(button) {
      const th = button.closest("th");
      const direction = th.getAttribute("aria-sort") === "ascending" ? "descending" : "ascending";
      for (const header of table.tHead.rows[0].cells) {
        header.removeAttribute("aria-sort");
      }
      th.setAttribute("aria-sort", direction);

      const index = th.cellIndex;
      const type = th.dataset.type || "text";
      const factor = direction === "ascending" ? 1 : -1;
      const valueOf = (row) => row.cells[index].dataset.value ?? row.cells[index].textContent.trim();

      const rows = [...tbody.rows].sort((a, b) =>
        factor * (type === "number" ? Number(valueOf(a)) - Number(valueOf(b)) : collator.compare(valueOf(a), valueOf(b)))
      );

      reorder(rows);
      announce(`Sorted by ${button.textContent.trim()}, ${direction}, ${rows.length} rows`);
    }

    table.addEventListener("command", (event) => {
      if (event.command === "--sort") sortBy(event.source);
    });

    if (!("commandForElement" in HTMLButtonElement.prototype)) {
      for (const button of table.tHead.querySelectorAll('button[command="--sort"]')) {
        button.addEventListener("click", () => sortBy(button));
      }
    }
  }

  async function loadCatalog() {
    try {
      const search = $("#catalog-search").value.trim();
      const category = $("#catalog-category-filter").value;
      const status = $("#catalog-status-filter").value;
      const qs = new URLSearchParams({ search, category, status });
      const data = await api(`/api/products?${qs.toString()}`);
      state.catalogItems = data.items;

      // Populate category filter once
      const catSelect = $("#catalog-category-filter");
      if (catSelect.options.length <= 1 && data.categories?.length) {
        data.categories.forEach((cat) => {
          const opt = document.createElement("option");
          opt.value = cat;
          opt.textContent = cat;
          catSelect.appendChild(opt);
        });
      }

      const tbody = $("#catalog-tbody");
      if (!data.items.length) {
        tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;padding:2rem;color:var(--text-muted);">No SKUs match your search criteria.</td></tr>`;
        return;
      }

      tbody.innerHTML = data.items
        .map((p) => {
          const gap = p.competitor_gap_pct;
          const gapDisplay = gap === null ? "—" : `${gap > 0 ? "+" : ""}${gap.toFixed(1)}%`;
          const gapCls = gap > 5 ? "text-warn" : gap < -4 ? "text-positive" : "text-muted";
          const dos = p.days_of_supply >= 999 ? "∞" : `${Math.round(p.days_of_supply)}d`;

          return `
            <tr>
              <th scope="row" data-value="${escapeHtml(p.name)}">
                ${escapeHtml(p.name)}
                <span class="cell-sub">${escapeHtml(p.sku)} · MRP ${fmtINR(p.mrp)}</span>
              </th>
              <td data-value="${escapeHtml(p.category)}">${escapeHtml(p.category)}</td>
              <td class="tabular" data-value="${p.effective_cost}">${fmtINR(p.effective_cost)}<span class="cell-sub">COGS ${fmtINR(p.cost_price)}</span></td>
              <td class="tabular" data-value="${p.current_price}"><strong>${fmtINR(p.current_price)}</strong><span class="cell-sub">Floor ${fmtINR(p.floor_price)}</span></td>
              <td class="tabular" data-value="${p.margin_pct}"><strong class="${p.margin_pct < p.min_margin_pct * 100 ? "text-negative" : ""}">${p.margin_pct.toFixed(1)}%</strong><span class="cell-sub">Target ${(p.target_margin_pct * 100).toFixed(0)}%</span></td>
              <td class="tabular ${gapCls}" data-value="${gap ?? 0}">${gapDisplay}<span class="cell-sub">${p.competitor_median ? `Med ${fmtINR(p.competitor_median)}` : "No quote"}</span></td>
              <td class="tabular" data-value="${p.days_of_supply}">${dos}<span class="cell-sub">${p.stock_qty} units</span></td>
              <td><span class="badge badge-${p.health_status}">${escapeHtml(STATUS_LABELS[p.health_status] || p.health_status)}</span></td>
              <td><button type="button" class="btn btn-secondary btn-sm" data-sim-id="${p.id}">Simulate</button></td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  /* What-If Simulator */
  async function loadSimulatorView() {
    try {
      const data = await api("/api/products");
      const items = data.items;
      state.catalogItems = items;

      const sel = $("#sim-product-select");
      sel.innerHTML = items
        .map((p) => `<option value="${p.id}">${escapeHtml(p.sku)} — ${escapeHtml(p.name)}</option>`)
        .join("");

      if (!state.selectedSimProductId || !items.some((i) => i.id === state.selectedSimProductId)) {
        state.selectedSimProductId = items[0]?.id ?? null;
      }
      if (state.selectedSimProductId) {
        sel.value = String(state.selectedSimProductId);
        await initSimProduct(state.selectedSimProductId);
      }
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function initSimProduct(productId) {
    state.selectedSimProductId = Number(productId);
    const prod = state.catalogItems.find((p) => p.id === state.selectedSimProductId);
    if (!prod) return;

    const slider = $("#sim-price-slider");
    const minSlider = Math.max(50, Math.floor(prod.cost_price * 1.05));
    const maxSlider = Math.ceil(prod.mrp);
    slider.min = String(minSlider);
    slider.max = String(maxSlider);
    slider.step = prod.mrp >= 2000 ? "10" : "5";
    slider.value = String(Math.round(prod.current_price));
    $("#sim-price-readout").textContent = fmtINR(prod.current_price);
    $("#sim-floor-label").textContent = `Floor: ${fmtINR(prod.floor_price)}`;
    $("#sim-mrp-label").textContent = `MRP: ${fmtINR(prod.mrp)}`;
    syncRangeProgress(slider);

    await runSimulation();
  }

  function syncRangeProgress(input) {
    if (!CSS.supports("accent-color", "auto")) {
      const pct = ((Number(input.value) - Number(input.min)) / Math.max(1, Number(input.max) - Number(input.min))) * 100;
      input.style.setProperty("--progress", `${pct}%`);
    }
  }

  async function runSimulation() {
    if (!state.selectedSimProductId) return;
    const price = Number($("#sim-price-slider").value);
    const horizon = Number($("#sim-horizon-select").value);
    const compShift = Number($("#sim-comp-shift").value);

    $("#sim-price-readout").textContent = fmtINR(price);
    $("#sim-comp-shift-readout").textContent = `${compShift > 0 ? "+" : ""}${compShift}%`;

    try {
      const data = await api("/api/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          product_id: state.selectedSimProductId,
          price,
          strategy: state.strategy,
          horizon_days: horizon,
          competitor_shift_pct: compShift,
        }),
      });
      state.lastSimData = data;
      const sel = data.selected;
      const pDelta = sel.profit_delta;
      const mDelta = sel.margin_delta_pts;

      $("#sim-kpis").innerHTML = `
        <div class="kpi-card">
          <span class="kpi-label">${horizon}d Projected Profit</span>
          <span class="kpi-value">${fmtINR(sel.profit)}</span>
          <span class="kpi-sub ${pDelta >= 0 ? "is-positive" : "is-negative"}">${pDelta >= 0 ? "+" : ""}${fmtINR(pDelta)} vs current</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Gross Margin</span>
          <span class="kpi-value">${sel.margin_pct.toFixed(1)}%</span>
          <span class="kpi-sub ${mDelta >= 0 ? "is-positive" : "is-negative"}">${mDelta >= 0 ? "+" : ""}${mDelta.toFixed(1)} pts</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Projected Units</span>
          <span class="kpi-value">${Math.round(sel.units)}</span>
          <span class="kpi-sub">${sel.daily_units.toFixed(1)}/day · ${sel.days_to_stockout >= 999 ? "∞" : `${Math.round(sel.days_to_stockout)}d`} cover</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Engine Optimal</span>
          <span class="kpi-value text-positive">${fmtINR(data.suggested.price)}</span>
          <span class="kpi-sub">${data.profit_delta >= 0 ? "+" : ""}${fmtINR(data.profit_delta)} lift</span>
        </div>
      `;

      $("#sim-floor-label").textContent = `Floor: ${fmtINR(data.floor_price)}`;
      $("#sim-mrp-label").textContent = `MRP: ${fmtINR(data.ceiling_price)}`;

      const warns = sel.warnings || [];
      $("#sim-warnings").innerHTML = warns.map((w) => `<div class="alert-note">${escapeHtml(w)}</div>`).join("");

      $("#sim-elasticity-meta").innerHTML = `
        <div><strong>Elasticity:</strong> ${data.elasticity.value.toFixed(2)} (${data.elasticity.source === "ols_sku" ? "SKU OLS regression" : "Category prior"})</div>
        <div><strong>Model fit:</strong> R² = ${data.elasticity.r_squared.toFixed(2)} across ${data.elasticity.sample_size} days</div>
        <div><strong>Confidence:</strong> ${Math.round(data.confidence * 100)}% · <strong>Signal:</strong> ${SIGNAL_LABELS[data.signal_type] || data.signal_type}</div>
        <div>${escapeHtml(data.reason)}</div>
      `;

      const compStrip = $("#sim-competitors");
      if (!data.competitors?.length) {
        compStrip.innerHTML = `<div class="text-muted">No competitor quotes recorded for this SKU.</div>`;
      } else {
        compStrip.innerHTML = data.competitors
          .map((c) => {
            const shifted = Number(c.price) * (1 + compShift / 100);
            const gap = ((price - shifted) / shifted) * 100;
            return `
              <div class="comp-chip">
                <div class="comp-name">${escapeHtml(c.competitor_name)} ${c.in_stock ? "" : "(OOS)"}</div>
                <div class="comp-price">${fmtINR(shifted)}</div>
                <div class="cell-sub ${gap > 3 ? "text-warn" : gap < -3 ? "text-positive" : ""}">You are ${gap >= 0 ? "+" : ""}${gap.toFixed(1)}% vs quote</div>
              </div>
            `;
          })
          .join("");
      }

      renderProfitCurveChart($("#sim-curve-chart"), data);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  /* Audit Log */
  async function loadAuditLog() {
    try {
      const data = await api("/api/audit-log");
      const tbody = $("#audit-tbody");
      if (!data.items.length) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:2rem;color:var(--text-muted);">No price changes logged yet.</td></tr>`;
        return;
      }

      tbody.innerHTML = data.items
        .map((row) => {
          const chg = Number(row.change_pct);
          return `
            <tr>
              <td class="tabular">${escapeHtml(row.changed_at)}</td>
              <th scope="row">${escapeHtml(row.product_name)}<span class="cell-sub">${escapeHtml(row.sku)}</span></th>
              <td class="tabular">${fmtINR(row.old_price)} → <strong>${fmtINR(row.new_price)}</strong><span class="cell-sub ${chg >= 0 ? "text-positive" : "text-warn"}">${chg >= 0 ? "+" : ""}${chg.toFixed(1)}%</span></td>
              <td class="tabular">${Number(row.old_margin_pct).toFixed(1)}% → ${Number(row.new_margin_pct).toFixed(1)}%</td>
              <td><span class="badge badge-${escapeHtml(row.action)}">${escapeHtml(row.action)}</span></td>
              <td>${escapeHtml(row.changed_by)}</td>
              <td>${escapeHtml(row.reason)}</td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  /* Event Bindings */
  function bindEvents() {
    $$(".nav-item").forEach((btn) => btn.addEventListener("click", () => switchView(btn.dataset.view)));
    $("#view-all-queue-btn").addEventListener("click", () => switchView("queue"));

    $("#open-sidebar-btn").addEventListener("click", () => $("#sidebar").classList.add("is-open"));
    $("#close-sidebar-btn").addEventListener("click", () => $("#sidebar").classList.remove("is-open"));

    $("#strategy-select").addEventListener("change", (ev) => {
      state.strategy = ev.target.value;
      if (state.activeView === "simulator") runSimulation();
    });

    $("#run-engine-btn").addEventListener("click", async () => {
      const btn = $("#run-engine-btn");
      btn.disabled = true;
      try {
        const res = await api("/api/recommendations/run", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ strategy: state.strategy }),
        });
        showToast(`${res.strategy_label}: ${res.recommendations_created} proposals (+${fmtINR(res.projected_profit_lift)}/mo lift).`);
        if (state.activeView === "queue") await loadRecommendations();
        else await loadOverview();
      } catch (err) {
        showToast(err.message, true);
      } finally {
        btn.disabled = false;
      }
    });

    $("#reset-demo-btn").addEventListener("click", async () => {
      try {
        await api("/api/reset-demo", { method: "POST" });
        showToast("Demo dataset reset to baseline.");
        switchView(state.activeView);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Approval queue filters & actions
    $$("[data-rec-status]").forEach((pill) => {
      pill.addEventListener("click", () => {
        state.recStatus = pill.dataset.recStatus;
        $$("[data-rec-status]").forEach((p) => {
          const active = p === pill;
          p.classList.toggle("is-active", active);
          p.setAttribute("aria-selected", String(active));
        });
        loadRecommendations();
      });
    });

    $("#rec-signal-filter").addEventListener("change", (ev) => {
      state.recSignal = ev.target.value;
      loadRecommendations();
    });

    $("#bulk-approve-safe-btn").addEventListener("click", async () => {
      const safeIds = state.recommendations
        .filter((r) => r.status === "pending" && Number(r.expected_profit_delta) > 0)
        .map((r) => r.id);
      if (!safeIds.length) {
        showToast("No pending positive-lift proposals to approve.");
        return;
      }
      try {
        const res = await api("/api/recommendations/bulk-decision", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ recommendation_ids: safeIds, decision: "approved" }),
        });
        showToast(`Approved ${res.processed} positive-lift price updates.`);
        loadRecommendations();
        loadOverviewBadge();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#queue-list").addEventListener("click", (ev) => {
      const btn = ev.target.closest("button[data-action]");
      if (!btn) return;
      const action = btn.dataset.action;
      if (action === "approve") decideRec(btn.dataset.id, "approved");
      if (action === "reject") decideRec(btn.dataset.id, "rejected");
      if (action === "simulate") {
        state.selectedSimProductId = Number(btn.dataset.productId);
        switchView("simulator");
      }
      if (action === "override") {
        const rec = state.recommendations.find((r) => String(r.id) === btn.dataset.id);
        if (!rec) return;
        $("#override-rec-id").value = String(rec.id);
        $("#override-product-summary").textContent = `${rec.sku} · ${rec.name} — Current ${fmtINR(rec.current_price)}, Engine suggests ${fmtINR(rec.suggested_price)}.`;
        $("#override-price-input").value = String(Math.round(rec.suggested_price));
        $("#override-bounds-hint").textContent = `Margin floor: ${fmtINR(rec.min_allowed_price)} · MRP cap: ${fmtINR(rec.max_allowed_price)}`;
        $("#override-note-input").value = "";
        $("#override-dialog").showModal();
      }
    });

    // Override modal
    const overrideDialog = $("#override-dialog");
    overrideDialog.addEventListener("close", () => {
      const rv = overrideDialog.returnValue;
      overrideDialog.returnValue = "";
      if (rv === "confirm") {
        const id = $("#override-rec-id").value;
        const price = Number($("#override-price-input").value);
        const note = $("#override-note-input").value.trim();
        if (price > 0) decideRec(id, "overridden", price, note);
      }
    });

    // Catalog filters & actions
    let searchTimer = null;
    $("#catalog-search").addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(loadCatalog, 160);
    });
    $("#catalog-category-filter").addEventListener("change", loadCatalog);
    $("#catalog-status-filter").addEventListener("change", loadCatalog);
    $("#catalog-tbody").addEventListener("click", (ev) => {
      const btn = ev.target.closest("button[data-sim-id]");
      if (!btn) return;
      state.selectedSimProductId = Number(btn.dataset.simId);
      switchView("simulator");
    });

    // Add SKU modal
    const addDialog = $("#add-sku-dialog");
    $("#add-sku-btn").addEventListener("click", () => addDialog.showModal());
    addDialog.addEventListener("close", async () => {
      const rv = addDialog.returnValue;
      addDialog.returnValue = "";
      if (rv !== "confirm") return;
      try {
        await api("/api/products", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            sku: $("#new-sku").value.trim(),
            name: $("#new-name").value.trim(),
            category: $("#new-category").value,
            cost_price: Number($("#new-cost").value),
            current_price: Number($("#new-price").value),
            mrp: Number($("#new-mrp").value),
            platform_fee_pct: Number($("#new-fee").value) / 100,
            shipping_cost: Number($("#new-ship").value),
            stock_qty: Number($("#new-stock").value),
          }),
        });
        $("#add-sku-form").reset();
        showToast("SKU added to catalog.");
        loadCatalog();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Import CSV modal
    const importDialog = $("#import-csv-dialog");
    $("#import-csv-btn").addEventListener("click", () => importDialog.showModal());
    importDialog.addEventListener("close", async () => {
      const rv = importDialog.returnValue;
      importDialog.returnValue = "";
      if (rv !== "confirm") return;
      const file = $("#csv-file-input").files[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("file", file);
      try {
        const res = await api("/api/products/import", { method: "POST", body: fd });
        showToast(`Imported: ${res.inserted} added, ${res.updated} updated.`);
        loadCatalog();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Simulator events
    $("#sim-product-select").addEventListener("change", (ev) => initSimProduct(ev.target.value));
    $("#sim-horizon-select").addEventListener("change", runSimulation);
    $("#sim-price-slider").addEventListener("input", (ev) => {
      syncRangeProgress(ev.target);
      $("#sim-price-readout").textContent = fmtINR(Number(ev.target.value));
      clearTimeout(state.simTimer);
      state.simTimer = setTimeout(runSimulation, 90);
    });
    $("#sim-comp-shift").addEventListener("input", (ev) => {
      syncRangeProgress(ev.target);
      clearTimeout(state.simTimer);
      state.simTimer = setTimeout(runSimulation, 110);
    });
    $("#sim-snap-optimal").addEventListener("click", () => {
      if (!state.lastSimData?.suggested) return;
      const slider = $("#sim-price-slider");
      slider.value = String(Math.round(state.lastSimData.suggested.price));
      syncRangeProgress(slider);
      runSimulation();
    });
    $("#sim-snap-current").addEventListener("click", () => {
      if (!state.lastSimData?.product) return;
      const slider = $("#sim-price-slider");
      slider.value = String(Math.round(state.lastSimData.product.current_price));
      syncRangeProgress(slider);
      runSimulation();
    });
    $("#sim-apply-price-btn").addEventListener("click", async () => {
      if (!state.lastSimData?.product) return;
      const prod = state.lastSimData.product;
      const targetPrice = Number($("#sim-price-slider").value);
      try {
        await api(`/api/products/${prod.id}/price`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            price: targetPrice,
            reason: `Applied from What-If Simulator (${state.strategy})`,
          }),
        });
        showToast(`Updated ${prod.sku} to ${fmtINR(targetPrice)}.`);
        await loadOverviewBadge();
        await loadSimulatorView();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  /* Boot */
  initThemeToggle();
  initDialogFallbacks();
  initSortableCatalogTable();
  bindEvents();
  loadOverview();
})();
