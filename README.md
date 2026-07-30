# NL2VIS Direct-LLM VisEval Study

这是一个面向 Vega-Lite 的 NL2VIS 实证研究项目。项目使用 DeepSeek API，在官方
VisEval 全量测试集上评估“大模型直接接收自然语言、表结构和有限样例行，然后一次性
生成 Vega-Lite”的能力。

本仓库同时包含：

- 2,524 个 VisEval NL–VIS 配对的全量实验结果；
- Vega-Lite Schema、编译、渲染、非空和警告检查；
- 基于 VisEval 官方 `chart_check`、`data_check` 的语义评估适配；
- 可浏览全部案例、参考答案和自动证据的结果工作台；
- 从实验失败模式推导出的 NL2VIS 系统结构建议。

## 核心结论

| 指标 | 数量 | 占 2,524 个样例 |
|---|---:|---:|
| 生成 Vega-Lite Spec | 1,807 | 71.6% |
| 严格技术通过 | 1,558 | 61.7% |
| 成功渲染且非空 | 1,701 | 67.4% |
| 最终语义合法 | 907 | 35.9% |
| 有图但语义失败 | 794 | 31.5% |

实验显示，主要瓶颈不是选择柱状图、折线图或散点图，而是得到正确的数据结果：

- 1,705 个可评估图表中，1,701 个图表类型正确；
- 但只有 1,195 个通过数据检查；
- 最终只有 907 个同时满足图表类型、数据和排序要求；
- 单表任务通过率为 56.4%，多表任务仅为 1.3%；
- Easy 任务通过率 76.2%，Extra Hard 任务仅为 2.1%。

因此，“成功渲染”不能作为 NL2VIS 正确性的代理指标。

![VisEval 全量实验概览](assets/viseval-case-detail.png)

下面的真实案例中，Vega-Lite Schema、编译、渲染、非空和图表类型全部通过，但数据
检查失败。这是典型的静默语义错误。

![技术通过但数据失败](assets/viseval-case-validation.png)

![错误图表仍可正常显示](assets/viseval-chart-vs-spec.png)

## 推荐系统结构

实验支持将 NL2VIS 拆分为可执行、可验证的阶段：

```mermaid
flowchart LR
    Q["自然语言"] --> I["任务解析与歧义检测"]
    D["Schema、统计摘要、完整数据工具"] --> L["字段定位与连接规划"]
    I --> L
    L --> IR["查询计划 Query IR"]
    IR --> SQL["SQL / DuckDB 执行"]
    SQL --> T["验证后的结果表"]
    T --> C["Chart Plan"]
    C --> VL["确定性 Vega-Lite 编译"]
    VL --> V["技术、语义、可读性验证"]
    V --> O["图表、Spec 与证据"]
    V -- "失败" --> IR
```

关键设计原则：

1. 复杂数据处理和多表连接由 SQL/查询引擎执行，不交给 Vega-Lite。
2. 大模型生成 `TaskIR`、`QueryPlan` 和 `ChartPlan`，程序生成最终 Vega-Lite。
3. Vega-Lite 只引用查询结果表中真实存在的字段。
4. 技术检查与语义检查分开记录。
5. 存在实质歧义时输出多个候选或询问用户。
6. 最终输出包含 SQL、结果表、Vega-Lite、图表和验证证据。

完整分析见 [docs/RESULTS_AND_ARCHITECTURE.md](docs/RESULTS_AND_ARCHITECTURE.md)。

## 实验设置

- 数据集：Microsoft VisEval，固定提交
  `e31f904bce65b029d2b5fa0edb3be786a73a5452`
- 样例数：2,524 个 NL–VIS 配对
- 模型：`deepseek-v4-flash`
- 输入条件：相关表字段信息 + 每张表前 10 行
- 输出：结构化分析计划 + Vega-Lite v6
- 重复次数：1
- 温度：0；Thinking 启用；Reasoning effort 为 high
- 数据绑定：`{"name": "source"}`

完整数据没有全部进入提示词。对 VisEval 全量任务估算，完整数据提示合计约需
3.57 亿输入 token，部分单例会接近或超过百万 token，因此它不适合作为统一的直接
提示条件。完整数据应由系统通过 SQL、文件或数据库工具按需访问。

## 运行结果工作台

```powershell
cd web
npm install
npm run dev
```

打开 `http://localhost:3000/`，选择“VisEval 全量实验”。

工作台支持：

- 浏览 2,524 个案例；
- 按单表/多表、难度和结果筛选；
- 查看模型图表和 Vega-Lite；
- 查看官方 SQL/VQL 与参考结果；
- 查看 Schema、编译、渲染、数据、排序证据；
- 定位静默错误和 benchmark 数据风险。

## 复现实验

设置 API 环境变量，密钥不会写入配置或结果：

```powershell
$env:DEEPSEEK_API_KEY = "your-key"
```

运行基线：

```powershell
cd experiment
python scripts/run_direct_baseline.py `
  --config configs/experiment.deepseek-v4-flash.viseval-full.json `
  --manifest data/viseval_full/viseval_full_2524.csv `
  --output runs/viseval_full.jsonl
```

本仓库保留了实验脚本和聚合/逐例结果，但没有重复分发 VisEval 的完整数据库副本。
请从 [Microsoft VisEval](https://github.com/microsoft/VisEval) 获取官方数据。

## 结果文件

- `experiment/data/viseval_full/VISEVAL_FULL_FINAL_REPORT.json`
- `experiment/data/viseval_full/viseval_full_technical_summary.json`
- `experiment/data/viseval_full/viseval_full_semantic_summary_v2.json`
- `experiment/data/viseval_full/viseval_full_semantic_eval_v2.jsonl`
- `experiment/data/viseval_full/viseval_full_deepseek_v4_flash_sample_rows_dedup.jsonl`

## 研究限制

- 当前全量结论来自一个模型、一个输入条件和一次生成，不能直接外推到所有大模型。
- `chart_check` 和 `data_check` 复用 VisEval 官方实现；排序检查使用单独报告的
  Vega 可见 mark 屏幕顺序适配器。
- 已识别 10 个 benchmark 风险案例；排除后通过率为 36.08%，不改变总体结论。
- 执行中曾因两个进程并行造成 1,499 次重复 API 调用。最终结果按
  `started_at_unix` 保留最早响应，不挑选更优答案，重复记录不进入指标。
- 估算成本只覆盖去重后保留的 2,524 次调用；实际账单还包含重复调用。

## 数据来源与归属

VisEval 数据集和官方评估逻辑归原项目及其贡献者所有。项目固定版本和适配差异记录在
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

