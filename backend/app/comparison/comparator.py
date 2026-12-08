"""비교 결과 생성 모듈.

매칭 결과와 편차 기준을 기반으로 8가지 비교 상태를 부여하고,
각 탱크 쌍의 비교 결과를 생성한다.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ..models import (
    ComparisonResult,
    ComparisonStatus,
    MatchPair,
    ParsedTank,
    SummaryStats,
)
from ..comparison.calculator import (
    calculate_diff,
    determine_comparison_status,
    validate_comparison_inputs,
)


def create_comparison_result(
    match_pair: MatchPair,
    user_abs_threshold: Decimal | None = None,
    user_rel_threshold: Decimal | None = None,
) -> ComparisonResult:
    """
    매칭 쌍에 대한 비교 결과 생성.

    - 비교 조건 검증 (is_comparable)
    - 수치 계산 (signed_diff, abs_diff, rel_dev_pct)
    - 비교 상태 부여 (8가지)
    """
    pdf_tank = match_pair.pdf_tank
    excel_tank = match_pair.excel_tank

    # 원본 용적
    am_volume = pdf_tank.volume      # PDF Volume (AM)
    cp_volume = excel_tank.volume    # Excel 100% FULL Volume (CP)

    # 비교 조건 검증
    is_comparable, comparable_reason = validate_comparison_inputs(
        am_volume=am_volume,
        cp_volume=cp_volume,
        am_is_volume=pdf_tank.is_volume,
        cp_is_volume=excel_tank.is_volume,
        am_unit=pdf_tank.unit,
        cp_unit=excel_tank.unit,
        am_fill_percent=pdf_tank.fill_percent,
        cp_fill_percent=excel_tank.fill_percent,
    )

    # 수치 계산
    calc_result = calculate_diff(am_volume, cp_volume)

    # 비교 상태 부여
    status = determine_comparison_status(
        calc_result.get("signed_diff"),
        calc_result.get("abs_diff"),
        calc_result.get("rel_dev_pct"),
        is_comparable,
        comparable_reason,
        match_status="confirmed" if match_pair.is_same_tank_confirmed() else "confirm_needed",
        user_abs_threshold=user_abs_threshold,
        user_rel_threshold=user_rel_threshold,
    )

    # SG 차이 확인 (별도 확인 사항)
    sg_diff = False
    if pdf_tank.sg is not None and excel_tank.sg is not None:
        try:
            sg_diff = pdf_tank.sg != excel_tank.sg
        except Exception:
            sg_diff = None

    # 편차 기준 초과 확인 (미설정 시 None)
    signed_diff = calc_result.get("signed_diff")
    abs_diff = calc_result.get("abs_diff")
    rel_dev_pct = calc_result.get("rel_dev_pct")

    above_abs = None
    if user_abs_threshold is not None and abs_diff is not None:
        above_abs = abs_diff > user_abs_threshold

    above_rel = None
    if user_rel_threshold is not None and rel_dev_pct is not None:
        above_rel = abs(rel_dev_pct) > user_rel_threshold

    return ComparisonResult(
        pdf_internal_id=pdf_tank.internal_id,
        excel_internal_id=excel_tank.internal_id,
        match_pair=match_pair,
        am_volume=am_volume,
        cp_volume=cp_volume,
        is_comparable=is_comparable,
        comparable_reason=comparable_reason,
        signed_diff=signed_diff,
        abs_diff=abs_diff,
        rel_dev_pct=rel_dev_pct,
        rel_dev_uncalculable=calc_result.get("rel_dev_uncalculable", False),
        status=status,
        above_abs_threshold=above_abs,
        above_rel_threshold=above_rel,
        sg_difference=sg_diff,
        notes=[],
    )


def create_summary_stats(
    matching_result: Any,
    comparison_results: list[dict[str, Any]],
) -> SummaryStats:
    """전체 요약 통계 생성."""
    numerically_equal = 0
    within_threshold = 0
    above_threshold = 0
    condition_unclear = 0
    not_comparable = 0
    confirmation_needed = 0

    threshold_not_set = 0

    for cr in comparison_results:
        status = cr.get("status") if isinstance(cr, dict) else cr.status
        if status == ComparisonStatus.NUMERICALLY_EQUAL:
            numerically_equal += 1
        elif status == ComparisonStatus.WITHIN_THRESHOLD:
            within_threshold += 1
        elif status == ComparisonStatus.ABOVE_THRESHOLD:
            above_threshold += 1
        elif status == ComparisonStatus.THRESHOLD_NOT_SET:
            threshold_not_set += 1
        elif status == ComparisonStatus.COMPARISON_CONDITION_UNCLEAR:
            condition_unclear += 1
        elif status == ComparisonStatus.NOT_COMPARABLE:
            not_comparable += 1
        elif status == ComparisonStatus.MATCH_CONFIRMATION_NEEDED:
            confirmation_needed += 1
        # UNMATCHED, DUPLICATE_CANDIDATE는 매칭 결과에서 계산

    return SummaryStats(
        total_pdf_compartments=matching_result.pdf_count,
        total_excel_tanks=matching_result.excel_count,
        matched_count=matching_result.match_count,
        confirmed_match_count=matching_result.confirmed_match_count,
        unmatched_pdf_count=len(matching_result.unmatched_pdf),
        unmatched_excel_count=len(matching_result.unmatched_excel),
        duplicate_candidate_count=len(matching_result.duplicate_candidates),
        numerically_equal_count=numerically_equal,
        within_threshold_count=within_threshold,
        above_threshold_count=above_threshold,
        threshold_not_set_count=threshold_not_set,
        comparison_condition_unclear_count=condition_unclear,
        not_comparable_count=not_comparable,
        match_confirmation_needed_count=confirmation_needed,
    )
