"""데이터 모델 테스트.

ParsedTank, MatchPair, MatchEvidence, ComparisonResult 등
데이터 클래스의 동작과 API 직렬화 정확성을 검증합니다.
"""

from __future__ import annotations

import pytest
import json
from decimal import Decimal

from app.models import (
    ParsedTank,
    TankSourceInfo,
    FrameRange,
    MatchEvidence,
    MatchPair,
    ComparisonResult,
    ComparisonStatus,
    AnalysisResultResponse,
)


def make_tank(
    internal_id: str,
    name: str,
    volume: Decimal | None = None,
    unit: str = "m³",
    is_volume: bool = True,
    side: str | None = None,
    sg: Decimal | None = None,
    category: str | None = None,
    code: str | None = None,
    lcg: Decimal | None = None,
    tcg: Decimal | None = None,
    vcg: Decimal | None = None,
    weight: Decimal | None = None,
    fill_percent: int | None = 0,
) -> ParsedTank:
    return ParsedTank(
        internal_id=internal_id,
        source=TankSourceInfo(file_name="test.xlsx", location="Sheet1!A1", row_index=1),
        name=name,
        category=category,
        code=code,
        frame_range=None,
        volume=volume,
        weight=weight,
        unit=unit,
        is_volume=is_volume,
        side=side,
        sg=sg,
        lcg=lcg,
        vcg=vcg,
        tcg=tcg,
        fill_percent=fill_percent,
    )


class TestParsedTank:
    """ParsedTank 데이터 클래스."""

    def test_create(self):
        tank = make_tank("test_001", "TEST TK", Decimal("100.000"),
                         side="PORT", sg=Decimal("1.025"), category="Cargo Oil",
                         code="C1P", lcg=Decimal("10.0"), tcg=Decimal("5.0"),
                         vcg=Decimal("8.0"), weight=Decimal("80000"))
        assert tank.internal_id == "test_001"
        assert tank.name == "TEST TK"
        assert tank.volume == Decimal("100.000")
        assert tank.unit == "m³"
        assert tank.is_volume is True
        assert tank.side == "PORT"
        assert tank.sg == Decimal("1.025")
        assert tank.code == "C1P"

    def test_none_values(self):
        """None 값 허용 확인."""
        tank = make_tank("test_002", "NO SG TK", Decimal("50.0"),
                         side=None, sg=None, category=None, code=None)
        assert tank.side is None
        assert tank.sg is None
        assert tank.category is None
        assert tank.code is None

    def test_pdf_compartment_with_code(self):
        """PDF 구획은 code 필드 사용."""
        comp = make_tank("pdf_001", "TEST COMPARTMENT", Decimal("500.000"),
                          side="PORT", sg=None, category="COT", code="T.C.P",
                          lcg=Decimal("20.0"), tcg=Decimal("0.0"), vcg=Decimal("5.0"),
                          weight=Decimal("400000"), fill_percent=0)
        assert comp.code == "T.C.P"
        assert comp.category == "COT"
        assert comp.sg is None  # SG 없는 Category

    def test_voi_weight_none(self):
        """VOI 구획은 Weight가 None."""
        comp = make_tank("pdf_voi_001", "VOID SPACE", Decimal("100.0"),
                          side=None, sg=None, category="VOI", code="VOIDP",
                          lcg=Decimal("10.0"), tcg=Decimal("0.0"), vcg=Decimal("3.0"),
                          weight=None, fill_percent=None)
        assert comp.weight is None
        assert comp.fill_percent is None


class TestMatchEvidence:
    """MatchEvidence 데이터 클래스."""

    def test_create(self):
        ev = MatchEvidence(
            evidence_type="tank_number",
            description="탱크 번호 일치: NO.1",
            is_bidirectional=True,
        )
        assert ev.evidence_type == "tank_number"
        assert ev.is_bidirectional is True

    def test_sg_evidence_not_bidirectional(self):
        """SG 증거는 양방향이 아님."""
        ev = MatchEvidence(
            evidence_type="sg",
            description="SG 일치: 1.025",
            is_bidirectional=False,
        )
        assert ev.is_bidirectional is False


class TestMatchPair:
    """MatchPair 데이터 클래스."""

    def test_create(self):
        pdf_tank = make_tank("pdf_001", "C1P", Decimal("5591.13"),
                              side="PORT", sg=Decimal("0.850"), category="Cargo Oil",
                              code="C1P", lcg=Decimal("30.0"), tcg=Decimal("0.0"),
                              vcg=Decimal("8.0"), weight=Decimal("4752460"))
        excel_tank = make_tank("excel_001", "NO.1 CARGO TK (P)", Decimal("5591.13"),
                                side="PORT", sg=Decimal("0.850"), category="Cargo Oil",
                                code=None, lcg=Decimal("30.0"), tcg=Decimal("0.0"),
                                vcg=Decimal("8.0"), weight=Decimal("4752460"))

        pair = MatchPair(
            pdf_internal_id=pdf_tank.internal_id,
            excel_internal_id=excel_tank.internal_id,
            pdf_tank=pdf_tank,
            excel_tank=excel_tank,
            match_method="rule",
            confidence="high",
            evidence=[
                MatchEvidence(
                    evidence_type="tank_number",
                    description="탱크 번호 일치: NO.1",
                    is_bidirectional=True,
                ),
                MatchEvidence(
                    evidence_type="side",
                    description="좌우현 일치: PORT",
                    is_bidirectional=True,
                ),
            ],
            has_conflict=False,
            bidirectional_verified=True,
            multiple_candidates=False,
            user_confirmed=False,
        )
        assert pair.pdf_internal_id == "pdf_001"
        assert pair.excel_internal_id == "excel_001"
        assert pair.match_method == "rule"
        assert pair.confidence == "high"
        assert len(pair.evidence) == 2
        assert pair.bidirectional_verified is True

    def test_volume_not_in_evidence(self):
        """MatchPair에 용적이 증거로 포함되지 않음."""
        pdf_tank = make_tank("pdf_vol_001", "VOL TEST", Decimal("1000.0"),
                              side="PORT", sg=None, category="MGO", code=None)
        excel_tank = make_tank("excel_vol_001", "VOL TEST", Decimal("1000.0"),
                                side="PORT", sg=None, category="MGO", code=None)

        pair = MatchPair(
            pdf_internal_id=pdf_tank.internal_id,
            excel_internal_id=excel_tank.internal_id,
            pdf_tank=pdf_tank,
            excel_tank=excel_tank,
            match_method="rule",
            confidence="high",
            evidence=[
                MatchEvidence(
                    evidence_type="side",
                    description="좌우현 일치: PORT",
                    is_bidirectional=True,
                ),
            ],
            has_conflict=False,
            bidirectional_verified=True,
            multiple_candidates=False,
            user_confirmed=False,
        )
        # 증거 목록에 용적 관련 내용이 없음
        evidence_types = [ev.evidence_type for ev in pair.evidence]
        assert "volume" not in evidence_types
        assert "vol" not in evidence_types


class TestComparisonResult:
    """ComparisonResult 데이터 클래스."""

    def test_create(self):
        pdf_tank = make_tank("pdf_001", "C1P", Decimal("5591.13"),
                              side="PORT", sg=Decimal("0.850"), category="Cargo Oil")
        excel_tank = make_tank("excel_001", "NO.1 CARGO TK (P)", Decimal("5591.13"),
                                side="PORT", sg=Decimal("0.850"), category="Cargo Oil")
        match_pair = MatchPair(
            pdf_internal_id=pdf_tank.internal_id,
            excel_internal_id=excel_tank.internal_id,
            pdf_tank=pdf_tank,
            excel_tank=excel_tank,
            match_method="rule",
            confidence="high",
            evidence=[],
            has_conflict=False,
            bidirectional_verified=True,
            multiple_candidates=False,
            user_confirmed=False,
        )
        result = ComparisonResult(
            pdf_internal_id="pdf_001",
            excel_internal_id="excel_001",
            match_pair=match_pair,
            am_volume=Decimal("5591.13"),
            cp_volume=Decimal("5591.13"),
            is_comparable=True,
            comparable_reason="OK",
            signed_diff=Decimal("0"),
            abs_diff=Decimal("0"),
            rel_dev_pct=Decimal("0"),
            rel_dev_uncalculable=False,
            status=ComparisonStatus.NUMERICALLY_EQUAL,
            above_abs_threshold=False,
            above_rel_threshold=False,
        )
        assert result.status == ComparisonStatus.NUMERICALLY_EQUAL
        assert result.signed_diff == Decimal("0")

    def test_ge_lub_above_threshold(self):
        """G/E LUB 사례: CP 4.804, AM 1.760 → 편차 -63.36%."""
        pdf_tank = make_tank("pdf_ge_001", "G.E LUB. OILSTOR. T.", Decimal("1.760"),
                              side=None, sg=Decimal("0.845"), category="Lubricating Oil")
        excel_tank = make_tank("excel_ge_001", "G/E.LUB.OILSTOR TK", Decimal("4.804"),
                                side=None, sg=Decimal("0.845"), category="Lubricating Oil")
        match_pair = MatchPair(
            pdf_internal_id=pdf_tank.internal_id,
            excel_internal_id=excel_tank.internal_id,
            pdf_tank=pdf_tank,
            excel_tank=excel_tank,
            match_method="rule",
            confidence="high",
            evidence=[
                MatchEvidence(evidence_type="abbreviation",
                              description="약어 의미 호환: G/E LUB OILSTOR",
                              is_bidirectional=True),
                MatchEvidence(evidence_type="sg",
                              description="SG 일치: 0.845",
                              is_bidirectional=False),
            ],
            has_conflict=False,
            bidirectional_verified=True,
            multiple_candidates=False,
            user_confirmed=False,
        )
        result = ComparisonResult(
            pdf_internal_id="pdf_ge_001",
            excel_internal_id="excel_ge_001",
            match_pair=match_pair,
            am_volume=Decimal("1.760"),
            cp_volume=Decimal("4.804"),
            is_comparable=True,
            comparable_reason="OK",
            signed_diff=Decimal("-3.044"),
            abs_diff=Decimal("3.044"),
            rel_dev_pct=Decimal("-63.364"),
            rel_dev_uncalculable=False,
            status=ComparisonStatus.ABOVE_THRESHOLD,
            above_abs_threshold=True,
            above_rel_threshold=True,
        )
        assert result.status == ComparisonStatus.ABOVE_THRESHOLD
        assert result.signed_diff == Decimal("-3.044")
        assert result.abs_diff == Decimal("3.044")
        # 상대 편차: -3.044 / 4.804 × 100 ≈ -63.364
        assert abs(result.rel_dev_pct - Decimal("-63.364")) < Decimal("0.01")


class TestAnalysisResultResponse:
    """AnalysisResultResponse 직렬화 테스트."""

    def test_response_structure(self):
        """AnalysisResultResponse의 구조 확인."""
        response = AnalysisResultResponse(
            result={
                "status": "ok",
                "upload_id": "test_123",
                "matching": {
                    "matched_pairs": [
                        {
                            "pdf_internal_id": "pdf_001",
                            "excel_internal_id": "excel_001",
                            "match_method": "rule",
                            "confidence": "high",
                            "evidence": [
                                {"evidence_type": "side", "description": "PORT", "is_bidirectional": True}
                            ]
                        }
                    ]
                }
            }
        )
        data = response.model_dump()
        assert data["result"]["status"] == "ok"
        assert data["result"]["upload_id"] == "test_123"
        assert "matched_pairs" in data["result"]["matching"]

    def test_json_serializable(self):
        """JSON 직렬화 가능 확인."""
        response = AnalysisResultResponse(
            result={"status": "ok", "upload_id": "abc123"}
        )
        json_str = response.model_dump_json()
        parsed = json.loads(json_str)
        assert parsed["result"]["status"] == "ok"
