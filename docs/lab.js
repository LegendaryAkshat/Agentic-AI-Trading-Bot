"use strict";
const byId = id => document.getElementById(id);
const slider = byId("cost");
const canvas = byId("chart");
const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const utc = new Intl.DateTimeFormat("en", {
  timeZone: "UTC", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23"
});
let reports;
function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}
function chart(report) {
  const ctx = canvas.getContext("2d");
  const { width, height } = canvas.getBoundingClientRect();
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  ctx.scale(scale, scale);
  const values = report.equity_curve.map(q => Number(q.equity));
  const baseline = reports[0].equity_curve.map(q => Number(q.equity));
  const low = Math.floor(Math.min(...values, ...baseline)) - 1;
  const high = Math.ceil(Math.max(...values, ...baseline)) + 1;
  const times = report.equity_curve.map(q => Date.parse(q.time));
  const x = i => 58 + (width - 72) * (times[i] - times[0]) / (times.at(-1) - times[0]);
  const y = value => 18 + (height - 51) * (high - value) / (high - low);
  ctx.font = "12px system-ui";
  ctx.fillStyle = "#a9bad0";
  for (let i = 0; i < 5; i++) {
    const value = high - i * (high - low) / 4;
    const row = y(value);
    ctx.fillText("$" + value.toFixed(1), 0, row + 4);
    ctx.strokeStyle = "#2b3e56";
    ctx.beginPath(); ctx.moveTo(58, row); ctx.lineTo(width - 14, row); ctx.stroke();
  }
  for (const [series, color, dash] of [[baseline, "#93a7c1", [5,4]], [values, "#5eead4", []]]) {
    ctx.beginPath(); ctx.strokeStyle = color; ctx.lineWidth = 2.5; ctx.setLineDash(dash);
    series.forEach((value, i) => i ? ctx.lineTo(x(i), y(value)) : ctx.moveTo(x(i), y(value)));
    ctx.stroke();
  }
  for (const trade of report.trades) {
    const index = times.indexOf(Date.parse(trade.fill_time));
    const up = trade.side === "BUY" ? -1 : 1;
    const left = x(index), top = y(values[index]);
    ctx.fillStyle = up < 0 ? "#77b8ff" : "#ffae6d";
    ctx.beginPath(); ctx.moveTo(left, top + up * 7);
    ctx.lineTo(left - 6, top - up * 5); ctx.lineTo(left + 6, top - up * 5); ctx.fill();
  }
  ctx.fillStyle = "#a9bad0";
  ctx.fillText(utc.format(times[0]), 58, height - 8);
  ctx.textAlign = "right";
  ctx.fillText(utc.format(times.at(-1)) + " UTC", width - 14, height - 8);
}
function update() {
  const cost = Number(slider.value), report = reports[cost];
  byId("cost-value").value = cost + " bps";
  const metrics = [
    ["Ending equity", currency.format(report.equity)],
    ["Simulated return", report.return_pct.toFixed(2) + "%"],
    ["Max drawdown", report.max_drawdown_pct.toFixed(2) + "%"],
    ["Simulated fills", report.trades.length]
  ];
  byId("stats").replaceChildren(...metrics.map(([name, value]) => {
    const card = document.createElement("div");
    card.append(element("dt", name), element("dd", value));
    return card;
  }));
  byId("fills").replaceChildren(...report.trades.map(fill => {
    const row = document.createElement("tr");
    row.append(...[fill.side, fill.quantity, utc.format(Date.parse(fill.signal_time)),
      utc.format(Date.parse(fill.fill_time)), currency.format(fill.fill_price)].map(value => element("td", value)));
    return row;
  }));
  byId("status").textContent = currency.format(reports[0].equity - report.equity) + " less equity than the zero-cost replay.";
  chart(report);
}
fetch("replay.json").then(response => {
  if (!response.ok) throw Error("Sample data unavailable");
  return response.json();
}).then(data => {
  reports = data;
  slider.disabled = false;
  slider.addEventListener("input", update);
  new ResizeObserver(() => chart(reports[Number(slider.value)])).observe(canvas);
  update();
}).catch(() => { byId("status").textContent = "Could not load the sample replay. Refresh to try again."; });
