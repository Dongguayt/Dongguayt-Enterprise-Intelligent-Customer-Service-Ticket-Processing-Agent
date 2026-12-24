
import re
from pathlib import Path
import csv

from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter


# 知识包目录
BACKEND_DIR = Path(__file__).resolve().parent.parent

KNOWLEDGE_PACKAGE_DIR = (
    BACKEND_DIR.parent
    / "ServicePilot_Knowledge_Base_v1"
    / "ServicePilot_Knowledge_Base_v1"
)

KNOWLEDGE_BASE_DIR = KNOWLEDGE_PACKAGE_DIR / "knowledge_base"

MANIFEST_PATH = KNOWLEDGE_PACKAGE_DIR / "document_manifest.csv"

headers_to_split_on = [
    ("#", "heading_1"),
    ("##", "heading_2"),
    ("###", "heading_3"),
]

markdown_splitter = MarkdownHeaderTextSplitter(
    headers_to_split_on=headers_to_split_on,
    strip_headers=False,
)

def load_manifest() -> list[dict]:
    """读取原始文档清单"""

    with MANIFEST_PATH.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        return list(csv.DictReader(file))


def split_all_documents() -> list[Document]:
    """批量切分 Manifest 中的全部 Markdown 文档"""

    manifest = load_manifest()
    all_chunks = []

    for item in manifest:
        doc_id = item["doc_id"].strip()
        relative_path = item["path"].strip()

        file_path = (
            KNOWLEDGE_PACKAGE_DIR / relative_path
        ).resolve()

        chunks = split_markdown_document(file_path)

        all_chunks.extend(chunks)

        print(
            f"{doc_id}: "
            f"生成 {len(chunks)} 个 Chunk"
        )

    return all_chunks


def split_markdown_document(
    file_path: Path,
) -> list[Document]:
    """将单份 Markdown 文档切分为 Document"""

    text = file_path.read_text(encoding="utf-8")

    # 提取 YAML Front Matter
    pattern = r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z"

    match = re.match(
        pattern,
        text,
        flags=re.DOTALL,
    )

    if not match:
        raise ValueError(f"缺少 YAML Front Matter：{file_path}")

    import yaml

    metadata = yaml.safe_load(match.group(1))
    markdown_content = match.group(2)

    # 按 Markdown 标题切分
    split_documents = markdown_splitter.split_text(
        markdown_content
    )

    result = []

    for index, doc in enumerate(split_documents, start=1):
        chunk_metadata = {
            "doc_id": metadata["doc_id"],
            "title": metadata["title"],
            "version": metadata["version"],
            "doc_type": metadata["doc_type"],
            "module": metadata["module"],
            "visibility": "INTERNAL",
            "source": str(
                file_path.relative_to(KNOWLEDGE_PACKAGE_DIR)
            ),
            "chunk_index": index,
            **doc.metadata,
        }

        chunk_id = (
            f"{metadata['doc_id']}"
            f"-v{metadata['version']}"
            f"-{index:03d}"
        )

        chunk_metadata["chunk_id"] = chunk_id

        result.append(
            Document(
                page_content=doc.page_content,
                metadata=chunk_metadata,
            )
        )

    return result


def analyze_chunks(chunks: list[Document]):
    """统计 Chunk 长度分布"""

    lengths = [
        len(chunk.page_content)
        for chunk in chunks
    ]

    print("\n========== Chunk 长度统计 ==========")
    print(f"Chunk 总数：{len(lengths)}")
    print(f"平均长度：{sum(lengths) / len(lengths):.2f}")
    print(f"最短长度：{min(lengths)}")
    print(f"最长长度：{max(lengths)}")

    print(
        f"小于 100 字："
        f"{sum(length < 100 for length in lengths)}"
    )

    print(
        f"超过 1000 字："
        f"{sum(length > 1000 for length in lengths)}"
    )


def inspect_short_chunks(chunks: list[Document]):
    """检查长度小于 100 字的 Chunk"""

    short_chunks = [
        chunk for chunk in chunks
        if len(chunk.page_content.strip()) < 100
    ]

    print("\n========== 短 Chunk 抽查 ==========")
    print(f"短 Chunk 数量：{len(short_chunks)}")

    for chunk in short_chunks[:15]:
        print("\n" + "=" * 50)
        print("Chunk ID：", chunk.metadata["chunk_id"])
        print("Doc ID：", chunk.metadata["doc_id"])
        print("标题：", chunk.metadata.get("heading_1"))
        print("长度：", len(chunk.page_content))
        print("正文：", chunk.page_content)


if __name__ == "__main__":
    all_chunks = split_all_documents()

    print("\n========== 批量切分统计 ==========")
    print(f"原始文档数量：{len(load_manifest())}")
    print(f"总 Chunk 数量：{len(all_chunks)}")

    print("\n前 5 个 Chunk：")

    for chunk in all_chunks[:5]:
        print("-" * 50)
        print("Chunk ID：", chunk.metadata["chunk_id"])
        print("Doc ID：", chunk.metadata["doc_id"])
        print("标题：", chunk.metadata.get("heading_1"))
        print("可见范围：", chunk.metadata["visibility"])
        print("正文长度：", len(chunk.page_content))

    analyze_chunks(all_chunks)
    inspect_short_chunks(all_chunks)
