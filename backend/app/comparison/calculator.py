"""정밀 수치 계산 엔진 (Python Decimal).

모든 수치 계산은 이 모듈에서 수행한다.
AI가 암산으로 계산하지 않는다.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from ..models import ComparisonResult, ComparisonStatus


def calculate_diff(
    am_volume: Decimal | None,
    cp_volume: Decimal | None,
) -> dict[str, Any]:
    """
    AM = AVEVA Marine (PDF Volume)
    CP = Capacity Plan (Excel 100% FULL Volume)

    부호: AM − CP (통일)

    반환: signed_diff, abs_diff, rel_dev_pct, rel_dev_uncalculable
    """
    if am_volume is None or cp_volume is None:
        return {
            "signed_diff": None,
            "abs_diff": None,
            "rel_dev_pct": None,
            "rel_dev_uncalculable": True,
            "reason": "원본 용적값이 없습니다",
        }

    # 원본 값 검증: 음수, NaN, 무한대는 정상 수치로 처리 안 함
    if _is_invalid_number(am_volume) or _is_invalid_number(cp_volume):
        return {
            "signed_diff": None,
            "abs_diff": None,
            "rel_dev_pct": None,
            "rel_dev_uncalculable": True,
            "reason": "용적값이 유효하지 않습니다 (음수, NaN, 무한대)",
        }

    signed_diff = am_volume - cp_volume
    abs_diff = abs(signed_diff)

    if cp_volume == 0:
        return {
            "signed_diff": signed_diff,
            "abs_diff": abs_diff,
            "rel_dev_pct": None,
            "rel_dev_uncalculable": True,
            "reason": "기준 용적(CP)이 0입니다 — 상대 편차 계산 불가",
        }

    rel_dev_pct = (signed_diff / cp_volume) * Decimal("100")

    return {
        "signed_diff": signed_diff,
        "abs_diff": abs_diff,
        "rel_dev_pct": rel_dev_pct,
        "rel_dev_uncalculable": False,
        "reason": None,
    }


def _is_invalid_number(value: Decimal) -> bool:
    """숫자가 유효하지 않은지 확인 (음수, NaN, Infinity)."""
    try:
        if value.is_nan():
            return True
        if value.is_infinite():
            return True
        if value < 0:
            return True
    except Exception:
        return True
    return False


def determine_comparison_status(
    signed_diff: Decimal | None,
    abs_diff: Decimal | None,
    rel_dev_pct: Decimal | None,
    is_comparable: bool | None,
    comparable_reason: str,
    match_status: str,
    user_abs_threshold: Decimal | None,
    user_rel_threshold: Decimal | None,
) -> str:
    """
    8가지 비교 상태 부여.

    - 수치상 일치
    - 편차 기준 이내
    - 편차 기준 초과
    - 비교 조건 불명확
    - 비교 불가
    - 매칭 확인 필요
    - 미매칭
    - 중복 후보
    """
    # 매칭 상태 확인
    if match_status == "unmatched":
        return ComparisonStatus.UNMATCHED
    if match_status == "duplicate_candidate":
        return ComparisonStatus.DUPLICATE_CANDIDATE
    if match_status == "confirm_needed":
        return ComparisonStatus.MATCH_CONFIRMATION_NEEDED

    # 비교 가능 여부 확인
    if is_comparable is None:
        return ComparisonStatus.COMPARISON_CONDITION_UNCLEAR
    if not is_comparable:
        if "비교 불가" in comparable_reason:
            return ComparisonStatus.NOT_COMPARABLE
        return ComparisonStatus.COMPARISON_CONDITION_UNCLEAR

    # 수치 비교
    if signed_diff is None or abs_diff is None:
        return ComparisonStatus.COMPARISON_CONDITION_UNCLEAR

    if abs_diff == 0:
        return ComparisonStatus.NUMERICALLY_EQUAL

    # 편차 기준 확인: 절대·상대 중 하나라도 초과 → 기준 초과
    above_abs = (
        user_abs_threshold is not None
        and abs_diff > user_abs_threshold
    )
    above_rel = (
        user_rel_threshold is not None
        and rel_dev_pct is not None
        and abs(rel_dev_pct) > user_rel_threshold
    )

    if above_abs or above_rel:
        return ComparisonStatus.ABOVE_THRESHOLD
    elif user_abs_threshold is None and user_rel_threshold is None:
        return ComparisonStatus.THRESHOLD_NOT_SET
    else:
        return ComparisonStatus.WITHIN_THRESHOLD


def validate_comparison_inputs(
    am_volume: Decimal | None,
    cp_volume: Decimal | None,
    am_is_volume: bool | None,
    cp_is_volume: bool | None,
    am_unit: str | None,
    cp_unit: str | None,
    am_fill_percent: int | None,
    cp_fill_percent: int | None,
) -> tuple[bool | None, str]:
    """
    비교 가능 여부 검증 (is_comparable 실제 로직).

    반환: (비교 가능 여부, 사유)
    - 정보가 부족하면 None (확인 필요)
    - 명백히 비교 불가면 False
    - 비교 가능하면 True
    """
    # 물리량 확인
    if am_is_volume is False or cp_is_volume is False:
        return False, "비교 불가: 양측 모두 용적(m³)이 아닙니다. 하나는 다른 물리량입니다."

    if am_is_volume is None or cp_is_volume is None:
        # 물리량 정보가 하나라도 없으면 확인 필요
        return None, "비교 조건 불명확: 물리량(용적 여부) 정보가 부족합니다. 확인이 필요합니다."

    if am_is_volume and cp_is_volume:
        # 둘 다 용적이면 다음 확인
        pass
    else:
        return None, "비교 조건 불명확: 물리량 정보를 확인할 수 없습니다."

    # 단위 확인
    if am_unit is not None and cp_unit is not None:
        if am_unit != cp_unit:
            # 단위 변환 가능 여부 확인
            if _are_units_convertible(am_unit, cp_unit):
                return None, f"단위가 다릅니다 ({am_unit} vs {cp_unit}). 변환 후 비교하려면 사용자 확인이 필요합니다."
            else:
                return False, f"비교 불가: 단위가 다르고 변환이 지원되지 않습니다 ({am_unit} vs {cp_unit})."
    elif am_unit is None and cp_unit is None:
        # 둘 다 단위 정보가 없으면 기본값 추정하지 않음 → 확인 필요
        return None, "비교 조건 불명확: 단위 정보가 없습니다. 확인이 필요합니다."
    elif am_unit is None or cp_unit is None:
        # 한쪽만 단위 정보 있음
        return None, "비교 조건 불명확: 한쪽 단위 정보만 있습니다. 확인이 필요합니다."

    # 용적 기준 확인
    # PDF 구획 산출 용적을 사용한다. 0% full 표기의 물리적 의미는 별도 확인 대상이다.
    # Excel 100% FULL: 탱크 전체 용량
    # 충전율이 다른 경우(98%, 91% 등)는 기본 비교 대상에서 제외 (호출 측에서 필터링)

    # SG 확인 (별도 확인 사항, 전체 비교 가능 여부와 구분)
    # SG 차이는 here where we note it but don't block comparison

    return True, "수치 비교 가능: 양측 모두 용적(m³). Excel 100% FULL과 PDF 구획 산출 용적을 비교하며, 산정 조건의 동일성은 별도 확인 필요."


def _are_units_convertible(unit1: str, unit2: str) -> bool:
    """단위 변환 가능 여부."""
    # m³, ft³, L 등 일반적인 용적 단위 간 변환 가능
    volume_units = {"m³", "m3", "cubic meter", "ft³", "ft3", "cubic foot", "l", "L", "liter"}
    return unit1.lower() in volume_units and unit2.lower() in volume_units


def calculate_total_sum(
    tanks: list[Any],
    filter_func=None,
) -> Decimal | None:
    """탱크 리스트에서 용적 합계. filter_func로 subset 지정 가능."""
    if not tanks:
        return None
    total = Decimal("0")
    for tank in tanks:
        vol = getattr(tank, "volume", None)
        if vol is not None and isinstance(vol, Decimal):
            if filter_func is None or filter_func(tank):
                total += vol
    return total
