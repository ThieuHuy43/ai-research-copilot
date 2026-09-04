"""Deterministic parsing + validation of uploaded experiment result files.

Deliberately NOT an agent/LLM call (see docs/phase-2-design.md): missing
values, duplicate rows, and impossible metric values are mechanical checks
an LLM could hallucinate a clean answer for. Plain Python only (stdlib csv/
json + openpyxl for xlsx) - no pandas, to keep the dependency footprint
Phase 1-sized.
"""

import csv
import io
import json
from dataclasses import dataclass, field
from pathlib import Path

ALLOWED_RESULT_EXTENSIONS = {".csv": "csv", ".xlsx": "xlsx", ".json": "json", ".txt": "txt", ".md": "md"}

MAX_RESULT_ROWS = 2000

# Column-name substrings treated as percentage-like metrics (0-100 range
# expected). Conservative on purpose - only flag values clearly out of
# range for metrics we can confidently name, not every numeric column.
_PERCENTAGE_METRIC_HINTS = ("acc", "iou", "f1", "precision", "recall", "miou", "map", "auc")
_METHOD_COLUMN_HINTS = ("method", "model", "approach", "variant")


class ResultFileError(Exception):
    pass


@dataclass
class ParsedResult:
    schema: dict
    rows: list[dict]
    truncated: bool = False


@dataclass
class ValidationOutcome:
    status: str  # valid | valid_with_warnings | invalid
    messages: list[str] = field(default_factory=list)


def validate_upload(filename: str, size_bytes: int, max_mb: int = 25) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_RESULT_EXTENSIONS:
        raise ResultFileError(
            f"Unsupported result file type '{ext}'. Allowed: {', '.join(ALLOWED_RESULT_EXTENSIONS)}"
        )
    if size_bytes == 0:
        raise ResultFileError("File is empty")
    if size_bytes > max_mb * 1024 * 1024:
        raise ResultFileError(f"File exceeds max size of {max_mb}MB")
    return ALLOWED_RESULT_EXTENSIONS[ext]


def parse_result_file(content: bytes, file_type: str) -> ParsedResult:
    if file_type == "csv":
        return _parse_csv(content)
    if file_type == "xlsx":
        return _parse_xlsx(content)
    if file_type == "json":
        return _parse_json(content)
    return _parse_text(content)


def _cap_rows(rows: list[dict]) -> tuple[list[dict], bool]:
    if len(rows) > MAX_RESULT_ROWS:
        return rows[:MAX_RESULT_ROWS], True
    return rows, False


def _parse_csv(content: bytes) -> ParsedResult:
    text = content.decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ResultFileError("CSV has no header row")
    rows = [dict(r) for r in reader]
    rows, truncated = _cap_rows(rows)
    return ParsedResult(schema={"columns": list(reader.fieldnames)}, rows=rows, truncated=truncated)


def _parse_xlsx(content: bytes) -> ParsedResult:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ResultFileError(f"Could not read XLSX file: {exc}") from exc
    sheet = wb.active
    rows_iter = sheet.iter_rows(values_only=True)
    try:
        header = [str(c) if c is not None else "" for c in next(rows_iter)]
    except StopIteration as exc:
        raise ResultFileError("XLSX sheet is empty") from exc
    rows = [dict(zip(header, row, strict=False)) for row in rows_iter if any(c is not None for c in row)]
    rows, truncated = _cap_rows(rows)
    return ParsedResult(schema={"columns": header}, rows=rows, truncated=truncated)


def _parse_json(content: bytes) -> ParsedResult:
    try:
        data = json.loads(content.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        raise ResultFileError(f"Invalid JSON: {exc}") from exc

    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = next((data[k] for k in ("results", "data", "rows") if isinstance(data.get(k), list)), None)
        if rows is None:
            rows = [data]
    else:
        raise ResultFileError("JSON must be an array of records or an object containing one")

    if not all(isinstance(r, dict) for r in rows):
        raise ResultFileError("Each JSON record must be an object")
    columns = sorted({k for r in rows for k in r})
    rows, truncated = _cap_rows(rows)
    return ParsedResult(schema={"columns": columns}, rows=rows, truncated=truncated)


def _parse_text(content: bytes) -> ParsedResult:
    text = content.decode("utf-8", errors="replace")
    if not text.strip():
        raise ResultFileError("File is empty")
    return ParsedResult(schema={"columns": ["text"]}, rows=[{"text": text}])


def validate_parsed_result(parsed: ParsedResult, expected_metrics: list[str] | None = None) -> ValidationOutcome:
    messages: list[str] = []
    columns = parsed.schema.get("columns", [])
    rows = parsed.rows

    if not rows:
        return ValidationOutcome(status="invalid", messages=["File contains no data rows."])

    if parsed.truncated:
        messages.append(f"Only the first {MAX_RESULT_ROWS} rows were stored/validated (file has more).")

    is_tabular = columns != ["text"]
    if not is_tabular:
        return ValidationOutcome(status="valid_with_warnings" if messages else "valid", messages=messages)

    # Duplicate records
    seen: dict[str, int] = {}
    for row in rows:
        key = json.dumps(row, sort_keys=True, default=str)
        seen[key] = seen.get(key, 0) + 1
    dup_count = sum(c - 1 for c in seen.values() if c > 1)
    if dup_count:
        messages.append(f"{dup_count} duplicate row(s) found.")

    # Missing values per column
    for col in columns:
        missing = sum(1 for r in rows if r.get(col) in (None, ""))
        if missing:
            messages.append(f"Column '{col}' has {missing} missing value(s).")

    # Type consistency + impossible values for numeric-looking columns
    for col in columns:
        values = [r.get(col) for r in rows if r.get(col) not in (None, "")]
        if not values:
            continue
        numeric_values: list[float] = []
        non_numeric = 0
        for v in values:
            try:
                numeric_values.append(float(v))
            except (TypeError, ValueError):
                non_numeric += 1
        looks_numeric = numeric_values and non_numeric <= len(values) * 0.2
        if looks_numeric and non_numeric:
            messages.append(f"Column '{col}' has inconsistent types (expected numeric, found {non_numeric} non-numeric value(s)).")
        if looks_numeric:
            negatives = [v for v in numeric_values if v < 0]
            if negatives:
                messages.append(f"Column '{col}' has {len(negatives)} negative value(s), which is unexpected for a metric.")
            if any(hint in col.lower() for hint in _PERCENTAGE_METRIC_HINTS):
                out_of_range = [v for v in numeric_values if v > 100]
                if out_of_range:
                    messages.append(
                        f"Column '{col}' has {len(out_of_range)} value(s) above 100, unexpected for a percentage-like metric."
                    )

    # Missing baseline: a method-like column with only one distinct value
    for col in columns:
        if any(hint in col.lower() for hint in _METHOD_COLUMN_HINTS):
            distinct = {r.get(col) for r in rows if r.get(col) not in (None, "")}
            if len(distinct) == 1:
                messages.append(
                    f"Column '{col}' has only one distinct value ({next(iter(distinct))!r}) - "
                    "no baseline comparison is possible from this file alone."
                )

    # Expected metrics declared on the experiment vs. what's actually present
    if expected_metrics:
        lower_cols = [c.lower() for c in columns]
        missing_metrics = [
            m for m in expected_metrics if not any(m.lower() in c or c in m.lower() for c in lower_cols)
        ]
        if missing_metrics:
            messages.append(
                f"Experiment expects metric(s) {', '.join(missing_metrics)}, "
                f"but the uploaded file has columns: {', '.join(columns)}. "
                "Analysis cannot evaluate hypotheses that depend on the missing metric(s)."
            )

    status = "valid_with_warnings" if messages else "valid"
    return ValidationOutcome(status=status, messages=messages)
