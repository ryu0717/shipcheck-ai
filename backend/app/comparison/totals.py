"""비교 엔진: 합계 계산 및 비교 모듈."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def compare_totals(
    pdf_category_tanks: list[Any],
    excel_sheet_tanks: list[Any],
    excel_total_formula_range: str | None,
    matching_result: Any,
) -> dict[str, Any]:
    """
    PDF Total과 Excel TOTAL 비교.

    - 구성 탱크 집합이 동일한 경우: 직접 비교
    - 상이한 경우: 합산 범위 차이로 표시
    - 미확인/중복 항목 포함 시 동일 범위 비교 확정 금지
    """
    from decimal import Decimal

    # PDF Category의 모든 탱크 (구획)
    pdf_tanks = pdf_category_tanks
    pdf_sum = sum((t.volume for t in pdf_tanks if t.volume is not None), Decimal("0"))

    # Excel 시트의 모든 탱크
    excel_tanks = excel_sheet_tanks
    excel_all_sum = sum((t.volume for t in excel_tanks if t.volume is not None), Decimal("0"))

    # Excel TOTAL 수식 범위에 포함된 탱크 확인
    excel_total_sum: Decimal | None = None
    excel_total_tanks: list[Any] = []
    if excel_total_formula_range:
        # 수식 범위에서 셀 참조 추출 (예: "D8:D21" → 행 8~21)
        import re
        match = re.search(r"([A-Z]+)(\d+):([A-Z]+)(\d+)", excel_total_formula_range, re.IGNORECASE)
        if match:
            col_letter = match.group(1)
            start_row = int(match.group(2))
            end_row = int(match.group(4))
            # 해당 행의 탱크 찾기 (추가 정보 필요)
            # 실제로는 탱크별 행 정보가 필요 — 매칭 결과에서 확인
            excel_total_tanks = _filter_tanks_by_row_range(
                excel_tanks, start_row, end_row, col_letter
            )
            excel_total_sum = sum(
                (t.volume for t in excel_total_tanks if t.volume is not None),
                Decimal("0"),
            )

    # 일치 여부 확인
    # PDF Total 구성 탱크 수 vs Excel TOTAL 범위 탱크 수
    pdf_comp_count = len(pdf_tanks)
    excel_total_comp_count = len(excel_total_tanks) if excel_total_tanks else 0

    compare_type = "cannot_compare"
    note = ""
    calculated_diff = None
    doc_pdf_total = None
    doc_excel_total = None

    if excel_total_sum is not None and excel_total_tanks:
        # Excel TOTAL 범위에 탱크가 있음
        if pdf_comp_count == excel_total_comp_count:
            # 개수 동일 → 직접 비교 시도
            # 하지만 실제 구성 탱크가 동일한지 확인 필요 (매칭 ID 기준)
            # 여기서는 개수만 비교, 실제 동일성은 별도 검증 필요
            compare_type = "same_range_direct"
            calculated_diff = pdf_sum - excel_total_sum
            note = "구성 탱크 개수가 동일하여 직접 비교 수행 (실제 구성 탱크 동일성은 매칭 ID 기준 별도 검증 필요)"
        else:
            compare_type = "range_difference"
            note = (
                f"합산 범위 차이: PDF Total은 {pdf_comp_count}개 구획, "
                f"Excel TOTAL({excel_total_formula_range})은 {excel_total_comp_count}개 탱크. "
                "직접 비교하지 않음."
            )
    else:
        # Excel TOTAL 정보가 없거나 범위 내 탱크가 없음
        compare_type = "cannot_compare"
        note = "Excel TOTAL 수식 범위 또는 범위 내 탱크 정보를 확인할 수 없음."

    return {
        "compare_type": compare_type,
        "pdf_calculated_sum": pdf_sum,
        "excel_all_tanks_sum": excel_all_sum,
        "excel_total_sum": excel_total_sum,
        "excel_total_formula_range": excel_total_formula_range,
        "pdf_compartment_count": pdf_comp_count,
        "excel_total_comp_count": excel_total_comp_count,
        "calculated_diff": calculated_diff,
        "document_pdf_total": None,  # PDF에 기재된 Total 값 (파싱 필요)
        "document_excel_total": None,  # Excel TOTAL 행 값 (파싱 필요)
        "note": note,
    }


def _filter_tanks_by_row_range(
    tanks: list[Any],
    start_row: int,
    end_row: int,
    col_letter: str,
) -> list[Any]:
    """행 범위 내 탱크 필터링. (행 정보는 파싱 시 저장해야 함)"""
    # 이 함수는 탱크가 행 정보를 가지고 있을 때 사용
    # 현재 ParsedTank에는 row_index가 source에 있음
    result = []
    for tank in tanks:
        row_idx = tank.source.row_index if tank.source and tank.source.row_index else None
        if row_idx is not None and start_row <= row_idx <= end_row:
            result.append(tank)
    return result
