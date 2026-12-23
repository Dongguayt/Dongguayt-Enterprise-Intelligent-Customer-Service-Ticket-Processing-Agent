
import csv
from pathlib import Path
import re
import yaml
import json


# Back_end 项目根目录
BACKEND_DIR = Path(__file__).resolve().parent.parent

# 知识包根目录
KNOWLEDGE_PACKAGE_DIR = (
    BACKEND_DIR.parent
    / "ServicePilot_Knowledge_Base_v1"
    / "ServicePilot_Knowledge_Base_v1"
)

# Manifest 文件
MANIFEST_PATH = KNOWLEDGE_PACKAGE_DIR / "document_manifest.csv"

# Markdown 知识库目录
KNOWLEDGE_BASE_DIR = KNOWLEDGE_PACKAGE_DIR / "knowledge_base"


def load_manifest() -> list[dict]:
    """读取知识库文档清单"""

    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(
            f"Manifest 文件不存在：{MANIFEST_PATH}"
        )

    with MANIFEST_PATH.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        reader = csv.DictReader(file)
        documents = list(reader)

    return documents


def scan_markdown_files() -> set[Path]:
    """扫描 knowledge_base 下的全部 Markdown 文件"""

    if not KNOWLEDGE_BASE_DIR.exists():
        raise FileNotFoundError(
            f"知识库目录不存在：{KNOWLEDGE_BASE_DIR}"
        )

    return {
        path.resolve()
        for path in KNOWLEDGE_BASE_DIR.rglob("*.md")
        if path.is_file()
    }


def check_manifest_files(
    documents: list[dict],
    actual_files: set[Path],
):
    """检查 Manifest 与实际 Markdown 文件是否一致"""

    missing_files = []
    duplicate_ids = set()
    seen_ids = set()
    expected_files = set()

    for document in documents:
        doc_id = document["doc_id"].strip()
        relative_path = document["path"].strip()

        # 检查重复文档编号
        if doc_id in seen_ids:
            duplicate_ids.add(doc_id)
        seen_ids.add(doc_id)

        # 根据 Manifest 中的相对路径定位文件
        file_path = (
            KNOWLEDGE_PACKAGE_DIR / relative_path
        ).resolve()

        expected_files.add(file_path)

        if not file_path.is_file():
            missing_files.append({
                "doc_id": doc_id,
                "path": relative_path,
            })

    # 实际存在但不在 Manifest 中的 Markdown
    extra_files = actual_files - expected_files

    # Manifest 有记录，但实际不存在的文件
    missing_from_disk = expected_files - actual_files

    return {
        "missing_files": missing_files,
        "missing_from_disk": missing_from_disk,
        "extra_files": extra_files,
        "duplicate_ids": duplicate_ids,
    }


def parse_markdown_document(file_path: Path) -> dict:
    """解析 Markdown 文档的 YAML、正文和标题"""

    text = file_path.read_text(encoding="utf-8")

    # 1. 匹配 YAML Front Matter
    pattern = r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z"

    match = re.match(
        pattern,
        text,
        flags=re.DOTALL,
    )

    if not match:
        raise ValueError(
            f"缺少有效的 YAML Front Matter：{file_path}"
        )

    yaml_content = match.group(1)
    markdown_content = match.group(2)

    # 2. 解析 YAML
    metadata = yaml.safe_load(yaml_content)

    if not isinstance(metadata, dict):
        raise ValueError(
            f"YAML 元数据格式错误：{file_path}"
        )

    # 3. 提取 Markdown 标题
    headings = []

    heading_pattern = r"^(#{1,6})\s+(.+?)\s*#*\s*$"

    for line in markdown_content.splitlines():
        heading_match = re.match(
            heading_pattern,
            line,
        )

        if heading_match:
            headings.append({
                "level": len(heading_match.group(1)),
                "title": heading_match.group(2).strip(),
            })

    return {
        "metadata": metadata,
        "headings": headings,
        "content": markdown_content.strip(),
        "source_path": str(file_path),
    }


def parse_all_documents(
    documents: list[dict],
) -> tuple[list[dict], list[dict]]:
    """批量解析 Manifest 中的全部文档"""

    parsed_documents = []
    errors = []

    for document in documents:
        doc_id = document["doc_id"].strip()
        relative_path = document["path"].strip()

        file_path = (
            KNOWLEDGE_PACKAGE_DIR / relative_path
        ).resolve()

        try:
            parsed = parse_markdown_document(file_path)

            # 检查 YAML 中的 doc_id 与 Manifest 是否一致
            metadata_id = parsed["metadata"].get("doc_id")

            if metadata_id != doc_id:
                raise ValueError(
                    f"doc_id 不一致：Manifest={doc_id}, "
                    f"YAML={metadata_id}"
                )

            parsed_documents.append(parsed)

        except Exception as exc:
            errors.append({
                "doc_id": doc_id,
                "path": relative_path,
                "error": str(exc),
            })

    return parsed_documents, errors



def export_document_inventory(
    parsed_documents: list[dict],
):
    """导出知识库文档清单"""

    reports_dir = BACKEND_DIR / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    output_path = reports_dir / "doc_inventory.csv"

    fieldnames = [
        "doc_id",
        "title",
        "version",
        "doc_type",
        "module",
        "audience",
        "updated_at",
        "source_path",
        "headings",
        "parse_status",
    ]

    rows = []

    for document in parsed_documents:
        metadata = document["metadata"]

        # 转换为相对于知识包根目录的路径
        source_path = str(
            Path(document["source_path"]).resolve()
            .relative_to(KNOWLEDGE_PACKAGE_DIR.resolve())
        )

        rows.append({
            "doc_id": metadata.get("doc_id", ""),
            "title": metadata.get("title", ""),
            "version": metadata.get("version", ""),
            "doc_type": metadata.get("doc_type", ""),
            "module": metadata.get("module", ""),
            "audience": metadata.get("audience", ""),
            "updated_at": metadata.get("updated_at", ""),
            "source_path": source_path,
            "headings": json.dumps(
                document["headings"],
                ensure_ascii=False,
            ),
            "parse_status": "SUCCESS",
        })

    with output_path.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"\n文档清单已生成：{output_path}")
    print(f"导出文档数量：{len(rows)}")


def main():
    documents = load_manifest()
    actual_files = scan_markdown_files()

    print(f"知识包目录：{KNOWLEDGE_PACKAGE_DIR}")
    print(f"知识库目录：{KNOWLEDGE_BASE_DIR}")
    print(f"Manifest 文档数量：{len(documents)}")
    print(f"实际 Markdown 文件数量：{len(actual_files)}")

    result = check_manifest_files(
        documents,
        actual_files,
    )

    # 测试 FD-FAQ-003
    test_document = next(
        doc for doc in documents
        if doc["doc_id"] == "FD-FAQ-003"
    )

    test_path = (
            KNOWLEDGE_PACKAGE_DIR / test_document["path"]
    ).resolve()

    parsed = parse_markdown_document(test_path)

    print("\n========== Markdown 解析测试 ==========")
    print("文档编号：", parsed["metadata"]["doc_id"])
    print("文档标题：", parsed["metadata"]["title"])
    print("标题数量：", len(parsed["headings"]))
    print("正文长度：", len(parsed["content"]))

    print("\n提取的标题：")
    for heading in parsed["headings"]:
        print(heading)


    # 批量解析全部文档
    parsed_documents, parse_errors = parse_all_documents(
        documents
    )

    if parse_errors:
        print("存在解析失败的文档，暂不生成完整清单。")
        return

    export_document_inventory(parsed_documents)

    print("\n========== 批量解析结果 ==========")
    print(f"成功解析：{len(parsed_documents)}")
    print(f"解析失败：{len(parse_errors)}")

    if parse_errors:
        print("\n解析失败详情：")
        for error in parse_errors:
            print(error)


    print("\n========== 文件完整性检查 ==========")

    print(f"Manifest 缺失文件：{len(result['missing_files'])}")
    print(f"实际缺失文件：{len(result['missing_from_disk'])}")
    print(f"额外 Markdown 文件：{len(result['extra_files'])}")
    print(f"重复 doc_id：{len(result['duplicate_ids'])}")

    if result["missing_files"]:
        print("\n缺失文件详情：")
        for item in result["missing_files"]:
            print(item)

    if result["extra_files"]:
        print("\n额外文件详情：")
        for path in sorted(result["extra_files"]):
            print(path)

    if result["duplicate_ids"]:
        print("\n重复编号：")
        for doc_id in sorted(result["duplicate_ids"]):
            print(doc_id)

    print("\n文件扫描完成！")


if __name__ == "__main__":
    main()

