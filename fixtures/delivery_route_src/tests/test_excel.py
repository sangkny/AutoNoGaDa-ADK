"""AC-003: Excel import/export round-trip for delivery lists."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook

from delivery_route.excel_io import export_excel, import_excel

ROOT = Path(__file__).resolve().parents[1]
STOPS_PATH = ROOT / "fixtures" / "stops.json"

CORE_FIELDS = ("name", "address", "phone", "memo")
FIXTURE_FIELDS = CORE_FIELDS + ("id", "lat", "lon", "source")
ROUNDTRIP_FIELDS = CORE_FIELDS + ("sequence", "completed")


def _load_fixture_stops() -> list[dict[str, Any]]:
    payload = json.loads(STOPS_PATH.read_text(encoding="utf-8"))
    return list(payload["stops"])


def _normalize_header(value: str) -> str:
    return "".join(str(value).split())


def _write_workbook(path: Path, headers: list[str], rows: list[list[Any]]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    workbook.close()


def _workbook_from_stops(
    path: Path,
    stops: list[dict[str, Any]],
    columns: list[tuple[str, str]],
    *,
    blank_ids: set[str] | None = None,
) -> None:
    headers = [header for header, _ in columns]
    rows: list[list[Any]] = []
    blank_ids = blank_ids or set()
    for stop in stops:
        row: list[Any] = []
        for _, field in columns:
            value = stop.get(field, "")
            if stop["id"] in blank_ids and field in {"phone", "memo"}:
                value = None if field == "memo" else ""
            elif field == "memo" and not value:
                value = ""
            row.append(value)
        rows.append(row)
    _write_workbook(path, headers, rows)


def _row_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (str(row.get("id") or ""), row["name"], row["address"])


def _values_equal(field: str, left: Any, right: Any) -> bool:
    if field in {"lat", "lon"}:
        if left in (None, "") and right in (None, ""):
            return True
        return abs(float(left) - float(right)) < 1e-9
    if field == "completed":
        return bool(left) == bool(right)
    if field == "sequence":
        left_seq = None if left in ("", None) else int(left)
        right_seq = None if right in ("", None) else int(right)
        return left_seq == right_seq
    left_text = "" if left is None else str(left)
    right_text = "" if right is None else str(right)
    return left_text == right_text


def match_ratio(
    expected: list[dict[str, Any]],
    actual: list[dict[str, Any]],
    fields: tuple[str, ...],
) -> float:
    """Share of expected rows whose listed fields are present and equal."""
    if not expected:
        return 1.0 if not actual else 0.0
    actual_by_key = {_row_key(row): row for row in actual}
    actual_by_name_address = {(row["name"], row["address"]): row for row in actual}
    matched = 0
    for row in expected:
        got = actual_by_key.get(_row_key(row))
        if got is None:
            got = actual_by_name_address.get((row["name"], row["address"]))
        if got is None:
            continue
        if all(_values_equal(field, row.get(field), got.get(field)) for field in fields):
            matched += 1
    return matched / len(expected)


def test_import_from_stops_json_is_lossless(tmp_path: Path) -> None:
    stops = _load_fixture_stops()
    path = tmp_path / "from_stops.xlsx"
    _workbook_from_stops(
        path,
        stops,
        [
            ("아이디", "id"),
            ("이름", "name"),
            ("주소", "address"),
            ("전화", "phone"),
            ("메모", "memo"),
            ("위도", "lat"),
            ("경도", "lon"),
            ("출처", "source"),
        ],
    )

    imported = import_excel(path)

    assert len(imported) == len(stops) == 41
    assert match_ratio(stops, imported, FIXTURE_FIELDS) == 1.0
    assert [row["id"] for row in imported] == [stop["id"] for stop in stops]


def test_blank_cells_reordered_columns_and_spaced_headers(tmp_path: Path) -> None:
    stops = _load_fixture_stops()
    path = tmp_path / "messy.xlsx"
    _workbook_from_stops(
        path,
        stops,
        [
            (" 메 모 ", "memo"),
            ("전화", "phone"),
            ("  주소", "address"),
            ("이름  ", "name"),
            (" 아이디", "id"),
        ],
        blank_ids={"DEPOT", "S004", "S008"},
    )

    imported = import_excel(path)
    expected = []
    for stop in stops:
        item = dict(stop)
        if stop["id"] in {"DEPOT", "S004", "S008"}:
            item["phone"] = ""
            item["memo"] = ""
        expected.append(item)

    assert len(imported) == len(stops)
    assert match_ratio(expected, imported, CORE_FIELDS + ("id",)) == 1.0
    depot = next(row for row in imported if row["id"] == "DEPOT")
    assert depot["phone"] == ""
    assert depot["memo"] == ""
    assert all(row["memo"] == "" or isinstance(row["memo"], str) for row in imported)


def test_export_reimport_roundtrip_match_ratio_is_one(tmp_path: Path) -> None:
    stops = _load_fixture_stops()
    source = tmp_path / "from_stops.xlsx"
    exported = tmp_path / "exported.xlsx"
    reexported = tmp_path / "reexported.xlsx"
    _workbook_from_stops(
        source,
        stops,
        [
            ("이름", "name"),
            ("주소", "address"),
            ("전화", "phone"),
            ("메모", "memo"),
            ("아이디", "id"),
            ("위도", "lat"),
            ("경도", "lon"),
            ("출처", "source"),
        ],
    )

    imported = import_excel(source)
    sequenced: list[dict[str, Any]] = []
    visit = 1
    for row in imported:
        item = dict(row)
        if row.get("id") == "DEPOT":
            item["sequence"] = None
            item["completed"] = False
        else:
            item["sequence"] = visit
            item["completed"] = row.get("id") in {"S001", "S010"}
            visit += 1
        sequenced.append(item)

    export_excel(sequenced, exported)
    roundtrip = import_excel(exported)
    export_excel(roundtrip, reexported)
    second = import_excel(reexported)

    assert len(roundtrip) == len(sequenced)
    assert match_ratio(sequenced, roundtrip, ROUNDTRIP_FIELDS + ("id", "lat", "lon", "source")) == 1.0
    assert match_ratio(roundtrip, second, ROUNDTRIP_FIELDS + ("id", "lat", "lon", "source")) == 1.0

    first_book = load_workbook(exported, data_only=True)
    second_book = load_workbook(reexported, data_only=True)
    first_rows = list(first_book.active.iter_rows(values_only=True))
    second_rows = list(second_book.active.iter_rows(values_only=True))
    headers = [_normalize_header(value) for value in first_rows[0]]
    first_book.close()
    second_book.close()

    assert "순서" in headers
    assert "완료" in headers
    assert first_rows == second_rows

    by_id = {row["id"]: row for row in roundtrip}
    assert by_id["S001"]["completed"] is True
    assert by_id["S010"]["completed"] is True
    assert by_id["S002"]["completed"] is False
    assert by_id["DEPOT"]["sequence"] is None
    assert by_id["S001"]["sequence"] == 1
    assert by_id["S040"]["sequence"] == 40


def test_minimal_korean_headers_import_every_delivery_row(tmp_path: Path) -> None:
    stops = [stop for stop in _load_fixture_stops() if stop["id"] != "DEPOT"]
    path = tmp_path / "minimal.xlsx"
    _write_workbook(
        path,
        ["이름", "주소", "전화", "메모"],
        [[stop["name"], stop["address"], stop["phone"], stop["memo"]] for stop in stops],
    )

    imported = import_excel(path)

    assert len(imported) == len(stops) >= 30
    assert match_ratio(stops, imported, CORE_FIELDS) == 1.0
    assert all(row["sequence"] is None for row in imported)
    assert all(row["completed"] is False for row in imported)


def test_optional_order_and_completion_headers_are_read(tmp_path: Path) -> None:
    path = tmp_path / "with_status.xlsx"
    _write_workbook(
        path,
        ["방문 순서", "완료 여부", "이름", "주소", "전화", "메모"],
        [
            [2, "예", "서영숙", "가상시 연습구 테스트로28길 74", "010-0000-0001", "문 앞에 두기"],
            [1, "아니오", "권복남", "가상시 연습구 테스트로23길 20", "010-0000-0002", ""],
        ],
    )

    imported = import_excel(path)

    assert [row["name"] for row in imported] == ["서영숙", "권복남"]
    assert imported[0]["sequence"] == 2
    assert imported[0]["completed"] is True
    assert imported[1]["sequence"] == 1
    assert imported[1]["completed"] is False
    assert imported[1]["memo"] == ""
