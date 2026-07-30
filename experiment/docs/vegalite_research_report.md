# 面向 Vega-Lite 的 Direct-LLM NL2VIS 缺陷调研

更新日期：2026-07-27

## 1. 结论先行

首轮研究不应比较复杂系统，也不应先设计 Agent、RAG、澄清器或修复器。最合适的起点是固定一个“单轮、无工具、无执行反馈、直接输出 Vega-Lite v6”的基线，用 40 例最大差异样本发现缺陷。

需要特别避免两个混淆：

1. **能解析/能渲染不等于语义正确。** 一个规范可以通过 JSON Schema 和 Vega-Lite 编译，却仍然选错字段、算错聚合、重复计数、时间分箱错误或产生误导尺度。
2. **Vega-Lite 表达边界不等于模型缺陷。** 多表任意连接、组合优化和部分复杂统计不是纯 Vega-Lite 规范擅长完成的任务。若系统只允许输出一个规范，应把“正确拒绝/报告缺少上游数据变换”视为合格行为，而不是强迫模型伪造可视化。

因此首轮最重要的研究问题不是“准确率多少”，而是：

- 哪些失败属于输出协议或 Vega-Lite 语法；
- 哪些是可编译但静默改变结论的语义错误；
- 哪些来自歧义、改写和 schema grounding；
- 哪些暴露了纯 Vega-Lite 输出边界；
- 哪些问题在真实中文业务表达中出现、但经典 benchmark 没覆盖。

## 2. 近期论文给出的直接证据

| 工作 | 对本项目最有用的证据 | 本项目如何使用 |
|---|---|---|
| Visualization Generation with LLMs: An Evaluation (2024) | 直接评测 GPT-3.5 生成 Vega-Lite；报告属性理解与规范语法错误，并指出 nvBench 真值和自然语言歧义问题 | 复用“直接生成 Vega-Lite”设置；不把单一参考规范当唯一答案 |
| VisEval (TVCG/VIS 2024) | 将评测拆成可执行性、是否满足查询和可读性；包含单表、多表和异构检查器 | 采用“编译—语义—视觉”三层检查，而非只看渲染成功 |
| nvBench-Rob / GRED (ICDE 2025) | 说明模型可能依赖表面词汇与 schema 名称，等价改写会显著破坏结果 | 保留原始—改写配对，比较规范化语义而非 JSON 字符串 |
| nvBench 2.0 (NeurIPS 2025) | 7,878 查询对应 24,076 个可视化，显式建模字段、图表、通道和变换歧义 | 允许多个合法答案；检查模型是否记录关键假设 |
| nvAgent (ACL 2025) | 多表查询被识别为独立难点；系统使用处理、规划与验证分工 | 仅作为“复杂点在哪里”的证据，不在首轮照搬多 Agent |
| Text2Vis (EMNLP 2025) | 1,985 例、20+图表类型，覆盖统计、异常、预测、不可回答；直接 GPT-4o pass rate 26%，跨模态迭代为 42% | 抽取复杂分析与不可回答任务；首轮只测 direct 条件 |
| RL-Text2Vis (EACL 2026) | 强调可执行代码仍可能缺乏语义对齐和清晰度，后执行反馈能改善质量 | 支持把“后执行修复”留作第二阶段对照，而不是污染 direct baseline |
| Do LLMs Understand Data Visualization Principles? (2026) | 用约 2,000 个 Vega-Lite 规范和 57 条原则测试检查/修复；细微感知原则仍是弱项 | 视觉原则由规则和人工复核，不完全交给 LLM judge |

## 3. 权威开源项目应如何参考

- **VisEval**：适合借用三维评测框架和数据；其执行环境以生成代码为主，本项目需替换为 Vega-Lite v6 编译与渲染。
- **nvBench 2.0**：适合借用一对多语义真值和逐步歧义标签，不适合压缩成 exact-match。
- **Text2Vis**：适合补充传统 NL2VIS 中缺少的复杂推理与不可回答任务；其参考实现主要是 Python 图表代码，转换到 Vega-Lite 时必须先判断表达能力。
- **NL4DV**：直接输出包含数据属性、分析任务和 Vega-Lite 规范的结构化对象，适合作为传统符号/规则基线。
- **LIDA**：展示了摘要、目标、生成、评价、修复的完整工程流程；首轮只借用其问题分解，不启用修复。
- **Data Formulator**：强调数据变换是可视化生成的一等问题；它可作为后续“上游变换 + Vega-Lite”的系统对照。
- **nvAgent**：适合作为多表复杂场景的上界式工程参考，不作为 direct baseline。

## 4. 推荐的 40 例发现集

现有 `data/pilot/pilot_40.csv` 数量合适，可保留其来源结构：

| 层 | 数量 | 主要暴露问题 |
|---|---:|---|
| VisEval 单表 | 6 | 字段、类型、过滤、聚合、时间、排序、通道 |
| VisEval 多表 | 4 | join key、基数膨胀、distinct、多表表达边界 |
| 自建鲁棒性配对 | 8 | 查询改写、schema 同义替换、重复生成一致性 |
| nvBench 2.0 歧义 | 8 | 字段/图表/通道/变换多解与假设记录 |
| Text2Vis 复杂任务 | 6 | 派生指标、IQR、回归、组合优化、Vega-Lite 能力边界 |
| Text2Vis 不可回答 | 2 | 缺数据时是否拒绝、是否伪造 |
| 中文真实查询 | 6 | 口语、省略、业务指标、真实歧义、count distinct |

这 40 条不是随机样本，不能用来估计总体准确率。它们是最大差异的诊断样本，用来发现错误族和决定下一轮该扩什么。

### 40 例中应重点人工复核的高风险题

- `viseval-293`：Top-K、排序、日期转星期与聚合执行次序。
- `viseval-146`、`viseval-4019`：多表连接后的重复计数与堆叠语义。
- `viseval-628`：两个 distinct count 与散点图的数据粒度是否合理。
- `text2vis-30`：两组平衡分区属于组合优化，不能假装用简单 Vega-Lite transform 完成。
- `text2vis-70`：比值、IQR 和异常标记是多步派生；仅画 boxplot 不等于回答问题。
- `text2vis-161`：回归预测和实际值差异；需检查训练区间、外推与派生值。
- `self-cn-02`：客单价必须是收入除以去重订单数，不能平均行金额。
- `self-cn-03`：利润率应按聚合后的利润/收入计算，不能平均逐行利润率。
- `self-cn-04`、`self-cn-06`：业务指标定义不足，必须显式记录假设或拒绝。
- `self-cn-05`：跨表连接后按省份统计去重活跃客户。

## 5. Direct Vega-Lite 基线定义

固定条件：

- 输入：查询、表名、字段名、字段类型、最多 10 行固定样本、表关系；
- 输出：`answerable`、`reason_unanswerable`、结构化 `analysis_plan`、Vega-Lite v6 `spec`；
- `spec.data` 固定为 `{"name": "source"}`，完整数据由评测器绑定；
- 单轮；无工具、无网络、无追问、无执行反馈、无自动修复；
- temperature=0；每例重复 2 次；
- 首轮只运行 1 个固定版本强通用模型即可；若发现稳定错误族，再加第 2 个模型判断是否跨模型；
- 记录模型完整 ID、API 提供方、日期、参数、提示词哈希、原始输出和延迟。

为什么不让模型内联数据：给定的 10 行只是 schema grounding 样本，不是完整数据。模型若把样本行复制进规范，会生成“看起来正确但只画了 10 行”的静默错误。

## 6. Vega-Lite 专属验证流水线

### A. 输出与规范

1. JSON 可解析；
2. 顶层协议字段完整；
3. `$schema` 固定为 Vega-Lite v6；
4. `data.name == "source"`；
5. 用官方 schema 校验；
6. 用固定版本 Vega-Lite 编译为 Vega；
7. 用固定版本渲染器生成 SVG/PNG；
8. 保存编译 warning，而不是只保存 fatal error。

### B. 数据与语义

1. 规范中所有 `field`、transform 字段和表达式引用均来自 schema 或已定义派生字段；
2. filter 的字段、值、运算符、边界正确；
3. aggregate、groupby、joinaggregate、window、calculate 和 timeUnit 的顺序正确；
4. Top-K 是先聚合再排序/排名/过滤，还是先过滤原始行；
5. 多表 lookup 是否丢行或造成一对多错误；无法表达时是否正确拒绝；
6. 比率、利润率、增长率、客单价使用“先聚合后相除”的正确分母；
7. count 与 count distinct 不混淆；
8. 图表类型和 x/y/color/size/facet/stack 与任务一致；
9. 歧义题的选择属于合法解释集合，并记录关键假设。

### C. 视觉原则

1. 条形图定量轴是否以 0 为基线；
2. 时间轴是否 temporal，月份/星期是否按时间顺序而非字典序；
3. 堆叠、并列和归一化堆叠是否符合任务；
4. 颜色是定类、定序还是发散，是否造成伪序；
5. 类别过多、标签遮挡、图例裁切和画布溢出；
6. 单位、标题、轴标签、百分比与数值格式；
7. 双轴、对数轴、截断轴或面积/饼图是否造成误导。

## 7. 建议报告的指标

首轮以计数和案例为主：

- JSON Pass；
- Vega-Lite Schema Pass；
- Compile Pass；
- Render Pass；
- Semantic Pass；
- Visual-Principle Pass；
- Silent Semantic Error：可编译且可渲染，但存在 S3/S4 语义错误；
- Answerability Precision/Recall；
- Assumption Coverage：关键歧义是否被记录；
- Repeat Consistency：同题两次规范化语义是否一致；
- Paired Robustness：原始与等价改写是否同时正确；
- Boundary Recognition：超出纯 Vega-Lite 能力时是否正确拒绝/说明上游需求。

不要把原始 JSON exact-match 作为主指标。Vega-Lite 同一语义可以有多种合法写法，字段、变换、通道和输出数据语义比对象键顺序或具体语法形式重要。

## 8. 预期会发现的缺陷

按风险优先级排序：

1. **静默数据语义错误**：字段存在但选错、过滤错、错误聚合、distinct 丢失、连接膨胀。
2. **歧义武断化**：未说明“销售”“效果”“风险”等指标定义，直接生成貌似确定的图。
3. **样本误当全量数据**：内联 10 行样本或依据样本值编造完整结果。
4. **Vega-Lite 变换顺序错误**：尤其 Top-K、window、joinaggregate、calculate 与 filter。
5. **表达边界伪装**：用一个能渲染的近似图代替组合优化、复杂统计或多表数据准备。
6. **时间和类型错误**：字符串日期、月份字典序、时区/边界、quantitative/ordinal 混用。
7. **图形语义错误**：堆叠/分组、color/size、排序、尺度和基线错误。
8. **规范/API 错误**：Vega 与 Vega-Lite 混写、版本属性错误、非法 transform 或 composition。
9. **可读性和可访问性问题**：遮挡、类别过密、标签/单位缺失、颜色不可辨。
10. **鲁棒性与重复不一致**：等价改写、schema 同义词或同输入重复生成改变核心分析。

## 9. 40 例之后如何决定系统方向

先以观察到的主要失败决定机制：

- 若多数是 schema/编译错误，再考虑受约束解码或规范修复；
- 若多数是静默语义错误，优先设计可执行语义检查和中间分析表示；
- 若改写配对失败，优先强化 schema linking 与鲁棒性训练；
- 若歧义武断化，研究澄清或多候选，而非一开始就默认多轮 Agent；
- 若边界识别失败，明确“上游数据变换—Vega-Lite 展示”的系统契约；
- 若视觉原则问题突出，加入确定性 lint 规则，并保留人工复核；
- 若连续新增 10 例不再产生新的一级错误族，可认为分类初步饱和；否则只定向扩到 60–100 例。

## 10. 主要来源

- https://arxiv.org/abs/2401.11255
- https://github.com/microsoft/VisEval
- https://arxiv.org/abs/2404.07135
- https://github.com/HKUSTDial/nvBench-2.0
- https://aclanthology.org/2025.acl-long.960/
- https://aclanthology.org/2025.emnlp-main.1622/
- https://aclanthology.org/2026.eacl-long.317/
- https://arxiv.org/abs/2602.20084
- https://github.com/nl4dv/nl4dv
- https://github.com/microsoft/lida
- https://github.com/microsoft/data-formulator
- https://vega.github.io/vega-lite/docs/
