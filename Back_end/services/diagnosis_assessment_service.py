import json

from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
)

from prompts.diagnosis_assessment import (
    DIAGNOSIS_ASSESSMENT_PROMPT,
)

from schemas.diagnosis import (
    DiagnosisAssessment,
    DiagnosisFacts,
)


# ============================================================
# 故障诊断证据评估服务
# ============================================================

class DiagnosisAssessmentService:

    def __init__(
        self,
        llm,
    ):

        # 绑定结构化输出模型
        self.assessor = llm.with_structured_output(
            DiagnosisAssessment,
            method="function_calling",
        )

    # ========================================================
    # 执行故障证据评估
    # ========================================================

    async def assess(
        self,
        *,
        query: str,
        facts: DiagnosisFacts,
        context: str,
    ) -> DiagnosisAssessment:

        # ----------------------------------------------------
        # Step 1：参数校验
        # ----------------------------------------------------

        if not query or not query.strip():

            raise ValueError(
                "用户故障问题不能为空"
            )

        if not context or not context.strip():

            raise ValueError(
                "故障知识上下文不能为空"
            )

        # ----------------------------------------------------
        # Step 2：构建诊断评估输入
        # ----------------------------------------------------

        payload = {

            # 用户当前问题
            "query": query.strip(),

            # 多轮累计故障事实
            "facts": facts.model_dump(
                mode="json",
            ),

            # 已经过权限过滤的知识证据
            "context": context,
        }

        # ----------------------------------------------------
        # Step 3：构建LLM消息
        # ----------------------------------------------------

        messages = [

            SystemMessage(
                content=DIAGNOSIS_ASSESSMENT_PROMPT,
            ),

            HumanMessage(
                content=json.dumps(
                    payload,
                    ensure_ascii=False,
                ),
            ),
        ]

        # ----------------------------------------------------
        # Step 4：调用大模型
        # ----------------------------------------------------

        result = await self.assessor.ainvoke(
            messages
        )

        # ----------------------------------------------------
        # Step 5：检查结构化输出
        # ----------------------------------------------------

        if not isinstance(
            result,
            DiagnosisAssessment,
        ):

            raise ValueError(
                "诊断证据结构化评估失败"
            )

        return result