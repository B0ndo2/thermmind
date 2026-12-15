import { LitElement, html, css } from "https://unpkg.com/lit-element@2.4.7/lit-element.js?module";

const CHART_URL = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js";
let chartLoaded = null;
const loadChart = () => chartLoaded || (chartLoaded = new Promise((res, rej) => {
  const s = document.createElement("script");
  s.src = CHART_URL; s.onload = res; s.onerror = rej;
  document.head.appendChild(s);
}));

class ThermMindPanel extends LitElement {
  static get properties() {
    return { hass: {}, _rooms: { type: Object } };
  }

  static get styles() {
    return css`
      :host { display: block; padding: 16px; background: var(--primary-background-color); }
      .room-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(460px, 1fr)); gap: 16px; }
      .room-card { background: var(--card-background-color); border-radius: 12px; padding: 16px; box-shadow: var(--ha-card-box-shadow); }
      .room-title { font-size: 1.25rem; font-weight: 500; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center; }
      .room-temp { font-size: 2rem; font-weight: 300; }
      .room-status { font-size: 0.9rem; color: var(--secondary-text-color); }
      .badge { display: inline-block; padding: 2px 8px; border-radius: 8px; font-size: 0.75rem; background: var(--primary-color); color: #fff; }
      .badge.idle { background: #607d8b; }
      .badge.heating { background: #f44336; }
      .badge.cooling { background: #00bcd4; }
      .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 12px 0; }
      .metric { background: rgba(0,0,0,0.04); border-radius: 8px; padding: 8px 12px; }
      .metric-label { font-size: 0.75rem; color: var(--secondary-text-color); }
      .metric-value { font-size: 1.25rem; font-weight: 500; }
      canvas { max-height: 180px; }
      .params { font-size: 0.8rem; color: var(--secondary-text-color); margin-top: 8px; display: flex; gap: 12px; flex-wrap: wrap; }
      .params span { background: rgba(0,0,0,0.05); padding: 2px 6px; border-radius: 4px; }
    `;
  }

  constructor() {
    super();
    this._rooms = {};
    this._charts = new Map();
    this._chartReady = false;
    loadChart().then(() => { this._chartReady = true; this._renderCharts(); });
  }

  set hass(hass) {
    this._hass = hass;
    this._discover();
    this.requestUpdate();
    if (this._chartReady) this._renderCharts();
  }
  get hass() { return this._hass; }

  _discover() {
    const rooms = {};
    for (const [eid, st] of Object.entries(this._hass.states)) {
      const m = eid.match(/^sensor\.(.+)_net_rate$/);
      if (!m) continue;
      const room = m[1];
      const p = (attr) => this._hass.states[`sensor.${room}_${attr}`];
      rooms[room] = {
        name: room.replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase()),
        net: parseFloat(st.state) || 0,
        t_in: parseFloat(st.attributes.t_in),
        t_out: parseFloat(st.attributes.t_out),
        action: st.attributes.action || "idle",
        target: st.attributes.target,
        target_time: st.attributes.target_time,
        a_pool: st.attributes.a_pool,
        b_heat: st.attributes.b_heat,
        b_cool: st.attributes.b_cool,
        n_updates: st.attributes.n_updates,
        heat_loss: parseFloat(p("heat_loss_rate")?.state) || 0,
        heat_gain: parseFloat(p("heat_gain_rate")?.state) || 0,
        cool_loss: parseFloat(p("cool_loss_rate")?.state) || 0,
        cool_gain: parseFloat(p("cool_gain_rate")?.state) || 0,
        mins_to_reach: p("minutes_to_reach")?.state,
        mins_to_target: p("mins_to_target")?.state,
        predicted: p("predicted_temp_at_target")?.state,
        recommended_start: p("recommended_start")?.state,
        temp: p("temperature")?.state,
      };
    }
    this._rooms = rooms;
  }

  _renderCharts() {
    for (const [room, r] of Object.entries(this._rooms)) {
      const canvas = this.shadowRoot.getElementById(`chart-${room}`);
      if (!canvas) continue;
      if (this._charts.has(room)) {
        const chart = this._charts.get(room);
        // Update the chart data from history via the recorder API
        this._updateChart(chart, room, r);
      } else {
        const ctx = canvas.getContext("2d");
        const chart = new Chart(ctx, {
          type: "line",
          data: { labels: [], datasets: [
            { label: "T in", borderColor: "#03a9f4", data: [], tension: 0.3, pointRadius: 0 },
            { label: "T out", borderColor: "#9e9e9e", data: [], tension: 0.3, pointRadius: 0, borderDash: [4, 4] },
            { label: "Predicted", borderColor: "#ff9800", data: [], tension: 0.3, pointRadius: 0, borderDash: [6, 4] },
          ]},
          options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { labels: { boxWidth: 10, font: { size: 10 } } } },
            scales: { y: { min: 14, max: 26 }, x: { display: false } },
          },
        });
        this._charts.set(room, chart);
        this._updateChart(chart, room, r);
      }
    }
  }

  async _updateChart(chart, room, r) {
    // Pull last 24 h of the temperature sensor from the recorder
    const end = new Date();
    const start = new Date(end.getTime() - 24 * 60 * 60 * 1000);
    try {
      const url = `/api/history/period/${start.toISOString()}?filter_entity_id=sensor.${room}_temperature&end_time=${end.toISOString()}`;
      const res = await fetch(url, {
        headers: { Authorization: `Bearer ${this._hass.auth.data.access_token}` },
      });
      const data = await res.json();
      if (!data?.[0]?.length) return;
      const tIn = data[0];
      chart.data.labels = tIn.map(s => new Date(s.last_changed).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
      chart.data.datasets[0].data = tIn.map(s => parseFloat(s.state));
      // Predict: last measured + current net * forward hours, clamped at target
      const last = parseFloat(tIn[tIn.length - 1].state);
      const pred = [];
      const steps = 24;
      for (let i = 0; i < steps; i++) {
        if (r.action === "heating") {
          pred.push(Math.min(r.target, last + r.net * (i + 1) * 0.25));
        } else {
          pred.push(last - r.heat_loss * (i + 1) * 0.25);
        }
      }
      chart.data.datasets[2].data = pred;
      chart.data.datasets[1].data = [];
      chart.update();
    } catch (e) {
      console.warn("chart update failed", e);
    }
  }

  render() {
    const roomKeys = Object.keys(this._rooms);
    return html`
      <div class="room-grid">
        ${roomKeys.length === 0
          ? html`<div class="room-card">No rooms found. Add a room in Settings → Devices & Services → ThermMind.</div>`
          : roomKeys.map(room => {
              const r = this._rooms[room];
              return html`
                <div class="room-card" id="card-${room}">
                  <div class="room-title">
                    <span>${r.name}</span>
                    <span class="badge ${r.action}">${r.action}</span>
                  </div>
                  <div class="room-temp">${r.temp ?? "—"} °C</div>
                  <div class="room-status">
                    Target ${r.target ?? "—"} °C
                    ${r.recommended_start ? html` · start at ${new Date(r.recommended_start).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"})}` : ""}
                  </div>

                  <div class="grid-2">
                    <div class="metric">
                      <div class="metric-label">Heat loss</div>
                      <div class="metric-value">${r.heat_loss.toFixed(2)} °C/h</div>
                    </div>
                    <div class="metric">
                      <div class="metric-label">Heat gain</div>
                      <div class="metric-value">${r.heat_gain.toFixed(2)} °C/h</div>
                    </div>
                    <div class="metric">
                      <div class="metric-label">Net rate</div>
                      <div class="metric-value">${r.net.toFixed(2)} °C/h</div>
                    </div>
                    <div class="metric">
                      <div class="metric-label">Predicted at target</div>
                      <div class="metric-value">${r.predicted ?? "—"} °C</div>
                    </div>
                  </div>

                  <canvas id="chart-${room}" height="180"></canvas>

                  <div class="params">
                    <span>a_pool ${r.a_pool?.toFixed(4)}</span>
                    <span>b_heat ${r.b_heat?.toFixed(2)}</span>
                    <span>b_cool ${r.b_cool?.toFixed(2)}</span>
                    <span>n ${r.n_updates}</span>
                    <span>t_out ${r.t_out?.toFixed(1)} °C</span>
                  </div>
                </div>
              `;
            })}
      </div>
    `;
  }
}
customElements.define("thermmind-panel", ThermMindPanel);