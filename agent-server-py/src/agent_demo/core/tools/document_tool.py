from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_demo.config import settings
from agent_demo.core.tools.file_paths import resolve_allowed_path

SUPPORTED_EXTENSIONS = {".xlsx", ".xlsm", ".xls", ".docx", ".pdf"}


def _truncate_text(text: str, max_chars: int) -> tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    return text[:max_chars], True


def _cell_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _read_excel(
    path: Path,
    sheet_name: str | None,
    start_row: int,
    max_rows: int,
) -> dict[str, Any]:
    suffix = path.suffix.lower()
    sheets: dict[str, Any] = {}
    has_more = False
    start_row = max(1, start_row)

    if suffix in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        target_sheets = [sheet_name] if sheet_name else workbook.sheetnames
        for name in target_sheets:
            if name not in workbook.sheetnames:
                workbook.close()
                return {"error": f"Sheet not found: {name}"}
            worksheet = workbook[name]
            rows: list[list[Any]] = []
            for index, row in enumerate(worksheet.iter_rows(values_only=True), start=1):
                if index < start_row:
                    continue
                if len(rows) >= max_rows:
                    has_more = True
                    break
                rows.append([_cell_value(cell) for cell in row])
            sheets[name] = {
                "start_row": start_row,
                "rows": rows,
                "rows_returned": len(rows),
            }
            if has_more:
                sheets[name]["next_start_row"] = start_row + len(rows)
        workbook.close()
    elif suffix == ".xls":
        import xlrd

        book = xlrd.open_workbook(path)
        target_sheets = [sheet_name] if sheet_name else book.sheet_names()
        for name in target_sheets:
            try:
                sheet = book.sheet_by_name(name)
            except xlrd.XLRDError:
                return {"error": f"Sheet not found: {name}"}
            rows: list[list[Any]] = []
            for row_index in range(start_row - 1, sheet.nrows):
                if len(rows) >= max_rows:
                    has_more = True
                    break
                rows.append([_cell_value(sheet.cell_value(row_index, col)) for col in range(sheet.ncols)])
            sheet_info: dict[str, Any] = {
                "start_row": start_row,
                "rows": rows,
                "rows_returned": len(rows),
            }
            if start_row - 1 + len(rows) < sheet.nrows:
                has_more = True
                sheet_info["next_start_row"] = start_row + len(rows)
            sheets[name] = sheet_info
    else:
        return {"error": f"Unsupported Excel format: {suffix}"}

    payload: dict[str, Any] = {
        "format": "excel",
        "sheets": sheets,
        "has_more": has_more,
    }
    if has_more:
        payload["hint"] = "Call read_document again with next_start_row to continue reading rows."
    return payload


def _read_docx(path: Path, start_paragraph: int, max_paragraphs: int, max_chars: int) -> dict[str, Any]:
    from docx import Document

    document = Document(path)
    start_paragraph = max(1, start_paragraph)
    parts: list[str] = []
    paragraph_index = 0
    captured = 0
    has_more = False

    for paragraph in document.paragraphs:
        paragraph_index += 1
        if paragraph_index < start_paragraph:
            continue
        text = paragraph.text.strip()
        if text:
            parts.append(text)
            captured += 1
            if captured >= max_paragraphs:
                has_more = paragraph_index < len(document.paragraphs)
                break

    for table in document.tables:
        if has_more:
            break
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))

    content, truncated = _truncate_text("\n".join(parts), max_chars)
    payload: dict[str, Any] = {
        "format": "docx",
        "total_paragraphs": len(document.paragraphs),
        "table_count": len(document.tables),
        "start_paragraph": start_paragraph,
        "paragraphs_returned": captured,
        "content": content,
        "has_more": has_more or truncated,
        "truncated": truncated,
    }
    if has_more and not truncated:
        payload["next_start_paragraph"] = start_paragraph + captured
        payload["hint"] = (
            f"Call read_document again with start_paragraph={payload['next_start_paragraph']} to continue."
        )
    elif truncated:
        payload["hint"] = "Content exceeded max_chars. Reduce max_paragraphs or max_chars and paginate."
    return payload


def _read_pdf(path: Path, start_page: int, max_pages: int, max_chars: int) -> dict[str, Any]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    total_pages = len(reader.pages)
    start_page = max(1, min(start_page, total_pages or 1))
    end_page = min(total_pages, start_page + max_pages - 1)
    pages: list[dict[str, Any]] = []
    chunks: list[str] = []

    for page_number in range(start_page, end_page + 1):
        text = reader.pages[page_number - 1].extract_text() or ""
        pages.append({"page": page_number, "text": text})
        chunks.append(text)

    content, truncated = _truncate_text("\n\n".join(chunks), max_chars)
    has_more = end_page < total_pages
    payload: dict[str, Any] = {
        "format": "pdf",
        "total_pages": total_pages,
        "start_page": start_page,
        "end_page": end_page,
        "pages_returned": len(pages),
        "content": content,
        "pages": pages,
        "has_more": has_more or truncated,
        "truncated": truncated,
    }
    if has_more and not truncated:
        payload["next_start_page"] = end_page + 1
        payload["hint"] = f"Call read_document again with start_page={payload['next_start_page']} to continue."
    elif truncated:
        payload["hint"] = "Content exceeded max_chars. Reduce max_pages or max_chars and paginate."
    return payload


def read_document(args: dict[str, Any]) -> str:
    path_str = str(args.get("path", "")).strip()
    sheet_name = args.get("sheet_name")
    start_row = max(1, int(args.get("start_row", 1)))
    max_rows = min(
        max(1, int(args.get("max_rows", settings.document_tool_default_rows))),
        settings.document_tool_max_rows,
    )
    start_page = max(1, int(args.get("start_page", 1)))
    max_pages = min(
        max(1, int(args.get("max_pages", settings.document_tool_default_pages))),
        settings.document_tool_max_pages,
    )
    start_paragraph = max(1, int(args.get("start_paragraph", 1)))
    max_paragraphs = min(
        max(1, int(args.get("max_paragraphs", settings.document_tool_default_paragraphs))),
        settings.document_tool_max_paragraphs,
    )
    max_chars = min(
        max(1, int(args.get("max_chars", settings.document_tool_default_chars))),
        settings.document_tool_max_chars,
    )

    resolved, error = resolve_allowed_path(path_str)
    if error or resolved is None:
        return json.dumps({"error": error}, ensure_ascii=False)
    if not resolved.exists():
        return json.dumps({"error": f"File not found: {resolved}"}, ensure_ascii=False)
    if not resolved.is_file():
        return json.dumps({"error": f"Not a file: {resolved}"}, ensure_ascii=False)

    suffix = resolved.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        return json.dumps(
            {"error": f"Unsupported document format: {suffix}. Supported: {supported}"},
            ensure_ascii=False,
        )

    try:
        if suffix in {".xlsx", ".xlsm", ".xls"}:
            payload = _read_excel(
                resolved,
                str(sheet_name).strip() if sheet_name else None,
                start_row,
                max_rows,
            )
        elif suffix == ".docx":
            payload = _read_docx(resolved, start_paragraph, max_paragraphs, max_chars)
        else:
            payload = _read_pdf(resolved, start_page, max_pages, max_chars)
    except ImportError as exc:
        return json.dumps({"error": f"Missing dependency: {exc.name}"}, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)

    if "error" in payload:
        return json.dumps(payload, ensure_ascii=False)

    payload.update(
        {
            "path": str(resolved),
            "size": resolved.stat().st_size,
            "extension": suffix,
        }
    )
    return json.dumps(payload, ensure_ascii=False, default=str)


READ_DOCUMENT_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "description": "Path to an Excel (.xlsx/.xls), Word (.docx), or PDF (.pdf) file.",
        },
        "sheet_name": {
            "type": "string",
            "description": "Optional Excel sheet name. Defaults to all sheets.",
        },
        "start_row": {
            "type": "integer",
            "description": "1-based Excel row to start from. Use next_start_row to paginate.",
        },
        "max_rows": {
            "type": "integer",
            "description": "Maximum rows per Excel sheet per request.",
        },
        "start_page": {
            "type": "integer",
            "description": "1-based PDF page to start from. Use next_start_page to paginate.",
        },
        "max_pages": {
            "type": "integer",
            "description": "Maximum PDF pages per request.",
        },
        "start_paragraph": {
            "type": "integer",
            "description": "1-based Word paragraph to start from. Use next_start_paragraph to paginate.",
        },
        "max_paragraphs": {
            "type": "integer",
            "description": "Maximum Word paragraphs per request.",
        },
        "max_chars": {
            "type": "integer",
            "description": "Maximum characters to return for docx/pdf text content per chunk.",
        },
    },
    "required": ["path"],
}
