# VisEval 全量结果分析与 NL2VIS 系统结构

## 1. 研究问题

本实验测试的是严格的 Direct-LLM 基线：模型在单轮中接收自然语言问题、相关表结构
以及每表前 10 行，然后直接生成 Vega-Lite。模型不能查询完整数据、不能接收执行反馈，
也没有自动修复阶段。

研究目的不是证明某个模型“好或坏”，而是定位直接生成范式在哪些阶段失效，并据此
决定 NL2VIS 系统需要哪些可验证模块。

## 2. 全量结果

### 2.1 输出和执行

| 状态 | 数量 | 比例 |
|---|---:|---:|
| Spec generated | 1,807 | 71.59% |
| Refused | 621 | 24.60% |
| Parse failed | 92 | 3.65% |
| API failed | 4 | 0.16% |
| Strict technical pass | 1,558 | 61.73% |
| Warning-free technical pass | 1,481 | 58.68% |
| Rendered and non-empty | 1,701 | 67.39% |
| Final legality pass | 907 | 35.94% |

`strict technical pass` 要求 Schema、编译、渲染和非空全部通过。它只证明代码可执行，
不证明数据语义正确。

### 2.2 静默错误

- 成功渲染且非空但 legality 失败：794 个；
- 严格技术通过但 legality 失败：683 个；
- 无警告技术通过但 legality 失败：612 个。

因此，编译器警告是有价值的风险信号，但即使完全没有警告，仍有大量语义错误。

### 2.3 单表与多表

| 类型 | 总数 | Spec | Strict technical | Legality |
|---|---:|---:|---:|---:|
| 单表 | 1,588 | 1,543 | 1,381 | 895（56.4%） |
| 多表 | 936 | 264 | 177 | 12（1.3%） |

多表任务是最明显的结构性瓶颈。直接提示无法可靠完成表选择、连接路径判断、连接基数
控制和去重计数；Vega-Lite `lookup` 也不是通用关系查询引擎。

### 2.4 难度

| 难度 | Legality |
|---|---:|
| Easy | 474/622 = 76.2% |
| Medium | 370/1,130 = 32.7% |
| Hard | 58/535 = 10.8% |
| Extra Hard | 5/237 = 2.1% |

随着过滤、连接、派生指标、聚合、排序和 Top-K 等操作组合，单轮生成准确率发生坍塌。

### 2.5 图表类型与数据

在 1,705 个可评估图表中：

- 图表类型通过 1,701 个；
- 数据通过 1,195 个；
- 最终 legality 通过 907 个。

这说明系统改进重点不应首先放在“用哪个 mark”，而应放在查询计划、数据执行、排序和
可验证的数据血缘上。

## 3. 主要失败机制

1. **不可回答判断过度。** 多表任务在缺少完整关系和命名数据源时大量拒答。
2. **Schema linking 不可靠。** 模型可能选错字段、编造字段或混淆语义相近字段。
3. **连接规划缺失。** 多表连接键、连接方向和连接基数无法仅凭少量样例稳定恢复。
4. **数据处理不可观察。** 过滤、聚合、排序和派生指标被埋在一次性 Vega-Lite 中。
5. **无效 transform 被静默忽略。** 图表仍能出现，但预期处理没有发生。
6. **排序和 Top-K 容易错位。** 排序发生在错误的聚合前后阶段，或者只排序视觉编码。
7. **堆叠语义混淆。** 计数对象、分组字段和 color 字段可能不一致。
8. **验证指标错位。** JSON、Schema 和渲染成功被错误地解释为任务正确。

## 4. 推荐架构

### 4.1 Data Catalog

保存表结构、数据类型、主外键、候选连接键、空值率、基数、数值范围、时间格式、分类
值摘要和代表性样例行。完整数据通过只读工具按需访问，不整体进入提示词。

### 4.2 Task Parser

将自然语言转换为独立于 Vega-Lite 的 `TaskIR`：

```json
{
  "intent": "comparison",
  "measures": ["order_count"],
  "dimensions": ["product", "delivery_status"],
  "filters": [],
  "requested_chart": "stacked_bar",
  "ambiguities": []
}
```

### 4.3 Schema Linker and Join Planner

为每个用户概念给出表字段映射、证据和连接路径。对连接键执行类型、键值覆盖率和基数
检查，并明确 `COUNT(*)`、`COUNT(id)` 与 `COUNT(DISTINCT id)`。

### 4.4 Query IR and Executor

大模型生成受 Schema 约束的查询计划，程序将其编译成 SQL，并在 DuckDB、SQLite 或
目标数据库执行。所有复杂连接、过滤、日期解析、多阶段聚合和 Top-K 在这里完成。

### 4.5 Result Table

查询结果表是图表生成与验证的共同事实来源。应保存字段类型、行数、预览、查询血缘和
完整结果的哈希。

### 4.6 Chart Planner

`ChartPlan` 只允许引用结果表真实字段，并明确 mark、x、y、color、detail、stack、
sort、scale 和标题。图表建议规则可以与模型共同完成。

### 4.7 Deterministic Vega-Lite Compiler

最终 Vega-Lite 由程序模板从 `ChartPlan` 编译，而不是让模型自由生成任意 JSON。
Vega-Lite 负责可视编码，避免承担复杂关系查询。

### 4.8 Validators

验证分为：

- 技术：JSON、Schema、Compile、Render、Non-empty、Warnings；
- 数据：结果等价、过滤、聚合、重复计数、排序、Top-K；
- 编码：图表类型、轴、分组、颜色、堆叠、比例尺；
- 可读性：遮挡、类别过多、颜色、图例、刻度和溢出。

自动规则输出“机器预警”，人工标签必须保持可修改并记录来源。

### 4.9 Targeted Repair

根据错误类型回退到最近的责任模块：

| 错误 | 回退模块 |
|---|---|
| 字段不存在 | Schema Linker |
| 连接重复计数 | Join Planner / Query IR |
| 聚合、过滤、Top-K 错误 | Query IR |
| 轴或堆叠错误 | Chart Planner |
| Vega-Lite 语法错误 | Compiler |
| 存在实质歧义 | Candidate Generator / 用户确认 |

修复时不重新自由生成整个答案，避免修复一个问题后引入新的随机错误。

## 5. 推荐输出协议

```json
{
  "status": "success",
  "interpretation": "...",
  "query_plan": {},
  "executed_sql": "...",
  "result_preview": [],
  "chart_plan": {},
  "vega_lite_spec": {},
  "validation": {
    "technical": "pass",
    "data_semantic": "pass",
    "encoding": "pass",
    "readability_warnings": []
  },
  "confidence": 0.91,
  "alternatives": []
}
```

## 6. 结论边界

当前结果足以否定“只要大模型能生成并渲染 Vega-Lite，就可以认为 NL2VIS 成功”的
假设，但还不能证明某一种新架构一定最优。后续需要在相同 VisEval 全量测试集上比较：

1. Direct LLM；
2. Schema only；
3. Schema + sample rows；
4. Schema + summary + on-demand full-data tools；
5. Query IR + SQL execution + deterministic Vega-Lite compiler；
6. 加入执行反馈后的定向修复版本。

