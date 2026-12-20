"""Excel import/export for delivery lists (R-001 / AC-003).

Import accepts 이름, 주소, 전화, 메모. 순서 and 완료 are read when present.
Header whitespace, column order, and blank cells are tolerated.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any, BinaryIO, Iterable, Mapping, Sequence, Union

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

ExcelSource = Union[str, Path, bytes, BinaryIO]
ExcelDest = Union[str, Path, BinaryIO]

EXPORT_HEADERS = ("이름", "주소", "전화", "메모", "순서", "완료")

_HEADER_ALIASES: dict[str, str] = {
    "이름": "name",
    "성명": "name",
    "수혜자": "name",
    "수령인": "name",
    "name": "name",
    "주소": "address",
    "address": "address",
    "전화": "phone",
    "전화번호": "phone",
    "연락처": "phone",
    "휴대폰": "phone",
    "phone": "phone",
    "tel": "phone",
    "mobile": "phone",
    "메모": "memo",
    "비고": "memo",
    "특이사항": "memo",
    "memo": "memo",
    "note": "memo",
    "notes": "memo",
    "순서": "sequence",
    "방문순서": "sequence",
    "방문순번": "sequence",
    "순번": "sequence",
    "sequence": "sequence",
    "완료": "completed",
    "완료여부": "completed",
    "completed": "completed",
    "done": "completed",
    "아이디": "id",
    "id": "id",
    "코드": "id",
    "위도": "lat",
    "lat": "lat",
    "경도": "lon",
    "lon": "lon",
    "출처": "source",
    "source": "source",
}

_TRUE_VALUES = {"1", "true", "yes", "y", "예", "완료", "o", "○", "v"}
_FALSE_VALUES = {"0", "false", "no", "n", "아니오", "아니요", "미완료", "x", "×", ""}

_PHONE_DIGITS = re.compile(r"\D")


class ExcelImportError(ValueError):
    """Workbook cannot be read as a delivery list."""


def _normalize_header(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip().lower()
    return re.sub(r"\s+", "", text)


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "예" if value else "아니오"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _normalize_phone(value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    raw = str(value).strip()
    if not raw:
        return ""
    digits = _PHONE_DIGITS.sub("", raw)
    if len(digits) == 10 and digits.startswith("10"):
        digits = "0" + digits
    if len(digits) == 11 and digits.startswith("010"):
        return f"{digits[:3]}-{digits[3:7]}-{digits[7:]}"
    return raw


def _parse_sequence(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if number.is_integer():
        return int(number)
    return None


def _parse_completed(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = re.sub(r"\s+", "", str(value).strip().lower())
    if text in _TRUE_VALUES:
        return True
    if text in _FALSE_VALUES:
        return False
    return False


def _parse_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _map_header_row(row: Sequence[Any]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for index, cell in enumerate(row):
        key = _HEADER_ALIASES.get(_normalize_header(cell))
        if key and key not in mapping:
            mapping[key] = index
    return mapping


def _find_header(ws: Worksheet) -> tuple[int, dict[str, int]]:
    max_scan = min(ws.max_row or 0, 20)
    for row_idx in range(1, max_scan + 1):
        values = [cell.value for cell in ws[row_idx]]
        mapping = _map_header_row(values)
        if "name" in mapping and "address" in mapping:
            return row_idx, mapping
    raise ExcelImportError("필수 머리글(이름, 주소)을 찾을 수 없습니다.")


def _row_value(row: Sequence[Any], mapping: Mapping[str, int], field: str) -> Any:
    index = mapping.get(field)
    if index is None or index >= len(row):
        return None
    return row[index]


def _is_empty_row(row: Sequence[Any]) -> bool:
    return all(_cell_text(value) == "" for value in row)


def _open_workbook(source: ExcelSource):
    if isinstance(source, (bytes, bytearray)):
        return load_workbook(io.BytesIO(source), data_only=True)
    return load_workbook(source, data_only=True)


def _stop_from_row(row: Sequence[Any], mapping: Mapping[str, int]) -> dict[str, Any]:
    stop: dict[str, Any] = {
        "name": _cell_text(_row_value(row, mapping, "name")),
        "address": _cell_text(_row_value(row, mapping, "address")),
        "phone": _normalize_phone(_row_value(row, mapping, "phone")),
        "memo": _cell_text(_row_value(row, mapping, "memo")),
        "sequence": _parse_sequence(_row_value(row, mapping, "sequence"))
        if "sequence" in mapping
        else None,
        "completed": _parse_completed(_row_value(row, mapping, "completed"))
        if "completed" in mapping
        else False,
    }
    if "id" in mapping:
        stop_id = _cell_text(_row_value(row, mapping, "id"))
        if stop_id:
            stop["id"] = stop_id
    if "lat" in mapping:
        stop["lat"] = _parse_float(_row_value(row, mapping, "lat"))
    if "lon" in mapping:
        stop["lon"] = _parse_float(_row_value(row, mapping, "lon"))
    if "source" in mapping:
        source = _cell_text(_row_value(row, mapping, "source"))
        if source:
            stop["source"] = source
    return stop


def import_excel(source: ExcelSource) -> list[dict[str, Any]]:
    """Read a delivery-list workbook into row dicts.

    Required headers: 이름, 주소. Optional: 전화, 메모, 순서, 완료.
    Blank cells become empty strings (or None/False for 순서/완료).
    """
    workbook = _open_workbook(source)
    try:
        worksheet = workbook.active
        header_row, mapping = _find_header(worksheet)
        stops: list[dict[str, Any]] = []
        for row in worksheet.iter_rows(min_row=header_row + 1, values_only=True):
            values = list(row)
            if _is_empty_row(values):
                continue
            stop = _stop_from_row(values, mapping)
            if not stop["name"] and not stop["address"]:
                continue
            stops.append(stop)
        return stops
    finally:
        workbook.close()


def _completed_label(value: Any) -> str:
    return "예" if _parse_completed(value) else "아니오"


def _export_headers(stops: Sequence[Mapping[str, Any]]) -> list[str]:
    headers: list[str] = []
    if any(_cell_text(stop.get("id")) for stop in stops):
        headers.append("아이디")
    headers.extend(EXPORT_HEADERS)
    if any(stop.get("lat") is not None for stop in stops):
        headers.append("위도")
    if any(stop.get("lon") is not None for stop in stops):
        headers.append("경도")
    if any(_cell_text(stop.get("source")) for stop in stops):
        headers.append("출처")
    return headers


def _export_row(stop: Mapping[str, Any], headers: Sequence[str]) -> list[Any]:
    values: list[Any] = []
    for header in headers:
        field = _HEADER_ALIASES[_normalize_header(header)]
        if field == "completed":
            values.append(_completed_label(stop.get("completed", False)))
        elif field == "sequence":
            sequence = stop.get("sequence")
            values.append("" if sequence is None else sequence)
        elif field in {"lat", "lon"}:
            coord = stop.get(field)
            values.append("" if coord is None else coord)
        elif field == "phone":
            values.append(_normalize_phone(stop.get("phone", "")))
        else:
            values.append(_cell_text(stop.get(field, "")))
    return values


def export_excel(
    stops: Iterable[Mapping[str, Any]],
    dest: ExcelDest,
    *,
    sheet_name: str = "배달목록",
) -> None:
    """Write stops to an .xlsx workbook including 순서 and 완료."""
    rows = [dict(stop) for stop in stops]
    headers = _export_headers(rows)
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet_name
    worksheet.append(headers)
    for stop in rows:
        worksheet.append(_export_row(stop, headers))
    # Keep phones as text so leading zeros survive Excel.
    phone_col = headers.index("전화") + 1
    for cell in worksheet.iter_cols(
        min_col=phone_col, max_col=phone_col, min_row=2, max_row=worksheet.max_row
    ):
        for item in cell:
            item.number_format = "@"
            if item.value is None:
                item.value = ""
            else:
                item.value = str(item.value)
    workbook.save(dest)
    workbook.close()
