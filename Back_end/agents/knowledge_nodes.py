import logging
from time import perf_counter
from typing import Literal

from agents.knowledge_state import KnowledgeState
from services.evidence_assessment_service import (
    EvidenceAssessmentError,
    EvidenceAssessmentService,
)
from services.rag_service import RAGService

from services.query_rewrite_service import (
    QueryRewriteService,
    QueryRewriteError,
)


logger = logging.getLogger(__name__)


# ============================================================
# 统一构建人工交接结果
# ============================================================

def handoff(reason: str) -> dict:
    """构建知识问答子图的人工交接结果"""

    return {
        "knowledge_outcome": "HANDOFF",
        "handoff_reason": reason,
        "answer": None,
        "citations": [],
        "clarification_question": None,
    }


# ============================================================
# 知识问答核心节点
# ============================================================

class KnowledgeNodes:
    """知识问答子图节点集合"""

    def __init__(self, rag: RAGService):

        self.rag = rag

        # 证据评估服务
        self.evaluator = EvidenceAssessmentService(
            rag.llm_service
        )

        # 查询改写服务
        self.rewriter = QueryRewriteService(
            rag.llm_service
        )

    # ========================================================
    # 节点一：知识检索与上下文构建
    # ========================================================

    async def retrieve(
        self,
        state: KnowledgeState,
    ) -> dict:
        """
        执行混合检索、重排序及上下文构建。

        同时记录检索次数、命中文档及检索耗时。
        """

        # 1. 获取检索参数
        query = state["retrieval_query"]

        workspace_id = state["knowledge_workspace_id"]

        visibility = state["visibility"]

        # 2. 更新检索次数
        count = state.get("retrieval_count", 0) + 1

        start = perf_counter()

        # 3. 清理上一轮检索遗留的状态
        update = {
            "retrieval_count": count,

            "context": "",
            "candidate_citations": [],
            "has_evidence": False,

            "evidence_status": None,
            "assessment_reason": None,
            "supporting_refs": [],
            "missing_fields": [],

            "knowledge_outcome": None,
            "answer": None,
            "citations": [],
            "clarification_question": None,
            "handoff_reason": None,
        }

        # 4. 执行知识检索
        try:
            result = await self.rag.retrieve_context(
                query=query,
                workspace_id=workspace_id,
                visibility=visibility,
            )

        except Exception as exc:

            logger.error(
                "知识检索失败 %s",
                type(exc).__name__,
            )

            update.update(
                handoff("RETRIEVAL_FAILED")
            )

        else:

            # 5. 检查是否存在有效知识片段
            if (
                result["has_evidence"]
                and result["context"].strip()
                and result["citations"]
            ):

                update.update(
                    context=result["context"],
                    candidate_citations=result["citations"],
                    has_evidence=True,
                )

            else:

                update.update(
                    handoff("NO_EVIDENCE")
                )

        # 6. 记录当前轮次检索结果
        record = {
            "round": count,

            "doc_ids": list(
                dict.fromkeys(
                    c["doc_id"]
                    for c in update["candidate_citations"]
                )
            ),

            "elapsed_ms": round(
                (perf_counter() - start) * 1000,
                2,
            ),

            "status": update["handoff_reason"] or "OK",
        }

        # 7. 追加检索历史
        update["retrieval_history"] = [
            *state.get("retrieval_history", []),
            record,
        ]

        return update

    # ========================================================
    # 节点二：证据评估
    # ========================================================

    async def assess(
        self,
        state: KnowledgeState,
    ) -> dict:
        """
        判断当前知识证据是否能够回答用户原始问题。
        """

        try:
            result = await self.evaluator.assess(
                state["original_query"],
                context=state["context"],
                citations=state["candidate_citations"],
            )

        except EvidenceAssessmentError:

            return handoff(
                "ASSESSMENT_FAILED"
            )

        return {
            "evidence_status": result.evidence_status.value,

            "assessment_reason": result.reason,

            "supporting_refs": result.supporting_refs,

            "missing_fields": result.missing_fields,

            "clarification_question": (
                result.clarification_question
            ),
        }

    # ========================================================
    # 节点三：生成答案
    # ========================================================

    async def generate(
        self,
        state: KnowledgeState,
    ) -> dict:
        """
        使用已经通过证据评估的知识上下文生成答案。
        """

        # 1. 防止未通过评估的知识进入生成阶段
        if state.get("evidence_status") != "SUFFICIENT":

            return handoff(
                "EVIDENCE_NOT_APPROVED"
            )

        # 2. 重建 RAGService 所需的上下文对象
        context_result = {
            "context": state["context"],
            "citations": state["candidate_citations"],
            "has_evidence": state["has_evidence"],
        }

        # 3. 生成答案
        try:
            result = await self.rag.generate_answer(
                state["original_query"],
                context_result=context_result,
            )

        except Exception as exc:

            logger.error(
                "答案生成失败 %s",
                type(exc).__name__,
            )

            return handoff(
                "GENERATION_FAILED"
            )

        # 4. 处理引用错误、证据不足等业务异常
        if result["status"] != "SUCCESS":

            return handoff(
                result["status"]
            )

        # 5. 返回最终回答与实际引用
        return {
            "knowledge_outcome": "ANSWERED",
            "answer": result["answer"],
            "citations": result["citations"],
        }

    # ========================================================
    # 节点四：查询改写
    # ========================================================

    async def rewrite_query(
        self,
        state: KnowledgeState,
    ) -> dict:
        """
        根据原始问题及证据评估理由执行查询改写。

        当前任务最多允许改写一次。
        改写失败时停止自动检索并交接人工。
        """

        # 1. 再次检查改写条件
        if not can_rewrite(state):

            return handoff(
                "REWRITE_LIMIT"
            )

        # 2. 记录改写开始时间
        start = perf_counter()

        # 3. 消耗唯一的一次改写预算
        update = {
            "remaining_rewrites": 0,
        }

        status = "OK"

        # 4. 调用查询改写服务
        try:

            result = await self.rewriter.rewrite(
                state["original_query"],

                assessment_reason=(
                    state.get("assessment_reason") or ""
                ),
            )

        except QueryRewriteError as exc:

            # 5. 改写失败，保留具体失败原因
            status = str(exc)

            update.update(
                handoff(status)
            )

        else:

            # 6. 只更新检索问题
            # 不修改用户原始问题
            update["retrieval_query"] = (
                result.rewritten_query
            )

        # 7. 保存查询改写执行记录
        update["rewrite_history"] = [
            {
                "status": status,

                "elapsed_ms": round(
                    (perf_counter() - start) * 1000,
                    2,
                ),
            }
        ]

        return update


# ============================================================
# 条件路由一：检索完成后的路径选择
# ============================================================

def after_retrieve(
    state: KnowledgeState,
) -> Literal["assess", "finish"]:
    """判断是否存在可用于评估的知识片段"""

    if state.get("has_evidence"):
        return "assess"

    return "finish"


# ============================================================
# 条件路由二：证据评估后的路径选择
# ============================================================

# ============================================================
# 查询改写资格检查
# ============================================================

def can_rewrite(
    state: KnowledgeState,
) -> bool:
    """
    判断当前任务是否允许执行查询改写。
    """

    return (
        # 1. 查询改写功能已开启
        state.get("rewrite_enabled", True) is True

        # 2. 证据评估明确建议改写
        and state.get("evidence_status") == "NEED_REWRITE"

        # 3. 当前任务仍有一次改写预算
        and state.get("remaining_rewrites") == 1

        # 4. 仅允许首次检索后改写
        and state.get("retrieval_count") == 1

        # 5. 尚未执行过查询改写
        and not state.get("rewrite_history")
    )


# ============================================================
# 条件路由二：证据评估后的路径选择
# ============================================================

def after_assess(
    state: KnowledgeState,
) -> Literal[
    "generate",
    "clarify",
    "rewrite_query",
    "finish",
]:
    """根据证据评估结果决定下一步操作"""

    # 1. 评估服务发生异常
    if state.get("knowledge_outcome") == "HANDOFF":
        return "finish"

    # 2. 证据充分
    if state.get("evidence_status") == "SUFFICIENT":
        return "generate"

    # 3. 客户需要补充信息
    if state.get("evidence_status") == "NEED_CLARIFICATION":
        return "clarify"

    # 4. 满足查询改写条件
    if can_rewrite(state):
        return "rewrite_query"

    # 5. 其他情况停止自动处理
    return "finish"


# ============================================================
# 条件路由三：查询改写后的路径选择
# ============================================================

def after_rewrite(
    state: KnowledgeState,
) -> Literal[
    "retrieve",
    "finish",
]:
    """查询改写完成后的条件路由"""

    # 改写失败，停止自动检索
    if state.get("knowledge_outcome") == "HANDOFF":
        return "finish"

    # 改写成功，重新执行知识检索
    return "retrieve"


# ============================================================
# 节点四：客户追问
# ============================================================

def clarify(
    state: KnowledgeState,
) -> dict:
    """检查追问预算，返回需要客户补充的信息"""

    remaining = state["remaining_clarifications"]

    # 1. 追问预算已耗尽
    if remaining <= 0:

        return handoff(
            "CLARIFICATION_LIMIT"
        )

    # 2. 检查追问信息是否完整
    if (
        not state.get("clarification_question")
        or not state.get("missing_fields")
    ):

        return handoff(
            "INVALID_CLARIFICATION"
        )

    # 3. 消耗一次追问预算
    return {
        "knowledge_outcome": "NEED_CLARIFICATION",

        "remaining_clarifications": remaining - 1,
    }


# ============================================================
# 节点五：结束自动处理并交接人工
# ============================================================

def finish(
    state: KnowledgeState,
) -> dict:
    """
    处理无法继续自动回答的情况。
    """

    # 优先保留已经记录的异常原因
    reason = (
        state.get("handoff_reason")
        or state.get("evidence_status")
    )

    # 区分功能关闭与改写限制
    if reason == "NEED_REWRITE":

        reason = (
            "REWRITE_LIMIT"
            if state.get("rewrite_enabled", True) is True
            else "REWRITE_DISABLED"
        )

    return handoff(
        reason or "UNKNOWN_EVIDENCE_STATUS"
    )