"""Parse uploaded CSV/XLSX into headers + rows. Format-agnostic to the caller."""
import csv
import io
import logging
from datetime import datetime, date
from typing import Optional

logger = logging.getLogger(__name__)


def parse(filename: str, content: bytes) -> tuple[list[str], list[dict]]:
    """Returns (headers, rows). Each row is a dict keyed by header.
    Raises ValueError on unsupported format or unreadable content."""
    name = (filename or "").lower()
    if name.endswith(".csv"):
        return _parse_csv(content)
    if name.endswith(".xlsx"):
        return _parse_xlsx(content)
    raise ValueError("Unsupported format. Upload .csv or .xlsx.")


def _parse_csv(content: bytes) -> tuple[list[str], list[dict]]:
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return [], []
    headers = [h.strip() for h in rows[0]]
    data = []
    for r in rows[1:]:
        if not any((c or "").strip() for c in r):
            continue
        data.append({headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))})
    return headers, data


def _parse_xlsx(content: bytes) -> tuple[list[str], list[dict]]:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        first = next(rows_iter)
    except StopIteration:
        return [], []
    headers = [(str(h).strip() if h is not None else f"col{i+1}") for i, h in enumerate(first)]
    data = []
    for r in rows_iter:
        if not r or not any(c is not None and str(c).strip() for c in r):
            continue
        row_dict: dict = {}
        for i, h in enumerate(headers):
            v = r[i] if i < len(r) else None
            if isinstance(v, (datetime, date)):
                row_dict[h] = v.isoformat()
            elif v is None:
                row_dict[h] = ""
            else:
                row_dict[h] = str(v)
        data.append(row_dict)
    return headers, data


def coerce_int(v) -> Optional[int]:
    if v is None or v == "":
        return None
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (ValueError, TypeError):
        return None


def coerce_datetime(v) -> Optional[datetime]:
    if v is None or v == "":
        return None
    s = str(v).strip()
    if not s:
        return None
    fmts = [
        "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y", "%m/%d/%Y %H:%M",
        "%d/%m/%Y", "%Y/%m/%d",
    ]
    for f in fmts:
        try:
            return datetime.strptime(s, f)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
