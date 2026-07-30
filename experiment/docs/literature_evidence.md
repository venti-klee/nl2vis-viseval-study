# 文献证据与研究定位

检索时间：2026-07-26。

## 核心证据

### VisEval（IEEE VIS / TVCG 2024）

VisEval 包含2,524条查询、146个数据库，并将生成质量分为有效性、合法性和可读性。论文的错误分析表明，LLM 图表会出现：

- 无效代码与不存在的 API；
- 幻觉字段；
- 重复数据未清理造成重复计数；
- 错误的过滤、聚合或统计对象；
- 图表类型和视觉通道映射错误；
- 排序字段或方向错误；
- 图例、刻度、标签和画布溢出问题。

论文中 GPT-4 在 Matplotlib 设置下的 pass rate 为75.27%，综合质量分为2.89/5。该数值属于论文当时的模型版本，不代表当前模型，后续实验只复用其问题定义和评估思想。

- 论文：https://arxiv.org/abs/2407.00981
- 项目：https://github.com/microsoft/VisEval

### nvBench-Rob（ICDE 2025）

该研究针对自然语言改写和 schema 同义替换构造鲁棒性测试。论文报告，Prompt4Vis 在原始随机划分 nvBench 上准确率为70.73%，在单项和双项扰动下出现超过50个百分点的下降；RGVisNet 从85.17%下降到双扰动条件下的24.81%。

它支持本项目的核心假设：经典 benchmark 的高分可能部分来自对显式列名和固定表达的依赖。

- 论文：https://hdzhangust.github.io/static/files/papers/2025%20ICDE%20Robustness.pdf

### nvBench 2.0（NeurIPS 2025）

nvBench 2.0 包含7,878条查询、24,076个有效可视化、780张表和153个领域。其关键变化是从“一条查询—唯一答案”转向“一条查询—多个有效解释”，并显式标注字段选择、图表类型、通道映射和数据变换等歧义。

- 论文：https://arxiv.org/abs/2503.12880
- 项目：https://github.com/HKUSTDial/nvBench-2.0

### Text2Vis（EMNLP 2025）

Text2Vis 包含1,985个样本和20多种图表，覆盖多轮、多图、动态检索、预测、统计分析、异常检测和不可回答查询。论文错误分析包括：

- 语法与运行时错误；
- 数据导入和日期解析失败；
- 多步计算与指标选择错误；
- 标签、比例尺、颜色等清晰度问题；
- 忽略指令约束；
- 代码或数据定义不完整。

论文报告其直接推理设置下 GPT-4o 的 pass rate 为26%，跨模态迭代框架提升到42%。本研究采用前者作为“直接生成”问题证据，不把后者的 Agent 结构预设为解决方案。

- 论文：https://aclanthology.org/2025.emnlp-main.1622/
- 项目：https://github.com/vis-nlp/Text2Vis

### nvAgent（ACL 2025）

nvAgent 将 NL2VIS 拆为数据库处理、可视化规划和代码验证，重点处理多表复杂查询。论文在 VisEval 上报告相对基线的单表和多表提升。其意义是证明多表 schema linking、连接与验证是独立困难环节，而不是要求本研究直接复用三代理结构。

- 论文：https://aclanthology.org/2025.acl-long.960/
- 项目：https://github.com/geliang0114/nvAgent

### CHARTAF / CHARTUIE-8K（NAACL 2025）

该工作指出图表评价具有多解性和主观性，单一参考代码或参考图片不足以覆盖有效设计。CHARTAF 提供参考无关的分数与细粒度反馈，CHARTUIE-8K 提供8,000多个交互实例。

- 论文：https://aclanthology.org/2025.naacl-long.232/
- 项目入口：https://chartsquared.github.io

## 权威开源系统参考

这些项目用于选择对照条件和理解工程实践，不作为本研究的直接基线：

- LIDA：数据摘要、目标生成、代码生成、解释、评价与修复。  
  https://github.com/microsoft/lida
- Data Formulator：概念驱动的数据变换与可视化，允许用户查看数据、公式、解释和代码。  
  https://github.com/microsoft/data-formulator
- NL4DV：将自然语言解析为属性、分析任务和 Vega-Lite 可视化规格。  
  https://github.com/nl4dv/nl4dv
- Chat2VIS：较早的 prompt-to-Python 直接图表代码生成系统。  
  https://github.com/frog-land/Chat2VIS_Streamlit

## 研究空白

现有研究分别覆盖了语义正确性、鲁棒性、歧义、多表和复杂任务，但仍缺少一个统一实验同时回答：

1. 现代通用 LLM 在单轮直接生成条件下的分层错误率；
2. 运行成功与数据语义正确之间的差距；
3. 同一模型跨查询改写、schema 改写和重复采样的一致性；
4. 中文真实请求与英文合成 benchmark 之间的差异；
5. 何种失败应当通过澄清、验证、约束或数据处理解决。

本项目的第一阶段目标是建立这一统一缺陷图谱，而不是提出完整系统。

