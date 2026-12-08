"""수치 계산 엔진 테스트.

G/E LUB 사례의 올바른 계산값을 검증합니다.
- CP: 4.804 m³
- AM: 1.760 m³
- 부호 있는 차이: −3.044 m³
- 절대 차이: 3.044 m³
- 상대 편차: 약 −63.36%
"""

from __future__ import annotations

import pytest
from decimal import Decimal

from app.comparison.calculator import (
    calculate_diff,
    validate_comparison_inputs,
    determine_comparison_status,
    _is_invalid_number,
)


class TestCalculateDiff:
    """calculate_diff 테스트."""

    def test_ge_lub_correct_values(self):
        """G/E LUB 사례의 올바른 계산값."""
        cp = Decimal("4.804")
        am = Decimal("1.760")

        result = calculate_diff(am, cp)

        assert result["signed_diff"] is not None
        assert result["signed_diff"] == Decimal("-3.044"), f"부호 차이: {result['signed_diff']}"
        assert result["abs_diff"] == Decimal("3.044"), f"절대 차이: {result['abs_diff']}"
        assert result["rel_dev_pct"] is not None
        # −3.044 / 4.804 × 100 ≈ −63.364...
        rel = result["rel_dev_pct"]
        assert abs(rel - Decimal("-63.364")) < Decimal("0.01"), f"상대 편차: {rel}"

    def test_signed_diff_is_am_minus_cp(self):
        """부호: AM − CP."""
        cp = Decimal("100")
        am = Decimal("120")
        result = calculate_diff(am, cp)
        assert result["signed_diff"] == Decimal("20")

        am2 = Decimal("80")
        result2 = calculate_diff(am2, cp)
        assert result2["signed_diff"] == Decimal("-20")

    def test_abs_diff_is_absolute_value(self):
        result = calculate_diff(Decimal("1.760"), Decimal("4.804"))
        assert result["abs_diff"] == Decimal("3.044")

    def test_rel_dev_uncalculable_when_cp_zero(self):
        result = calculate_diff(Decimal("5"), Decimal("0"))
        assert result["rel_dev_uncalculable"] is True
        assert result["rel_dev_pct"] is None

    def test_none_volumes_return_none(self):
        result = calculate_diff(None, Decimal("10"))
        assert result["signed_diff"] is None
        assert result["rel_dev_uncalculable"] is True

        result2 = calculate_diff(Decimal("10"), None)
        assert result2["signed_diff"] is None

    def test_negative_volume_is_invalid(self):
        result = calculate_diff(Decimal("-5"), Decimal("10"))
        assert result["rel_dev_uncalculable"] is True

    def test_zero_am_volume(self):
        """AM=0이면 signed_diff = -cp."""
        result = calculate_diff(Decimal("0"), Decimal("10"))
        assert result["signed_diff"] == Decimal("-10")
        assert result["abs_diff"] == Decimal("10")
        assert result["rel_dev_pct"] is not None


class TestIsInvalidNumber:
    """숫자 유효성 검증."""

    def test_valid_positive(self):
        assert _is_invalid_number(Decimal("10")) is False

    def test_zero(self):
        assert _is_invalid_number(Decimal("0")) is False

    def test_negative(self):
        assert _is_invalid_number(Decimal("-1")) is True

    def test_nan(self):
        assert _is_invalid_number(Decimal("NaN")) is True

    def test_infinity(self):
        assert _is_invalid_number(Decimal("Infinity")) is True


class TestValidateComparisonInputs:
    """is_comparable 검증."""

    def test_both_volume_same_unit(self):
        ok, reason = validate_comparison_inputs(
            am_volume=Decimal("10"), cp_volume=Decimal("10"),
            am_is_volume=True, cp_is_volume=True,
            am_unit="m³", cp_unit="m³",
            am_fill_percent=0, cp_fill_percent=0,
        )
        assert ok is True
        assert "비교 가능" in reason

    def test_one_not_volume(self):
        ok, reason = validate_comparison_inputs(
            am_volume=Decimal("10"), cp_volume=Decimal("10"),
            am_is_volume=True, cp_is_volume=False,
            am_unit="m³", cp_unit="m³",
            am_fill_percent=0, cp_fill_percent=0,
        )
        assert ok is False
        assert "비교 불가" in reason

    def test_missing_volume_info_returns_none(self):
        """is_volume 정보가 없으면 None (확인 필요)."""
        ok, reason = validate_comparison_inputs(
            am_volume=Decimal("10"), cp_volume=Decimal("10"),
            am_is_volume=None, cp_is_volume=True,
            am_unit="m³", cp_unit="m³",
            am_fill_percent=0, cp_fill_percent=0,
        )
        assert ok is None

    def test_different_units_returns_none(self):
        ok, reason = validate_comparison_inputs(
            am_volume=Decimal("10"), cp_volume=Decimal("10"),
            am_is_volume=True, cp_is_volume=True,
            am_unit="m³", cp_unit="ft³",
            am_fill_percent=0, cp_fill_percent=0,
        )
        assert ok is None  # 변환 확인 필요

    def test_no_unit_info_returns_none(self):
        ok, reason = validate_comparison_inputs(
            am_volume=Decimal("10"), cp_volume=Decimal("10"),
            am_is_volume=True, cp_is_volume=True,
            am_unit=None, cp_unit=None,
            am_fill_percent=0, cp_fill_percent=0,
        )
        assert ok is None


class TestDetermineComparisonStatus:
    """8가지 비교 상태 부여."""

    def test_numerically_equal(self):
        status = determine_comparison_status(
            signed_diff=Decimal("0"), abs_diff=Decimal("0"),
            rel_dev_pct=Decimal("0"), is_comparable=True,
            comparable_reason="OK", match_status="confirmed",
            user_abs_threshold=Decimal("0.01"), user_rel_threshold=Decimal("1"),
        )
        assert status == "numerically_equal"

    def test_within_threshold(self):
        status = determine_comparison_status(
            signed_diff=Decimal("0.005"), abs_diff=Decimal("0.005"),
            rel_dev_pct=Decimal("0.5"), is_comparable=True,
            comparable_reason="OK", match_status="confirmed",
            user_abs_threshold=Decimal("0.01"), user_rel_threshold=Decimal("1"),
        )
        assert status == "within_threshold"

    def test_above_threshold_abs(self):
        status = determine_comparison_status(
            signed_diff=Decimal("0.05"), abs_diff=Decimal("0.05"),
            rel_dev_pct=Decimal("0.5"), is_comparable=True,
            comparable_reason="OK", match_status="confirmed",
            user_abs_threshold=Decimal("0.01"), user_rel_threshold=Decimal("1"),
        )
        assert status == "above_threshold"

    def test_above_threshold_rel(self):
        status = determine_comparison_status(
            signed_diff=Decimal("0.005"), abs_diff=Decimal("0.005"),
            rel_dev_pct=Decimal("2"), is_comparable=True,
            comparable_reason="OK", match_status="confirmed",
            user_abs_threshold=Decimal("0.01"), user_rel_threshold=Decimal("1"),
        )
        assert status == "above_threshold"

    def test_unmatched(self):
        status = determine_comparison_status(
            signed_diff=None, abs_diff=None, rel_dev_pct=None,
            is_comparable=None, comparable_reason="",
            match_status="unmatched",
            user_abs_threshold=None, user_rel_threshold=None,
        )
        assert status == "unmatched"
