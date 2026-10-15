"""体检报告多格式统一解析。

单一入口 extract_report_text(filename, content) -> ParsedReport：
- .txt/.md/.csv：直接文本解码（utf-8 失败回退 gbk）；
- .pdf：优先 pypdf 抽文本层；文本层为空（扫描件）时用 PyMuPDF 渲染页面 → RapidOCR；
- .docx：python-docx 抽取段落与表格；.doc（旧二进制格式）明确报错引导另存；
- .xlsx/.xls：openpyxl 按行拼接（仅支持 xlsx）；
- .jpg/.jpeg/.png/.bmp/.webp/.tif：RapidOCR 中文识别。

铁律：下游解读只能消费本模块真实抽取的文本，禁止任何示例/模拟内容兜底。
OCR 为 CPU 重操作，在调用方通过 asyncio.to_thread 包装，本模块保持同步实现。
"""
import io
import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
TEXT_EXTS = {".txt", ".md", ".csv"}
SUPPORTED_EXTS = TEXT_EXTS | {".pdf", ".docx", ".xlsx", *IMAGE_EXTS}

# 判定扫描件：平均每页可抽文本少于该字符数
_SCANNED_CHAR_PER_PAGE = 20

_ocr = None  # RapidOCR 单例（首次初始化加载内置模型，约数秒）


class ReportParseError(Exception):
    """报告解析失败（文件损坏/格式不支持/内容为空）。"""


@dataclass
class ParsedReport:
    text: str
    parser: str                       # pdf_text / pdf_ocr / docx / xlsx / image_ocr / text
    page_count: int = 0
    ocr_pages: int = 0
    truncated: bool = False
    warnings: list[str] = field(default_factory=list)


def get_ocr():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR

        logger.info("初始化 RapidOCR（首次加载内置中英文模型）")
        _ocr = RapidOCR()
    return _ocr


def extract_report_text(filename: str, content: bytes, *,
                        max_chars: int = 30000, ocr_max_pages: int = 10) -> ParsedReport:
    import os

    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in SUPPORTED_EXTS:
        raise ReportParseError(
            f"暂不支持 {ext or '该'} 格式，支持 PDF / Word(.docx) / Excel(.xlsx) / "
            "JPG/PNG 等图片 / TXT；旧版 .doc 请先用 Word 另存为 .docx 或 PDF"
        )
    if not content:
        raise ReportParseError("文件内容为空")

    if ext in TEXT_EXTS:
        return ParsedReport(text=_decode_text(content)[:max_chars], parser="text")
    if ext == ".pdf":
        return _parse_pdf(content, max_chars=max_chars, ocr_max_pages=ocr_max_pages)
    if ext == ".docx":
        return _parse_docx(content, max_chars=max_chars)
    if ext == ".xlsx":
        return _parse_xlsx(content, max_chars=max_chars)
    if ext in IMAGE_EXTS:
        return _parse_image(content, max_chars=max_chars)
    raise ReportParseError(f"未实现的解析类型: {ext}")


# ------------------------------------------------------------------ 文本
def _decode_text(content: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="ignore")


# ------------------------------------------------------------------ PDF
def _parse_pdf(content: bytes, *, max_chars: int, ocr_max_pages: int) -> ParsedReport:
    # 1) pypdf 抽文本层
    text_pypdf, page_count = _extract_with_pypdf(content)
    parser = "pdf_text"
    merged = text_pypdf

    # 2) 质量门控：CJK CID 字体等场景 pypdf 会抽出乱码，改用 PyMuPDF
    if not _text_is_legible(merged, page_count):
        text_mu = _extract_with_pymupdf_text(content)
        if _text_is_legible(text_mu, page_count) and len(text_mu.strip()) > len(merged.strip()):
            merged = text_mu

    if _text_is_legible(merged, page_count):
        return ParsedReport(
            text=merged[:max_chars], parser=parser, page_count=page_count,
            truncated=len(merged) > max_chars,
        )

    # 3) 文本层不可用（扫描件/乱码）→ 渲染成图 OCR
    return _ocr_pdf(content, page_count_hint=page_count,
                    max_chars=max_chars, ocr_max_pages=ocr_max_pages)


def _extract_with_pypdf(content: bytes) -> tuple[str, int]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(content))
    except Exception as exc:  # noqa: BLE001
        raise ReportParseError(f"PDF 文件损坏或已加密，无法打开：{exc}") from exc

    texts = []
    for page in reader.pages:
        try:
            texts.append(page.extract_text() or "")
        except Exception as exc:  # noqa: BLE001
            logger.warning("PDF 单页文本抽取失败: %s", exc)
            texts.append("")
    return _normalize("\n".join(texts)), len(reader.pages)


def _extract_with_pymupdf_text(content: bytes) -> str:
    import pymupdf

    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        logger.warning("PyMuPDF 文本抽取失败: %s", exc)
        return ""
    parts = []
    for page in doc:
        try:
            parts.append(page.get_text("text") or "")
        except Exception as exc:  # noqa: BLE001
            logger.warning("PyMuPDF 单页文本抽取失败: %s", exc)
    doc.close()
    return _normalize("\n".join(parts))


_LEGIT_RE = re.compile(
    r"[\u4e00-\u9fffA-Za-z0-9，。、；：？！%（）()/\-+.<>≤≥~^↑↓μ×·#:：\s]"
)


def _text_is_legible(text: str, page_count: int) -> bool:
    """文本质量门控：可读字符占比高且每页有足够内容才算有效文本层。

    CJK CID 字体被 pypdf 错抽时会出现大量私用区/控制字符，可读占比很低。
    """
    if not text:
        return False
    stripped = text.strip()
    if len(stripped) < max(8, page_count * _SCANNED_CHAR_PER_PAGE):
        return False
    legit = len(_LEGIT_RE.findall(text))
    return legit / max(len(text), 1) >= 0.9


def _ocr_pdf(content: bytes, *, page_count_hint: int,
             max_chars: int, ocr_max_pages: int) -> ParsedReport:
    import pymupdf

    warnings: list[str] = []
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise ReportParseError(f"扫描版 PDF 打开失败：{exc}") from exc

    page_count = doc.page_count or page_count_hint
    pages_to_ocr = min(page_count, ocr_max_pages)
    if page_count > ocr_max_pages:
        warnings.append(f"PDF 共 {page_count} 页，为控制耗时仅识别前 {ocr_max_pages} 页")

    ocr = get_ocr()
    parts: list[str] = []
    zoom = 2.0  # 144 dpi，体检表小字识别率与速度的平衡
    for i in range(pages_to_ocr):
        try:
            pix = doc[i].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
            img_bytes = pix.tobytes("png")
            parts.append(_ocr_image_bytes(img_bytes, ocr))
        except Exception as exc:  # noqa: BLE001
            logger.warning("PDF 第 %s 页 OCR 失败: %s", i + 1, exc)
    doc.close()

    merged = _normalize("\n".join(parts))
    if not merged.strip():
        raise ReportParseError("扫描版 PDF 经 OCR 未识别到文字，请上传更清晰的文件或文字版 PDF")
    return ParsedReport(
        text=merged[:max_chars], parser="pdf_ocr", page_count=page_count,
        ocr_pages=pages_to_ocr, truncated=len(merged) > max_chars, warnings=warnings,
    )


# ------------------------------------------------------------------ Word
def _parse_docx(content: bytes, *, max_chars: int) -> ParsedReport:
    import docx

    try:
        document = docx.Document(io.BytesIO(content))
    except Exception as exc:  # noqa: BLE001
        raise ReportParseError(f"Word(.docx) 文件损坏，无法打开：{exc}") from exc

    parts = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    merged = _normalize("\n".join(parts))
    if not merged.strip():
        raise ReportParseError("Word 文档中未抽取到文字内容（可能是纯图片扫描版，请转成 PDF 或图片上传）")
    return ParsedReport(text=merged[:max_chars], parser="docx",
                        page_count=len(document.paragraphs), truncated=len(merged) > max_chars)


# ------------------------------------------------------------------ Excel
def _parse_xlsx(content: bytes, *, max_chars: int) -> ParsedReport:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ReportParseError(f"Excel(.xlsx) 文件损坏，无法打开：{exc}") from exc

    parts: list[str] = []
    for ws in wb.worksheets:
        parts.append(f"## {ws.title}")
        for row in ws.iter_rows(values_only=True):
            cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
            if cells:
                parts.append(" | ".join(cells))
    wb.close()
    merged = _normalize("\n".join(parts))
    if not merged.strip():
        raise ReportParseError("Excel 中未抽取到有效内容")
    return ParsedReport(text=merged[:max_chars], parser="xlsx",
                        truncated=len(merged) > max_chars)


# ------------------------------------------------------------------ 图片
def _parse_image(content: bytes, *, max_chars: int) -> ParsedReport:
    # 先确认是合法图片，给出友好错误
    try:
        from PIL import Image

        Image.open(io.BytesIO(content)).verify()
    except Exception as exc:  # noqa: BLE001
        raise ReportParseError(f"图片文件损坏或格式无法识别：{exc}") from exc

    text = _ocr_image_bytes(content, get_ocr())
    text = _normalize(text)
    if not text.strip():
        raise ReportParseError("图片 OCR 未识别到文字，请上传对焦清晰、无反光的体检报告照片")
    return ParsedReport(text=text[:max_chars], parser="image_ocr",
                        truncated=len(text) > max_chars)


def _ocr_image_bytes(img_bytes: bytes, ocr) -> str:
    import numpy as np
    from PIL import Image

    image = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    arr = np.array(image)
    result, _ = ocr(arr)
    if not result:
        return ""
    # rapidocr 结果项: [box, text, score]，按上到下排序更接近报告阅读顺序
    lines = [(min(pt[1] for pt in item[0]), item[1]) for item in result if item and item[1]]
    lines.sort(key=lambda x: x[0])
    return "\n".join(text for _, text in lines)


# ------------------------------------------------------------------ 清洗
_SPACE_RE = re.compile(r"[ \t　]{2,}")
_BLANK_RE = re.compile(r"\n{3,}")


def _normalize(text: str) -> str:
    lines = []
    for line in (text or "").splitlines():
        line = _SPACE_RE.sub(" ", line).strip()
        if line:
            lines.append(line)
    return _BLANK_RE.sub("\n\n", "\n".join(lines))
