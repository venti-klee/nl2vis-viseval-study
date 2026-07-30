"use client";

import { useEffect, useMemo, useState } from "react";
import fullData from "./data/viseval-full.json";

type FullCase = (typeof fullData.cases)[number];
type VerdictFilter = "all" | "pass" | "fail" | "silent";

const stateLabels: Record<string, string> = {
  spec_generated: "已生成 Spec",
  refused: "模型拒答",
  parse_failed: "JSON 解析失败",
  api_failed: "API 失败",
  missing_spec: "缺少 Spec",
};

function Check({ label, value }: { label: string; value: boolean | null }) {
  const tone = value === true ? "ok" : value === false ? "bad" : "skip";
  return (
    <span className={`full-check ${tone}`}>
      <b>{value === true ? "✓" : value === false ? "×" : "—"}</b>{label}
    </span>
  );
}

function pct(value: number, total = fullData.metadata.total) {
  return `${(value * 100 / total).toFixed(1)}%`;
}

export default function FullBenchmarkView({ onBack }: { onBack: () => void }) {
  const [search, setSearch] = useState("");
  const [stratum, setStratum] = useState("all");
  const [hardness, setHardness] = useState("all");
  const [verdict, setVerdict] = useState<VerdictFilter>("all");
  const [selectedId, setSelectedId] = useState(fullData.cases[0].id);
  const [page, setPage] = useState(1);
  const pageSize = 50;
  const report = fullData.finalReport;

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return fullData.cases.filter((item) => {
      const silent = item.nonemptyRender === true && item.legalityPass !== true;
      const matchesVerdict =
        verdict === "all" ||
        (verdict === "pass" && item.legalityPass === true) ||
        (verdict === "fail" && item.legalityPass !== true) ||
        (verdict === "silent" && silent);
      return (
        (!needle || item.id.toLowerCase().includes(needle) || item.query.toLowerCase().includes(needle)) &&
        (stratum === "all" || item.stratum === stratum) &&
        (hardness === "all" || item.hardness === hardness) &&
        matchesVerdict
      );
    });
  }, [search, stratum, hardness, verdict]);

  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(page, pageCount);
  const visible = filtered.slice((safePage - 1) * pageSize, safePage * pageSize);
  useEffect(() => {
    if (filtered.length > 0 && !filtered.some((item) => item.id === selectedId)) {
      setSelectedId(filtered[0].id);
    }
  }, [filtered, selectedId]);
  const selected =
    fullData.cases.find((item) => item.id === selectedId) ??
    visible[0] ??
    fullData.cases[0];
  const silent = selected.nonemptyRender === true && selected.legalityPass !== true;

  const resetPage = () => setPage(1);

  return (
    <main className="full-benchmark">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">N∿V</span>
          <div><strong>VisEval Full Benchmark</strong><small>2,524 条公开基准完整实验</small></div>
        </div>
        <div className="top-actions">
          <span className="full-source">官方提交 e31f904b</span>
          <button className="primary-button" onClick={onBack}>返回人工审核台</button>
        </div>
      </header>

      <section className="full-hero">
        <div>
          <span className="eyebrow">DEEPSEEK-V4-FLASH · SAMPLE ROWS · 2026-07-30</span>
          <h1>完整 VisEval，不再用 20 条样例代替总体。</h1>
          <p>全部 2,524 个 NL–VIS 配对；图表类型与数据复用官方检查，排序使用 Vega 可见 mark 屏幕顺序适配器。</p>
        </div>
        <div className="full-metrics">
          <article><strong>907</strong><span>Legality 通过</span><small>{pct(907)} · 类型 + 数据 + 排序</small></article>
          <article><strong>1,558</strong><span>严格技术通过</span><small>{pct(1558)} · Schema/编译/渲染/非空</small></article>
          <article><strong>794</strong><span>静默错误候选</span><small>有图但 legality 失败</small></article>
          <article className="danger"><strong>12 / 936</strong><span>多表 Legality</span><small>1.3% · 主要瓶颈</small></article>
        </div>
      </section>

      <section className="full-method">
        <div><b>输入条件</b><span>字段信息 + 每个相关表前 10 行</span></div>
        <div><b>输出状态</b><span>1,807 spec · 621 拒答 · 92 解析失败 · 4 API 失败</span></div>
        <div><b>执行证据</b><span>1,584 Schema · 1,740 编译 · 1,705 渲染 · 1,701 非空</span></div>
        <div><b>实验事故披露</b><span>1,499 次重复调用已按最早响应去重，不进入指标</span></div>
      </section>

      <section className="full-controls">
        <input
          value={search}
          onChange={(event) => { setSearch(event.target.value); resetPage(); }}
          placeholder="搜索样例 ID 或自然语言问题"
        />
        <select value={stratum} onChange={(event) => { setStratum(event.target.value); resetPage(); }}>
          <option value="all">全部表类型</option>
          <option value="single_table">单表</option>
          <option value="multiple_table">多表</option>
        </select>
        <select value={hardness} onChange={(event) => { setHardness(event.target.value); resetPage(); }}>
          <option value="all">全部难度</option>
          {["Easy", "Medium", "Hard", "Extra Hard"].map((value) => <option key={value}>{value}</option>)}
        </select>
        <div className="full-segments">
          {([
            ["all", "全部"],
            ["pass", "Legality 通过"],
            ["fail", "失败"],
            ["silent", "静默错误"],
          ] as const).map(([value, label]) => (
            <button key={value} className={verdict === value ? "active" : ""} onClick={() => { setVerdict(value); resetPage(); }}>
              {label}
            </button>
          ))}
        </div>
      </section>

      <section className="full-workspace">
        <aside className="full-list">
          <div className="full-list-head">
            <b>{filtered.length.toLocaleString()} / 2,524</b>
            <span>第 {safePage} / {pageCount} 页</span>
          </div>
          <div className="full-list-scroll">
            {visible.map((item) => {
              const isSilent = item.nonemptyRender === true && item.legalityPass !== true;
              return (
                <button key={item.id} className={selected.id === item.id ? "selected" : ""} onClick={() => setSelectedId(item.id)}>
                  <div><code>{item.id}</code><span className={item.legalityPass ? "pass" : "fail"}>{item.legalityPass ? "通过" : "失败"}</span></div>
                  <p>{item.query}</p>
                  <small>{item.stratum === "single_table" ? "单表" : "多表"} · {item.hardness} · {item.chartType}{isSilent ? " · 静默错误" : ""}</small>
                </button>
              );
            })}
          </div>
          <div className="full-pagination">
            <button disabled={safePage <= 1} onClick={() => setPage(safePage - 1)}>上一页</button>
            <span>{(safePage - 1) * pageSize + 1}–{Math.min(safePage * pageSize, filtered.length)}</span>
            <button disabled={safePage >= pageCount} onClick={() => setPage(safePage + 1)}>下一页</button>
          </div>
        </aside>

        <article className="full-detail">
          <div className="full-detail-head">
            <div>
              <div className="full-id-row">
                <code>{selected.id}</code>
                <span>{selected.stratum === "single_table" ? "单表" : "多表"}</span>
                <span>{selected.hardness}</span>
                <strong className={selected.legalityPass ? "pass" : "fail"}>{selected.legalityPass ? "Legality 通过" : "Legality 失败"}</strong>
                {silent && <strong className="silent">静默错误候选</strong>}
                {selected.benchmarkRisk && <strong className="risk">基准风险</strong>}
              </div>
              <h2>{selected.query}</h2>
            </div>
            <div className="full-model-card">
              <span>deepseek-v4-flash</span>
              <b>{selected.latency?.toFixed(2) ?? "—"}s</b>
              <small>{selected.tokens?.toLocaleString() ?? "—"} tokens</small>
            </div>
          </div>

          <div className="full-checks">
            <Check label="Schema" value={selected.schemaPass} />
            <Check label="Compile" value={selected.compilePass} />
            <Check label="Render" value={selected.renderPass} />
            <Check label="Non-empty" value={selected.nonemptyRender} />
            <Check label="Chart type" value={selected.chartTypePass} />
            <Check label="Data" value={selected.dataPass} />
            <Check label="Order" value={selected.orderPass} />
          </div>

          <div className="full-output-grid">
            <section className="full-card">
              <header><div><span className="eyebrow">RENDERED OUTPUT</span><h3>模型实际图表</h3></div><b>{stateLabels[selected.outputState] ?? selected.outputState}</b></header>
              <div className="full-chart">
                {selected.chartPath ? <img src={selected.chartPath} alt={`${selected.id} 图表`} /> : (
                  <div className="full-empty"><strong>没有可渲染图表</strong><p>{selected.reasonUnanswerable || selected.parseError || selected.renderError || "模型未生成有效 Vega-Lite。"}</p></div>
                )}
              </div>
            </section>
            <section className="full-card full-code">
              <header><div><span className="eyebrow">MODEL OUTPUT</span><h3>Vega-Lite Spec</h3></div></header>
              <pre>{selected.spec ? JSON.stringify(selected.spec, null, 2) : "null"}</pre>
            </section>
          </div>

          <section className="full-evidence">
            <div>
              <span className="eyebrow">REFERENCE</span><h3>VisEval 参考答案</h3>
              <dl>
                <div><dt>图表类型</dt><dd>{selected.gold.chartType}</dd></div>
                <div><dt>X / Y</dt><dd>{selected.gold.xName} / {selected.gold.yName}</dd></div>
                <div><dt>排序</dt><dd><code>{JSON.stringify(selected.gold.sort)}</code></dd></div>
              </dl>
              <details><summary>参考 SQL / VQL</summary><pre>{selected.gold.sql}{"\n\n"}{selected.gold.vql}</pre></details>
              <details><summary>参考结果序列</summary><pre>{JSON.stringify({ x: selected.gold.xData, y: selected.gold.yData, classify: selected.gold.classify }, null, 2)}</pre></details>
            </div>
            <div>
              <span className="eyebrow">AUTOMATED EVIDENCE</span><h3>失败依据</h3>
              <dl>
                <div><dt>预测图表</dt><dd>{selected.predictedChartType ?? "—"}</dd></div>
                <div><dt>数据比较</dt><dd>{selected.dataRationale || "未执行"}</dd></div>
                <div><dt>排序比较</dt><dd>{selected.orderRationale || "未执行"}</dd></div>
                <div><dt>运行错误</dt><dd>{selected.schemaError || selected.renderError || "无"}</dd></div>
              </dl>
              {selected.warnings.length > 0 && (
                <details open><summary>编译/运行警告（{selected.warnings.length}）</summary><ul>{selected.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul></details>
              )}
            </div>
          </section>
        </article>
      </section>
    </main>
  );
}
