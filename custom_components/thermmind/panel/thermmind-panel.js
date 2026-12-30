class ThermMindPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._rooms = {};
    this._histories = {};
    this._histFetchPending = false;
    this._lastHistFetch = 0;
    this._hass = null;
  }

  set hass(hass) {
    this._hass = hass;
    this._discover();
    this._render();
    this._fetchHistories();
  }
  get hass() { return this._hass; }

  set narrow(value) {
    this._narrow = value;
    this._updateMenu();
  }

  _updateMenu() {
    if (!this._menuBtn) return;
    // Like built-in panels: only needed when the sidebar is not docked
    this._menuBtn.hidden = !(this._narrow || this._hass?.dockedSidebar === "always_hidden");
  }

  // Header and scroll area are built once, so updates never move the page
  _buildShell() {
    const root = this.shadowRoot;
    root.innerHTML = `<style>${this._style()}</style>
      <div class="header">
        <button class="menu-btn" aria-label="Open menu">☰</button>
        <span class="title">ThermMind</span>
      </div>
      <div class="content"></div>`;
    this._menuBtn = root.querySelector(".menu-btn");
    this._menuBtn.addEventListener("click", () => this._openMenu());
    this._content = root.querySelector(".content");
  }

  _discover() {
    if (!this._hass || !this._hass.states) return;
    const rooms = {};
    for (const [eid, st] of Object.entries(this._hass.states)) {
      const m = eid.match(/^sensor\.(.+)_net_rate$/);
      if (!m || st.attributes?.a_pool == null) continue;
      const room = m[1];
      const g = (attr) => this._hass.states[`sensor.${room}_${attr}`];
      const attr = (k) => (st.attributes && st.attributes[k] != null) ? st.attributes[k] : null;

      const tempSensorAttr = attr("temp_sensor");
      const fallbackTempEntity = g("temperature") ? `sensor.${room}_temperature` : null;

      rooms[room] = {
        name: room.replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase()),
        net: parseFloat(st.state) || 0,
        t_in: attr("t_in"),
        t_out: attr("t_out"),
        action: attr("action") || "idle",
        target: attr("target"),
        target_time: attr("target_time"),
        a_pool: attr("a_pool"),
        b_heat: attr("b_heat"),
        b_cool: attr("b_cool"),
        n_updates: attr("n_updates"),
        learning: (attr("n_loss") ?? 0) < 3 || (attr("n_heat") ?? 0) < 3,
        heat_loss: parseFloat(g("heat_loss_rate")?.state) || 0,
        heat_gain: parseFloat(g("heat_gain_rate")?.state) || 0,
        cool_loss: parseFloat(g("cool_loss_rate")?.state) || 0,
        cool_gain: parseFloat(g("cool_gain_rate")?.state) || 0,
        mins_to_reach: g("minutes_to_reach")?.state,
        mins_to_target: g("mins_to_target")?.state,
        predicted: g("predicted_temp_at_target")?.state,
        recommended_start: g("recommended_start")?.state,
        temp: attr("t_in"),
        temp_entity: tempSensorAttr || fallbackTempEntity,
      };
    }
    this._rooms = rooms;
  }

  _style() {
    return `
      :host { display: flex; flex-direction: column; height: 100vh; height: 100dvh; overflow: hidden; background: var(--primary-background-color, #111); color: var(--primary-text-color, #eee); font-family: var(--paper-font-body1_-_font-family, sans-serif); }
      .header { flex: none; box-sizing: content-box; display: flex; align-items: center; gap: 8px; height: var(--header-height, 56px); padding: env(safe-area-inset-top, 0px) 12px 0; background: var(--app-header-background-color, var(--primary-color, #03a9f4)); color: var(--app-header-text-color, #fff); border-bottom: var(--app-header-border-bottom, none); }
      .content { flex: 1; min-height: 0; overflow-y: auto; padding: 16px 16px calc(16px + env(safe-area-inset-bottom, 0px)); }
      .menu-btn[hidden] { display: none; }
      .menu-btn { background: none; border: none; font-size: 1.5rem; cursor: pointer; color: inherit; padding: 4px 10px; border-radius: 8px; }
      .menu-btn:hover { background: rgba(255,255,255,0.08); }
      .title { font-size: 1.2rem; font-weight: 500; }
      .room-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(460px, 100%), 1fr)); gap: 16px; }
      .room-card { background: var(--card-background-color, #1e1e1e); border-radius: 12px; padding: 16px; box-shadow: var(--ha-card-box-shadow, 0 2px 6px rgba(0,0,0,0.3)); }
      .room-title { font-size: 1.25rem; font-weight: 500; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center; }
      .room-temp { font-size: 2rem; font-weight: 300; }
      .room-status { font-size: 0.9rem; color: var(--secondary-text-color, #aaa); }
      .badge { display: inline-block; padding: 2px 8px; border-radius: 8px; font-size: 0.75rem; background: var(--primary-color, #03a9f4); color: #fff; text-transform: capitalize; }
      .badge.idle { background: #607d8b; }
      .badge.heating { background: #f44336; }
      .badge.cooling { background: #00bcd4; }
      .badge.learning { background: #ef6c00; }
      .badge.learned { background: #2e7d32; }
      .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 12px 0; }
      .metric { background: rgba(128,128,128,0.12); border-radius: 8px; padding: 8px 12px; }
      .metric-label { font-size: 0.75rem; color: var(--secondary-text-color, #aaa); }
      .metric-value { font-size: 1.25rem; font-weight: 500; }
      canvas { width: 100%; height: 180px; display: block; background: rgba(128,128,128,0.08); border-radius: 8px; }
      .params { font-size: 0.8rem; color: var(--secondary-text-color, #aaa); margin-top: 8px; display: flex; gap: 12px; flex-wrap: wrap; }
      .params span { background: rgba(128,128,128,0.15); padding: 2px 6px; border-radius: 4px; }
      .empty { padding: 24px; text-align: center; color: var(--secondary-text-color, #aaa); }
    `;
  }

  _openMenu() {
    this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true }));
  }

  connectedCallback() {
    this._resize = new ResizeObserver(() => this._drawAllCharts());
    this._resize.observe(this);
  }

  disconnectedCallback() {
    this._resize?.disconnect();
  }

  _render() {
    const root = this.shadowRoot;
    if (!root) return;
    if (!this._content) this._buildShell();
    this._updateMenu();
    const snapshot = JSON.stringify(this._rooms);
    if (snapshot === this._snapshot) return;
    this._snapshot = snapshot;
    const keys = Object.keys(this._rooms);
    if (keys.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = "No ThermMind rooms found. Add a room under Settings → Devices & Services → ThermMind.";
      this._content.replaceChildren(empty);
      return;
    }

    const grid = document.createElement("div");
    grid.className = "room-grid";

    for (const room of keys) {
      const r = this._rooms[room];
      const card = document.createElement("div");
      card.className = "room-card";

      const roomTitle = document.createElement("div");
      roomTitle.className = "room-title";
      const name = document.createElement("span");
      name.textContent = r.name;
      const badge = document.createElement("span");
      badge.className = `badge ${r.action}`;
      badge.textContent = r.action;
      roomTitle.appendChild(name);
      roomTitle.appendChild(badge);
      const learnBadge = document.createElement("span");
      learnBadge.className = `badge ${r.learning ? "learning" : "learned"}`;
      learnBadge.textContent = r.learning ? "learning…" : "learned";
      learnBadge.title = `${r.n_updates ?? 0} updates`;
      roomTitle.appendChild(learnBadge);

      const temp = document.createElement("div");
      temp.className = "room-temp";
      const tempVal = r.temp != null ? Number(r.temp).toFixed(1) : "—";
      temp.textContent = `${tempVal} °C`;

      const status = document.createElement("div");
      status.className = "room-status";
      const targetVal = r.target != null ? Number(r.target).toFixed(1) : "—";
      let startTxt = "—";
      if (r.recommended_start && r.recommended_start !== "unknown" && r.recommended_start !== "None") {
        const startDate = new Date(r.recommended_start);
        if (!isNaN(startDate.getTime())) {
          // Only show if the recommended start is in the past by <= 2 hours or in the future
          const now = new Date();
          const diffMin = (startDate.getTime() - now.getTime()) / 60000;
          if (diffMin > -120) {
            startTxt = startDate.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
          }
        }
      }
      status.textContent = `Target ${targetVal} °C · start at ${startTxt}`;

      const metrics = document.createElement("div");
      metrics.className = "grid-2";
      const addMetric = (label, value, hint) => {
        const m = document.createElement("div");
        m.className = "metric";
        if (hint) m.title = hint;
        const l = document.createElement("div");
        l.className = "metric-label";
        l.textContent = label;
        const v = document.createElement("div");
        v.className = "metric-value";
        v.textContent = value;
        m.appendChild(l);
        m.appendChild(v);
        metrics.appendChild(m);
      };
      addMetric("Heat loss", `${r.heat_loss.toFixed(2)} °C/h`);
      addMetric("Heat gain", `${r.heat_gain.toFixed(2)} °C/h`);
      addMetric("Net rate", `${r.net.toFixed(2)} °C/h`);
      const predVal = r.predicted != null ? `${Number(r.predicted).toFixed(1)} °C` : "—";
      addMetric(
        "Predicted at target time",
        predVal,
        "Estimate if the current heating or cooling state continues"
      );

      const canvas = document.createElement("canvas");
      canvas.id = `chart-${room}`;

      const params = document.createElement("div");
      params.className = "params";
      const addParam = (text) => {
        const s = document.createElement("span");
        s.textContent = text;
        params.appendChild(s);
      };
      addParam(`a_pool ${r.a_pool != null ? Number(r.a_pool).toFixed(4) : "—"}`);
      addParam(`b_heat ${r.b_heat != null ? Number(r.b_heat).toFixed(2) : "—"}`);
      addParam(`b_cool ${r.b_cool != null ? Number(r.b_cool).toFixed(2) : "—"}`);
      addParam(`n ${r.n_updates ?? 0}`);
      addParam(`t_out ${r.t_out != null ? Number(r.t_out).toFixed(1) : "—"} °C`);

      card.appendChild(roomTitle);
      card.appendChild(temp);
      card.appendChild(status);
      card.appendChild(metrics);
      card.appendChild(canvas);
      card.appendChild(params);
      grid.appendChild(card);
    }

    this._content.replaceChildren(grid);
    this._drawAllCharts();
  }

  async _fetchHistories() {
    if (this._histFetchPending || !this._hass) return;
    const now = Date.now();
    if (now - this._lastHistFetch < 60000) return;
    this._histFetchPending = true;
    this._lastHistFetch = now;
    try {
      for (const room of Object.keys(this._rooms)) {
        const r = this._rooms[room];
        if (!r.temp_entity) continue;
        const end = new Date();
        const start = new Date(end.getTime() - 24 * 60 * 60 * 1000);
        try {
          const res = await this._hass.callWS({
            type: "history/history_during_period",
            start_time: start.toISOString(),
            end_time: end.toISOString(),
            entity_ids: [r.temp_entity],
            minimal_response: true,
            no_attributes: true,
          });
          const series = res?.[r.temp_entity] || [];
          this._histories[room] = series
            .map(p => ({ t: new Date(p.lu * 1000), v: parseFloat(p.s) }))
            .filter(p => !isNaN(p.v));
        } catch (e) {
          console.warn("history fetch failed", room, e);
        }
      }
      this._drawAllCharts();
    } finally {
      this._histFetchPending = false;
    }
  }

  _drawAllCharts() {
    for (const room of Object.keys(this._rooms)) {
      const canvas = this.shadowRoot.getElementById(`chart-${room}`);
      const hist = this._histories[room];
      if (!canvas || !hist || hist.length < 1) continue;
      const r = this._rooms[room];
      const dpr = window.devicePixelRatio || 1;
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      if (w === 0 || h === 0) continue;
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      const ctx = canvas.getContext("2d");
      ctx.scale(dpr, dpr);
      ctx.clearRect(0, 0, w, h);

      const left = 36, right = 12, top = 24, bottom = 20;
      const now = Date.now();
      const t0 = now - 24 * 3600 * 1000;
      // History only records changes: hold the last value up to now
      const points = hist.map(p => ({ t: Math.max(p.t.getTime(), t0), v: p.v }));
      points.push({ t: now, v: points[points.length - 1].v });
      const target = parseFloat(r.target);
      const values = points.map(p => p.v);
      if (!isNaN(target)) values.push(target);
      const minT = Math.min(...values) - 0.5;
      const maxT = Math.max(...values) + 0.5;
      const x = (t) => left + (w - left - right) * ((t - t0) / (now - t0));
      const y = (v) => h - bottom - (h - top - bottom) * ((v - minT) / (maxT - minT));
      const textColor = getComputedStyle(this).getPropertyValue("--secondary-text-color").trim() || "#888";
      const line = (x1, y1, x2, y2, color, dash = []) => {
        ctx.strokeStyle = color;
        ctx.setLineDash(dash);
        ctx.beginPath();
        ctx.moveTo(x1, y1);
        ctx.lineTo(x2, y2);
        ctx.stroke();
        ctx.setLineDash([]);
      };
      ctx.font = "10px sans-serif";
      ctx.fillStyle = textColor;
      ctx.lineWidth = 1;

      // y-axis
      ctx.textAlign = "left";
      for (let i = 0; i <= 4; i++) {
        const v = minT + (maxT - minT) * (i / 4);
        line(left, y(v), w - right, y(v), "rgba(128,128,128,0.3)");
        ctx.fillText(`${v.toFixed(1)}°`, 4, y(v) + 3);
      }

      // x-axis: clock time every 6 hours
      ctx.textAlign = "center";
      const tick = new Date(t0);
      tick.setHours(Math.ceil((tick.getHours() + 1) / 6) * 6, 0, 0, 0);
      for (; tick.getTime() <= now; tick.setHours(tick.getHours() + 6)) {
        const px = x(tick.getTime());
        line(px, top, px, h - bottom, "rgba(128,128,128,0.2)");
        const label = tick.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
        ctx.fillText(label, Math.min(Math.max(px, left), w - 20), h - 6);
      }

      ctx.lineWidth = 2;
      ctx.strokeStyle = "#03a9f4";
      ctx.beginPath();
      points.forEach((p, i) => {
        if (i === 0) ctx.moveTo(x(p.t), y(p.v));
        else ctx.lineTo(x(p.t), y(p.v));
      });
      ctx.stroke();
      if (!isNaN(target)) line(left, y(target), w - right, y(target), "#f44336", [4, 4]);

      // legend
      ctx.textAlign = "left";
      line(left, 10, left + 16, 10, "#03a9f4");
      ctx.fillText("Room temperature", left + 22, 13);
      if (!isNaN(target)) {
        line(left + 130, 10, left + 146, 10, "#f44336", [4, 4]);
        ctx.fillText("Target", left + 152, 13);
      }
    }
  }
}

if (!customElements.get("thermmind-panel")) {
  customElements.define("thermmind-panel", ThermMindPanel);
}