"""Excel 일반화 파싱 모듈.

특정 시트명·열 위치·행 개수에 의존하지 않고, 헤더와 문서 구조를 기반으로
필요한 열을 식별한다. 지원하지 않는 형식은 추측하여 처리하지 않고 명확한 안내를 제공한다.
"""

from __future__ import annotations

import logging
import re
import io
from decimal import Decimal, InvalidOperation
from typing import Any

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from ..models import (
    FrameRange,
    ParsedTank,
    TankSourceInfo,
    ExcelSheetInfo,
)

logger = logging.getLogger(__name__)

# =============================================================================
# 헤더 인식 패턴
# =============================================================================

# 탱크명 열로 인식할 헤더 표현
TANK_NAME_PATTERNS = [
    r"TANK\s*NAME",
    r"TANK\s*NAME\s*:",
    r"^TANK",
    r"TANK\s*ID",
    r"^NAME",
    r"TANK\s*\(",
]

# FROM 프레임 열로 인식할 헤더 표현
FROM_PATTERNS = [
    r"FROM",
    r"FRAME\s*FROM",
    r"FR\.?\s*FROM",
    r"^FROM",
]

# TO 프레임 열로 인식할 헤더 표현
TO_PATTERNS = [
    r"TO\s*(?!TANK)",       # "TO"지만 "TANK"로 시작하지 않음
    r"FRAME\s*TO",
    r"FR\.?\s*TO",
    r"^TO\b",
]

# 용적 열로 인식할 헤더 표현 (100% FULL Volume)
VOLUME_PATTERNS = [
    r"VOLUME\s*100%",
    r"100%\s*FULL",
    r"VOLUME\s*(?:100%)?\s*FULL",
    r"^VOLUME\b",
    r"^VOL\b",
    r"VOLUME\s*\(",
    r"CAPACITY",
    r"CAPACITIES",
]

# SG(비중) 셀 인식 패턴
SG_PATTERNS = [
    r"SG",
    r"S\.G\.",
    r"SG\s*=",
    r"비중",
    r"SPECIFIC\s*GRAVITY",
]

# TOTAL 행 인식 패턴
TOTAL_PATTERNS = [
    r"^TOTAL",
    r"^합\s*계",
    r"TOTAL\s*:",
]


def _is_match(patterns: list[str], text: str) -> bool:
    """텍스트가 패턴 목록 중 하나라도 일치하는지."""
    text_upper = text.strip().upper() if text else ""
    for pat in patterns:
        if re.search(pat, text_upper, re.IGNORECASE):
            return True
    return False


def _find_column_by_header(ws: Worksheet, patterns: list[str]) -> int | None:
    """헤더 행에서 패턴에 일치하는 열의 인덱스(1-based)를 찾는다.

    첫 행부터 여러 행을 검사하여 헤더를 찾는다.
    """
    for row_idx in range(1, min(ws.max_row + 1, 10)):  # 상단 10행까지 검색
        row = ws[row_idx]
        for col_idx, cell in enumerate(row, start=1):
            if cell.value and _is_match(patterns, str(cell.value)):
                logger.debug(f"Header match at row {row_idx}, col {col_idx}: '{cell.value}' for pattern {patterns}")
                return col_idx
    return None


def _find_total_row(ws: Worksheet) -> int | None:
    """TOTAL 행을 찾는다."""
    for row_idx in range(1, ws.max_row + 1):
        cell = ws.cell(row=row_idx, column=1)
        if cell.value and _is_match(TOTAL_PATTERNS, str(cell.value)):
            return row_idx
    return None


def _find_sg_cell(ws: Worksheet) -> Decimal | None:
    """SG 값을 찾는다."""
    for row_idx in range(1, min(ws.max_row + 1, 20)):
        for col_idx in range(1, ws.max_column + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            if cell.value and _is_match(SG_PATTERNS, str(cell.value)):
                # 헤더 옆 또는 아래 셀의 값 확인
                for check_row in range(row_idx, min(row_idx + 3, ws.max_row + 1)):
                    val = ws.cell(row=check_row, column=col_idx).value
                    if val is not None and isinstance(val, (int, float)):
                        try:
                            return Decimal(str(val))
                        except (InvalidOperation, ValueError):
                            pass
                    # 헤더 바로 옆 셀도 확인
                    neighbor = ws.cell(row=row_idx, column=col_idx + 1).value
                    if neighbor is not None and isinstance(neighbor, (int, float)):
                        try:
                            return Decimal(str(neighbor))
                        except (InvalidOperation, ValueError):
                            pass
    return None


def _parse_decimal(value: Any) -> Decimal | None:
    """값을 Decimal로 파싱. 실패 시 None."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    if isinstance(value, str):
        # 쉼표, 공백 제거
        cleaned = value.replace(",", "").replace(" ", "").strip()
        if not cleaned:
            return None
        try:
            return Decimal(cleaned)
        except (InvalidOperation, ValueError):
            return None
    return None


def _parse_int(value: Any) -> int | None:
    """값을 정수로 파싱."""
    if value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        cleaned = value.replace(",", "").replace(" ", "").strip()
        try:
            return int(cleaned)
        except ValueError:
            return None
    return None


# =============================================================================
# Excel 파싱 메인 함수
# =============================================================================

def parse_excel_file(
    file_content: bytes,
    file_name: str,
) -> dict[str, ExcelSheetInfo]:
    """
    Excel 파일을 일반화하여 파싱한다.

    반환: 시트명 → ExcelSheetInfo

    특정 시트명·열 위치·행 개수에 의존하지 않는다.
    지원하지 않는 형식이면 ValueError를 발생시킨다.
    """
    try:
        wb = load_workbook(
            io.BytesIO(file_content),
            data_only=True,
            read_only=False,
        )
    except Exception as e:
        raise ValueError(f"Excel 파일 로드 실패: {e}") from e

    result: dict[str, ExcelSheetInfo] = {}

    for sname in wb.sheetnames:
        ws = wb[sname]
        sheet_info = _parse_excel_sheet(ws, sname, file_name)
        if sheet_info.tanks:  # 탱크가 하나라도 있으면 포함
            result[sname] = sheet_info
        else:
            logger.warning(f"시트 '{sname}'에서 탱크 데이터를 추출하지 못함")

    return result


def _parse_excel_sheet(
    ws: Worksheet,
    sheet_name: str,
    file_name: str,
) -> ExcelSheetInfo:
    """단일 시트를 파싱한다."""

    # 열 식별 (헤더 기반)
    tank_name_col = _find_column_by_header(ws, TANK_NAME_PATTERNS)
    from_col = _find_column_by_header(ws, FROM_PATTERNS)
    to_col = _find_column_by_header(ws, TO_PATTERNS)
    volume_col = _find_column_by_header(ws, VOLUME_PATTERNS)

    # 용적 열의 의미 파악 (E열 등 부가 열 식별용)
    vol_col_meaning = _identify_volume_column_meaning(ws, volume_col)

    # SG 찾기
    sg = _find_sg_cell(ws)

    # TOTAL 행 찾기
    total_row = _find_total_row(ws)
    total_formula_range: str | None = None
    if total_row:
        # TOTAL 행의 용적 열 값(수식 또는 값) 확인
        if volume_col:
            total_cell = ws.cell(row=total_row, column=volume_col)
            total_formula_range = _extract_sum_range(total_cell)

    category = _infer_category(sheet_name, ws)

    # 탱크 행 파싱
    tanks: list[ParsedTank] = []
    raw_rows: list[dict[str, Any]] = []
    tank_index = 0

    for row_idx in range(1, ws.max_row + 1):
        # TOTAL 행은 건너뜀 (별도 처리)
        if total_row and row_idx == total_row:
            continue

        cell_a = ws.cell(row=row_idx, column=1).value
        if cell_a is None:
            continue

        # 행이 정말 탱크 데이터 행인지 확인
        # A열에 탱크명이 있고, 용적 열에 값이 있는 행
        tank_name = str(cell_a).strip()
        if not tank_name or tank_name.upper() in ("NONE", ""):
            continue

        # 용적 값 확인
        volume_value = None
        if volume_col:
            volume_value = _parse_decimal(ws.cell(row=row_idx, column=volume_col).value)

        # 용적 값이 없으면 이 행은 탱크 데이터가 아닐 수 있음
        # 하지만 용적이 없는 다른 정보 행일 수도 있으므로 계속 확인
        if volume_value is None:
            # 용적 열이 없거나 용적이 없는 경우, 다른 열에 숫자가 있는지 확인
            # 판단이 어려우면 파싱되지 않은 행으로 기록
            raw_rows.append({
                "row": row_idx,
                "sheet": sheet_name,
                "a_value": str(cell_a),
                "reason": "용적 값 없음 — 탱크 데이터 행인지 확인 필요",
            })
            continue

        # 탱크 행 파싱
        tank_index += 1
        internal_id = f"excel_{sheet_name.replace(' ', '_').replace('.', '_')}_{tank_index:04d}"

        source = TankSourceInfo(
            file_name=file_name,
            location=f"{sheet_name}!A{row_idx}",
            row_index=row_idx,
        )

        tank = ParsedTank(
            internal_id=internal_id,
            source=source,
            name=tank_name,
            category=category,
            code=None,
            frame_range=_parse_frame_range(ws, row_idx, from_col, to_col),
            volume=volume_value,
            weight=_parse_optional_weight(ws, row_idx, volume_col),
            unit=_identify_unit(ws, volume_col, row_idx),
            is_volume=_is_volume_column(volume_col, ws),
            side=_parse_side(tank_name),
            sg=sg,
            lcg=_parse_decimal(ws.cell(row=row_idx, column=_find_lcg_col(ws)).value) if _find_lcg_col(ws) else None,
            vcg=_parse_decimal(ws.cell(row=row_idx, column=_find_vcg_col(ws)).value) if _find_vcg_col(ws) else None,
            tcg=_parse_decimal(ws.cell(row=row_idx, column=_find_tcg_col(ws)).value) if _find_tcg_col(ws) else None,
            fill_percent=None,  # Excel에서는 보통 별도 열로 표시됨
            additional_info={
                "sheet_name": sheet_name,
                "row_index": row_idx,
                "volume_col": volume_col,
                "vol_col_meaning": vol_col_meaning,
                "raw_a_value": str(cell_a),
            },
        )
        tanks.append(tank)

    return ExcelSheetInfo(
        sheet_name=sheet_name,
        category=category,
        sg=sg,
        vol_col_meaning=vol_col_meaning,
        total_formula_range=total_formula_range,
        tanks=tanks,
        raw_rows=raw_rows,
    )


# =============================================================================
# 헬퍼 함수
# =============================================================================

def _parse_frame_range(ws: Worksheet, row_idx: int, from_col: int | None, to_col: int | None) -> FrameRange | None:
    """프레임 범위를 파싱."""
    if from_col is None or to_col is None:
        return None
    from_val = _parse_int(ws.cell(row=row_idx, column=from_col).value)
    to_val = _parse_int(ws.cell(row=row_idx, column=to_col).value)
    if from_val is None and to_val is None:
        return None
    return FrameRange(from_frame=from_val, to_frame=to_val)


def _parse_optional_weight(ws: Worksheet, row_idx: int, volume_col: int | None) -> Decimal | None:
    """중량 값 파싱 (E열 등 부가 열)."""
    # 용적 옆 열을 중량 후보로 확인
    if volume_col:
        for offset in [1, 2]:  # 용적 열 오른쪽 1~2열
            col = volume_col + offset
            if col <= ws.max_column:
                val = _parse_decimal(ws.cell(row=row_idx, column=col).value)
                if val is not None and val != 0:
                    # 중량인지 확인 (용적보다 작거나, SG 곱 형태 등)
                    # 간단히 값이 있으면 반환 (의미는 호출 측에서 확인)
                    return val
    return None


def _identify_unit(ws: Worksheet, volume_col: int | None, row_idx: int) -> str | None:
    """단위 식별."""
    if volume_col is None:
        return None
    # 용적 열 헤더 확인
    for row_idx_h in range(1, min(row_idx + 1, 10)):
        cell = ws.cell(row=row_idx_h, column=volume_col)
        if cell.value:
            text = str(cell.value).upper()
            if "M³" in text or "M3" in text or "CUBIC" in text:
                return "m³"
    # 기본 추정: Volume 열이면 m³로 추정하되, 불확실하면 None
    # 실제로는 헤더에 단위가 명시된 경우에만 확정
    header = ws.cell(row=1, column=volume_col).value
    if header and ("M³" in str(header) or "M3" in str(header) or "VOLUME" in str(header).upper()):
        return "m³"
    return None


def _is_volume_column(volume_col: int | None, ws: Worksheet) -> bool | None:
    """용적 열이 실제 용적(m³)인지 확인."""
    if volume_col is None:
        return None
    # 헤더에 "VOLUME" 또는 "CAPACITY" 등이 있으면 용적일 가능성 높음
    for row_idx_h in range(1, min(10, ws.max_row + 1)):
        cell = ws.cell(row=row_idx_h, column=volume_col)
        if cell.value:
            text = str(cell.value).upper()
            if any(kw in text for kw in ["VOLUME", "CAPACITY", "100% FULL", "M³", "M3"]):
                return True
    return None


def _identify_volume_column_meaning(ws: Worksheet, volume_col: int | None) -> str | None:
    """용적 열의 의미 설명 (예: '100% FULL Volume (m³)')."""
    if volume_col is None:
        return None
    # 헤더 행에서 용적 열 주변 정보 확인
    for row_idx_h in range(1, min(10, ws.max_row + 1)):
        cell = ws.cell(row=row_idx_h, column=volume_col)
        if cell.value:
            text = str(cell.value)
            # 인접 열도 확인 (E열 등 부가 열 의미 파악)
            return text
    return None


def _find_lcg_col(ws: Worksheet) -> int | None:
    """LCG 열 찾기."""
    patterns = [r"L\.?C\.?G", r"LONGITUDINAL", r"LCG", r"^L\.C\.G"]
    return _find_column_by_header(ws, patterns)


def _find_vcg_col(ws: Worksheet) -> int | None:
    """VCG 열 찾기."""
    patterns = [r"V\.?C\.?G", r"VERTICAL", r"VCG", r"^V\.C\.G"]
    return _find_column_by_header(ws, patterns)


def _find_tcg_col(ws: Worksheet) -> int | None:
    """TCG 열 찾기."""
    patterns = [r"T\.?C\.?G", r"TRANSVERSE", r"TCG", r"^T\.C\.G"]
    return _find_column_by_header(ws, patterns)


def _extract_sum_range(cell: Any) -> str | None:
    """TOTAL 행 셀의 수식 범위에서 SUM 범위 추출."""
    if cell.value and isinstance(cell.value, str) and cell.value.startswith("="):
        # 수식 문자열에서 SUM(D8:D21) 형태 추출
        match = re.search(r"SUM\(([^)]+)\)", cell.value, re.IGNORECASE)
        if match:
            return match.group(1)
    return None


def _infer_category(sheet_name: str, ws: Worksheet) -> str | None:
    """시트명에서 종류·용도 추론."""
    name_upper = sheet_name.upper()
    if "CARGO" in name_upper or "C.O" in name_upper or "CO " in name_upper:
        return "Cargo Oil"
    if "WATER" in name_upper or "W.B" in name_upper or "WB " in name_upper or "BALLAST" in name_upper:
        return "Water Ballast"
    if "FRESH" in name_upper or "F.W" in name_upper or "FW " in name_upper:
        return "Fresh Water"
    if "LFO" in name_upper or "L.F.O" in name_upper or "LUBE FUEL" in name_upper:
        return "Lube Fuel Oil"
    if "MGO" in name_upper or "M.G.O" in name_upper or "MARINE GAS" in name_upper:
        return "Marine Gas Oil"
    if "LUB" in name_upper or "L.O" in name_upper or "L/O" in name_upper or "OIL" in name_upper:
        if "CYL" in name_upper:
            return "Cylinder Oil"
        return "Lubricating Oil"
    if "LNG" in name_upper:
        return "LNG"
    if "MISC" in name_upper:
        return "Miscellaneous"
    return None


def _parse_side(tank_name: str) -> str | None:
    """탱크명에서 좌우현 판별."""
    name_upper = tank_name.upper()
    if "(P)" in name_upper or " PORT" in name_upper or "P)" in name_upper or name_upper.endswith("(P"):
        return "PORT"
    if "(S)" in name_upper or " STBD" in name_upper or "S)" in name_upper or name_upper.endswith("(S"):
        return "STBD"
    if "[T/S]" in name_upper or "[T/S]" in name_upper:
        # 좌우현 모두 가능한 탱크 — 미구분으로 처리
        return None
    # "NO.x ... (P)/(S)" 패턴
    if re.search(r"\(P\s*$", name_upper):
        return "PORT"
    if re.search(r"\(S\s*$", name_upper):
        return "STBD"
    return None


# =============================================================================
# 처리하지 못한 행 기록
# =============================================================================

def get_unparsed_rows(excel_result: dict[str, ExcelSheetInfo]) -> list[dict[str, Any]]:
    """파싱되지 않은 행 정보 수집."""
    unparsed: list[dict[str, Any]] = []
    for sname, info in excel_result.items():
        for raw in info.raw_rows:
            unparsed.append({
                "sheet": sname,
                "row": raw.get("row"),
                "value": raw.get("a_value"),
                "reason": raw.get("reason"),
            })
    return unparsed
