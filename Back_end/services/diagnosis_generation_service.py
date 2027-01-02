import json
import re

from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
)

from prompts.diagnosis_generation import (
    DIAGNOSIS_GENERATION_PROMPT,
)

from schemas.diagnosis import (
    DiagnosisAssessment,
    DiagnosisEvidenceStatus,
    DiagnosisFacts,
    DiagnosisGeneration,
)


# ============================================================
# 故障诊断建议生成服务
# ============================================================

class DiagnosisGenerationService:

    def __init__(
        self,
        llm,
    ):

        self.generator = llm.with_structured_output(
            DiagnosisGeneration,
            method="function_calling",
        )

    # ========================================================
    # 生成个性化排查建议
    # ========================================================

    async def generate(
        self,
        *,
        query: str,
        facts: DiagnosisFacts,
        assessment: DiagnosisAssessment,
        context: str,
        citations: list[dict],
        suggested_steps: list[str],
    ) -> dict:

        # ====================================================
        # Step 1：检查证据评估状态
        # ====================================================

        if (
            assessment.status
            != DiagnosisEvidenceStatus.SUFFICIENT
        ):

            raise ValueError(
                "当前状态不允许生成建议"
            )

        # ====================================================
        # Step 2：检查输入
        # ====================================================

        if (
            not query.strip()
            or not context.strip()
            or not citations
        ):

            raise ValueError(
                "缺少问题或知识证据"
            )

        # ====================================================
        # Step 3：建立引用白名单
        # ====================================================

        sources = {
            c["ref"]: c
            for c in citations
        }

        if len(sources) != len(citations):

            raise ValueError(
                "候选引用编号重复"
            )

        # ====================================================
        # Step 4：构建模型输入
        # ====================================================

        payload = {

            # 当前用户问题
            "query": query,

            # 多轮累计故障事实
            "facts": facts.model_dump(
                mode="json",
            ),

            # 诊断证据评估结果
            "assessment": assessment.model_dump(
                mode="json",
            ),

            # 完整知识上下文
            "context": context,

            # 历史排查建议
            "suggested_steps": suggested_steps,

            # 允许使用的引用编号
            "allowed_refs": list(sources),
        }

        # ====================================================
        # Step 5：调用大模型
        # ====================================================

        result = await self.generator.ainvoke(
            [
                SystemMessage(
                    content=DIAGNOSIS_GENERATION_PROMPT,
                ),

                HumanMessage(
                    content=json.dumps(
                        payload,
                        ensure_ascii=False,
                    ),
                ),
            ]
        )

        if not isinstance(
            result,
            DiagnosisGeneration,
        ):

            raise ValueError(
                "建议生成失败"
            )

        # ====================================================
        # Step 6：引用校验与格式化
        # ====================================================

        used = {}

        def render(
            text: str,
            refs: list[str],
        ) -> str:

            # 禁止模型自行在正文中生成引用编号
            if re.search(
                r"\[\d+\]",
                text,
            ):

                raise ValueError(
                    "正文不得内嵌引用编号"
                )

            # 引用必须来自当前知识证据
            for ref in refs:

                if ref not in sources:

                    raise ValueError(
                        f"无效引用 {ref}"
                    )

                # 记录实际使用的引用
                used[ref] = sources[ref]

            # 去重并拼接引用
            return text + "".join(
                dict.fromkeys(refs)
            )

        # ====================================================
        # Step 7：生成故障解释
        # ====================================================

        parts = [
            render(
                result.explanation,
                result.explanation_refs,
            )
        ]

        # ====================================================
        # Step 8：检查并格式化排查建议
        # ====================================================

        attempted = {
            s.strip().casefold()
            for s in facts.attempted_steps
        }

        for i, step in enumerate(
            result.steps,
            1,
        ):

            # 拦截名称完全相同的已执行操作
            if step.action.casefold() in attempted:

                raise ValueError(
                    "重复已执行操作"
                )

            text = (
                f"{i}. **{step.action}**\n"
                f"{step.instruction}"
            )

            parts.append(
                render(
                    text,
                    step.refs,
                )
            )

        # ====================================================
        # Step 9：添加反馈引导
        # ====================================================

        parts.append(
            render(
                result.feedback_question,
                [],
            )
        )

        # ====================================================
        # Step 10：返回最终结果
        # ====================================================

        return {

            # 用户最终看到的回答
            "answer": "\n\n".join(parts),

            # 实际使用的知识引用
            "citations": list(
                used.values()
            ),

            # 本轮生成的结构化建议
            "steps": [
                step.model_dump(
                    mode="json",
                )
                for step in result.steps
            ],
        }