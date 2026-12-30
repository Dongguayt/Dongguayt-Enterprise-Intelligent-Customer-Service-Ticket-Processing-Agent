from typing import Literal, TypedDict


class KnowledgeState(TypedDict, total=False):
    """知识问答子图的工作流状态"""

    # ========================================================
    # 1. 用户问题
    # ========================================================

    # 用户原始问题，整个子图执行期间保持不变
    original_query: str

    # 当前用于知识检索的问题，允许被 Query Rewrite 更新
    retrieval_query: str

    # ========================================================
    # 2. 知识访问权限
    # ========================================================

    # 知识库所属工作空间
    knowledge_workspace_id: int

    # 知识访问范围，由后端可信身份确定
    visibility: Literal["CUSTOMER", "INTERNAL"]

    # 当前任务已有的风险标记
    risk_flags: list[str]

    # 已确认的错误码，改写时需要保留
    error_code: str | None

    # ========================================================
    # 3. 知识检索结果
    # ========================================================

    # 构建完成的知识上下文
    context: str

    # 本次检索得到的候选引用
    candidate_citations: list[dict]

    # 是否存在通过权限及版本检查的知识片段
    has_evidence: bool

    # ========================================================
    # 4. 证据评估结果
    # ========================================================

    evidence_status: Literal[
        "SUFFICIENT",
        "NEED_CLARIFICATION",
        "NEED_REWRITE",
        "INSUFFICIENT",
        "CONFLICTING",
    ] | None

    # 证据判断依据
    assessment_reason: str | None

    # 支持回答的引用编号
    supporting_refs: list[int]

    # 需要客户补充的信息
    missing_fields: list[str]

    # ========================================================
    # 5. 执行预算
    # ========================================================

    # 是否启用查询改写
    rewrite_enabled: bool

    # 剩余查询改写次数
    remaining_rewrites: int

    # 剩余追问次数
    remaining_clarifications: int

    # ========================================================
    # 6. 检索及改写记录
    # ========================================================

    # 当前任务的检索次数
    retrieval_count: int

    # 查询改写记录
    rewrite_history: list[dict]

    # 每轮检索的文档编号、耗时等信息
    retrieval_history: list[dict]

    # ========================================================
    # 7. 最终业务输出
    # ========================================================

    # 知识问答子图的执行结果
    knowledge_outcome: Literal[
        "ANSWERED",
        "NEED_CLARIFICATION",
        "HANDOFF",
    ] | None

    # 最终生成的答案
    answer: str | None

    # 最终回答实际使用的引用
    citations: list[dict]

    # 需要向客户提出的问题
    clarification_question: str | None

    # 人工交接原因
    handoff_reason: str | None