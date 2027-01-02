from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
)

from prompts.diagnosis_extraction import DIAGNOSIS_EXTRACTION_PROMPT
from schemas.diagnosis import DiagnosisExtraction


# ============================================================
# 2. 故障事实提取服务
# ============================================================

class DiagnosisExtractionService:

    def __init__(
        self,
        llm,
    ):

        self.extractor = llm.with_structured_output(
            DiagnosisExtraction,
            method="function_calling",
        )

    # --------------------------------------------------------
    # 提取当前轮次故障事实
    # --------------------------------------------------------

    async def extract(
        self,
        query: str,
    ) -> DiagnosisExtraction:

        if not query or not query.strip():

            raise ValueError(
                "故障信息不能为空"
            )

        messages = [
            SystemMessage(
                content=DIAGNOSIS_EXTRACTION_PROMPT,
            ),

            HumanMessage(
                content=query.strip(),
            ),
        ]

        result = await self.extractor.ainvoke(
            messages
        )

        if not isinstance(
            result,
            DiagnosisExtraction,
        ):

            raise ValueError(
                "故障信息结构化提取失败"
            )

        return result