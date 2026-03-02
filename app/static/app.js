const runBtn = document.getElementById("runBtn");
const reportBtn = document.getElementById("reportBtn");
const fabricateBtn = document.getElementById("fabricateBtn");
const collabBtn = document.getElementById("collabBtn");
const fullflowBtn = document.getElementById("fullflowBtn");
const parseTextBtn = document.getElementById("parseTextBtn");

const fileInput = document.getElementById("csvFile");
const historyText = document.getElementById("historyText");
const summary = document.getElementById("summary");
const reportBox = document.getElementById("reportBox");
const detailAccordion = document.getElementById("detailAccordion");
const cityTbody = document.querySelector("#cityPreviewTable tbody");
const skuTbody = document.querySelector("#skuPreviewTable tbody");
const presetSelect = document.getElementById("presetSelect");
const applyPresetBtn = document.getElementById("applyPresetBtn");

const agentDefs = document.getElementById("agentDefs");
const agentFinal = document.getElementById("agentFinal");
const agentTrace = document.getElementById("agentTrace");

const kpiQuota = document.getElementById("kpiQuota");
const kpiProfit = document.getElementById("kpiProfit");
const kpiAction = document.getElementById("kpiAction");
const kpiCollab = document.getElementById("kpiCollab");
const badgePreset = document.getElementById("badgePreset");
const badgeCollab = document.getElementById("badgeCollab");

const cityTrendCanvas = document.getElementById("cityTrendChart");
const skuBarCanvas = document.getElementById("skuBarChart");

function pct(v) { return `${Number(v).toFixed(2)}%`; }
function n2(v) { return Number(v).toFixed(2); }
function setBtn(btn, text, disabled) { btn.disabled = disabled; btn.textContent = text; }

async function loadPresets() {
  const resp = await fetch("/api/config/presets");
  const data = await resp.json();
  presetSelect.innerHTML = "";
  (data.available || []).forEach((name) => {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    if (name === data.current) opt.selected = true;
    presetSelect.appendChild(opt);
  });
  badgePreset.textContent = `预设: ${data.current || "-"}`;
}

function detectInputSource() {
  const txt = (historyText?.value || "").trim();
  if (fileInput.files[0]) {
    const fd = new FormData();
    fd.append("file", fileInput.files[0]);
    return { kind: "file", fd };
  }
  if (txt) {
    return { kind: "text", payload: { text: txt } };
  }
  alert("请上传 CSV，或粘贴历史文本。");
  return null;
}

async function postBySource(source, fileApi, textApi) {
  if (source.kind === "file") {
    const resp = await fetch(fileApi, { method: "POST", body: source.fd });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "请求失败");
    return data;
  }
  const resp = await fetch(textApi, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(source.payload),
  });
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.detail || "请求失败");
  return data;
}

function drawLineChart(canvas, labels, values) {
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  ctx.strokeStyle = "rgba(103,208,255,0.2)";
  for (let i = 0; i < 5; i += 1) {
    const y = 20 + (h - 40) * (i / 4);
    ctx.beginPath(); ctx.moveTo(40, y); ctx.lineTo(w - 10, y); ctx.stroke();
  }
  if (!values.length) return;
  const min = Math.min(...values, 0), max = Math.max(...values, 1);
  const span = Math.max(max - min, 1e-6), sx = (w - 60) / Math.max(values.length - 1, 1);
  ctx.strokeStyle = "#67d0ff"; ctx.lineWidth = 2; ctx.beginPath();
  values.forEach((v, i) => {
    const x = 40 + i * sx;
    const y = 20 + ((max - v) / span) * (h - 40);
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  });
  ctx.stroke();
  ctx.fillStyle = "#2effbf";
  values.forEach((v, i) => {
    const x = 40 + i * sx;
    const y = 20 + ((max - v) / span) * (h - 40);
    ctx.beginPath(); ctx.arc(x, y, 3, 0, Math.PI * 2); ctx.fill();
  });
  ctx.fillStyle = "#9fd8eb"; ctx.font = "12px Rajdhani";
  labels.forEach((lb, i) => {
    const x = 40 + i * sx;
    ctx.fillText(String(lb).slice(0, 4), x - 12, h - 6);
  });
}

function drawBarChart(canvas, labels, values) {
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  if (!values.length) return;
  const max = Math.max(...values, 1e-6), bw = (w - 60) / values.length;
  values.forEach((v, i) => {
    const x = 40 + i * bw + 6;
    const barW = bw - 12;
    const barH = (v / max) * (h - 50);
    const y = h - 30 - barH;
    ctx.fillStyle = "rgba(50,255,191,0.75)";
    ctx.fillRect(x, y, barW, barH);
    ctx.fillStyle = "#9fd8eb";
    ctx.font = "12px Rajdhani";
    ctx.fillText(labels[i].slice(0, 4), x, h - 8);
  });
}

function renderRecommendation(data) {
  const assumptions = (data.assumptions || []).map((x) => `<li>${x}</li>`).join("");
  summary.innerHTML = `<p>生成时间: ${data.generated_at}</p><p>建议条数: ${data.total_rows}</p><p>省份: ${data.province}</p><ul>${assumptions}</ul>`;
  if (!detailAccordion) return;

  const rows = data.items || [];
  if (!rows.length) {
    detailAccordion.classList.add("muted");
    detailAccordion.textContent = "没有可展示的建议";
    return;
  }

  const groups = new Map();
  rows.forEach((row) => {
    const key = row.district_county || "未知区县";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  });

  detailAccordion.classList.remove("muted");
  detailAccordion.innerHTML = "";

  Array.from(groups.keys()).sort((a, b) => a.localeCompare(b, "zh-CN")).forEach((district) => {
    const list = groups.get(district);
    const avgMargin = list.reduce((s, x) => s + Number(x.expected_margin_rate || 0), 0) / Math.max(list.length, 1);

    const details = document.createElement("details");
    details.className = "acc-item";

    const summaryEl = document.createElement("summary");
    summaryEl.className = "acc-summary";
    summaryEl.innerHTML = `<span class="acc-title">${district}</span><span class="acc-meta">${list.length} 个品规 | 平均毛利率 ${pct(avgMargin * 100)}</span>`;
    details.appendChild(summaryEl);

    const content = document.createElement("div");
    content.className = "acc-content";

    const tableWrap = document.createElement("div");
    tableWrap.className = "table-wrap";

    const table = document.createElement("table");
    table.innerHTML = "<thead><tr><th>品规</th><th>建议配额</th><th>预计毛利率</th><th>置信度</th><th>策略标签</th><th>说明</th></tr></thead>";
    const tbody = document.createElement("tbody");

    list.forEach((row) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${row.cigarette_type}</td><td>${row.recommended_quota}</td><td>${pct(Number(row.expected_margin_rate || 0) * 100)}</td><td>${pct(Number(row.confidence || 0) * 100)}</td><td>${(row.strategy_tags || []).join(", ")}</td><td>${row.explanation || ""}</td>`;
      tbody.appendChild(tr);
    });

    table.appendChild(tbody);
    tableWrap.appendChild(table);
    content.appendChild(tableWrap);
    details.appendChild(content);
    detailAccordion.appendChild(details);
  });
}

function renderReport(report) {
  reportBox.innerHTML = `
    <p>生成时间: ${report.generated_at}</p>
    <p>配额变化: ${n2(report.summary.quota_change_pct)}%</p>
    <p>毛利变化: ${n2(report.summary.profit_change_pct)}%</p>
    <p><a href="${report.files.top10_by_county}" target="_blank">区县Top10</a></p>
    <p><a href="${report.files.sku_profit_delta}" target="_blank">品规毛利变化</a></p>
    <p><a href="${report.files.onepager_actions}" target="_blank">区县动作表</a></p>
    <p><a href="${report.files.city_summary}" target="_blank">地市汇总</a></p>
    <p><a href="${report.files.brief}" target="_blank">执行摘要</a></p>
    ${report.files.source_data ? `<p><a href="${report.files.source_data}" target="_blank">虚构源数据</a></p>` : ""}
  `;

  kpiQuota.textContent = `${n2(report.summary.quota_change_pct)}%`;
  kpiProfit.textContent = `${n2(report.summary.profit_change_pct)}%`;
  const actionMix = report.summary.action_mix || {};
  kpiAction.textContent = Object.keys(actionMix).map((k) => `${k}:${actionMix[k]}`).join(" | ") || "-";

  const cityRows = report.preview?.city_top || [];
  cityTbody.innerHTML = "";
  cityRows.forEach((x) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${x.city}</td><td>${x.action}</td><td>${n2(x.profit_delta_pct)}%</td><td>${n2(x.quota_change_pct)}%</td>`;
    cityTbody.appendChild(tr);
  });

  const skuRows = report.preview?.sku_top || [];
  skuTbody.innerHTML = "";
  skuRows.forEach((x) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${x.cigarette_type}</td><td>${n2(x.profit_delta)}</td><td>${n2(x.profit_delta_pct)}%</td><td>${n2(x.quota_change_pct)}%</td>`;
    skuTbody.appendChild(tr);
  });

  drawLineChart(cityTrendCanvas, cityRows.map((x) => x.city), cityRows.map((x) => Number(x.quota_change_pct)));
  drawBarChart(skuBarCanvas, skuRows.map((x) => x.cigarette_type), skuRows.map((x) => Number(x.profit_delta)));
}

function renderCollab(data) {
  kpiCollab.textContent = `完成 (${(data.traces || []).length}步)`;
  badgeCollab.textContent = "协同: 已完成";
  agentDefs.innerHTML = (data.agents || []).map((a) => `<p><b>${a.name}</b> (${a.id})：${a.goal}</p>`).join("");
  const fs = data.final_strategy || {};
  const renderList = (arr) => (arr || []).map((x) => `<li>${x}</li>`).join("");
  agentFinal.innerHTML = `<b>协同结论</b><p>周策略</p><ul>${renderList(fs.weekly_strategy)}</ul><p>配额规则</p><ul>${renderList(fs.allocation_rules)}</ul><p>政策动作</p><ul>${renderList(fs.policy_actions)}</ul><p>季节动作</p><ul>${renderList(fs.seasonal_actions)}</ul><p>风险</p><ul>${renderList(fs.risks)}</ul><p>KPI</p><ul>${renderList(fs.kpis)}</ul>`;
  agentTrace.innerHTML = "";
  (data.traces || []).forEach((t) => {
    const div = document.createElement("div");
    div.className = "trace-item";
    div.innerHTML = `<div class="trace-head"><span>${t.agent}</span><span>${t.time}</span></div><div>${String(t.content).replaceAll("\n", "<br/>")}</div>`;
    agentTrace.appendChild(div);
  });
}

async function doGenerateRecommendation(source) {
  const data = await postBySource(source, "/api/recommendations/upload", "/api/recommendations/text");
  renderRecommendation(data);
  return data;
}

async function runCollaboration(source) {
  badgeCollab.textContent = "协同: 运行中";
  kpiCollab.textContent = "运行中...";
  agentDefs.innerHTML = "<p>协同中，请等待约 10-40 秒...</p>";
  agentFinal.innerHTML = "<p>正在汇总智能体观点...</p>";
  agentTrace.innerHTML = "";
  const data = await postBySource(source, "/api/agents/collaboration", "/api/agents/collaboration/text");
  renderCollab(data);
  return data;
}

async function doGenerateReport(source, autoCollab) {
  const data = await postBySource(source, "/api/execution/report", "/api/execution/report/text");
  renderReport(data);
  if (autoCollab) await runCollaboration(source);
  return data;
}

applyPresetBtn.addEventListener("click", async () => {
  const selected = presetSelect.value;
  if (!selected) return;
  setBtn(applyPresetBtn, "应用中...", true);
  try {
    const resp = await fetch(`/api/config/preset/${encodeURIComponent(selected)}`, { method: "POST" });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "应用失败");
    await loadPresets();
  } catch (e) { alert(e.message); }
  finally { setBtn(applyPresetBtn, "应用预设", false); }
});

parseTextBtn.addEventListener("click", async () => {
  const txt = (historyText?.value || "").trim();
  if (!txt) { alert("请先粘贴文本。"); return; }
  setBtn(parseTextBtn, "解析中...", true);
  try {
    const resp = await fetch("/api/text/parse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: txt }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "文本解析失败");
    const notes = (data.notes || []).map((x) => `<li>${x}</li>`).join("");
    summary.innerHTML = `<p>文本解析成功：${data.rows} 行</p><p>字段: ${(data.columns || []).join(", ")}</p><ul>${notes}</ul>`;
  } catch (e) {
    alert(e.message);
  } finally {
    setBtn(parseTextBtn, "文本解析预览", false);
  }
});

runBtn.addEventListener("click", async () => {
  const source = detectInputSource(); if (!source) return;
  setBtn(runBtn, "生成中...", true);
  try { await doGenerateRecommendation(source); }
  catch (e) { alert(e.message); }
  finally { setBtn(runBtn, "1) 生成建议", false); }
});

reportBtn.addEventListener("click", async () => {
  const source = detectInputSource(); if (!source) return;
  setBtn(reportBtn, "生成中...", true);
  try { await doGenerateReport(source, true); }
  catch (e) {
    badgeCollab.textContent = "协同: 失败";
    kpiCollab.textContent = "失败";
    agentDefs.innerHTML = `<p>协同失败: ${e.message}</p>`;
    alert(e.message);
  } finally { setBtn(reportBtn, "2) 执行报告", false); }
});

collabBtn.addEventListener("click", async () => {
  const source = detectInputSource(); if (!source) return;
  setBtn(collabBtn, "协同中...", true);
  try { await runCollaboration(source); }
  catch (e) {
    badgeCollab.textContent = "协同: 失败";
    kpiCollab.textContent = "失败";
    agentDefs.innerHTML = `<p>协同失败: ${e.message}</p>`;
    agentFinal.innerHTML = "<p>未形成协同策略，请检查模型连通性后重试。</p>";
    alert(e.message);
  } finally { setBtn(collabBtn, "3) 智能体协同", false); }
});

fullflowBtn.addEventListener("click", async () => {
  const source = detectInputSource(); if (!source) return;
  setBtn(fullflowBtn, "全流程运行中...", true);
  try {
    await doGenerateRecommendation(source);
    await doGenerateReport(source, true);
  } catch (e) {
    alert(e.message);
  } finally {
    setBtn(fullflowBtn, "一键全流程", false);
  }
});

fabricateBtn.addEventListener("click", async () => {
  setBtn(fabricateBtn, "生成中...", true);
  try {
    const preset = presetSelect.value || "profit_first";
    const resp = await fetch(`/api/fabricate/report?weeks=30&seed=20260302&preset=${encodeURIComponent(preset)}`, { method: "POST" });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "虚构执行失败");
    renderReport(data);
    badgeCollab.textContent = "协同: 待运行";
    kpiCollab.textContent = "待运行";
    agentDefs.innerHTML = "<p>虚构报告已生成。若需协同轨迹，请上传CSV或粘贴文本后点“3) 智能体协同”。</p>";
  } catch (e) { alert(e.message); }
  finally { setBtn(fabricateBtn, "虚构数据演练", false); }
});

loadPresets().catch(console.error);
