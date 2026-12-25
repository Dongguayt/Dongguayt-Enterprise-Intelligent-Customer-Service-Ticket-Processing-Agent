import json


class ContextService:
    """RAG 上下文构建服务"""

    @staticmethod
    def build_context(
        results: list[dict],
        *,
        workspace_id: int,
        active_versions: dict[str, str],
        visibility: str = "CUSTOMER",
        top_k: int = 5,
        max_chars: int = 6000,
    ) -> dict:
        """
        根据检索结果构建大模型所需的上下文。

        Args:
            results: Rerank 后的检索结果
            workspace_id: 当前知识库所属工作空间
            active_versions: 当前生效的文档版本
            visibility: 当前用户的知识访问范围
            top_k: 最大上下文片段数量
            max_chars: 上下文最大字符数量

        Returns:
            context: 构建后的上下文
            citations: 引用信息
            has_evidence: 是否存在可用证据
        """

        # 1. 参数校验
        if visibility not in {"CUSTOMER", "INTERNAL"}:
            raise ValueError("不支持的 visibility")

        if type(workspace_id) is not int or workspace_id < 0:
            raise ValueError("workspace_id 无效")

        if top_k <= 0:
            raise ValueError("top_k 必须大于 0")

        if max_chars <= 0:
            raise ValueError("max_chars 必须大于 0")

        # 2. 确定允许访问的知识范围
        if visibility == "CUSTOMER":
            allowed_visibility = {"CUSTOMER"}
        else:
            allowed_visibility = {"CUSTOMER", "INTERNAL"}

        # 用于保存筛选和去重后的 Chunk
        selected = {}

        # 3. 遍历检索结果
        for item in results:

            # 工作空间校验
            if (
                type(item.get("workspace_id")) is not int
                or item["workspace_id"] != workspace_id
            ):
                continue

            # 可见性校验
            if item.get("visibility") not in allowed_visibility:
                continue

            # 必要字段校验
            required_fields = (
                "chunk_id",
                "doc_id",
                "title",
                "content",
                "version",
            )

            if any(
                not isinstance(item.get(field), str)
                or not item[field].strip()
                for field in required_fields
            ):
                continue

            # 文档版本校验
            doc_id = item["doc_id"]
            version = item["version"]

            if active_versions.get(doc_id) != version:
                continue

            # 4. 同源 Chunk 去重
            chunk_id = item["chunk_id"]

            original_chunk_id = chunk_id.removesuffix("-PUBLIC")

            key = (doc_id, original_chunk_id)

            previous = selected.get(key)

            # 第一次出现，直接保留
            if previous is None:
                selected[key] = item

            # 内部用户优先保留原始正文
            elif (
                previous["chunk_id"].endswith("-PUBLIC")
                and chunk_id == original_chunk_id
                and item["visibility"] == "INTERNAL"
            ):
                selected[key] = item

        # 5. 构建上下文
        context_parts = []
        citations = []

        current_chars = 0

        for item in selected.values():

            # 生成引用编号
            ref = f"[{len(context_parts) + 1}]"

            # 构建引用信息
            citation = {
                "ref": ref,
                "doc_id": item["doc_id"],
                "chunk_id": item["chunk_id"],
                "title": item["title"],
                "version": item["version"],
            }

            # 构建传递给大模型的知识片段
            context_item = {
                **citation,
                "content": item["content"].strip(),
            }

            context_text = json.dumps(
                context_item,
                ensure_ascii=False,
            )

            # 计算当前片段占用的字符数量
            # 除首个片段外，还需要计算换行符
            item_chars = len(context_text)

            if context_parts:
                item_chars += 1

            # 超出上下文长度限制，跳过当前片段
            if current_chars + item_chars > max_chars:
                continue

            # 保存上下文和引用
            context_parts.append(context_text)
            citations.append(citation)

            current_chars += item_chars

            # 达到最大片段数量
            if len(context_parts) >= top_k:
                break

        # 6. 拼接最终上下文
        context = "\n".join(context_parts)

        return {
            "context": context,
            "citations": citations,
            "has_evidence": bool(context_parts),
        }