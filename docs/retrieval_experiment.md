# ServicePilot 知识库检索对照实验

## 1. 实验背景

ServicePilot 是一个面向企业客服场景的智能工单处理系统，通过 RAG（Retrieval-Augmented Generation，检索增强生成）技术，为用户问题提供知识库支持。

在企业客服场景中，用户提出的问题具有多种不同的表达形式，例如：

- 自然语言咨询：取消订阅后服务是不是立即停止？
- 精确错误码查询：E-1006 是什么原因，怎么解决？
- 产品规则查询：Starter 套餐一次最多能导入多大的文件和多少行？
- 权限规则查询：哪个角色可以管理知识库文档和 API Token？
- 故障排查：HTTP 429 应该如何处理？

不同类型的问题对检索算法提出了不同要求。语义检索能够处理同义表达和自然语言描述，关键词检索能够捕捉错误码、产品名称和专业术语等信息。

为了评估不同检索策略在当前业务场景下的实际表现，本项目设计了四组对照实验，分别从文档召回能力、排序质量和检索耗时三个方面进行分析，为后续 RAG 系统的技术选型提供依据。

---

## 2. 实验目的

本次实验主要研究以下问题：

1. Dense Retrieval 和 BM25 在当前知识库中的检索表现有何差异？
2. 使用 RRF 融合两路检索结果能否提高召回率和排序质量？
3. 引入 Reranker 能否改善混合检索的排序结果？
4. Reranker 带来的检索质量提升需要付出多少额外的时间成本？
5. 如何在检索质量与系统响应速度之间进行权衡？

---

## 3. 实验环境与数据集

### 3.1 技术环境

| 组件 | 技术方案 |
| --- | --- |
| 编程语言 | Python |
| 向量数据库 | Milvus |
| 向量检索 | Dense Vector Search |
| 相似度度量 | COSINE |
| 关键词检索 | BM25 |
| 稀疏向量检索 | Sparse Vector Search |
| 排名融合算法 | Reciprocal Rank Fusion（RRF） |
| 重排服务 | DashScope Rerank API |
| 异步任务管理 | asyncio |
| 实验结果存储 | CSV |

Embedding 和 Reranker 的具体模型由项目环境变量及对应 Service 配置管理。

### 3.2 知识库

实验使用 ServicePilot 配套的模拟企业知识库 FlowDesk，共包含 45 份原始知识文档，涵盖以下业务内容：

- 产品功能与套餐说明
- 常见问题解答（FAQ）
- API 接口说明
- 故障排查手册
- 客服标准操作流程（SOP）
- 历史工单案例

知识文档经过解析、Chunk 切分、元数据提取及向量化处理后存储至 Milvus。

每个 Chunk 保留以下主要元数据：

| 字段 | 含义 |
| --- | --- |
| chunk_id | 知识片段唯一标识 |
| doc_id | 所属文档唯一标识 |
| title | 文档标题 |
| content | 知识片段正文 |
| version | 文档版本 |
| visibility | 文档可见范围 |
| workspace_id | 所属工作空间 |
| module | 业务模块 |
| doc_type | 文档类型 |
| source | 原始文档来源 |
| chunk_index | 片段在文档中的位置 |

通过保留原始文档信息，可以支持后续的检索评测、权限过滤和引用溯源。

### 3.3 评测数据集

使用知识库配套的 `retrieval_gold_set.json` 作为开发阶段评测集，共包含 20 道人工标注的问题。

评测集主要包含以下字段：

| 字段 | 含义 |
| --- | --- |
| query_id | 问题唯一标识 |
| question | 用户原始问题 |
| expected_doc_ids | 预期命中的正确文档 ID |
| expected_chunk_ids | 预期命中的正确知识片段 ID |
| answer_points | 预期回答要点 |

部分评测问题如下：

| Query ID | Question | Expected Document |
| --- | --- | --- |
| RAG-001 | 连续输错密码几次会锁定账号？锁定多久？ | FD-FAQ-001 |
| RAG-002 | Starter 套餐一次最多能导入多大的文件和多少行？ | FD-PRD-001 |
| RAG-003 | 导入 CSV 必须有哪些列？event_time 应该是什么格式？ | FD-PRD-006 |
| RAG-004 | E-1006 是什么原因，怎么解决？ | FD-TS-003 |
| RAG-008 | HTTP 429 应该如何处理？ | FD-TS-005 |
| RAG-017 | Data Import 的 E-1003 是什么？ | FD-TS-003 |
| RAG-020 | 客服多久没有收到客户回复后可以关闭等待中的工单？ | FD-SOP-003 |

实验过程中仅将 `question` 作为检索输入。

`expected_doc_ids` 和 `expected_chunk_ids` 仅用于离线指标计算，`answer_points` 用于人工核验，避免将标准答案引入检索过程。

---

## 4. 实验方案

本次实验设置四组检索方案。

| 实验组 | 检索方案 | 实验目的 |
| --- | --- | --- |
| A | Dense | 评估单独语义检索的效果 |
| B | BM25 | 评估单独关键词检索的效果 |
| C | Dense + BM25 + RRF | 评估混合检索与排名融合的效果 |
| D | Dense + BM25 + RRF + Reranker | 评估相关性重排带来的收益 |

### 4.1 实验组 A — Dense Retrieval

Dense Retrieval 通过 Embedding 模型将用户问题转换为稠密向量，并使用余弦相似度计算 Query 与知识片段之间的向量相似程度。

余弦相似度计算公式为：

$$
\operatorname{CosineSimilarity}(q,d)
=
\frac{q \cdot d}{\|q\| \|d\|}
$$

其中：

- $q$ 表示用户问题的 Embedding 向量。
- $d$ 表示知识片段的 Embedding 向量。

检索流程：

1. 对用户 Query 进行向量化。
2. 使用 Milvus 执行稠密向量检索。
3. 获取相似度排名前 20 的 Chunk。
4. 按照 `doc_id` 去重。
5. 获取排名前 5 的 Document 并计算评价指标。

Dense Retrieval 主要用于评估语义检索在自然语言问题、同义表达和业务描述中的表现。

### 4.2 实验组 B — BM25

BM25 是一种基于词项匹配的文本相关性计算算法，综合考虑词频、逆文档频率及文档长度等因素。

其常见计算形式为：

$$
\operatorname{BM25}(Q,D)
=
\sum_{i=1}^{n}
\operatorname{IDF}(q_i)
\cdot
\frac{f(q_i,D)(k_1+1)}
{f(q_i,D)+k_1(1-b+b\frac{|D|}{avgdl})}
$$

其中：

- $f(q_i,D)$ 表示词项在文档中的出现次数。
- $\operatorname{IDF}(q_i)$ 表示逆文档频率。
- $|D|$ 表示文档长度。
- $avgdl$ 表示平均文档长度。
- $k_1$ 和 $b$ 为算法参数。

检索流程：

1. 将用户原始 Query 输入 Milvus。
2. 使用 BM25 执行稀疏向量检索。
3. 获取排名前 20 的 Chunk。
4. 按照 `doc_id` 去重。
5. 获取排名前 5 的 Document 并计算评价指标。

BM25 主要用于评估关键词、错误码、产品名称及专业术语的匹配能力。

### 4.3 实验组 C — Hybrid Retrieval + RRF

Dense 和 BM25 使用不同的相关性计算方式，两路原始检索分数具有不同的数值尺度和分布，直接相加可能导致某一路检索结果占据主导地位。

因此，本项目使用 Reciprocal Rank Fusion（RRF）算法融合两路检索结果。

RRF 根据候选结果在各检索列表中的排名计算融合分数。

$$
\operatorname{RRF}(d)
=
\sum_{r \in R}
\frac{1}{k+\operatorname{rank}_r(d)}
$$

其中：

- $R$ 表示参与融合的检索结果列表集合。
- $\operatorname{rank}_r(d)$ 表示候选片段在第 $r$ 路检索结果中的排名，排名从 1 开始。
- $k$ 为平滑参数，本次实验取 60。
- 候选片段未出现在某一路检索结果中时，该路贡献为 0。

例如，某个 Chunk 在 Dense 中排名第 2，在 BM25 中排名第 5，则其融合分数为：

$$
\operatorname{RRF}(d)
=
\frac{1}{60+2}
+
\frac{1}{60+5}
\approx 0.031514
$$

实验流程：

1. Dense 检索 Top-20 Chunk。
2. BM25 检索 Top-20 Chunk。
3. 按照 `chunk_id` 合并两路候选。
4. 累加每个 Chunk 的 RRF 分数。
5. 按照融合分数降序排列。
6. 保留融合后的 Top-20 Chunk。
7. 按照 `doc_id` 去重，计算 Document Top-5 指标。

实验脚本使用 Python 实现 RRF 融合，以便保留原始排名并分析融合过程。业务检索服务使用 Milvus 内置的 `RRFRanker`。

### 4.4 实验组 D — Hybrid Retrieval + RRF + Reranker

RRF 主要依据候选片段在不同检索列表中的排名进行融合，融合阶段没有直接分析 Query 与候选片段正文之间的具体相关性。

在 RRF 融合的基础上，本项目引入 Reranker，对候选片段进行进一步的相关性评分和重新排序。

检索流程如下：

```mermaid
flowchart TD
    A[用户 Query] --> B[Dense Retrieval]
    A --> C[BM25 Retrieval]

    B --> D[Dense Top-20 Chunks]
    C --> E[BM25 Top-20 Chunks]

    D --> F[RRF Fusion]
    E --> F

    F --> G[Top-20 Candidate Chunks]

    G --> H[保留 RRF 原始排名]
    G --> I[Reranker 重排]

    H --> J[Document 去重]
    I --> K[Document 去重]

    J --> L[RRF Document Top-5]
    K --> M[Reranker Document Top-5]

    L --> N[Recall@5 / MRR@5]
    M --> N
```

Reranker 接收用户原始问题和候选 Chunk 正文，通过 DashScope Rerank API 获取相关性分数及重新排序后的结果。

实验中设置：

```python
top_n = len(documents)
```

保留全部候选片段的重排结果，便于分析每个 Chunk 的排名变化。

根据 Reranker 返回的原始索引 `index` 恢复对应的 Chunk 元数据，确保重排过程不会丢失文档来源和版本等信息。

---

## 5. 实验参数与控制变量

为了保证不同检索策略之间具有可比性，本次实验使用相同的开发评测集、知识库及权限过滤配置。

| 参数 | 实验配置 |
| --- | --- |
| Query Count | 20 |
| Workspace ID | 0 |
| Visibility | INTERNAL |
| Dense Top-K | 20 |
| BM25 Top-K | 20 |
| Dense Metric | COSINE |
| Sparse Metric | BM25 |
| RRF K | 60 |
| Reranker Candidate Top-K | 20 |
| Evaluation Top-K | 5 |
| Evaluation Level | Document |

### 5.1 数据一致性检查

在最终汇总阶段，对不同实验报告进行逐题校验。

| 检查项目 | 检查结果 |
| --- | --- |
| Query ID 一致性 | 通过 |
| Question 内容一致性 | 通过 |
| Expected Document IDs 一致性 | 通过 |
| Document Top-5 评价口径 | 通过 |
| 原始 RRF 与配对 RRF Top-5 一致性 | 20/20 |
| 逐题评价指标重新计算 | 通过 |

### 5.2 RRF 候选范围说明

原始 `evaluate_rrf.py` 对全部融合候选进行 Document 去重。

`evaluate_reranker.py` 则先截取融合后的 Top-20 Chunk，再分别计算重排前后的 Document 指标。

为保证 Reranker 对照实验的公平性，最终汇总采用 `evaluate_reranker.py` 中的配对 RRF 结果，使 RRF 与 RRF + Reranker 使用完全相同的候选集合。

经过逐题验证，两种 RRF 实现流程在本次 20 道问题上的 Document Top-5 结果完全一致。

该结论仅适用于当前实验数据。对于其他数据集，两种候选截断方式仍可能产生不同结果。

---

## 6. 评价指标

本次实验主要使用 Document Recall@5、Document MRR@5 和平均检索耗时作为评价指标。

### 6.1 Chunk 级评价与 Document 级评价

知识库中的一份 Document 通常会被切分为多个 Chunk。

例如：

| Document ID | Chunk ID |
| --- | --- |
| FD-FAQ-001 | FD-FAQ-001-v1.0-001 |
| FD-FAQ-001 | FD-FAQ-001-v1.0-002 |
| FD-FAQ-001 | FD-FAQ-001-v1.0-003 |

因此，检索系统可以从两个不同粒度进行评价。

| 评价粒度 | Ground Truth | 评价目标 |
| --- | --- | --- |
| Chunk | expected_chunk_ids | 是否命中人工标注的具体知识片段 |
| Document | expected_doc_ids | 是否命中人工标注的正确知识文档 |

Dense 和 BM25 基线实验同时记录 Chunk 级与 Document 级指标。

四种方案的最终对照实验统一采用 Document 级指标，使用 `expected_doc_ids` 作为 Ground Truth。

Document 去重采用首次出现保留策略，保留每份文档排名最高的 Chunk 所对应的位置。

```python
def deduplicate_by_doc_id(results):

    seen = set()
    unique_results = []

    for result in results:

        doc_id = result["doc_id"]

        if doc_id not in seen:
            seen.add(doc_id)
            unique_results.append(result)

    return unique_results
```

需要注意，命中正确文档并不能保证命中了包含完整答案的具体片段。

因此，Document 级指标用于评价文档检索能力，Chunk 级指标和后续引用核验用于进一步评价实际证据质量。

### 6.2 Recall@5

Recall@5 用于衡量前 5 个检索结果覆盖了多少预期正确文档。

对于单个问题：

$$
\operatorname{Recall@5}(q)
=
\frac{|D_q^5 \cap G_q|}{|G_q|}
$$

其中：

- $D_q^5$ 表示去重后的前 5 个检索文档。
- $G_q$ 表示该问题的标准答案文档集合。

例如：

```text
Expected Documents  = [A, B]
Retrieved Documents = [A, C, D, E, F]
```

共存在两份正确文档，实际命中一份。

$$
\operatorname{Recall@5}=\frac{1}{2}=0.5
$$

最终实验指标采用所有问题 Recall@5 的算术平均值。

$$
\operatorname{MeanRecall@5}
=
\frac{1}{N}
\sum_{i=1}^{N}
\operatorname{Recall@5}(q_i)
$$

### 6.3 MRR@5

MRR（Mean Reciprocal Rank）用于衡量第一个正确文档在检索结果中的排名。

首先计算每道题的 Reciprocal Rank（RR）。

$$
\operatorname{RR@5}(q)=
\begin{cases}
\frac{1}{r_q}, & r_q \leq 5 \\
0, & \text{otherwise}
\end{cases}
$$

其中，$r_q$ 表示第一个正确文档的排名，未命中时记为无穷大。

例如：

```text
Expected Documents  = [A, B]
Retrieved Documents = [C, D, A, B, E]
```

第一个正确文档 A 排名第 3。

$$
\operatorname{RR@5}=\frac{1}{3}\approx0.3333
$$

最终计算全部问题的平均倒数排名：

$$
\operatorname{MRR@5}
=
\frac{1}{N}
\sum_{i=1}^{N}
\operatorname{RR@5}(q_i)
$$

| 首个正确文档排名 | RR@5 |
| --- | ---: |
| 1 | 1.0000 |
| 2 | 0.5000 |
| 3 | 0.3333 |
| 4 | 0.2500 |
| 5 | 0.2000 |
| Top-5 未命中 | 0.0000 |

Recall@5 关注正确文档的覆盖程度，MRR@5 关注首个正确文档的位置。

两个指标结合使用能够同时评价检索系统的召回能力和排序质量。

### 6.4 检索耗时

使用 Python 的 `time.perf_counter()` 统计各检索阶段的执行耗时。

```python
start_time = time.perf_counter()

# Execute retrieval

elapsed_ms = (
    time.perf_counter() - start_time
) * 1000
```

本次离线实验中，Dense 与 BM25 采用串行调用。

RRF 总耗时为：

$$
T_{RRF}
=
T_{Dense}+T_{BM25}+T_{Fusion}
$$

加入 Reranker 后的总耗时为：

$$
T_{Total}
=
T_{RRF}+T_{Reranker}
$$

统计范围包括各阶段实际 Service 调用及相关网络请求耗时，不包括 Service 初始化、CSV 导出和 LLM 回答生成时间。

实验耗时用于分析当前检索方案的时间成本，不能直接等同于线上接口的端到端响应时间。

---

## 7. 实验结果

### 7.1 四种检索方案对比

在相同的 20 道开发评测问题上，得到以下结果。

| Method | Document Recall@5 ↑ | Document MRR@5 ↑ | Avg Latency (ms) ↓ |
| --- | ---: | ---: | ---: |
| Dense | 0.9750 | 0.6292 | 131.454 |
| BM25 | 0.8500 | 0.5842 | **17.441** |
| Dense + BM25 + RRF | 0.9500 | 0.5683 | 379.783 |
| Dense + BM25 + RRF + Reranker | **1.0000** | **0.7417** | 593.500 |

> Dense 和 BM25 的耗时来源于基线实验，RRF 和 RRF + Reranker 的耗时来源于同一次配对实验。不同运行批次可能受到网络状态、服务负载等因素影响，因此跨批次耗时仅作为参考。

### 7.2 Dense 与 BM25 基线结果

基线实验同时记录了 Chunk 级和 Document 级指标。

| Metric | Dense | BM25 |
| --- | ---: | ---: |
| Document Recall@5 | **0.9750** | 0.8500 |
| Document MRR@5 | **0.6292** | 0.5842 |
| Chunk Recall@5 | **0.7500** | 0.6500 |
| Chunk MRR@5 | **0.5142** | 0.4992 |
| Avg Latency (ms) | 131.454 | **17.441** |

Dense 在当前评测集的四项检索质量指标上均优于 BM25，而 BM25 具有更低的平均检索耗时。

同时，Dense 的 Document Recall@5 达到 97.5%，Chunk Recall@5 为 75.0%，两者相差 22.5 个百分点。

该结果说明，检索到正确文档之后，仍然可能没有找到人工标注的具体答案片段。后续需要结合 Chunk 级评价和引用核验进一步分析证据质量。

### 7.3 Reranker 收益分析

对相同的 RRF Top-20 候选 Chunk 分别执行原始排序评价和 Reranker 重排评价。

| Metric | RRF | RRF + Reranker | Change |
| --- | ---: | ---: | ---: |
| Document Recall@5 | 0.9500 | 1.0000 | +0.0500 |
| Document MRR@5 | 0.5683 | 0.7417 | +0.1733 |
| Avg Latency (ms) | 379.783 | 593.500 | +213.718 |

根据未舍入的原始实验数据计算：

- Recall@5 提升 5 个百分点。
- MRR@5 相对提升约 30.5%。
- 平均检索耗时增加约 213.72 ms。
- 平均检索耗时相对增加约 56.3%。

对全部 20 道问题进行逐题统计：

| 首个正确文档排名变化 | 问题数量 | 占比 |
| --- | ---: | ---: |
| 排名改善 | 7 | 35% |
| 排名不变 | 12 | 60% |
| 排名下降 | 1 | 5% |

Reranker 对部分问题具有明显的排序改善效果，同时也存在将原本排名靠前的正确文档降低的情况。

### 7.4 Reranker 延迟分析

进一步统计 Reranker 独立调用阶段的耗时。

| Metric | Latency (ms) |
| --- | ---: |
| Mean | 213.718 |
| P50 | 140.745 |
| P95 | 347.129 |
| Max | 1271.001 |

其中，RAG-008 的 Reranker 调用耗时达到 1271.001 ms，明显高于其余多数请求。

平均耗时受到个别高延迟请求的影响。考虑到本次实验仅包含 20 次重排请求，以上分位数仅用于描述本次运行结果。

---

## 8. 典型案例分析

### 8.1 案例一：正确知识片段从第 15 名提升至第 1 名

**Query ID：RAG-004**

> E-1006 是什么原因，怎么解决？

预期正确文档为 `FD-TS-003`。

| Rank | RRF | RRF + Reranker |
| ---: | --- | --- |
| 1 | FD-CASE-004 | **FD-TS-003** |
| 2 | FD-API-003 | FD-FAQ-003 |
| 3 | FD-FAQ-007 | FD-API-003 |
| 4 | FD-CASE-002 | FD-CASE-004 |
| 5 | FD-CASE-003 | FD-CASE-002 |

评价结果：

| Metric | RRF | RRF + Reranker |
| --- | ---: | ---: |
| Recall@5 | 0.0000 | 1.0000 |
| RR@5 | 0.0000 | 1.0000 |

进一步查看 Chunk 排名变化：

| Chunk ID | RRF Rank | Rerank Rank | Rank Change |
| --- | ---: | ---: | ---: |
| FD-TS-003-v1.0-001 | 15 | 1 | +14 |
| FD-TS-003-v1.0-004 | 11 | 8 | +3 |

此问题中，正确文档所属的知识片段已经出现在 RRF Top-20 候选集合中，但原始排序未能使其进入 Document Top-5。

经过 Reranker 重新评分后，`FD-TS-003-v1.0-001` 从第 15 名提升至第 1 名，使正确文档成功进入最终检索结果。

该案例说明，初步召回成功后，排序质量仍然会直接影响最终的 Top-K 检索效果。

### 8.2 案例二：召回率不变，正确文档排名改善

**Query ID：RAG-017**

> Data Import 的 E-1003 是什么？

预期正确文档为 `FD-TS-003`。

| Rank | RRF | RRF + Reranker |
| ---: | --- | --- |
| 1 | FD-FAQ-002 | **FD-TS-003** |
| 2 | FD-CASE-002 | FD-PRD-006 |
| 3 | FD-API-003 | FD-API-003 |
| 4 | **FD-TS-003** | FD-FAQ-002 |
| 5 | FD-PRD-006 | FD-CASE-002 |

评价结果：

| Metric | RRF | RRF + Reranker |
| --- | ---: | ---: |
| Recall@5 | 1.0000 | 1.0000 |
| RR@5 | 0.2500 | 1.0000 |

两种方案均能够在 Top-5 中找到正确文档，但 Reranker 将其从第 4 名提升至第 1 名。

该案例体现了 Recall 和 MRR 两种指标的互补性。仅观察 Recall@5 无法体现此次排序改善。

### 8.3 案例三：Reranker 导致正确文档排名下降

**Query ID：RAG-001**

> 连续输错密码几次会锁定账号？锁定多久？

预期正确文档为 `FD-FAQ-001`。

| Rank | RRF | RRF + Reranker |
| ---: | --- | --- |
| 1 | **FD-FAQ-001** | FD-PRD-003 |
| 2 | FD-CASE-001 | **FD-FAQ-001** |
| 3 | FD-PRD-003 | FD-CASE-001 |
| 4 | FD-TS-001 | FD-TS-001 |
| 5 | FD-PRD-010 | FD-PRD-010 |

评价结果：

| Metric | RRF | RRF + Reranker |
| --- | ---: | ---: |
| Recall@5 | 1.0000 | 1.0000 |
| RR@5 | 1.0000 | 0.5000 |

查看重排模型的相关性评分：

| Chunk ID | Reranker Score |
| --- | ---: |
| FD-PRD-003-v1.0-003 | 0.998401 |
| FD-FAQ-001-v1.0-002 | 0.997305 |

两个候选片段的相关性得分非常接近。

按照当前 Ground Truth，Reranker 将正确文档从第 1 名降低至第 2 名，导致 RR@5 下降。

对于此类问题，后续可以人工核验其他高分候选是否同样包含有效答案，进一步检查知识库内容重叠和 Ground Truth 标注的完整性。

---

## 9. 实验结论与技术选型

### 9.1 Dense 优于单独 BM25 检索

在当前开发评测集上，Dense 的 Document Recall@5 和 MRR@5 均高于 BM25。

Dense 具备较好的整体检索能力，可以作为后续检索优化的主要质量基线。

BM25 具有较低的检索耗时，其对错误码和专业术语等问题的独立贡献仍需通过更大规模的分类评测进行验证。

### 9.2 RRF 融合未超过 Dense 基线

在当前参数配置下，RRF 的 Document Recall@5 为 0.9500，MRR@5 为 0.5683，均低于 Dense 单独检索。

可能的原因包括：

- Dense 与 BM25 在当前业务语料中的检索质量存在差异。
- 等权 RRF 可能将两路共同召回但相关性较弱的片段排到更高位置。
- 单路检索中排名靠前的正确片段可能在融合后受到影响。
- 当前 RRF 平滑参数和候选数量仍有优化空间。

以上为待验证的原因假设，后续可通过控制变量实验进一步分析。

### 9.3 Reranker 改善了混合检索的排序质量

在相同 RRF Top-20 候选集合上，引入 Reranker 后：

- Document Recall@5 从 0.9500 提升至 1.0000。
- Document MRR@5 从 0.5683 提升至 0.7417。
- MRR@5 相对提升约 30.5%。
- 平均额外耗时约为 213.72 ms。

实验表明，Reranker 在当前开发评测集上具有较好的排序优化效果。

同时，Reranker 的能力受到初始候选集合的限制。如果正确知识片段未进入候选集合，重排模型无法通过重新排序找回该片段。

### 9.4 当前技术选型

综合考虑当前实验的检索质量与响应成本，暂定使用以下方案作为后续 RAG 知识问答模块的主要检索方案：

```text
Dense Retrieval + BM25 + RRF + Reranker
```

建议采用以下参数作为后续业务验证的起点：

| Parameter | Value |
| --- | ---: |
| Dense Top-K | 20 |
| BM25 Top-K | 20 |
| RRF K | 60 |
| Reranker Candidate Top-K | 20 |
| LLM Context Top-K | 5 |

需要区分离线评价与实际回答生成的处理方式：

- 离线检索评价使用去重后的 Document Top-5。
- 实际回答生成使用经过权限、版本及证据有效性检查的 Chunk Top-5。
- 最终回答需要保留文档编号、版本和知识片段来源，以支持引用溯源。

当前实验尚未验证 Dense + Reranker 方案，因此暂时无法确定 BM25 和 RRF 在引入重排模型后是否仍然具有独立的增益。

最终技术选型需要结合独立测试集、回答质量和端到端响应时间进一步确定。

---

## 10. 实验复现

### 10.1 文件结构

```text
Back_end/
├── scripts/
│   ├── evaluate_retrieval_baseline.py
│   ├── evaluate_rrf.py
│   ├── evaluate_reranker.py
│   └── summarize_retrieval_results.py
│
├── services/
│   ├── embedding_service.py
│   ├── retrieval_service.py
│   └── rerank_service.py
│
└── reports/
    ├── retrieval_baseline.csv
    ├── rrf_evaluation.csv
    ├── rerank_evaluation.csv
    ├── rerank_rank_changes.csv
    ├── retrieval_compare.csv
    └── retrieval_comparison_detail.csv
```

实验脚本与业务服务分离，通过复用已有检索接口完成独立评测，避免实验逻辑侵入业务代码。

### 10.2 前置条件

运行实验前需要完成以下准备工作：

- 安装项目依赖。
- 启动 Milvus 服务。
- 创建 `servicepilot` Database。
- 完成 `knowledge_chunks` Collection 初始化。
- 完成知识文档解析、Chunk 切分及向量入库。
- 配置 Embedding 和 Reranker 服务。
- 确保评测集路径正确。
- 配置项目所需环境变量。

API Key 等敏感信息通过本地 `.env` 文件管理，不提交至 Git 仓库。

### 10.3 运行命令

在 `Back_end` 目录下依次执行以下命令。

#### Step 1. Dense 和 BM25 基线评测

```bash
uv run python -m scripts.evaluate_retrieval_baseline
```

生成：

```text
reports/retrieval_baseline.csv
```

#### Step 2. RRF 混合检索评测

```bash
uv run python -m scripts.evaluate_rrf
```

生成：

```text
reports/rrf_evaluation.csv
```

#### Step 3. Reranker 重排评测

```bash
uv run python -m scripts.evaluate_reranker
```

生成：

```text
reports/rerank_evaluation.csv
reports/rerank_rank_changes.csv
```

#### Step 4. 汇总四种检索方案

```bash
uv run python -m scripts.summarize_retrieval_results
```

生成：

```text
reports/retrieval_compare.csv
reports/retrieval_comparison_detail.csv
```

汇总脚本仅依赖已有 CSV 文件，无需再次执行向量检索或调用模型 API。

### 10.4 实验报告说明

| 文件 | 内容 | 数据量 |
| --- | --- | ---: |
| [retrieval_baseline.csv](../Back_end/reports/retrieval_baseline.csv) | Dense 和 BM25 基线评测结果 | 40 |
| [rrf_evaluation.csv](../Back_end/reports/rrf_evaluation.csv) | RRF 混合检索评测结果 | 20 |
| [rerank_evaluation.csv](../Back_end/reports/rerank_evaluation.csv) | RRF 与 Reranker 配对评测结果 | 20 |
| [rerank_rank_changes.csv](../Back_end/reports/rerank_rank_changes.csv) | 重排前后 Chunk 排名变化 | 400 |
| [retrieval_compare.csv](../Back_end/reports/retrieval_compare.csv) | 四种检索方案汇总结果 | 4 |
| [retrieval_comparison_detail.csv](../Back_end/reports/retrieval_comparison_detail.csv) | 四种检索方案逐题对照结果 | 20 |

排名变化按照以下公式计算：

$$
\Delta Rank = Rank_{RRF} - Rank_{Reranker}
$$

- 正数表示排名提升。
- 负数表示排名下降。
- 0 表示排名不变。

排名变化报告中的 `is_relevant` 根据所属文档是否位于 `expected_doc_ids` 中进行判断，仅表示该 Chunk 属于标注的正确文档。

---

## 11. 实验局限性与后续优化

### 11.1 评测集规模有限

当前实验仅使用 20 道模拟企业客服问题，属于开发阶段评测。

由于样本数量有限，个别问题可能对整体指标产生较大影响，现有结果不能直接代表真实生产环境中的检索效果。

后续将使用独立留出评测集进行验证，降低开发阶段反复测试及参数调整带来的评估偏差。

### 11.2 补充 Dense + Reranker 对照实验

当前实验中，Dense 单独检索的表现优于 RRF。

因此，后续可以增加以下对照方案：

```text
Dense Retrieval + Reranker
```

通过比较 Dense + Reranker 和 Dense + BM25 + RRF + Reranker，进一步判断 BM25 和 RRF 是否能够在重排阶段提供额外的有效候选。

### 11.3 优化混合检索参数

后续可以围绕以下参数开展控制变量实验：

- Dense 与 BM25 的候选数量。
- RRF 平滑参数。
- Weighted RRF 融合权重。
- Reranker 候选数量。
- 不同问题类型下的检索策略。

### 11.4 优化检索延迟

后续可尝试以下优化方法：

- Dense 与 BM25 并行检索。
- 减少重复的 Collection 加载操作。
- 优化 Embedding 请求的异步执行方式。
- 对高频问题进行缓存。
- 根据问题类型和检索结果决定是否启用重排。
- 增加预热和重复测试，统计 P50、P95 等延迟指标。

### 11.5 完善端到端 RAG 评价

当前实验主要评价 Retrieval 阶段的表现，尚未覆盖完整的回答生成过程。

后续将增加以下评价维度：

- Chunk Recall@5
- Chunk MRR@5
- Answer Correctness
- Faithfulness
- Citation Accuracy
- 无依据问题拒答表现
- 端到端响应时间
- Token 消耗与 API 调用成本

Document Recall@5 达到 100% 仅表示在当前开发评测集中，所有标注的正确文档均出现在对应问题的前五份检索文档中。

该结果不能直接代表知识片段命中率、回答准确率或业务问题解决率。

---

## 12. 总结

本项目围绕企业客服知识库检索场景，构建了包含语义检索、关键词检索、混合检索以及相关性重排的离线评测流程。

在当前 20 道开发评测问题上，Dense + BM25 + RRF + Reranker 取得了四种方案中最高的 Document Recall@5 和 Document MRR@5，分别为 1.0000 和 0.7417。

相较于相同候选集合下的 RRF，Reranker 将 MRR@5 相对提升约 30.5%，平均额外耗时约为 214 ms。

实验同时发现，等权 RRF 在当前知识库上未超过 Dense 单独检索，后续仍需进一步验证混合召回的独立贡献。

本次实验结果为 ServicePilot 后续的知识问答、上下文组装、引用溯源以及检索策略优化提供了数据依据。