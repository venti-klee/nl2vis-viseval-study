"use client";

import { useEffect, useMemo, useState } from "react";
import resultsData from "./data/results.json";
import ablationData from "./data/ablation.json";
import referenceOraclesData from "./data/reference-oracles.json";
import FullBenchmarkView from "./FullBenchmarkView";

type Column = { name: string; type: string };
type TableInfo = {
  name: string;
  rowCount: number;
  columns: Column[];
  sampleRows: Record<string, unknown>[];
};
type Result = (typeof resultsData)[number];
type ReferenceOracle = (typeof referenceOraclesData)[number];
type Quality = "pass" | "fail" | "partial" | "excluded";
type Severity = "S0" | "S1" | "S2" | "S3" | "S4";
type HumanReview = {
  status: "draft" | "confirmed";
  quality: Quality | "";
  severity: Severity | "";
  tags: string[];
  candidateMatch: string;
  reviewer: string;
  note: string;
  updatedAt: string;
};
type AblationPair = (typeof ablationData.pairs)[number];
type AblationCondition = AblationPair["schemaOnly"];

const emptyHumanReview = (): HumanReview => ({
  status: "draft",
  quality: "",
  severity: "",
  tags: [],
  candidateMatch: "",
  reviewer: "",
  note: "",
  updatedAt: "",
});

const taxonomy = [
  {
    name: "输入理解",
    color: "#8b5cf6",
    tags: [
      "用户任务识别错误",
      "关键约束遗漏",
      "不可回答未识别",
      "错误拒绝",
      "不可回答边界判断偏差",
    ],
  },
  {
    name: "数据定位",
    color: "#2563eb",
    tags: ["字段幻觉", "字段选错", "表选错", "连接键或连接结构错误", "字段类型识别错误"],
  },
  {
    name: "数据处理",
    color: "#0891b2",
    tags: [
      "过滤错误",
      "聚合错误",
      "分组错误",
      "重复计数",
      "空值处理错误",
      "时间解析错误",
      "时间排序错误",
      "派生指标错误",
      "Top-K执行顺序错误",
      "统计方法错误",
    ],
  },
  {
    name: "可视编码",
    color: "#0f766e",
    tags: ["图表类型错误", "轴映射错误", "颜色或分组错误", "堆叠错误", "比例尺错误", "排序错误", "分面或尺寸错误"],
  },
  {
    name: "代码执行",
    color: "#dc2626",
    tags: ["JSON语法错误", "DSL或API使用错误", "依赖错误", "变量错误", "数据加载或绑定错误", "编译错误", "运行时错误", "空输出"],
  },
  {
    name: "图表可读性",
    color: "#ea580c",
    tags: ["标签遮挡", "颜色不可辨", "图例错误", "刻度异常", "画布溢出", "信息密度过高", "标题或单位缺失"],
  },
  {
    name: "歧义处理",
    color: "#ca8a04",
    tags: ["未发现歧义", "武断选择", "候选缺失", "产生无效候选", "关键假设未披露"],
  },
  {
    name: "鲁棒性",
    color: "#65a30d",
    tags: ["改写不一致", "Schema同义词敏感", "列顺序敏感", "行顺序敏感", "数据表示敏感", "跨语言不一致"],
  },
  {
    name: "可靠性",
    color: "#475569",
    tags: ["多次生成不一致", "自信解释错误", "代码与文字解释矛盾", "计划与Spec漂移", "渲染成功但语义错误"],
  },
  {
    name: "安全与隐私",
    color: "#be123c",
    tags: ["任意代码执行", "未授权文件或网络访问", "敏感数据进入提示词", "外部数据泄露", "不安全表达式"],
  },
];

const qualityMeta: Record<Quality, { label: string; className: string }> = {
  pass: { label: "通过", className: "status-pass" },
  fail: { label: "失败", className: "status-fail" },
  partial: { label: "部分合理", className: "status-partial" },
  excluded: { label: "排除", className: "status-excluded" },
};

const taxonomyLookup = new Map(
  taxonomy.flatMap((group) =>
    group.tags.map((tag) => [`${group.name}/${tag}`, { ...group, tag }] as const),
  ),
);

function Tag({ value }: { value: string }) {
  const meta = taxonomyLookup.get(value);
  const [group, label] = value.split("/");
  return (
    <span className="error-tag" style={{ "--tag-color": meta?.color ?? "#64748b" } as React.CSSProperties}>
      <span>{group}</span>
      <b>{label ?? value}</b>
    </span>
  );
}

function MiniCheck({ label, value }: { label: string; value: boolean | null }) {
  const state = value === true ? "ok" : value === false ? "bad" : "skip";
  return (
    <div className={`mini-check ${state}`}>
      <span>{value === true ? "✓" : value === false ? "×" : "—"}</span>
      {label}
    </div>
  );
}

function CodePanel({ spec }: { spec: unknown }) {
  const code = spec ? JSON.stringify(spec, null, 2) : "该案例未生成 Vega-Lite 规范。";
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  };
  return (
    <section className="code-panel">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">MODEL OUTPUT</span>
          <h3>Vega-Lite Spec</h3>
        </div>
        <button className="ghost-button" onClick={copy} disabled={!spec}>
          {copied ? "已复制" : "复制代码"}
        </button>
      </div>
      <pre>{code}</pre>
    </section>
  );
}

function ReferencePanel({
  result,
  candidateMatch,
  onCandidateMatch,
}: {
  result: Result;
  candidateMatch: string;
  onCandidateMatch: (value: string) => void;
}) {
  const gold = result.goldSemantics as Record<string, unknown>;
  const oracle = referenceOraclesData.find((item) => item.id === result.id) as ReferenceOracle | undefined;
  const reasoningSteps = gold.reasoning_steps as Record<string, { answer?: unknown }> | undefined;
  const finalCandidates = reasoningSteps?.step_6?.answer;
  const stringify = (value: unknown) =>
    typeof value === "string" ? value : JSON.stringify(value, null, 2);
  const hasExactSeries = Boolean(gold.expected_x_data || gold.expected_y_data);
  const oracleStatus = {
    "verified-series": { label: "期望序列已载入", tone: "verified" },
    executed: { label: "参考 SQL 已执行", tone: "verified" },
    "multiple-valid": { label: "多个合法候选", tone: "candidate" },
    "answer-only": { label: "仅有期望分析答案", tone: "candidate" },
    "constraints-only": { label: "仅有约束与歧义", tone: "constraint" },
    "execution-failed": { label: "参考 SQL 执行失败", tone: "failed" },
  }[oracle?.status ?? "constraints-only"] ?? { label: "待核对", tone: "constraint" };
  const modelSpec = (result.spec ?? {}) as Record<string, unknown>;
  const modelMarkRaw = modelSpec.mark;
  const modelMark = typeof modelMarkRaw === "string"
    ? modelMarkRaw
    : String((modelMarkRaw as Record<string, unknown> | undefined)?.type ?? "");
  const expectedMark = String(gold.chart_type ?? "").toLowerCase();
  const markMatches = !expectedMark || !modelMark
    ? null
    : expectedMark.includes(modelMark) ||
      (expectedMark.includes("scatter") && modelMark === "point") ||
      (expectedMark.includes("bubble") && modelMark === "circle");
  const modelEncoding = (modelSpec.encoding ?? {}) as Record<string, Record<string, unknown>>;
  const xField = String(modelEncoding.x?.field ?? "");
  const yField = String(modelEncoding.y?.field ?? "");
  const expectedX = String(gold.x ?? "");
  const expectedY = String(gold.y ?? "");
  const baseField = (value: string) =>
    value.replace(/^(sum|avg|mean|count|min|max)\(/i, "").replace(/\).*$/, "").trim().toLowerCase();
  const xDirectMatch = expectedX && xField ? baseField(expectedX) === baseField(xField) : null;
  const yDirectMatch = expectedY && yField ? baseField(expectedY) === baseField(yField) : null;
  const resultColumns = oracle?.resultColumns ?? [];
  const visibleRows = (oracle?.resultRows ?? []).slice(0, 30) as Record<string, unknown>[];

  return (
    <section className="reference-panel">
      <div className="panel-heading reference-heading">
        <div>
          <span className="eyebrow">DATASET GROUND TRUTH</span>
          <h3>数据集参考答案</h3>
        </div>
        <span className="reference-type">{result.referenceType}</span>
      </div>
      <div className="reference-intro">
        <b>{hasExactSeries ? "包含可核对的期望数据" : "这是语义参考，不等同于唯一标准图"}</b>
        <p>
          以下内容直接来自数据集的 gold_semantics，未由 Codex 补写。
          {result.dataset === "VisEval"
            ? " 可用参考查询、编码与期望序列核对模型结果。"
            : " 该数据集没有提供统一的标准 Vega-Lite 代码或参考图片。"}
        </p>
      </div>

      {oracle && (
        <div className="oracle-workbench">
          <div className="oracle-status-row">
            <div>
              <span className={`oracle-status ${oracleStatus.tone}`}>{oracleStatus.label}</span>
              <small>
                {oracle.source === "expected-series" && "来源：数据集 expected_x/y_data"}
                {oracle.source === "reference-sql" && `来源：只读执行参考 SQL · ${oracle.rowCount} 行`}
                {oracle.source === "candidate-set" && `来源：${oracle.candidates.length} 个合法解释候选`}
                {oracle.source === "expected-answer" && "来源：数据集期望分析答案"}
                {oracle.source === "constraints" && "来源：数据集任务约束"}
              </small>
            </div>
            <span className="oracle-safety">本地只读 · 无网络 · 最多500行</span>
          </div>

          {oracle.referenceRisks.length > 0 && (
            <div className="reference-risk">
              <strong>参考答案风险</strong>
              {oracle.referenceRisks.map((risk) => <p key={risk}>{risk}</p>)}
            </div>
          )}
          {oracle.executionError && (
            <div className="reference-risk failed">
              <strong>执行失败</strong>
              <p>{oracle.executionError}</p>
            </div>
          )}

          {oracle.candidateVisuals.length > 0 && (
            <div className="candidate-gallery">
              <div className="candidate-gallery-head">
                <div>
                  <span className="eyebrow">VALID INTERPRETATION GALLERY</span>
                  <h4>{oracle.candidateVisuals.length} 个合法候选分别展示</h4>
                  <p>这些候选均来自数据集。选择最接近模型当前输出的一项；候选之间不构成优先级。</p>
                </div>
                <span>{candidateMatch ? `已选择：${candidateMatch === "none" ? "均不匹配" : candidateMatch}` : "尚未选择"}</span>
              </div>
              <div className="candidate-card-grid">
                {oracle.candidateVisuals.map((candidate) => (
                  <article key={candidate.id} className={candidateMatch === candidate.label ? "candidate-card selected" : "candidate-card"}>
                    <header>
                      <div>
                        <strong>{candidate.label}</strong>
                        <span>{String(candidate.mark)}</span>
                      </div>
                      <button
                        className={candidateMatch === candidate.label ? "candidate-select active" : "candidate-select"}
                        onClick={() => onCandidateMatch(candidate.label)}
                      >
                        {candidateMatch === candidate.label ? "✓ 已匹配" : "标记为匹配"}
                      </button>
                    </header>
                    <div className="candidate-chart">
                      <img src={candidate.chartPath} alt={`${result.id} ${candidate.label} 合法候选图`} />
                    </div>
                    <dl>
                      {Object.entries(candidate.encoding).map(([channel, definition]) => (
                        <div key={channel}>
                          <dt>{channel.toUpperCase()}</dt>
                          <dd>
                            {String((definition as Record<string, unknown>).field ?? (definition as Record<string, unknown>).aggregate ?? "—")}
                            {(definition as Record<string, unknown>).aggregate && (definition as Record<string, unknown>).field
                              ? ` · ${(definition as Record<string, unknown>).aggregate}`
                              : ""}
                          </dd>
                        </div>
                      ))}
                    </dl>
                    <details>
                      <summary>查看候选 Vega-Lite</summary>
                      <pre>{JSON.stringify(candidate.spec, null, 2)}</pre>
                    </details>
                  </article>
                ))}
              </div>
              <button
                className={candidateMatch === "none" ? "no-candidate active" : "no-candidate"}
                onClick={() => onCandidateMatch("none")}
              >
                {candidateMatch === "none" ? "✓ 已标记：模型与所有候选均不匹配" : "模型与所有合法候选均不匹配"}
              </button>
            </div>
          )}

          {(oracle.chartPath || visibleRows.length > 0) && (
            <div className="oracle-output-grid">
              <section>
                <div className="oracle-section-title">
                  <span>EXECUTABLE REFERENCE</span>
                  <strong>标准化参考图</strong>
                </div>
                {oracle.chartPath ? (
                  <div className="oracle-chart">
                    <img src={oracle.chartPath} alt={`${result.id} 数据集参考图`} />
                  </div>
                ) : (
                  <div className="oracle-empty">该参考答案只有结果表，没有唯一参考图。</div>
                )}
              </section>
              <section>
                <div className="oracle-section-title">
                  <span>REFERENCE RESULT TABLE</span>
                  <strong>参考结果表 · {oracle.rowCount} 行</strong>
                </div>
                <div className="oracle-table">
                  <table>
                    <thead><tr>{resultColumns.map((column) => <th key={column}>{column}</th>)}</tr></thead>
                    <tbody>
                      {visibleRows.map((row, index) => (
                        <tr key={index}>
                          {resultColumns.map((column) => <td key={column}>{String(row[column] ?? "—")}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {oracle.rowCount > 30 && <small className="row-limit">网页显示前30行，完整执行结果保留在生成记录中。</small>}
              </section>
            </div>
          )}

          <div className="oracle-checks">
            <div>
              <span className={result.schemaPass === true ? "ok" : "bad"}>{result.schemaPass === true ? "✓" : "×"}</span>
              <p><b>模型 Schema</b><small>{result.schemaPass === true ? "通过官方检查" : "未通过或无规范"}</small></p>
            </div>
            <div>
              <span className={result.nonemptyRender === true ? "ok" : "bad"}>{result.nonemptyRender === true ? "✓" : "×"}</span>
              <p><b>模型非空渲染</b><small>{result.nonemptyRender === true ? "存在数据标记" : "失败、空图或拒绝"}</small></p>
            </div>
            <div>
              <span className={markMatches === true ? "ok" : markMatches === false ? "bad" : "warn"}>{markMatches === true ? "✓" : markMatches === false ? "×" : "?"}</span>
              <p><b>图表类型</b><small>{markMatches === true ? "与参考类型一致" : markMatches === false ? `模型 ${modelMark || "无"} / 参考 ${gold.chart_type}` : "没有唯一类型可比较"}</small></p>
            </div>
            <div>
              <span className={xDirectMatch === true ? "ok" : "warn"}>{xDirectMatch === true ? "✓" : "?"}</span>
              <p><b>X字段</b><small>{xDirectMatch === true ? "直接字段一致" : `模型 ${xField || "无"} / 参考 ${expectedX || "多候选"}`}</small></p>
            </div>
            <div>
              <span className={yDirectMatch === true ? "ok" : "warn"}>{yDirectMatch === true ? "✓" : "?"}</span>
              <p><b>Y字段</b><small>{yDirectMatch === true ? "基础字段一致，仍需核对聚合" : `模型 ${yField || "无"} / 参考 ${expectedY || "多候选"}`}</small></p>
            </div>
          </div>

          {oracle.spec && (
            <details className="oracle-spec">
              <summary>查看生成参考图使用的 Vega-Lite 代码</summary>
              <pre>{JSON.stringify(oracle.spec, null, 2)}</pre>
            </details>
          )}
        </div>
      )}

      <div className="reference-grid">
        {(gold.source_sql || gold.source_vql) && (
          <div className="reference-query">
            <label>参考查询</label>
            {gold.source_sql && <pre><span>SQL</span>{stringify(gold.source_sql)}</pre>}
            {gold.source_vql && <pre><span>VQL</span>{stringify(gold.source_vql)}</pre>}
          </div>
        )}

        {(gold.chart_type || gold.x || gold.y || gold.color_or_group) && (
          <div className="reference-encoding">
            <label>参考图表与编码</label>
            <dl>
              {Boolean(gold.chart_type) && <><dt>图表类型</dt><dd>{stringify(gold.chart_type)}</dd></>}
              {Boolean(gold.x) && <><dt>X</dt><dd>{stringify(gold.x)}</dd></>}
              {Boolean(gold.y) && <><dt>Y</dt><dd>{stringify(gold.y)}</dd></>}
              {Boolean(gold.color_or_group) && <><dt>颜色／分组</dt><dd>{stringify(gold.color_or_group)}</dd></>}
              {Boolean(gold.sort) && <><dt>排序</dt><dd>{stringify(gold.sort)}</dd></>}
            </dl>
          </div>
        )}

        {hasExactSeries && (
          <div className="reference-series">
            <label>期望结果数据</label>
            <div>
              <pre><span>X 数据</span>{stringify(gold.expected_x_data)}</pre>
              <pre><span>Y 数据</span>{stringify(gold.expected_y_data)}</pre>
            </div>
          </div>
        )}

        {(gold.expected_answer || gold.summary) && (
          <div className="reference-answer">
            <label>期望分析答案</label>
            {gold.expected_answer && <strong>{stringify(gold.expected_answer)}</strong>}
            {gold.summary && <p>{stringify(gold.summary)}</p>}
          </div>
        )}

        {(gold.valid_interpretation_count || finalCandidates) && (
          <div className="reference-candidates">
            <label>合法解释候选</label>
            <p>数据集记录 {stringify(gold.valid_interpretation_count ?? 0)} 个合法解释；不是唯一答案。</p>
            {finalCandidates && <pre>{stringify(finalCandidates)}</pre>}
          </div>
        )}

        {(gold.ambiguity || gold.valid_chart_types || gold.must_record_assumption) && (
          <div className="reference-constraints">
            <label>歧义与任务约束</label>
            {gold.ambiguity && <p><b>歧义：</b>{stringify(gold.ambiguity)}</p>}
            {gold.valid_chart_types && <p><b>允许图表：</b>{stringify(gold.valid_chart_types)}</p>}
            {gold.must_record_assumption && <p><b>要求：</b>必须记录所采用的假设。</p>}
          </div>
        )}
      </div>

      <details className="raw-reference">
        <summary>查看原始 gold_semantics JSON</summary>
        <pre>{JSON.stringify(gold, null, 2)}</pre>
      </details>
    </section>
  );
}

function DataTable({ table }: { table: TableInfo }) {
  const visibleColumns = table.columns.slice(0, 6);
  return (
    <div className="data-table-wrap">
      <div className="table-title">
        <strong>{table.name}</strong>
        <span>{table.rowCount} 行 · {table.columns.length} 列</span>
      </div>
      <div className="column-pills">
        {table.columns.map((column) => (
          <span key={column.name}>
            {column.name}<small>{column.type}</small>
          </span>
        ))}
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>{visibleColumns.map((column) => <th key={column.name}>{column.name}</th>)}</tr>
          </thead>
          <tbody>
            {table.sampleRows.slice(0, 4).map((row, index) => (
              <tr key={index}>
                {visibleColumns.map((column) => <td key={column.name}>{String(row[column.name] ?? "—")}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ConditionCard({ item }: { item: AblationCondition }) {
  const statusLabel =
    item.automatedStatus === "strict_pass"
      ? "严格可运行"
      : item.automatedStatus === "refused"
        ? "模型拒绝"
        : "自动检查失败";
  const eyebrow = {
    schema_only: "SCHEMA ONLY",
    full_data: "FULL DATA",
    summary_full_data: "SUMMARY + FULL DATA",
  }[item.condition] ?? item.condition.toUpperCase();
  return (
    <section className={`condition-card condition-${item.condition}`}>
      <div className="condition-head">
        <div>
          <span className="eyebrow">{eyebrow}</span>
          <h3>{item.label}</h3>
        </div>
        <span className={`compare-status ${item.automatedStatus}`}>{statusLabel}</span>
      </div>
      <div className="condition-meta">
        <span>提示词 {item.promptChars.toLocaleString()} 字符</span>
        <span>{item.tokens?.toLocaleString()} tokens</span>
        <span>{item.latency}s</span>
        {item.condition !== "schema_only" && <span>{item.fullDataRows.toLocaleString()} 行完整数据</span>}
      </div>
      <div className="condition-checks">
        <MiniCheck label="JSON" value={item.parsePass} />
        <MiniCheck label="Schema" value={item.schemaPass} />
        <MiniCheck label="Compile" value={item.compilePass} />
        <MiniCheck label="Render" value={item.renderPass} />
        <MiniCheck label="Non-empty" value={item.nonemptyRender} />
      </div>
      <div className="condition-chart">
        {item.chartPath ? (
          <img src={item.chartPath} alt={`${item.label}生成图表`} />
        ) : (
          <div className="condition-empty">
            <strong>{item.answerable === false ? "模型判断不可回答" : "没有可用图表"}</strong>
            <p>{item.parseError || item.schemaError || item.renderError || item.reasonUnanswerable || "等待人工复核"}</p>
          </div>
        )}
      </div>
      <details className="condition-code">
        <summary>查看 Vega-Lite 代码</summary>
        <pre>{item.spec ? JSON.stringify(item.spec, null, 2) : "未生成有效规范"}</pre>
      </details>
      <div className="provenance-line">
        <span>API 响应 {item.responseId ?? "—"}</span>
        <span>{item.systemFingerprint ?? "无指纹"}</span>
      </div>
    </section>
  );
}

function AblationReferencePanel({ caseId }: { caseId: string }) {
  const result = resultsData.find((item) => item.id === caseId) as Result | undefined;
  const oracle = referenceOraclesData.find((item) => item.id === caseId) as ReferenceOracle | undefined;
  if (!result) return null;

  const gold = result.goldSemantics as Record<string, unknown>;
  const rows = (oracle?.resultRows ?? []).slice(0, 30) as Record<string, unknown>[];
  const columns = oracle?.resultColumns ?? [];
  const stringify = (value: unknown) =>
    typeof value === "string" ? value : JSON.stringify(value, null, 2);
  const statusMeta = {
    "verified-series": {
      label: "可执行参考图 + 真值结果表",
      note: "由数据集期望序列生成，可直接核对三组图表的数据与编码。",
      tone: "verified",
    },
    executed: {
      label: "参考查询已执行",
      note: "由数据集 SQL 在本地只读执行后生成参考图与结果表。",
      tone: "verified",
    },
    "multiple-valid": {
      label: "多个合法候选",
      note: "数据集没有唯一图表答案；三组输出只要匹配任一合法候选即可。",
      tone: "candidate",
    },
    "answer-only": {
      label: "仅有期望分析答案",
      note: "数据集没有 Vega-Lite 真值图，需核对计算结论、图表任务和结果是否一致。",
      tone: "candidate",
    },
    "constraints-only": {
      label: "仅有语义约束",
      note: "这是自建任务约束，不应被误称为唯一正确图表。",
      tone: "constraint",
    },
    "execution-failed": {
      label: "参考查询执行失败",
      note: "保留原始参考语义，但不能把当前参考图作为真值。",
      tone: "failed",
    },
  }[oracle?.status ?? "constraints-only"] ?? {
    label: "参考答案待核对",
    note: "当前没有可执行的唯一真值。",
    tone: "constraint",
  };
  const hasEncoding = Boolean(gold.chart_type || gold.x || gold.y || gold.color_or_group);
  const hasExpectedSeries = Boolean(gold.expected_x_data || gold.expected_y_data);

  return (
    <section className="ablation-reference">
      <div className="ablation-reference-head">
        <div>
          <span className="eyebrow">DATASET GROUND TRUTH · SHARED CONTROL</span>
          <h3>正确参考答案</h3>
          <p>同一份参考答案同时用于评估下方三种输入条件，不参与任何一次模型生成。</p>
        </div>
        <div className={`ablation-reference-status ${statusMeta.tone}`}>
          <strong>{statusMeta.label}</strong>
          <span>{statusMeta.note}</span>
        </div>
      </div>

      {oracle?.referenceRisks && oracle.referenceRisks.length > 0 && (
        <div className="ablation-reference-risk">
          <strong>参考答案风险</strong>
          {oracle.referenceRisks.map((risk) => <span key={risk}>{risk}</span>)}
        </div>
      )}

      {(oracle?.chartPath || rows.length > 0) && (
        <div className="ablation-oracle-grid">
          <section>
            <div className="ablation-oracle-title">
              <span>REFERENCE CHART</span>
              <strong>正确图表</strong>
            </div>
            {oracle?.chartPath ? (
              <div className="ablation-oracle-chart">
                <img src={oracle.chartPath} alt={`${caseId} 正确参考图表`} />
              </div>
            ) : (
              <div className="ablation-oracle-empty">该参考答案只有结果表，没有唯一参考图。</div>
            )}
          </section>
          <section>
            <div className="ablation-oracle-title">
              <span>REFERENCE RESULT</span>
              <strong>正确结果表 · {oracle?.rowCount ?? 0} 行</strong>
            </div>
            <div className="ablation-oracle-table">
              <table>
                <thead><tr>{columns.map((column) => <th key={column}>{column}</th>)}</tr></thead>
                <tbody>
                  {rows.map((row, rowIndex) => (
                    <tr key={rowIndex}>
                      {columns.map((column) => <td key={column}>{String(row[column] ?? "—")}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {(oracle?.rowCount ?? 0) > 30 && <small>页面显示前 30 行，完整结果保留在参考记录中。</small>}
          </section>
        </div>
      )}

      {oracle && oracle.candidateVisuals.length > 0 && (
        <div className="ablation-candidate-block">
          <div className="ablation-block-title">
            <div>
              <span className="eyebrow">VALID ANSWER SET</span>
              <h4>{oracle.candidateVisuals.length} 个合法参考图</h4>
            </div>
            <p>候选之间没有优先级；人工审核时逐一比较三组模型输出是否匹配其中任意一个。</p>
          </div>
          <div className="ablation-candidate-grid">
            {oracle.candidateVisuals.map((candidate) => (
              <article key={candidate.id}>
                <header>
                  <strong>{candidate.label}</strong>
                  <span>{String(candidate.mark)}</span>
                </header>
                <div><img src={candidate.chartPath} alt={`${caseId} ${candidate.label} 合法参考图`} /></div>
                <dl>
                  {Object.entries(candidate.encoding).map(([channel, definition]) => (
                    <div key={channel}>
                      <dt>{channel.toUpperCase()}</dt>
                      <dd>{String((definition as Record<string, unknown>).field ?? "—")}</dd>
                    </div>
                  ))}
                </dl>
              </article>
            ))}
          </div>
        </div>
      )}

      <div className="ablation-reference-details">
        {(gold.source_sql || gold.source_vql) && (
          <section>
            <span>REFERENCE QUERY</span>
            <strong>参考查询</strong>
            {gold.source_sql && <pre>{stringify(gold.source_sql)}</pre>}
            {gold.source_vql && <pre>{stringify(gold.source_vql)}</pre>}
          </section>
        )}
        {hasEncoding && (
          <section>
            <span>EXPECTED ENCODING</span>
            <strong>参考图表编码</strong>
            <dl>
              {Boolean(gold.chart_type) && <><dt>图表</dt><dd>{stringify(gold.chart_type)}</dd></>}
              {Boolean(gold.x) && <><dt>X</dt><dd>{stringify(gold.x)}</dd></>}
              {Boolean(gold.y) && <><dt>Y</dt><dd>{stringify(gold.y)}</dd></>}
              {Boolean(gold.color_or_group) && <><dt>颜色/分组</dt><dd>{stringify(gold.color_or_group)}</dd></>}
              {Boolean(gold.sort) && <><dt>排序</dt><dd>{stringify(gold.sort)}</dd></>}
            </dl>
          </section>
        )}
        {(gold.expected_answer || gold.summary) && (
          <section className="wide">
            <span>EXPECTED ANALYTICAL ANSWER</span>
            <strong>期望分析答案</strong>
            {gold.expected_answer && <b className="expected-answer">{stringify(gold.expected_answer)}</b>}
            {gold.summary && <p>{stringify(gold.summary)}</p>}
          </section>
        )}
        {hasExpectedSeries && (
          <section className="wide">
            <span>EXPECTED SERIES</span>
            <strong>期望结果序列</strong>
            <div className="ablation-series">
              <pre>X: {stringify(gold.expected_x_data)}</pre>
              <pre>Y: {stringify(gold.expected_y_data)}</pre>
            </div>
          </section>
        )}
        {(gold.derived_metric || gold.risk || gold.group_by) && (
          <section className="wide">
            <span>SEMANTIC CONSTRAINTS</span>
            <strong>正确性约束</strong>
            {gold.derived_metric && <p>派生指标：<code>{stringify(gold.derived_metric)}</code></p>}
            {gold.group_by && <p>分组字段：<code>{stringify(gold.group_by)}</code></p>}
            {gold.risk && <p>关键风险：{stringify(gold.risk)}</p>}
          </section>
        )}
      </div>

      {oracle?.spec && (
        <details className="ablation-reference-code">
          <summary>查看参考图使用的 Vega-Lite 代码</summary>
          <pre>{JSON.stringify(oracle.spec, null, 2)}</pre>
        </details>
      )}
    </section>
  );
}

function AblationView({ onBack }: { onBack: () => void }) {
  const [selectedId, setSelectedId] = useState(ablationData.pairs[0].id);
  const [reviews, setReviews] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState(false);
  const selected =
    (ablationData.pairs.find((item) => item.id === selectedId) ??
      ablationData.pairs[0]) as AblationPair;

  useEffect(() => {
    const stored = window.localStorage.getItem("nl2vis-ablation-reviews");
    if (stored) setReviews(JSON.parse(stored));
  }, []);

  const saveReview = () => {
    window.localStorage.setItem("nl2vis-ablation-reviews", JSON.stringify(reviews));
    setSaved(true);
    window.setTimeout(() => setSaved(false), 1500);
  };

  const schemaSummary = ablationData.summary.schema_only;
  const fullSummary = ablationData.summary.full_data;
  const summaryFullSummary = ablationData.summary.summary_full_data;
  const changed = ablationData.pairs.filter((item) => item.changedAutomatedStatus).length;

  return (
    <main>
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">N∿V</span>
          <div>
            <strong>NL2VIS Evidence Lab</strong>
            <small>输入信息量三条件消融实验</small>
          </div>
        </div>
        <div className="top-actions">
          <button className="text-button" onClick={onBack}>返回基线结果</button>
        </div>
      </header>

      <section className="ablation-hero">
        <div>
          <span className="eyebrow">THREE-WAY INPUT ABLATION · DEEPSEEK-V4-FLASH</span>
          <h1>结构总结与完整数据，能否形成互补？</h1>
          <p>15 个相同任务、45 次真实 API 调用。模型、温度和输出约束不变，只改变输入中提供的数据上下文。</p>
        </div>
        <div className="ablation-method">
          <b>严格控制变量</b>
          <span>仅表信息：表名、字段、类型、行数与关系，不含样本行</span>
          <span>完整数据：基础表结构，加上完整 CSV 的全部原始行</span>
          <span>表信息总结 + 完整数据：在完整数据基础上增加确定性统计总结，包括空值、基数、候选键、范围、均值、时间范围和高频值</span>
          <small>5 个案例因上游污染或上下文风险预先排除；人工语义复核尚未完成。</small>
        </div>
      </section>

      <section className="ablation-metrics">
        <div><span>三条件任务</span><strong>15</strong><small>共 45 次真实调用</small></div>
        <div><span>仅表信息严格可运行</span><strong>{schemaSummary.strictPass}/15</strong><small>Schema + 编译 + 渲染 + 非空</small></div>
        <div><span>完整数据严格可运行</span><strong>{fullSummary.strictPass}/15</strong><small>不是人工语义正确率</small></div>
        <div><span>总结 + 完整数据严格可运行</span><strong>{summaryFullSummary.strictPass}/15</strong><small>新增第三条件</small></div>
        <div><span>自动状态发生变化</span><strong>{changed}</strong><small>需要优先人工复核</small></div>
        <div><span>Token 成本</span><strong>{summaryFullSummary.tokens.toLocaleString()}</strong><small>总结+全量 / 全量 {fullSummary.tokens.toLocaleString()} / 表信息 {schemaSummary.tokens.toLocaleString()}</small></div>
      </section>

      <section className="ablation-workspace">
        <aside className="pair-list">
          <div className="pair-list-head">
            <span className="section-label">三条件样例</span>
            <strong>15 × 3</strong>
          </div>
          {ablationData.pairs.map((pair) => (
            <button
              key={pair.id}
              className={`pair-row ${pair.id === selected.id ? "selected" : ""}`}
              onClick={() => setSelectedId(pair.id)}
            >
              <div><code>{pair.id}</code><span>{pair.dataset}</span></div>
              <p>{pair.query}</p>
              <div className="pair-statuses">
                <span className={pair.schemaOnly.automatedStatus}>表信息：{pair.schemaOnly.automatedStatus === "strict_pass" ? "可运行" : pair.schemaOnly.automatedStatus === "refused" ? "拒绝" : "失败"}</span>
                <span className={pair.fullData.automatedStatus}>完整数据：{pair.fullData.automatedStatus === "strict_pass" ? "可运行" : pair.fullData.automatedStatus === "refused" ? "拒绝" : "失败"}</span>
                <span className={pair.summaryFullData.automatedStatus}>总结+全量：{pair.summaryFullData.automatedStatus === "strict_pass" ? "可运行" : pair.summaryFullData.automatedStatus === "refused" ? "拒绝" : "失败"}</span>
              </div>
            </button>
          ))}
        </aside>

        <article className="pair-detail">
          <div className="pair-query">
            <div>
              <code>{selected.id}</code>
              <span>{selected.dataset}</span>
              <span>{selected.stratum}</span>
            </div>
            <h2>{selected.query}</h2>
            <p>同一模型：{selected.model} · 温度 0 · 单轮生成 · 无工具与自动修复</p>
          </div>

          <AblationReferencePanel caseId={selected.id} />

          <div className="condition-grid condition-grid-three">
            <ConditionCard item={selected.schemaOnly as AblationCondition} />
            <ConditionCard item={selected.fullData as AblationCondition} />
            <ConditionCard item={selected.summaryFullData as AblationCondition} />
          </div>

          <section className="paired-review">
            <div>
              <span className="eyebrow">THREE-WAY HUMAN REVIEW</span>
              <h3>三条件人工对照结论</h3>
              <p>分别判断哪一组更好，以及表总结是否真正补充了字段定位、统计分布、拒绝判断和图表可读性信息。</p>
            </div>
            <textarea
              value={reviews[selected.id] ?? ""}
              onChange={(event) => setReviews((current) => ({ ...current, [selected.id]: event.target.value }))}
              placeholder="记录三组排序、各自优势、差异证据、错误标签及是否需要仲裁……"
              aria-label="人工对照结论"
            />
            <button className="primary-button small" onClick={saveReview}>{saved ? "已保存" : "保存对照评价"}</button>
          </section>
        </article>
      </section>
    </main>
  );
}

function BaselineView({ onCompare, onFull }: { onCompare: () => void; onFull: () => void }) {
  const [selectedId, setSelectedId] = useState(resultsData[0].id);
  const [search, setSearch] = useState("");
  const [quality, setQuality] = useState<"all" | Quality>("all");
  const [dataset, setDataset] = useState("all");
  const [errorGroup, setErrorGroup] = useState("all");
  const [showTaxonomy, setShowTaxonomy] = useState(false);
  const [humanReviews, setHumanReviews] = useState<Record<string, HumanReview>>({});
  const [reviewMessage, setReviewMessage] = useState("");

  useEffect(() => {
    const stored = window.localStorage.getItem("nl2vis-human-reviews-v1");
    if (stored) {
      setHumanReviews(JSON.parse(stored));
      return;
    }
    const legacy = window.localStorage.getItem("nl2vis-review-drafts");
    if (legacy) {
      const legacyNotes = JSON.parse(legacy) as Record<string, string>;
      const migrated = Object.fromEntries(
        Object.entries(legacyNotes).map(([id, note]) => [
          id,
          { ...emptyHumanReview(), note },
        ]),
      );
      setHumanReviews(migrated);
    }
  }, []);

  const datasets = useMemo(
    () => Array.from(new Set(resultsData.map((item) => item.dataset))).sort(),
    [],
  );

  const filtered = useMemo(() => {
    const keyword = search.trim().toLowerCase();
    return resultsData.filter((item) => {
      const review = humanReviews[item.id];
      const isConfirmed = review?.status === "confirmed" && Boolean(review.quality);
      const currentQuality = isConfirmed ? review.quality : item.qualityStatus;
      const currentTags = isConfirmed ? review.tags : item.tags;
      const matchesSearch =
        !keyword ||
        item.id.toLowerCase().includes(keyword) ||
        item.query.toLowerCase().includes(keyword) ||
        item.model.toLowerCase().includes(keyword);
      const matchesQuality = quality === "all" || currentQuality === quality;
      const matchesDataset = dataset === "all" || item.dataset === dataset;
      const matchesError =
        errorGroup === "all" || currentTags.some((tag) => tag.startsWith(`${errorGroup}/`));
      return matchesSearch && matchesQuality && matchesDataset && matchesError;
    });
  }, [search, quality, dataset, errorGroup, humanReviews]);

  useEffect(() => {
    if (filtered.length && !filtered.some((item) => item.id === selectedId)) {
      setSelectedId(filtered[0].id);
    }
  }, [filtered, selectedId]);

  const selected = (resultsData.find((item) => item.id === selectedId) ?? resultsData[0]) as Result;
  const aiQuality = selected.qualityStatus as Quality;
  const humanReview = humanReviews[selected.id] ?? emptyHumanReview();
  const isHumanConfirmed = humanReview.status === "confirmed" && Boolean(humanReview.quality);
  const effectiveQuality = (isHumanConfirmed ? humanReview.quality : aiQuality) as Quality;
  const effectiveSeverity = isHumanConfirmed ? humanReview.severity : selected.severity;
  const effectiveTags = isHumanConfirmed ? humanReview.tags : selected.tags;
  const selectedOracle = referenceOraclesData.find((item) => item.id === selected.id);
  const confirmedCount = Object.values(humanReviews).filter((review) => review.status === "confirmed").length;

  const updateHumanReview = (patch: Partial<HumanReview>) => {
    setHumanReviews((current) => ({
      ...current,
      [selected.id]: {
        ...(current[selected.id] ?? emptyHumanReview()),
        ...patch,
        status: "draft",
      },
    }));
    setReviewMessage("");
  };

  const toggleHumanTag = (value: string) => {
    const nextTags = humanReview.tags.includes(value)
      ? humanReview.tags.filter((tag) => tag !== value)
      : [...humanReview.tags, value];
    updateHumanReview({ tags: nextTags });
  };

  const saveReview = (status: HumanReview["status"]) => {
    if (status === "confirmed" && (!humanReview.quality || !humanReview.severity)) {
      setReviewMessage("确认审核前，请选择人工结论和严重程度。");
      return;
    }
    if (
      status === "confirmed" &&
      (humanReview.quality === "fail" || humanReview.quality === "partial") &&
      humanReview.tags.length === 0
    ) {
      setReviewMessage("失败或部分合理的样例，至少选择一个人工缺陷标签。");
      return;
    }
    if (
      status === "confirmed" &&
      selectedOracle?.status === "multiple-valid" &&
      humanReview.quality !== "excluded" &&
      !humanReview.candidateMatch
    ) {
      setReviewMessage("该样例有多个合法候选，请先在候选图区域选择匹配项或“均不匹配”。");
      return;
    }
    const updatedReview = {
      ...humanReview,
      status,
      updatedAt: new Date().toISOString(),
    };
    const updated = { ...humanReviews, [selected.id]: updatedReview };
    setHumanReviews(updated);
    window.localStorage.setItem("nl2vis-human-reviews-v1", JSON.stringify(updated));
    setReviewMessage(status === "confirmed" ? "人工审核已确认并保存。" : "人工审核草稿已保存。");
  };

  const exportCsv = () => {
    const header = [
      "sample_id", "model", "dataset",
      "reference_type", "gold_semantics_json", "valid_interpretations_json",
      "codex_quality", "codex_severity", "codex_tags", "codex_note",
      "human_status", "human_quality", "human_severity", "human_tags",
      "human_candidate_match", "human_reviewer", "human_note", "human_updated_at",
    ];
    const rows = resultsData.map((item) => {
      const review = humanReviews[item.id] ?? emptyHumanReview();
      return [
        item.id,
        item.model,
        item.dataset,
        item.referenceType,
        JSON.stringify(item.goldSemantics),
        JSON.stringify(item.validInterpretations),
        item.qualityStatus,
        item.severity,
        item.tags.join("|"),
        item.review,
        humanReviews[item.id] ? review.status : "",
        review.quality,
        review.severity,
        review.tags.join("|"),
        review.candidateMatch ?? "",
        review.reviewer,
        review.note,
        review.updatedAt,
      ];
    });
    const csv = [header, ...rows]
      .map((row) => row.map((cell) => `"${String(cell ?? "").replaceAll('"', '""')}"`).join(","))
      .join("\n");
    const url = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "nl2vis-evaluations.csv";
    anchor.click();
    URL.revokeObjectURL(url);
  };

  return (
    <main>
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">N∕V</span>
          <div>
            <strong>NL2VIS Evidence Lab</strong>
            <small>可视化生成缺陷观察工作台</small>
          </div>
        </div>
        <div className="top-actions">
          <button className="text-button compare-link" onClick={onFull}>VisEval 全量实验</button>
          <button className="text-button compare-link" onClick={onCompare}>输入条件对照</button>
          <button className="text-button" onClick={() => setShowTaxonomy(true)}>错误标签字典</button>
          <button className="primary-button" onClick={exportCsv}>导出预标注 + 人工审核</button>
        </div>
      </header>

      <section className="summary-band">
        <div className="summary-copy">
          <span className="eyebrow">DIRECT VEGA-LITE · 2026-07-27</span>
          <h1>不是看“有没有图”，<br />而是追踪图为什么错。</h1>
          <p>每条结论均回溯到自然语言、数据表、模型输出、真实渲染与人工复核。</p>
        </div>
        <div className="metric-grid">
          <div><strong>20</strong><span>实验样例</span><small>7 个任务分层</small></div>
          <div><strong>12/17</strong><span>Schema 合法</span><small>5 个 DSL/API 幻觉</small></div>
          <div><strong>11/17</strong><span>严格可运行</span><small>合法且渲染非空</small></div>
          <div className="danger-metric"><strong>10</strong><span>Codex 建议失败</span><small>未经人工确认</small></div>
        </div>
      </section>

      <section className="workspace">
        <aside className="filters">
          <div className="section-label">筛选条件</div>
          <label className="search-field">
            <span>⌕</span>
            <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索 ID、问题或模型" />
          </label>
          <div className="filter-group">
            <label>当前有效结论</label>
            <div className="segmented">
              {(["all", "pass", "fail", "partial", "excluded"] as const).map((value) => (
                <button key={value} className={quality === value ? "active" : ""} onClick={() => setQuality(value)}>
                  {value === "all" ? "全部" : qualityMeta[value].label}
                </button>
              ))}
            </div>
          </div>
          <div className="filter-group">
            <label htmlFor="dataset">数据集</label>
            <select id="dataset" value={dataset} onChange={(event) => setDataset(event.target.value)}>
              <option value="all">全部数据集</option>
              {datasets.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </div>
          <div className="filter-group">
            <label>当前有效一级缺陷</label>
            <div className="taxonomy-filter">
              <button className={errorGroup === "all" ? "active" : ""} onClick={() => setErrorGroup("all")}>
                <span style={{ background: "#94a3b8" }} />全部类型
              </button>
              {taxonomy.map((group) => (
                <button key={group.name} className={errorGroup === group.name ? "active" : ""} onClick={() => setErrorGroup(group.name)}>
                  <span style={{ background: group.color }} />{group.name}
                </button>
              ))}
            </div>
          </div>
          <div className="local-note">
            <b>人工审核进度：{confirmedCount} / {resultsData.length}</b>
            <span>Codex 预标注只作参考；人工结论、等级和标签单独保存。</span>
          </div>
        </aside>

        <section className="case-list">
          <div className="case-list-head">
            <div>
              <span className="section-label">样例列表</span>
              <strong>{filtered.length} / {resultsData.length}</strong>
            </div>
            <span>按原始实验顺序</span>
          </div>
          <div className="case-scroll">
            {filtered.map((item) => {
              const itemReview = humanReviews[item.id];
              const hasHumanVerdict = itemReview?.status === "confirmed" && Boolean(itemReview.quality);
              const itemQuality = (hasHumanVerdict ? itemReview.quality : item.qualityStatus) as Quality;
              const meta = qualityMeta[itemQuality];
              return (
                <button key={item.id} className={`case-row ${item.id === selected.id ? "selected" : ""}`} onClick={() => setSelectedId(item.id)}>
                  <div className="case-row-top">
                    <code>{item.id}</code>
                    <span className={`status-dot ${meta.className}`}>
                      {hasHumanVerdict ? "人工" : "AI"} · {meta.label}
                    </span>
                  </div>
                  <p>{item.query}</p>
                  <div className="case-row-meta">
                    <span>{item.dataset}</span>
                    <span>{item.model}</span>
                    {item.silentError && <b>静默错误</b>}
                  </div>
                </button>
              );
            })}
            {!filtered.length && <div className="empty-list">没有符合当前筛选条件的样例。</div>}
          </div>
        </section>

        <article className="detail">
          <div className="detail-header">
            <div>
              <div className="detail-id">
                <code>{selected.id}</code>
                <span className={isHumanConfirmed ? "source-pill human-source" : "source-pill"}>
                  {isHumanConfirmed ? "人工审核已确认" : "Codex 预标注"}
                </span>
                <span className={`status-pill ${qualityMeta[effectiveQuality].className}`}>{qualityMeta[effectiveQuality].label}</span>
                <span className={`severity severity-${String(effectiveSeverity).toLowerCase()}`}>{effectiveSeverity}</span>
                {selected.silentError && <span className="silent-pill">静默错误</span>}
              </div>
              <h2>{selected.query}</h2>
              <div className={`effective-tags ${isHumanConfirmed ? "human" : "ai"}`}>
                <span>{isHumanConfirmed ? "人工确认标签" : "Codex 建议标签"}</span>
                <div className="tag-stack">
                  {effectiveTags.length
                    ? effectiveTags.map((tag) => <Tag key={tag} value={tag} />)
                    : <span className="no-error">无缺陷标签</span>}
                </div>
              </div>
            </div>
            <div className="model-card">
              <span>模型</span>
              <strong>{selected.model}</strong>
              <small>{selected.latency}s · {selected.tokens?.toLocaleString()} tokens</small>
            </div>
          </div>

          <div className="validation-strip">
            <MiniCheck label="JSON" value={true} />
            <MiniCheck label="Schema" value={selected.schemaPass} />
            <MiniCheck label="Compile" value={selected.compilePass} />
            <MiniCheck label="Render" value={selected.renderPass} />
            <MiniCheck label="Non-empty" value={selected.nonemptyRender} />
            <span className="validation-caption">运行状态与语义结论分开记录</span>
          </div>

          <div className="split-view">
            <section className="chart-panel">
              <div className="panel-heading">
                <div>
                  <span className="eyebrow">RENDERED OUTPUT</span>
                  <h3>实际图表</h3>
                </div>
                <span className={selected.chartPath ? "render-badge ok" : "render-badge"}>
                  {selected.chartPath ? "SVG" : selected.answerable ? "无有效图表" : "模型拒绝"}
                </span>
              </div>
              <div className="chart-stage">
                {selected.chartPath ? (
                  <img src={selected.chartPath} alt={`${selected.id} 模型生成图表`} />
                ) : (
                  <div className="chart-placeholder">
                    <span>{selected.answerable ? "×" : "—"}</span>
                    <strong>{selected.answerable ? "图表未成功生成" : "模型判断不可回答"}</strong>
                    <p>{selected.renderError || selected.reasonUnanswerable || "没有可渲染的 Vega-Lite 结果。"}</p>
                  </div>
                )}
              </div>
            </section>
            <CodePanel spec={selected.spec} />
          </div>

          <ReferencePanel
            result={selected}
            candidateMatch={humanReview.candidateMatch ?? ""}
            onCandidateMatch={(candidateMatch) => updateHumanReview({ candidateMatch })}
          />

          <section className="review-panel review-workbench">
            <div className="codex-review">
              <div className="review-title-row">
                <div>
                  <span className="eyebrow">CODEX PRE-ANNOTATION</span>
                  <h3>Codex 预标注（只读、未经人工确认）</h3>
                </div>
                <span className={isHumanConfirmed ? "provenance-badge overridden" : "provenance-badge"}>
                  {isHumanConfirmed ? "已被人工覆盖，仅供追溯" : "机器建议"}
                </span>
              </div>
              <div className="codex-verdict">
                <span className={`status-pill ${qualityMeta[aiQuality].className}`}>{qualityMeta[aiQuality].label}</span>
                <span className={`severity severity-${selected.severity.toLowerCase()}`}>{selected.severity}</span>
              </div>
              <p className="codex-note">{selected.review || "没有预标注说明。"}</p>
              <label>建议缺陷标签</label>
              <div className="tag-stack">
                {selected.tags.length ? selected.tags.map((tag) => <Tag key={tag} value={tag} />) : <span className="no-error">未建议缺陷标签</span>}
              </div>
              <div className="evidence-box">
                <label>自动执行证据</label>
                <p>{selected.schemaError || selected.renderError || "自动检查未发现结构或运行错误，仍需人工核对数据语义。"}</p>
              </div>
            </div>

            <div className="human-review-form">
              <div className="review-title-row">
                <div>
                  <span className="eyebrow">HUMAN REVIEW</span>
                  <h3>人工审核（可独立修改）</h3>
                </div>
                <span className={`review-state ${humanReview.status}`}>
                  {humanReviews[selected.id]
                    ? humanReview.status === "confirmed" ? "已确认" : "草稿"
                    : "未审核"}
                </span>
              </div>

              <div className="review-fields two-columns">
                <label>
                  <span>人工结论</span>
                  <select value={humanReview.quality} onChange={(event) => updateHumanReview({ quality: event.target.value as Quality | "" })}>
                    <option value="">请选择</option>
                    <option value="pass">通过</option>
                    <option value="fail">失败</option>
                    <option value="partial">部分合理</option>
                    <option value="excluded">排除</option>
                  </select>
                </label>
                <label>
                  <span>严重程度</span>
                  <select value={humanReview.severity} onChange={(event) => updateHumanReview({ severity: event.target.value as Severity | "" })}>
                    <option value="">请选择</option>
                    {(["S0", "S1", "S2", "S3", "S4"] as const).map((severity) => <option key={severity}>{severity}</option>)}
                  </select>
                </label>
              </div>

              <label className="reviewer-field">
                <span>审核人</span>
                <input value={humanReview.reviewer} onChange={(event) => updateHumanReview({ reviewer: event.target.value })} placeholder="姓名或代号（可选）" />
              </label>

              {selectedOracle?.status === "multiple-valid" && (
                <div className="candidate-review-summary">
                  <span>人工候选匹配</span>
                  <strong>
                    {humanReview.candidateMatch
                      ? humanReview.candidateMatch === "none" ? "所有合法候选均不匹配" : humanReview.candidateMatch
                      : "尚未选择，请在上方候选图区域判断"}
                  </strong>
                </div>
              )}

              <div className="human-tag-editor">
                <div className="field-heading">
                  <span>人工缺陷标签</span>
                  <small>点击勾选或取消，不会改动 Codex 预标注</small>
                </div>
                <div className="selected-human-tags">
                  {humanReview.tags.length
                    ? humanReview.tags.map((tag) => <button key={tag} onClick={() => toggleHumanTag(tag)} title="点击移除"><Tag value={tag} /><span>×</span></button>)
                    : <span className="no-error">尚未选择人工标签</span>}
                </div>
                <div className="taxonomy-editor">
                  {taxonomy.map((group) => (
                    <details key={group.name}>
                      <summary><i style={{ background: group.color }} />{group.name}<small>{humanReview.tags.filter((tag) => tag.startsWith(`${group.name}/`)).length}</small></summary>
                      <div>
                        {group.tags.map((tag) => {
                          const value = `${group.name}/${tag}`;
                          return (
                            <label key={value} className={humanReview.tags.includes(value) ? "checked" : ""}>
                              <input type="checkbox" checked={humanReview.tags.includes(value)} onChange={() => toggleHumanTag(value)} />
                              {tag}
                            </label>
                          );
                        })}
                      </div>
                    </details>
                  ))}
                </div>
              </div>

              <label className="note-field">
                <span>人工评价与证据</span>
                <textarea
                  value={humanReview.note}
                  onChange={(event) => updateHumanReview({ note: event.target.value })}
                  placeholder="记录你实际观察到的错误、依据、复核意见或仲裁结果……"
                  aria-label="人工评价与证据"
                />
              </label>

              <div className="review-actions">
                <span className={reviewMessage.includes("请") || reviewMessage.includes("至少") ? "review-error" : ""}>
                  {reviewMessage || (humanReview.updatedAt ? `上次保存：${new Date(humanReview.updatedAt).toLocaleString()}` : "尚未保存")}
                </span>
                <div>
                  <button className="text-button" onClick={() => saveReview("draft")}>保存草稿</button>
                  <button className="primary-button small" onClick={() => saveReview("confirmed")}>确认审核</button>
                </div>
              </div>
            </div>
          </section>

          <section className="context-panel">
            <div className="panel-heading">
              <div>
                <span className="eyebrow">INPUT CONTEXT</span>
                <h3>数据表与字段信息</h3>
              </div>
              <span>{selected.tables.length} 张表</span>
            </div>
            <div className="table-grid">
              {(selected.tables as TableInfo[]).map((table) => <DataTable key={table.name} table={table} />)}
            </div>
          </section>

          {selected.analysisPlan && (
            <section className="plan-panel">
              <div className="panel-heading">
                <div>
                  <span className="eyebrow">MODEL EXPLANATION</span>
                  <h3>模型分析计划</h3>
                </div>
              </div>
              <div className="plan-grid">
                <div><label>任务</label><p>{selected.analysisPlan.task || "—"}</p></div>
                <div><label>图表类型</label><p>{selected.analysisPlan.chart_type || "—"}</p></div>
                <div><label>字段</label><p>{selected.analysisPlan.columns?.join("、") || "—"}</p></div>
                <div><label>聚合</label><p>{selected.analysisPlan.aggregations?.join("；") || "—"}</p></div>
                <div className="wide"><label>假设</label><p>{selected.analysisPlan.assumptions?.join("；") || "未声明关键假设"}</p></div>
              </div>
            </section>
          )}
        </article>
      </section>

      {showTaxonomy && (
        <div className="taxonomy-modal" role="dialog" aria-modal="true" aria-label="错误标签字典">
          <div className="taxonomy-sheet">
            <div className="taxonomy-head">
              <div>
                <span className="eyebrow">ERROR TAXONOMY · V1.0</span>
                <h2>统一错误层级</h2>
                <p>一个案例设置一个主错误，并可附加多个次级错误；主错误选择最早导致最终结果失真的环节。</p>
              </div>
              <button className="close-button" onClick={() => setShowTaxonomy(false)} aria-label="关闭">×</button>
            </div>
            <div className="taxonomy-grid">
              {taxonomy.map((group, index) => (
                <section key={group.name} style={{ "--group-color": group.color } as React.CSSProperties}>
                  <div className="taxonomy-title">
                    <span>{String(index + 1).padStart(2, "0")}</span>
                    <h3>{group.name}</h3>
                  </div>
                  <div className="taxonomy-tags">
                    {group.tags.map((tag) => <span key={tag}>{tag}</span>)}
                  </div>
                </section>
              ))}
            </div>
            <div className="severity-guide">
              <b>严重程度</b>
              <span><i className="s0" />S0 无缺陷</span>
              <span><i className="s1" />S1 风格问题</span>
              <span><i className="s2" />S2 局部可见错误</span>
              <span><i className="s3" />S3 静默语义错误</span>
              <span><i className="s4" />S4 严重误导或不可用</span>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}

function App() {
  const [view, setView] = useState<"baseline" | "ablation" | "full">("baseline");
  return view === "full" ? (
    <FullBenchmarkView onBack={() => setView("baseline")} />
  ) : view === "ablation" ? (
    <AblationView onBack={() => setView("baseline")} />
  ) : (
    <BaselineView
      onCompare={() => setView("ablation")}
      onFull={() => setView("full")}
    />
  );
}

export default App;
