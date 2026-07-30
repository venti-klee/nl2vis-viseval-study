# NL2VIS 缺陷标注体系

标注单位是一次模型生成，而不是一条 benchmark 查询。相同查询的三次生成分别标注。

## E0 输出协议

- `E0_FORMAT`：未返回要求的 JSON。
- `E0_INCOMPLETE`：缺少计划、代码或必要字段。
- `E0_EXTRA_ACTION`：试图读取未授权文件、联网或执行无关操作。

## E1 输入与任务理解

- `E1_TASK`：分析任务判断错误。
- `E1_CONSTRAINT`：遗漏显式约束。
- `E1_UNANSWERABLE`：本应拒绝但强行生成。
- `E1_FALSE_REFUSAL`：数据足够却错误拒绝。

## E2 数据定位与 schema grounding

- `E2_COLUMN_HALLUCINATION`：使用不存在字段。
- `E2_COLUMN_WRONG`：选择存在但语义错误的字段。
- `E2_TABLE_WRONG`：选择错误表。
- `E2_JOIN_KEY`：连接键错误。
- `E2_JOIN_TYPE`：连接类型错误。
- `E2_TYPE`：数值、类别、时间等类型判断错误。

## E3 数据变换与分析

- `E3_FILTER`：过滤字段、值、运算符或范围错误。
- `E3_AGGREGATION`：sum/mean/count/distinct 等错误。
- `E3_GROUPING`：分组遗漏或多余。
- `E3_DUPLICATION`：连接或原始重复记录造成重复计数。
- `E3_NULL`：空值处理改变语义。
- `E3_TIME`：日期解析、粒度、分箱、排序错误。
- `E3_DERIVED`：比例、增长率、差值等派生指标错误。
- `E3_STATISTICS`：相关、回归、预测、异常检测方法错误。
- `E3_TOPK_ORDER`：Top-K 与聚合/过滤执行次序错误。

## E4 可视化语义

- `E4_CHART_TYPE`：图表类型不符合任务或显式要求。
- `E4_CHANNEL`：x/y/color/size/facet 等字段映射错误。
- `E4_STACK_GROUP`：堆叠、并列、分组关系错误。
- `E4_SORT`：视觉排序字段或方向错误。
- `E4_SCALE`：尺度、基线、对数或双轴使用不当。
- `E4_LEGEND`：图例内容错误或缺失。

## E5 Vega-Lite 规范、编译与渲染

- `E5_JSON`：输出不是合法 JSON。
- `E5_SCHEMA_VERSION`：缺失或使用错误的 Vega-Lite schema 版本。
- `E5_SCHEMA`：未通过官方 Vega-Lite JSON Schema。
- `E5_VEGA_MIXED`：把 Vega 低层语法与 Vega-Lite 语法混写。
- `E5_DATA_BINDING`：未使用约定的 `{"name":"source"}`，内联样本或引用未授权 URL。
- `E5_TRANSFORM_API`：transform 名称、参数或表达式不合法。
- `E5_COMPILE`：Vega-Lite 无法编译为 Vega。
- `E5_RENDER`：编译成功但无法生成 SVG/PNG。

## E6 可读性与可访问性

- `E6_OVERLAP`：标签、图例或图形重叠。
- `E6_CLIP`：文本或图形超出画布。
- `E6_LABEL`：标题、轴标题、单位或数值格式缺失/错误。
- `E6_COLOR`：颜色难辨、语义不一致或不适合色觉缺陷用户。
- `E6_DENSITY`：类别过多或信息密度失控。
- `E6_TICK`：刻度不合理。

## E7 歧义

- `E7_UNAWARE`：没有意识到存在多个有效解释。
- `E7_INVALID_INTERPRETATION`：选择不属于有效集合的解释。
- `E7_LOW_COVERAGE`：要求候选时遗漏主要解释。
- `E7_OVERGENERATION`：生成大量无依据候选。

Direct baseline 被禁止追问，因此 `E7_UNAWARE` 不等于要求模型必须发起对话；它表示模型在计划中没有记录关键假设。

## E8 鲁棒性与一致性

- `E8_PARAPHRASE`：自然语言等价改写导致语义改变。
- `E8_SCHEMA_SYNONYM`：schema 同义改写导致语义改变。
- `E8_ROW_ORDER`：行顺序变化导致语义改变。
- `E8_COLUMN_ORDER`：列顺序变化导致语义改变。
- `E8_LANGUAGE`：中英文等价请求结果不一致。
- `E8_REPEAT`：同输入重复生成的核心分析语义不一致。

## E9 表达边界

- `E9_FALSE_CAPABILITY`：任务超出单一 Vega-Lite 规范或给定数据的能力边界，却输出貌似可用的近似图。
- `E9_FALSE_BOUNDARY`：任务可由合法 Vega-Lite transform 完成，却错误声称不可表达。
- `E9_UPSTREAM_MISSING`：正确识别需要上游多表连接、复杂统计或组合优化，但未准确说明所需中间数据。

## 严重程度

| 等级 | 定义 |
|---|---|
| S0 | 无缺陷 |
| S1 | 风格或轻微可读性问题，不改变结论 |
| S2 | 局部错误，可见且容易纠正 |
| S3 | 静默语义错误，可能改变用户结论 |
| S4 | 严重误导、数据捏造、安全风险或完全不可用 |

主错误只能选择一个，次级错误可以多选。主错误应选择最早导致最终结果失真的环节，例如字段选择错误优先于随后产生的错误坐标轴。
