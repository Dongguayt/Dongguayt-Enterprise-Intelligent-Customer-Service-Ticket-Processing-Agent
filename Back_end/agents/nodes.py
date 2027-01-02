import re

from langchain_core.messages import (
    HumanMessage,
    AIMessage,
    RemoveMessage,
)

from prompts.history_summary import HISTORY_SUMMARY_PROMPT
from services.llm_service import LLMService

from agents.state import AgentState

from schemas.agent_analysis import (
    AgentAnalysis,
    RiskFlag,
)

from services.agent_analysis_service import (
    AgentAnalysisService,
    AgentAnalysisError,
)

from services.agent_routing_service import (
    AgentRoutingService,
    RoutingDecision,
)

from agents.knowledge_graph import build_knowledge_graph
from agents.knowledge_state import KnowledgeState

from scripts.parse_knowledge_base import load_manifest

from services.rag_service import RAGService

from agents.business_graph import build_business_graph

from agents.diagnosis_graph import build_diagnosis_graph


from services.chat_model_service import build_chat_model

# 错误码匹配规则
ERROR_CODE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_-])"
    r"(?:"
    r"HTTP\s*[1-5]\d{2}"
    r"|(?:AUTH|IAM|API|WEB|E)-\d{4}"
    r")"
    r"(?![A-Za-z0-9_-])",
    re.IGNORECASE,
)


# 单独出现的 HTTP 状态码
HTTP_STATUS_PATTERN = re.compile(
    r"(?:错误码|状态码|报错|返回|报|实际是|应该是|是)"
    r"\s*[:：]?\s*"
    r"([45]\d{2})"
    r"(?![A-Za-z0-9_-])",
    re.IGNORECASE,
)

# 保留最近 6 轮对话
MAX_HISTORY_ROUNDS = 6

# 历史摘要最大字符数量
MAX_SUMMARY_CHARS = 500


def extract_error_code(query: str) -> str | None:
    """
    从用户输入中提取明确的错误码。

    支持示例：
        HTTP 429
        HTTP401
        E-1006
        AUTH-1001
        IAM-2001
        API-2003
        WEB-3001
        报 429
        429

    存在多个不同错误码且无法明确判断时，
    暂时不更新原有错误码。
    """

    if not query or not query.strip():
        return None

    query = query.strip()

    # 1. 提取明确的更正内容
    correction = re.search(
        r"不是\s*(?:HTTP\s*)?"
        r"(?:\d{3}|[A-Za-z]+-\d{4})"
        r"\s*[,，]?\s*"
        r"(?:而是|是|应该是)\s*(.+)$",
        query,
        re.IGNORECASE,
    )

    if correction:
        query = correction.group(1).strip()

    # 2. 匹配标准错误码
    candidates = []

    for match in ERROR_CODE_PATTERN.finditer(query):

        error_code = match.group().upper()

        # 统一 HTTP 错误码格式
        if error_code.startswith("HTTP"):
            status_code = re.search(
                r"\d{3}",
                error_code,
            ).group()

            error_code = f"HTTP {status_code}"

        candidates.append(error_code)

    # 3. 匹配带有描述词的 HTTP 状态码
    for match in HTTP_STATUS_PATTERN.finditer(query):

        status_code = match.group(1)

        candidates.append(
            f"HTTP {status_code}"
        )

    # 4. 处理用户直接回复数字的情况
    if re.fullmatch(r"[45]\d{2}", query):
        candidates.append(
            f"HTTP {query}"
        )

    # 5. 去重
    candidates = list(dict.fromkeys(candidates))

    # 6. 仅在存在唯一明确结果时返回
    if len(candidates) == 1:
        return candidates[0]

    return None


def load_context(state: AgentState) -> dict:
    """
    节点一：加载当前对话上下文。

    将后端已经校验过的用户消息转换为
    LangChain HumanMessage。
    """

    # 1. 获取当前用户问题
    query = state.get("query", "").strip()

    if not query:
        raise ValueError("当前用户问题不能为空")

    # 2. 获取当前消息 ID
    message_id = state.get("message_id")

    if message_id is None:
        raise ValueError("当前消息 ID 不能为空")

    # 3. 构建用户消息
    human_message = HumanMessage(
        content=query,
        id=f"message_{message_id}",
    )

    # 4. 返回需要更新的状态字段
    updates = {
        "messages": [human_message],
        "query": query,
    }

    # 检测到敏感凭证，直接交由人工处理
    if state.get("sensitive_data_detected", False):

        updates.update({
            "risk_flags": sorted(
                set(state.get("risk_flags", []))
                | {RiskFlag.TOKEN_LEAK.value}
            ),

            "need_human": True,

            "handoff_reason": (
                "用户消息包含疑似真实敏感凭证"
            ),

            "route": None,

            "route_reason": (
                "敏感凭证保护机制触发"
            ),
        })

    return updates


def update_known_info(state: AgentState) -> dict:
    """
    节点二：更新当前已知业务信息。

    1. 提取当前用户提供的错误码。
    2. 保留历史错误码。
    3. 用户纠正错误码时更新最新值。
    4. 更新待补充字段。
    """

    # 1. 获取当前问题
    query = state.get("query", "")

    # 2. 获取历史状态
    previous_error_code = state.get("error_code")

    error_code_history = list(
        state.get("error_code_history", [])
    )

    missing_fields = list(
        state.get("missing_fields", [])
    )

    # 3. 提取当前消息中的错误码
    extracted_error_code = extract_error_code(query)

    # 4. 默认沿用之前的错误码
    current_error_code = previous_error_code

    # 5. 如果用户提供了新的错误码
    if extracted_error_code is not None:

        current_error_code = extracted_error_code

        # 错误码发生变化时，记录修订历史
        if extracted_error_code != previous_error_code:

            error_code_history.append(
                extracted_error_code
            )

    # 6. 已获得错误码，移除相应的待补充字段
    if current_error_code is not None:

        missing_fields = [
            field
            for field in missing_fields
            if field != "error_code"
        ]

    # 7. 返回需要更新的状态字段
    return {
        "error_code": current_error_code,
        "error_code_history": error_code_history,
        "missing_fields": missing_fields,
    }


async def summarize_history(state: AgentState) -> dict:
    """
    节点三：管理对话历史。

    1. 保留最近 6 轮对话。
    2. 将更早的消息合并到历史摘要中。
    3. 使用 RemoveMessage 删除已摘要的消息。
    4. 保留独立存储的结构化业务信息。
    """

    # 1. 获取当前历史消息
    messages = state.get("messages", [])

    # 2. 获取已有历史摘要
    previous_summary = state.get("summary", "")

    # 3. 获取所有用户消息的索引位置
    human_indices = [
        index
        for index, message in enumerate(messages)
        if isinstance(message, HumanMessage)
    ]

    # 4. 未超过 6 轮，无须生成摘要
    if len(human_indices) <= MAX_HISTORY_ROUNDS:
        return {}

    # 5. 确定最近 6 轮对话的起始位置
    cutoff_index = human_indices[-MAX_HISTORY_ROUNDS]

    # 6. 获取需要压缩的旧消息
    old_messages = messages[:cutoff_index]

    if not old_messages:
        return {}

    # 7. 将历史消息转换为文本
    history_parts = []

    for message in old_messages:

        if message.id is None:
            raise ValueError("历史消息缺少消息 ID")

        if isinstance(message, HumanMessage):
            role = "用户"

        elif isinstance(message, AIMessage):
            role = "助手"

        else:
            # 暂不将系统消息和工具原始输出提供给摘要模型
            continue

        history_parts.append(
            f"{role}：{message.content}"
        )

    if not history_parts:
        return {}

    history_text = "\n".join(history_parts)

    # 8. 构建摘要 Prompt
    summary_prompt = f"""
已有历史摘要：

<previous_summary>
{previous_summary or "暂无历史摘要"}
</previous_summary>

需要合并的历史对话：

<history>
{history_text}
</history>

请将已有历史摘要与历史对话合并，
生成一份新的完整摘要。
""".strip()

    # 9. 调用大模型生成历史摘要
    llm_service = LLMService()

    try:
        new_summary = await llm_service.chat(
            messages=[
                {
                    "role": "system",
                    "content": HISTORY_SUMMARY_PROMPT,
                },
                {
                    "role": "user",
                    "content": summary_prompt,
                },
            ],
            temperature=0.1,
            max_tokens=1024,
        )

    finally:
        await llm_service.close()

    # 10. 校验摘要
    new_summary = new_summary.strip()

    if not new_summary:
        raise RuntimeError("历史摘要生成失败")

    if len(new_summary) > MAX_SUMMARY_CHARS:
        raise RuntimeError("历史摘要超过最大字符限制")

    # 11. 构建需要移除的历史消息
    remove_messages = [
        RemoveMessage(id=message.id)
        for message in old_messages
    ]

    # 12. 更新摘要并删除已经压缩的旧消息
    return {
        "summary": new_summary,
        "messages": remove_messages,
    }

# ============================================================
# 意图识别与智能路由
# ============================================================
def _build_decision_update(
    decision: RoutingDecision,
) -> dict:
    """将路由决策转换为 AgentState 更新数据"""

    return {
        "route": (
            decision.route.value
            if decision.route is not None
            else None
        ),
        "route_reason": decision.route_reason,
        "need_human": decision.need_human,
        "handoff_reason": decision.handoff_reason,
        "risk_flags": [
            flag.value for flag in decision.risk_flags
        ],
    }

async def analyze_intent(state: AgentState) -> dict:
    """
    意图识别节点。

    根据当前问题、历史对话和已知业务信息，
    调用大模型生成结构化工单分析结果。
    """

    query = state["query"]

    # 当前消息已经由 load_context 写入 messages
    current_message_id = f"message_{state['message_id']}"

    # 排除当前消息，避免重复传入大模型
    history_messages = [
        message
        for message in state.get("messages", [])
        if message.id != current_message_id
    ]

    analysis_service = AgentAnalysisService()

    try:
        analysis = await analysis_service.analyze(
            query=query,
            history_summary=state.get("summary", ""),
            history_messages=history_messages,
            error_code=state.get("error_code"),
            impact_scope=state.get("impact_scope"),
            attempted_steps=state.get(
                "attempted_steps", []
            ),
        )

    except AgentAnalysisError:
        return {
            "analysis_failed": True,
            "issue_summary": None,
            "category": None,
            "priority": None,
            "suggested_route": None,
            "suggested_route_reason": None,
            "secondary_intents": [],
        }

    finally:
        await analysis_service.close()

    # 合并当前任务已经识别的风险信号
    previous_flags = set(
        state.get("risk_flags", [])
    )

    model_flags = {
        flag.value for flag in analysis.risk_flags
    }

    risk_flags = sorted(
        previous_flags | model_flags
    )

    return {
        "analysis_failed": False,

        # 工单分析结果
        "issue_summary": analysis.summary,
        "category": analysis.category.value,
        "priority": analysis.priority.value,

        # 大模型建议的路径
        "suggested_route": analysis.route.value,
        "suggested_route_reason": analysis.route_reason,

        # 补充业务信息
        "impact_scope": (
            analysis.impact_scope
            or state.get("impact_scope")
        ),
        "missing_fields": analysis.missing_fields,
        "secondary_intents": analysis.secondary_intents,

        # 累计风险标记
        "risk_flags": risk_flags,
    }


def decide_route(state: AgentState) -> dict:
    """
    最终路由决策节点。

    结合大模型分析结果、当前用户输入及历史风险，
    由服务端规则确定最终处理路径。
    """
    previous_risk_flags = [
        RiskFlag(flag)
        for flag in state.get("risk_flags", [])
    ]

    # 模型分析失败时，交由路由服务进行兜底处理
    if state.get("analysis_failed", False):
        analysis = None

    else:
        # 从 AgentState 中恢复结构化分析对象
        analysis = AgentAnalysis.model_validate(
            {
                "summary": state["issue_summary"],
                "category": state["category"],
                "priority": state["priority"],
                "route": state["suggested_route"],
                "route_reason": state[
                    "suggested_route_reason"
                ],
                "impact_scope": state.get("impact_scope"),
                "error_code": state.get("error_code"),
                "missing_fields": state.get(
                    "missing_fields", []
                ),
                "secondary_intents": state.get(
                    "secondary_intents", []
                ),
                "risk_flags": state.get("risk_flags", []),
            }
        )

    decision = AgentRoutingService.decide(
        analysis=analysis,
        previous_risk_flags=previous_risk_flags,
    )

    return _build_decision_update(decision)

# ============================================================
# 业务分支节点
# ============================================================


async def knowledge_node(
    state: AgentState,
) -> dict:
    """
    知识问答业务分支。

    1. 加载当前有效知识版本。
    2. 将 AgentState 转换为 KnowledgeState。
    3. 执行知识问答子图。
    4. 将必要结果返回主图。
    """

    # ========================================================
    # 1. 加载知识库有效版本
    # ========================================================

    rows = load_manifest()

    versions = {
        r["doc_id"].strip(): r["version"].strip()
        for r in rows
    }

    if (
        not versions
        or len(versions) != len(rows)
        or not all(versions)
        or not all(versions.values())
    ):
        raise ValueError("知识库文档清单无效")

    # ========================================================
    # 2. 从主图构建子图初始状态
    # ========================================================

    initial: KnowledgeState = {

        # 用户问题
        "original_query": state["query"],
        "retrieval_query": state["query"],

        # 平台公共知识库
        "knowledge_workspace_id": 0,

        # 当前 Agent 入口为客户自助问答
        "visibility": "CUSTOMER",

        # 保留已知业务信息
        "error_code": state.get("error_code"),

        # 保留风险标记
        "risk_flags": list(
            state.get("risk_flags", [])
        ),

        # 继承当前 AgentRun 的执行预算
        "remaining_rewrites": (
            state["remaining_rewrites"]
        ),

        "remaining_clarifications": (
            state["remaining_clarifications"]
        ),
    }

    # ========================================================
    # 3. 初始化 RAG 服务
    # ========================================================

    rag = RAGService(
        active_versions=versions,
    )

    try:

        # 4. 构建知识问答子图
        graph = build_knowledge_graph(rag)

        # 5. 执行知识问答子图
        result = await graph.ainvoke(initial)

    finally:

        # 6. 释放客户端资源
        await rag.close()

    # ========================================================
    # 7. 获取最终知识问答结果
    # ========================================================

    outcome = result["knowledge_outcome"]

    # ========================================================
    # 8. 将必要业务结果返回 AgentState
    # ========================================================

    return {
        # 当前实际执行的主图分支
        "selected_branch": "knowledge",

        # 子图最终业务结果
        "knowledge_outcome": outcome,

        # 人工交接
        "need_human": outcome == "HANDOFF",

        "handoff_reason": result.get(
            "handoff_reason"
        ),

        # 最终回答及引用
        "answer": result.get("answer"),

        "citations": result.get(
            "citations", []
        ),

        # 客户追问
        "clarification_question": result.get(
            "clarification_question"
        ),

        "missing_fields": result.get(
            "missing_fields", []
        ),

        # 更新执行预算
        "remaining_rewrites": result[
            "remaining_rewrites"
        ],

        "remaining_clarifications": result[
            "remaining_clarifications"
        ],

        # 证据评估结果
        "evidence_status": result.get(
            "evidence_status"
        ),

        "assessment_reason": result.get(
            "assessment_reason"
        ),

        # 检索执行记录
        "retrieval_history": result.get(
            "retrieval_history", []
        ),
    }


async def business_node(
    state: AgentState,
) -> dict:
    """
    BUSINESS 业务查询分支。

    1. 初始化知识库及工具依赖。
    2. 构建 BUSINESS Agent 子图。
    3. 执行多工具协同查询。
    4. 将业务结果同步回主图。
    """

    # ========================================================
    # 1. 加载知识库有效版本
    # ========================================================

    rows = load_manifest()

    versions = {
        row["doc_id"].strip(): row["version"].strip()
        for row in rows
    }

    if (
        not versions
        or len(versions) != len(rows)
        or not all(versions)
        or not all(versions.values())
    ):

        raise ValueError(
            "知识库文档清单无效"
        )

    # ========================================================
    # 2. 初始化 BUSINESS 子图状态
    # ========================================================

    initial = {
        "original_query": state["query"],

        # 真实登录用户身份
        "user_id": state["user_id"],

        "workspace_id": state["workspace_id"],

        # 风险信息
        "risk_flags": list(
            state.get("risk_flags", [])
        ),

        "error_code": state.get("error_code"),

        # 执行预算
        "remaining_rewrites": state[
            "remaining_rewrites"
        ],

        "remaining_clarifications": state[
            "remaining_clarifications"
        ],

        "remaining_tool_calls": state[
            "remaining_tool_calls"
        ],

        "remaining_llm_rounds": state[
            "remaining_llm_rounds"
        ],
    }

    # ========================================================
    # 3. 初始化依赖
    # ========================================================

    llm = build_chat_model()

    rag = RAGService(
        active_versions=versions,
    )

    try:

        # 构建知识问答子图
        knowledge_graph = build_knowledge_graph(
            rag
        )

        # 构建 BUSINESS 子图
        business_graph = build_business_graph(
            llm=llm,
            knowledge_graph=knowledge_graph,
        )

        # 执行业务查询
        result = await business_graph.ainvoke(
            initial
        )

    finally:

        await rag.close()

    # ========================================================
    # 4. 获取执行结果
    # ========================================================

    outcome = result["business_outcome"]

    handoff_reason = result.get(
        "handoff_reason"
    )

    need_human = bool(handoff_reason)

    # ========================================================
    # 5. 返回主图状态
    # ========================================================

    return {

        # 实际执行分支
        "selected_branch": "business",

        # 最终业务状态
        "business_outcome": outcome,

        # 人工处理状态
        "need_human": need_human,

        "handoff_reason": handoff_reason,

        # 最终回答
        "answer": result.get("answer"),

        # 知识库引用
        "citations": result.get(
            "citations", []
        ),

        # 补充问题
        "clarification_question": result.get(
            "clarification_question"
        ),

        # 结构化订阅结果
        "subscription_result": result.get(
            "subscription_result"
        ),

        # 工具执行轨迹
        "tool_history": result.get(
            "tool_history", []
        ),

        # 同步剩余执行预算
        "remaining_tool_calls": result[
            "remaining_tool_calls"
        ],

        "remaining_llm_rounds": result[
            "remaining_llm_rounds"
        ],

        "remaining_rewrites": result[
            "remaining_rewrites"
        ],

        "remaining_clarifications": result[
            "remaining_clarifications"
        ],
    }


async def diagnosis_node(
    state: AgentState,
) -> dict:
    """
    DIAGNOSIS 故障诊断分支。

    1. 加载知识库版本。
    2. 初始化诊断子图状态。
    3. 执行故障诊断。
    4. 将诊断结果映射回主图。
    """

    # ========================================================
    # 1. 加载有效知识库版本
    # ========================================================

    rows = load_manifest()

    versions = {
        row["doc_id"].strip(): row["version"].strip()
        for row in rows
    }

    if (
        not versions
        or len(versions) != len(rows)
        or not all(versions)
        or not all(versions.values())
    ):

        raise ValueError(
            "知识库文档清单无效"
        )

    # ========================================================
    # 2. 初始化诊断子图状态
    # ========================================================

    initial = {

        # 当前用户问题
        "query": state["query"],

        # 主图已经识别的风险
        "risk_flags": state.get(
            "risk_flags",
            [],
        ),

        # 累计故障事实
        "facts": state.get(
            "diagnosis_facts",
            {},
        ),

        # 历史排查建议
        "history": state.get(
            "diagnosis_history",
            [],
        ),

        # 剩余追问次数
        "asks": state["remaining_clarifications"],

        # 剩余改写次数
        "rewrites": state["remaining_rewrites"],

        # 剩余建议轮数
        "rounds": state.get(
            "remaining_advice_rounds",
            3,
        ),

        # 累计知识检索次数
        "searches": state.get(
            "diagnosis_searches",
            0,
        ),
    }

    # ========================================================
    # 3. 初始化服务
    # ========================================================

    llm = build_chat_model(
        temperature=0.0,
    )

    rag = RAGService(
        active_versions=versions,
    )

    try:

        diagnosis_graph = build_diagnosis_graph(
            llm=llm,
            rag=rag,
        )

        # 执行诊断子图
        result = await diagnosis_graph.ainvoke(
            initial
        )

    finally:

        await rag.close()

    # ========================================================
    # 4. 获取诊断结果
    # ========================================================

    outcome = result["outcome"]

    need_human = outcome == "HANDOFF"

    facts = result.get(
        "facts",
        {},
    )

    assessment = result.get(
        "assessment",
        {},
    )

    answer = result.get(
        "answer"
    )

    # ========================================================
    # 5. 映射回主图状态
    # ========================================================

    return {

        # 实际执行分支
        "selected_branch": "diagnosis",

        # 诊断结果
        "diagnosis_outcome": outcome,

        # 人工处理状态
        "need_human": need_human,

        "handoff_reason": result.get(
            "handoff_reason"
        ),

        # 最终回答
        "answer": answer,

        # 实际使用的知识引用
        "citations": result.get(
            "citations",
            [],
        ),

        # 追问内容
        "clarification_question": (
            answer
            if outcome == "NEED_CLARIFICATION"
            else None
        ),

        # 累计故障事实
        "diagnosis_facts": facts,

        # 诊断证据评估
        "diagnosis_assessment": assessment,

        # 历史建议
        "diagnosis_history": result.get(
            "history",
            [],
        ),

        # 知识检索次数
        "diagnosis_searches": result.get(
            "searches",
            0,
        ),

        # 证据评估状态
        "evidence_status": assessment.get(
            "status"
        ),

        # 证据评估依据
        "assessment_reason": assessment.get(
            "assessment_reason"
        ),

        # 用户已经尝试的操作
        "attempted_steps": facts.get(
            "attempted_steps",
            [],
        ),

        # 影响范围
        "impact_scope": facts.get(
            "impact_scope"
        ),

        # 剩余预算
        "remaining_clarifications": result.get(
            "asks",
            initial["asks"],
        ),

        "remaining_rewrites": result.get(
            "rewrites",
            initial["rewrites"],
        ),

        "remaining_advice_rounds": result.get(
            "rounds",
            initial["rounds"],
        ),
    }


def high_risk_node(state: AgentState) -> dict:
    """
    高风险业务分支。

    后续接入审批流程。
    当前阶段禁止执行任何实际写操作。
    """

    return {
        "selected_branch": "high_risk",
        "need_human": True,
    }


def handoff_node(state: AgentState) -> dict:
    """
    人工交接分支。

    后续接入人工客服队列及交接记录。
    """

    return {
        "selected_branch": "handoff",
        "need_human": True,
        "route": None,
        "handoff_reason": (
            state.get("handoff_reason")
            or "无法确定安全可靠的自动处理路径"
        ),
    }