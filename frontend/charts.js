/* Zero-dependency responsive SVG charts for MarginIQ */

window.MarginCharts = (() => {
  function fmtCompactINR(value) {
    const abs = Math.abs(value);
    const sign = value < 0 ? "-" : "";
    if (abs >= 1e7) return `${sign}₹${(abs / 1e7).toFixed(2)}Cr`;
    if (abs >= 1e5) return `${sign}₹${(abs / 1e5).toFixed(1)}L`;
    if (abs >= 1e3) return `${sign}₹${(abs / 1e3).toFixed(1)}k`;
    return `${sign}₹${Math.round(abs)}`;
  }

  function fmtINR(value) {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      maximumFractionDigits: 0,
    }).format(value);
  }

  function el(tag, attrs = {}, parent = null) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) {
      node.setAttribute(k, String(v));
    }
    if (parent) parent.appendChild(node);
    return node;
  }

  function attachTooltip(container) {
    let tip = container.querySelector(".chart-tooltip");
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "chart-tooltip";
      tip.hidden = true;
      container.appendChild(tip);
    }
    return {
      show(html, xPx, yPx) {
        tip.innerHTML = html;
        tip.style.left = `${Math.max(58, Math.min(container.clientWidth - 58, xPx))}px`;
        tip.style.top = `${Math.max(46, yPx)}px`;
        tip.hidden = false;
      },
      hide() {
        tip.hidden = true;
      },
    };
  }

  function clearHost(container) {
    container.innerHTML = "";
    return attachTooltip(container);
  }

  /* 1. 30-Day Revenue & Gross Profit Dual Line/Area Chart */
  function renderTrendChart(container, data) {
    const tip = clearHost(container);
    if (!data || !data.length) {
      container.innerHTML = `<div class="empty-state">No sales history available.</div>`;
      return;
    }

    const w = 640;
    const h = 250;
    const pad = { top: 18, right: 16, bottom: 32, left: 56 };
    const iw = w - pad.left - pad.right;
    const ih = h - pad.top - pad.bottom;

    const maxVal = Math.max(...data.map((d) => Math.max(d.revenue, d.profit))) * 1.12 || 1;
    const xAt = (i) => pad.left + (data.length === 1 ? iw / 2 : (i / (data.length - 1)) * iw);
    const yAt = (v) => pad.top + ih - (v / maxVal) * ih;

    const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": "30-day revenue and gross profit trend chart" });

    // Horizontal gridlines & labels
    for (let t = 0; t <= 4; t++) {
      const val = (maxVal / 4) * t;
      const y = yAt(val);
      el("line", {
        x1: pad.left,
        x2: w - pad.right,
        y1: y,
        y2: y,
        stroke: "var(--border)",
        "stroke-dasharray": t === 0 ? "none" : "3 3",
      }, svg);
      const label = el("text", {
        x: pad.left - 8,
        y: y + 4,
        "text-anchor": "end",
        fill: "var(--text-muted)",
        "font-size": "10.5",
      }, svg);
      label.textContent = fmtCompactINR(val);
    }

    // X-axis date ticks
    const stepIdx = Math.max(1, Math.floor((data.length - 1) / 5));
    for (let i = 0; i < data.length; i += stepIdx) {
      const d = data[i].date.slice(5);
      const lbl = el("text", {
        x: xAt(i),
        y: h - 10,
        "text-anchor": "middle",
        fill: "var(--text-muted)",
        "font-size": "10.5",
      }, svg);
      lbl.textContent = d;
    }

    const revLine = data.map((d, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(d.revenue).toFixed(1)}`).join(" ");
    const profLine = data.map((d, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(d.profit).toFixed(1)}`).join(" ");
    const profArea = `${profLine} L${xAt(data.length - 1).toFixed(1)},${yAt(0).toFixed(1)} L${xAt(0).toFixed(1)},${yAt(0).toFixed(1)} Z`;

    el("path", { d: profArea, fill: "var(--accent)", "fill-opacity": "0.14" }, svg);
    el("path", { d: revLine, fill: "none", stroke: "var(--info)", "stroke-width": "2.2", "stroke-linejoin": "round" }, svg);
    el("path", { d: profLine, fill: "none", stroke: "var(--accent)", "stroke-width": "2.5", "stroke-linejoin": "round" }, svg);

    const hoverLine = el("line", {
      y1: pad.top,
      y2: pad.top + ih,
      stroke: "var(--border-strong)",
      "stroke-dasharray": "3 3",
      visibility: "hidden",
    }, svg);
    const dotP = el("circle", { r: "4", fill: "var(--accent)", visibility: "hidden" }, svg);
    const dotR = el("circle", { r: "4", fill: "var(--info)", visibility: "hidden" }, svg);

    // Hit overlay
    const overlay = el("rect", {
      x: pad.left,
      y: pad.top,
      width: iw,
      height: ih,
      fill: "transparent",
      cursor: "crosshair",
    }, svg);

    overlay.addEventListener("pointermove", (ev) => {
      const rect = svg.getBoundingClientRect();
      const relX = ((ev.clientX - rect.left) / rect.width) * w;
      const ratio = Math.max(0, Math.min(1, (relX - pad.left) / iw));
      const idx = Math.round(ratio * (data.length - 1));
      const d = data[idx];
      const cx = xAt(idx);

      hoverLine.setAttribute("x1", cx);
      hoverLine.setAttribute("x2", cx);
      hoverLine.setAttribute("visibility", "visible");
      dotP.setAttribute("cx", cx);
      dotP.setAttribute("cy", yAt(d.profit));
      dotP.setAttribute("visibility", "visible");
      dotR.setAttribute("cx", cx);
      dotR.setAttribute("cy", yAt(d.revenue));
      dotR.setAttribute("visibility", "visible");

      const hostX = (cx / w) * rect.width;
      const hostY = (yAt(d.revenue) / h) * rect.height;
      tip.show(
        `<strong>${d.date}</strong><br>Revenue: ${fmtINR(d.revenue)}<br>Profit: ${fmtINR(d.profit)} (${d.margin_pct.toFixed(1)}%)`,
        hostX,
        hostY
      );
    });

    overlay.addEventListener("pointerleave", () => {
      hoverLine.setAttribute("visibility", "hidden");
      dotP.setAttribute("visibility", "hidden");
      dotR.setAttribute("visibility", "hidden");
      tip.hide();
    });

    container.prepend(svg);
  }

  /* 2. Category Margin % vs Target % Horizontal Bars */
  function renderCategoryChart(container, categories) {
    const tip = clearHost(container);
    if (!categories || !categories.length) {
      container.innerHTML = `<div class="empty-state">No category data available.</div>`;
      return;
    }

    const w = 480;
    const rowH = 42;
    const pad = { top: 14, right: 42, bottom: 26, left: 112 };
    const h = pad.top + pad.bottom + categories.length * rowH;
    const iw = w - pad.left - pad.right;
    const maxPct = Math.max(45, ...categories.flatMap((c) => [c.margin_pct, c.target_margin_pct])) * 1.12;
    const xAt = (pct) => pad.left + (pct / maxPct) * iw;

    const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": "Actual margin percentage versus target margin by category" });

    for (let t = 0; t <= 4; t++) {
      const val = (maxPct / 4) * t;
      const x = xAt(val);
      el("line", {
        x1: x,
        x2: x,
        y1: pad.top,
        y2: h - pad.bottom,
        stroke: "var(--border)",
        "stroke-dasharray": t === 0 ? "none" : "3 3",
      }, svg);
      const lbl = el("text", {
        x,
        y: h - 8,
        "text-anchor": "middle",
        fill: "var(--text-muted)",
        "font-size": "10",
      }, svg);
      lbl.textContent = `${val.toFixed(0)}%`;
    }

    categories.forEach((cat, idx) => {
      const cy = pad.top + idx * rowH + rowH / 2;
      const nameLbl = el("text", {
        x: pad.left - 10,
        y: cy + 4,
        "text-anchor": "end",
        fill: "var(--text-secondary)",
        "font-size": "11.5",
        "font-weight": "600",
      }, svg);
      nameLbl.textContent = cat.category;

      // Track
      el("rect", {
        x: pad.left,
        y: cy - 9,
        width: iw,
        height: 18,
        rx: 4,
        fill: "var(--bg-surface-alt)",
      }, svg);

      const barW = Math.max(4, xAt(cat.margin_pct) - pad.left);
      const onTarget = cat.margin_pct >= cat.target_margin_pct - 1.5;
      const bar = el("rect", {
        x: pad.left,
        y: cy - 9,
        width: barW,
        height: 18,
        rx: 4,
        fill: onTarget ? "var(--accent)" : "var(--warn)",
        cursor: "pointer",
      }, svg);

      // Target marker line
      const tx = xAt(cat.target_margin_pct);
      el("line", {
        x1: tx,
        x2: tx,
        y1: cy - 13,
        y2: cy + 13,
        stroke: "var(--text-primary)",
        "stroke-width": "2.2",
        "stroke-linecap": "round",
      }, svg);

      const valTxt = el("text", {
        x: Math.min(w - 4, Math.max(pad.left + barW, tx) + 7),
        y: cy + 4,
        fill: "var(--text-primary)",
        "font-size": "10.5",
        "font-weight": "700",
      }, svg);
      valTxt.textContent = `${cat.margin_pct.toFixed(1)}%`;

      bar.addEventListener("pointerenter", (ev) => {
        const rect = svg.getBoundingClientRect();
        tip.show(
          `<strong>${cat.category}</strong> (${cat.sku_count} SKUs)<br>Actual: ${cat.margin_pct.toFixed(1)}% · Target: ${cat.target_margin_pct.toFixed(1)}%<br>30d Profit: ${fmtINR(cat.profit_30d)}`,
          ev.clientX - rect.left,
          ((cy - 10) / h) * rect.height
        );
      });
      bar.addEventListener("pointerleave", () => tip.hide());
    });

    container.prepend(svg);
  }

  /* 3. Price Position vs Margin Matrix (Scatter Plot) */
  function renderOpportunityScatter(container, items, onSelectSku) {
    const tip = clearHost(container);
    if (!items || !items.length) {
      container.innerHTML = `<div class="empty-state">No SKU data available.</div>`;
      return;
    }

    const w = 600;
    const h = 260;
    const pad = { top: 18, right: 20, bottom: 38, left: 50 };
    const iw = w - pad.left - pad.right;
    const ih = h - pad.top - pad.bottom;

    const minX = -15;
    const maxX = 18;
    const minY = Math.min(5, ...items.map((d) => d.margin_pct)) - 3;
    const maxY = Math.max(45, ...items.map((d) => d.margin_pct)) + 4;
    const maxProfit = Math.max(...items.map((d) => Math.max(1, d.profit_30d)));

    const xAt = (v) => pad.left + ((Math.max(minX, Math.min(maxX, v)) - minX) / (maxX - minX)) * iw;
    const yAt = (v) => pad.top + ih - ((v - minY) / (maxY - minY)) * ih;

    const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": "Price gap versus gross margin matrix" });

    // Grid & zero line
    for (let yv = Math.ceil(minY / 10) * 10; yv <= maxY; yv += 10) {
      const y = yAt(yv);
      el("line", { x1: pad.left, x2: w - pad.right, y1: y, y2: y, stroke: "var(--border)", "stroke-dasharray": "3 3" }, svg);
      const t = el("text", { x: pad.left - 8, y: y + 4, "text-anchor": "end", fill: "var(--text-muted)", "font-size": "10.5" }, svg);
      t.textContent = `${yv}%`;
    }

    [-10, -5, 0, 5, 10, 15].forEach((xv) => {
      const x = xAt(xv);
      el("line", {
        x1: x,
        x2: x,
        y1: pad.top,
        y2: pad.top + ih,
        stroke: xv === 0 ? "var(--border-strong)" : "var(--border)",
        "stroke-dasharray": xv === 0 ? "4 3" : "2 4",
      }, svg);
      const t = el("text", { x, y: h - 20, "text-anchor": "middle", fill: "var(--text-muted)", "font-size": "10.5" }, svg);
      t.textContent = `${xv > 0 ? "+" : ""}${xv}%`;
    });

    const xCaption = el("text", { x: pad.left + iw / 2, y: h - 4, "text-anchor": "middle", fill: "var(--text-secondary)", "font-size": "10.5" }, svg);
    xCaption.textContent = "Gap vs. Competitor Median (← cheaper | pricier →)";

    const colorFor = (status) => {
      if (status === "margin_risk") return "var(--danger)";
      if (status === "undercut" || status === "overstock" || status === "low_stock") return "var(--warn)";
      return "var(--accent)";
    };

    items.forEach((d) => {
      const cx = xAt(d.competitor_gap_pct);
      const cy = yAt(d.margin_pct);
      const r = 5 + Math.sqrt(Math.max(0, d.profit_30d) / maxProfit) * 9;
      const circle = el("circle", {
        cx,
        cy,
        r: r.toFixed(1),
        fill: colorFor(d.health_status),
        "fill-opacity": "0.72",
        stroke: "var(--bg-surface)",
        "stroke-width": "1.5",
        cursor: "pointer",
      }, svg);

      circle.addEventListener("pointerenter", () => {
        const rect = svg.getBoundingClientRect();
        tip.show(
          `<strong>${d.sku} · ${d.name}</strong><br>Margin: ${d.margin_pct.toFixed(1)}% · Gap: ${d.competitor_gap_pct > 0 ? "+" : ""}${d.competitor_gap_pct.toFixed(1)}%<br>30d Profit: ${fmtINR(d.profit_30d)}`,
          (cx / w) * rect.width,
          (cy / h) * rect.height
        );
      });
      circle.addEventListener("pointerleave", () => tip.hide());
      circle.addEventListener("click", () => onSelectSku && onSelectSku(d.product_id));
    });

    container.prepend(svg);
  }

  /* 4. Interactive What-If Profit & Demand Elasticity Curve */
  function renderProfitCurveChart(container, simData) {
    const tip = clearHost(container);
    const curve = simData?.curve || [];
    if (!curve.length) {
      container.innerHTML = `<div class="empty-state">Select a SKU to render its profit curve.</div>`;
      return;
    }

    const w = 680;
    const h = 300;
    const pad = { top: 24, right: 24, bottom: 40, left: 62 };
    const iw = w - pad.left - pad.right;
    const ih = h - pad.top - pad.bottom;

    const minP = curve[0].price;
    const maxP = curve[curve.length - 1].price;
    const profits = curve.map((c) => c.profit);
    if (simData.selected) profits.push(simData.selected.profit);
    const minY = Math.min(0, Math.min(...profits)) * 1.08;
    const maxY = Math.max(100, Math.max(...profits)) * 1.16;

    const xAt = (p) => pad.left + ((p - minP) / Math.max(1, maxP - minP)) * iw;
    const yAt = (v) => pad.top + ih - ((v - minY) / Math.max(1, maxY - minY)) * ih;

    const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": "Projected gross profit across candidate prices" });

    // Horizontal grid
    for (let t = 0; t <= 4; t++) {
      const val = minY + ((maxY - minY) / 4) * t;
      const y = yAt(val);
      el("line", { x1: pad.left, x2: w - pad.right, y1: y, y2: y, stroke: "var(--border)", "stroke-dasharray": t === 0 ? "none" : "3 3" }, svg);
      const lbl = el("text", { x: pad.left - 8, y: y + 4, "text-anchor": "end", fill: "var(--text-muted)", "font-size": "10.5" }, svg);
      lbl.textContent = fmtCompactINR(val);
    }

    // X ticks
    for (let t = 0; t <= 5; t++) {
      const pv = minP + ((maxP - minP) / 5) * t;
      const x = xAt(pv);
      const lbl = el("text", { x, y: h - 18, "text-anchor": "middle", fill: "var(--text-muted)", "font-size": "10.5" }, svg);
      lbl.textContent = `₹${Math.round(pv).toLocaleString("en-IN")}`;
    }

    // Margin floor shading
    if (simData.floor_price > minP) {
      const fx = Math.min(w - pad.right, xAt(simData.floor_price));
      el("rect", {
        x: pad.left,
        y: pad.top,
        width: Math.max(0, fx - pad.left),
        height: ih,
        fill: "var(--danger)",
        "fill-opacity": "0.08",
      }, svg);
      el("line", {
        x1: fx,
        x2: fx,
        y1: pad.top,
        y2: pad.top + ih,
        stroke: "var(--danger)",
        "stroke-dasharray": "4 3",
        "stroke-width": "1.5",
      }, svg);
      const fLbl = el("text", { x: fx + 4, y: pad.top + 12, fill: "var(--danger)", "font-size": "10", "font-weight": "700" }, svg);
      fLbl.textContent = "Floor";
    }

    // Competitor median marker
    const compMed = simData.competitor?.shifted_median;
    if (compMed && compMed >= minP && compMed <= maxP) {
      const cx = xAt(compMed);
      el("line", {
        x1: cx,
        x2: cx,
        y1: pad.top,
        y2: pad.top + ih,
        stroke: "var(--warn)",
        "stroke-dasharray": "4 3",
        "stroke-width": "1.6",
      }, svg);
      const cLbl = el("text", { x: cx, y: pad.top - 7, "text-anchor": "middle", fill: "var(--warn)", "font-size": "10", "font-weight": "700" }, svg);
      cLbl.textContent = "Market";
    }

    // Profit curve & area
    const lineD = curve.map((c, i) => `${i === 0 ? "M" : "L"}${xAt(c.price).toFixed(1)},${yAt(c.profit).toFixed(1)}`).join(" ");
    const zeroY = yAt(Math.max(0, minY));
    const areaD = `${lineD} L${xAt(maxP).toFixed(1)},${zeroY.toFixed(1)} L${xAt(minP).toFixed(1)},${zeroY.toFixed(1)} Z`;
    el("path", { d: areaD, fill: "var(--accent)", "fill-opacity": "0.12" }, svg);
    el("path", { d: lineD, fill: "none", stroke: "var(--accent)", "stroke-width": "2.6", "stroke-linejoin": "round" }, svg);

    // Optimal recommendation marker
    if (simData.suggested) {
      const ox = xAt(Math.max(minP, Math.min(maxP, simData.suggested.price)));
      const oy = yAt(simData.suggested.profit);
      el("circle", { cx: ox, cy: oy, r: "5.5", fill: "var(--accent)", stroke: "var(--bg-surface)", "stroke-width": "2" }, svg);
    }

    // Selected slider marker
    if (simData.selected) {
      const sx = xAt(Math.max(minP, Math.min(maxP, simData.selected.price)));
      const sy = yAt(simData.selected.profit);
      el("line", { x1: sx, x2: sx, y1: pad.top, y2: pad.top + ih, stroke: "var(--info)", "stroke-width": "1.6", "stroke-opacity": "0.5" }, svg);
      el("circle", { cx: sx, cy: sy, r: "6.5", fill: "var(--info)", stroke: "var(--bg-surface)", "stroke-width": "2.2" }, svg);
    }

    // Hover crosshair
    const overlay = el("rect", { x: pad.left, y: pad.top, width: iw, height: ih, fill: "transparent", cursor: "crosshair" }, svg);
    overlay.addEventListener("pointermove", (ev) => {
      const rect = svg.getBoundingClientRect();
      const relX = ((ev.clientX - rect.left) / rect.width) * w;
      const ratio = Math.max(0, Math.min(1, (relX - pad.left) / iw));
      const idx = Math.round(ratio * (curve.length - 1));
      const pt = curve[idx];
      tip.show(
        `<strong>${fmtINR(pt.price)}</strong><br>Profit: ${fmtINR(pt.profit)} (${pt.margin_pct.toFixed(1)}%)<br>Est. units: ${Math.round(pt.units)}`,
        (xAt(pt.price) / w) * rect.width,
        (yAt(pt.profit) / h) * rect.height
      );
    });
    overlay.addEventListener("pointerleave", () => tip.hide());

    container.prepend(svg);
  }

  return {
    fmtINR,
    fmtCompactINR,
    renderTrendChart,
    renderCategoryChart,
    renderOpportunityScatter,
    renderProfitCurveChart,
  };
})();
