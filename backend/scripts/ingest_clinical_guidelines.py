"""诊疗指南/健康科普 Markdown 文档切块向量化导入 Milvus（clin_guideline_kb）。

文件约定（见 docs/clinical_guidelines/README.md）：
- 目录：docs/clinical_guidelines/**/*.md；
- 文件名建议：来源_标题_版本.md（如 医学会_急性胃肠炎诊疗指南_2024.md），source 取文件名；
- 文内第一个 # 一级标题为文档 title；## 二级标题为切块边界，
  每个二级标题下正文为一个 chunk（超长按段落再切，约 900 字/块）；
- chunk_id = md5(source + section + content)，内容不变重复导入自动去重；
- 同名 source 重新导入会先删除旧块（按文件更新）。

用法：backend/.venv/bin/python scripts/ingest_clinical_guidelines.py [文件或目录...]
      不带参数时扫描默认目录 docs/clinical_guidelines
"""
import asyncio
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.llm.embedder import embedding_ready, get_embedder  # noqa: E402
from app.rag.clinical_store import ClinGuidelineStore  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DIR = BACKEND_DIR.parent / "docs" / "clinical_guidelines"
MAX_CHUNK = 900
EMBED_BATCH = 32

store = ClinGuidelineStore()


def split_markdown(text: str, source: str) -> list[dict]:
    """按二级标题切块；无二级标题时整篇作为一块。返回 chunk 行（不含向量）。"""
    title_match = re.search(r"^#\s+(.+)$", text, re.M)
    title = title_match.group(1).strip() if title_match else Path(source).stem

    parts = re.split(r"^##\s+(.+)$", text, flags=re.M)
    # parts: [前言, 标题1, 正文1, 标题2, 正文2, ...]
    sections: list[tuple[str, str]] = []
    if len(parts) == 1:
        sections.append(("全文", parts[0]))
    else:
        if parts[0].strip():
            sections.append(("概述", parts[0]))
        for i in range(1, len(parts) - 1, 2):
            sections.append((parts[i].strip(), parts[i + 1]))

    version = ""
    m = re.search(r"(20\d{2})", source)
    if m:
        version = m.group(1)

    rows: list[dict] = []
    for section, body in sections:
        body = body.strip()
        if not body:
            continue
        for piece in _slice_body(body):
            content = f"{title} - {section}\n{piece}".strip()
            chunk_id = hashlib.md5(
                f"{source}|{section}|{piece}".encode("utf-8")
            ).hexdigest()
            rows.append({
                "chunk_id": chunk_id,
                "source": source,
                "title": title[:256],
                "section": section[:256],
                "version": version,
                "content": content,
            })
    return rows


def _slice_body(body: str) -> list[str]:
    """超长正文按段落聚合切到 MAX_CHUNK 左右，尽量不拆断条目。"""
    if len(body) <= MAX_CHUNK:
        return [body]
    paragraphs = re.split(r"\n\s*\n", body)
    chunks: list[str] = []
    buf = ""
    for p in paragraphs:
        if len(p) > MAX_CHUNK:
            if buf:
                chunks.append(buf)
                buf = ""
            for i in range(0, len(p), MAX_CHUNK):
                chunks.append(p[i : i + MAX_CHUNK])
            continue
        if len(buf) + len(p) + 2 > MAX_CHUNK:
            chunks.append(buf)
            buf = p
        else:
            buf = f"{buf}\n\n{p}".strip()
    if buf:
        chunks.append(buf)
    return chunks


def collect_files(args: list[str]) -> list[Path]:
    files: list[Path] = []
    if not args:
        if DEFAULT_DIR.exists():
            files.extend(sorted(DEFAULT_DIR.glob("**/*.md")))
    else:
        for a in args:
            p = Path(a)
            if p.is_dir():
                files.extend(sorted(p.glob("**/*.md")))
            elif p.suffix.lower() == ".md":
                files.append(p)
    # 排除目录说明文件本身
    return [f for f in files if f.name.lower() != "readme.md"]


async def main() -> None:
    files = collect_files(sys.argv[1:])
    if not files:
        print(f"[提示] 未发现指南文档（目录 {DEFAULT_DIR}）。"
              "放入 .md 文档后重新执行，格式见该目录 README.md。")
        return
    if not embedding_ready():
        print("[失败] 嵌入模型未就绪")
        sys.exit(1)
    if not store.ensure_collection():
        print("[失败] Milvus 不可用")
        sys.exit(1)

    embedder = get_embedder()
    total_written = 0
    for f in files:
        source = f.name
        text = f.read_text(encoding="utf-8")
        rows = split_markdown(text, source)
        if not rows:
            print(f"[跳过] {source} 无有效内容")
            continue
        store.delete_by_source(source)  # 同名文件更新：先清旧块
        written = 0
        for i in range(0, len(rows), EMBED_BATCH):
            chunk = rows[i : i + EMBED_BATCH]
            vectors = await embedder.embed_texts([r["content"] for r in chunk])
            written += store.upsert_chunks(chunk, vectors)
        total_written += written
        print(f"[OK] {source}: {written} 块")

    try:
        from pymilvus import Collection
        Collection(store.collection_name).flush()
    except Exception:  # noqa: BLE001
        pass
    print(f"[完成] 共 {len(files)} 个文档 / {total_written} 块；"
          f"clin_guideline_kb 实体数 {store.count()}")


if __name__ == "__main__":
    asyncio.run(main())
