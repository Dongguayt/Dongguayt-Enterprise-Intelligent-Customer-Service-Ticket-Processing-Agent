from schemas.diagnosis import (
    DiagnosisFacts,
    DiagnosisAssessment,
)

from agents.diagnosis_state import (
    DiagnosisState,
)

from services.diagnosis_extraction_service import (
    DiagnosisExtractionService,
)

from services.diagnosis_merge_service import (
    merge_facts,
)

from services.diagnosis_decision_service import (
    DiagnosisDecisionService as Policy,
)

from services.diagnosis_query_service import (
    build_diagnosis_query,
)

from services.diagnosis_assessment_service import (
    DiagnosisAssessmentService,
)

from services.diagnosis_generation_service import (
    DiagnosisGenerationService,
)

from services.query_rewrite_service import (
    QueryRewriteService,
)


# ============================================================
# 1. 统一人工交接结果
# ============================================================

def stop(reason: str) -> dict:

    return {
        "route": "finish",
        "outcome": "HANDOFF",
        "handoff_reason": reason,
        "answer": "需要人工客服继续协助排查。",
        "citations": [],
    }


# ============================================================
# 2. 业务决策转换为子图状态
# ============================================================

def route_decision(
    decision,
    state: DiagnosisState,
) -> dict:

    # --------------------------------------------------------
    # 人工交接
    # --------------------------------------------------------

    if decision.action == "HANDOFF":

        return stop(
            decision.handoff_reason
        )

    # --------------------------------------------------------
    # 用户确认故障解决
    # --------------------------------------------------------

    if decision.action == "RESOLVE":

        return {
            "route": "finish",
            "outcome": "RESOLVED",
            "answer": "已确认故障恢复。",
        }

    # --------------------------------------------------------
    # 提前检查自动排查预算
    # --------------------------------------------------------

    if state["rounds"] <= 0:

        return stop("ADVICE_LIMIT")

    # --------------------------------------------------------
    # 需要补充故障信息
    # --------------------------------------------------------

    if decision.action == "ASK":

        fields = set(
            decision.missing_fields
        )

        # HTTP状态码与业务错误码冲突
        if "http_status" in fields:

            question = (
                "请核对同一次请求的 HTTP 状态码"
                "和业务错误码。"
            )

        # 缺少基本故障信息
        elif fields & {
            "error_code",
            "impact_scope",
        }:

            names = [
                value
                for key, value in [
                    (
                        "error_code",
                        "HTTP 状态码或业务错误码",
                    ),
                    (
                        "impact_scope",
                        "受影响范围",
                    ),
                ]
                if key in fields
            ]

            question = (
                "请补充"
                + "和".join(names)
                + "。"
            )

        # 缺少Retry-After
        elif any(
            "retry" in field.lower()
            for field in fields
        ):

            question = (
                "请只提供本次 Retry-After 的秒数。"
            )

        # 暂不支持的追问字段
        else:

            return stop(
                "UNKNOWN_CLARIFICATION"
            )

        return {
            "route": "finish",
            "outcome": "NEED_CLARIFICATION",
            "answer": question,
            "asks": state["asks"] - 1,
        }

    # --------------------------------------------------------
    # 继续执行其他诊断节点
    # --------------------------------------------------------

    return {
        "route": decision.action.lower(),
    }


# ============================================================
# 3. 故障诊断节点
# ============================================================

class DiagnosisNodes:

    def __init__(
        self,
        llm,
        rag,
    ):

        self.rag = rag

        self.extractor = (
            DiagnosisExtractionService(llm)
        )

        self.assessor = (
            DiagnosisAssessmentService(llm)
        )

        self.generator = (
            DiagnosisGenerationService(llm)
        )

        self.rewriter = QueryRewriteService(
            rag.llm_service
        )

    # ========================================================
    # Node 1：故障事实提取与诊断准备
    # ========================================================

    async def prepare(
        self,
        state: DiagnosisState,
    ) -> dict:

        # 初始化本轮输出
        update = {

            "answer": "",
            "citations": [],
            "assessment": {},
            "outcome": "",
            "handoff_reason": None,

            # 保留历史剩余预算
            "asks": state.get("asks", 2),
            "rewrites": state.get("rewrites", 1),
            "rounds": state.get("rounds", 3),
        }

        # 1. 提取当前轮次故障事实
        new = await self.extractor.extract(
            state["query"]
        )

        # 2. 恢复历史事实
        old = DiagnosisFacts.model_validate(
            state.get("facts", {})
        )

        # 3. 合并事实
        merged = merge_facts(
            old,
            new,
        )

        facts = DiagnosisFacts.model_validate(
            merged["facts"]
        )

        update["facts"] = merged["facts"]

        # 4. 处理旧知识证据
        cache = (
            {}
            if merged["invalidate_evidence"]
            else state.get("cache", {})
        )

        update["cache"] = cache

        # 5. 执行检索前决策
        decision = Policy.decide(
            facts,
            request_human=merged["request_human"],
            code_conflict=merged["code_conflict"],
            risk_flags=state.get("risk_flags", []),
            remaining_clarifications=update["asks"],
        )

        update.update(
            route_decision(
                decision,
                update,
            )
        )

        # 6. 判断是否可以复用知识证据
        if update["route"] == "retrieve":

            key = build_diagnosis_query(
                facts
            )

            update["search_query"] = key

            if cache.get("key") == key:

                update["route"] = "assess"

        return update

    # ========================================================
    # Node 2：知识检索
    # ========================================================

    async def retrieve(
        self,
        state: DiagnosisState,
    ) -> dict:

        evidence = await self.rag.retrieve_context(
            query=state["search_query"],
            workspace_id=0,
            visibility="CUSTOMER",
        )

        count = state.get(
            "searches",
            0,
        ) + 1

        # 检查知识证据
        if not (
            evidence["has_evidence"]
            and evidence["context"].strip()
            and evidence["citations"]
        ):

            return {
                **stop("NO_EVIDENCE"),
                "cache": {},
                "searches": count,
            }

        # 使用原始故障Query作为缓存标识
        facts = DiagnosisFacts.model_validate(
            state["facts"]
        )

        key = build_diagnosis_query(
            facts
        )

        return {

            "cache": {
                "key": key,
                "evidence": evidence,
            },

            "searches": count,

            "route": "assess",
        }

    # ========================================================
    # Node 3：诊断证据评估
    # ========================================================

    async def assess(
        self,
        state: DiagnosisState,
    ) -> dict:

        facts = DiagnosisFacts.model_validate(
            state["facts"]
        )

        evidence = state["cache"]["evidence"]

        # 1. 调用LLM评估证据
        assessment = await self.assessor.assess(
            query=state["query"],
            facts=facts,
            context=evidence["context"],
        )

        # 2. 执行评估后决策
        decision = Policy.decide_after_assessment(
            assessment,
            remaining_clarifications=state["asks"],
            remaining_rewrites=state["rewrites"],
            remaining_advice_rounds=state["rounds"],
        )

        return {

            **route_decision(
                decision,
                state,
            ),

            "assessment": assessment.model_dump(
                mode="json",
            ),
        }

    # ========================================================
    # Node 4：检索问题改写
    # ========================================================

    async def rewrite(
        self,
        state: DiagnosisState,
    ) -> dict:

        remaining = state["rewrites"] - 1

        try:

            result = await self.rewriter.rewrite(
                state["search_query"],
                assessment_reason=(
                    state["assessment"]["assessment_reason"]
                ),
            )

        except Exception:

            return {
                **stop("REWRITE_FAILED"),
                "rewrites": remaining,
            }

        return {

            "search_query": result.rewritten_query,

            "rewrites": remaining,

            # 新一轮检索不再使用旧缓存
            "cache": {},

            "route": "retrieve",
        }

    # ========================================================
    # Node 5：生成个性化排查建议
    # ========================================================

    async def generate(
        self,
        state: DiagnosisState,
    ) -> dict:

        evidence = state["cache"]["evidence"]

        history = state.get(
            "history",
            [],
        )

        # 恢复完整历史建议
        suggested_steps = [

            step["action"]
            + "："
            + step["instruction"]

            for turn in history
            for step in turn["steps"]
        ]

        # 调用建议生成服务
        output = await self.generator.generate(

            query=state["query"],

            facts=DiagnosisFacts.model_validate(
                state["facts"]
            ),

            assessment=DiagnosisAssessment.model_validate(
                state["assessment"]
            ),

            context=evidence["context"],

            citations=evidence["citations"],

            suggested_steps=suggested_steps,
        )

        # 保存本轮建议
        current_turn = {

            "steps": output["steps"],

            "citations": output["citations"],
        }

        return {

            "route": "finish",

            "outcome": "WAITING_FEEDBACK",

            "answer": output["answer"],

            "citations": output["citations"],

            # 成功生成后扣减预算
            "rounds": state["rounds"] - 1,

            # 追加历史建议
            "history": history + [current_turn],
        }