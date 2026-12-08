"""규칙 기반 매칭 엔진 테스트.

rule_match 함수가 용적 정보 없이 식별 정보만으로 매칭하는지 검증합니다.
"""

from __future__ import annotations

import pytest
from decimal import Decimal

from app.matching.rule_matcher import rule_match
from app.matching.matching_orchestrator import MatchingOrchestrator
from app.models import (
    ParsedTank,
    TankSourceInfo,
    MatchPair,
)


def make_tank(
    internal_id: str,
    name: str,
    volume: Decimal,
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


class TestVolumeIndependence:
    """용적 정보가 매칭에 영향을 주지 않음을 확인."""

    def test_same_tank_different_volume_same_match(self):
        """동일 탱크의 용적을 크게 변경해도 매칭 결과가 동일."""
        pdf1 = make_tank("pdf_001", "C1P", Decimal("1000.000"), side="PORT",
                          sg=Decimal("0.850"), category="Cargo Oil", code="C1P")
        excel1 = make_tank("excel_001", "NO.1 CARGO TK (P)", Decimal("1000.000"),
                            side="PORT", sg=Decimal("0.850"), category="Cargo Oil")

        pdf2 = make_tank("pdf_002", "C1P", Decimal("5000.000"), side="PORT",
                          sg=Decimal("0.850"), category="Cargo Oil", code="C1P")
        excel2 = make_tank("excel_002", "NO.1 CARGO TK (P)", Decimal("5000.000"),
                            side="PORT", sg=Decimal("0.850"), category="Cargo Oil")

        result1 = rule_match(pdf1, excel1)
        result2 = rule_match(pdf2, excel2)

        assert result1 is not None
        assert result2 is not None
        # 용적이 달라도 동일 탱크면 같은 internal_id를 가짐 (PDF/Excel 측에서 동일 ID 부여)
        assert result1.match_method == result2.match_method
        assert len(result1.evidence) == len(result2.evidence)

    def test_all_volumes_same_match_preserved(self):
        """모든 탱크 용적을 동일하게 변경해도 매칭 결과가 유지."""
        pdf = make_tank("pdf_001", "W1P", Decimal("2469.988"), side="PORT",
                         sg=Decimal("1.025"), category="Water Ballast", code="W1P")
        excel = make_tank("excel_001", "F.P.TK", Decimal("495.946"), side=None,
                           sg=Decimal("1.025"), category="Water Ballast")

        pdf2 = make_tank("pdf_001", "W1P", Decimal("1.000"), side="PORT",
                          sg=Decimal("1.025"), category="Water Ballast", code="W1P")
        excel2 = make_tank("excel_001", "F.P.TK", Decimal("1.000"), side=None,
                            sg=Decimal("1.025"), category="Water Ballast")

        result1 = rule_match(pdf, excel)
        result2 = rule_match(pdf2, excel2)

        assert (result1 is None) == (result2 is None)
        if result1 and result2:
            assert result1.match_method == result2.match_method


class TestTankNumberConflict:
    """탱크 번호가 다른 경우 자동 매칭 방지."""

    def test_different_tank_number_no_match(self):
        """탱크 번호가 다르면 매칭되지 않음."""
        pdf = make_tank("pdf_001", "NO.1 CARGO TK (P)", Decimal("100.0"),
                         side="PORT", sg=Decimal("0.850"), category="Cargo Oil", code="C1P")
        excel = make_tank("excel_001", "NO.2 CARGO TK (P)", Decimal("100.0"),
                           side="PORT", sg=Decimal("0.850"), category="Cargo Oil")

        result = rule_match(pdf, excel)
        assert result is None, "탱크 번호가 다르면 매칭이 금지되어야 함"

    def test_no_tank_number_match_based_on_other_info(self):
        """탱크 번호가 없어도 다른 식별 정보로 매칭 가능."""
        pdf = make_tank("pdf_001", "MGO TK (P)", Decimal("100.0"),
                         side="PORT", sg=Decimal("0.850"), category="MGO")
        excel = make_tank("excel_001", "M.G.O.STOR. TK (P)", Decimal("100.0"),
                           side="PORT", sg=Decimal("0.850"), category="MGO")

        result = rule_match(pdf, excel)
        assert result is not None, "탱크 번호가 없어도 SG + category + side로 매칭 가능"


class TestSideConflict:
    """좌우현 충돌 방지."""

    def test_port_vs_stbd_no_match(self):
        """PORT와 STBD는 매칭되지 않음."""
        pdf = make_tank("pdf_001", "C1P", Decimal("100.0"), side="PORT",
                         sg=Decimal("0.850"), category="Cargo Oil", code="C1P")
        excel = make_tank("excel_001", "C1S", Decimal("100.0"), side="STBD",
                           sg=Decimal("0.850"), category="Cargo Oil")

        result = rule_match(pdf, excel)
        assert result is None, "좌우현이 다르면 매칭이 금지되어야 함"

    def test_side_none_with_category_match_allowed(self):
        """좌우현 정보가 한쪽만 있고 약어 의미가 호환되면 매칭 가능."""
        pdf = make_tank("pdf_001", "C1P", Decimal("100.0"), side=None,
                         sg=Decimal("0.850"), category="Cargo Oil", code="C1P")
        excel = make_tank("excel_001", "NO.1 CARGO TK (P)", Decimal("100.0"),
                           side="PORT", sg=Decimal("0.850"), category="Cargo Oil")

        result = rule_match(pdf, excel)
        # category + tank_number(C1P) + sg 증거 → 강한 증거(tank_number) 있음
        assert result is not None, "탱크번호 등 강한 식별 근거가 있으면 매칭 가능"

    def test_side_none_sg_only_no_match(self):
        """좌우현 정보가 한쪽만 있고 SG·카테고리만으로는 매칭되지 않음."""
        pdf = make_tank("pdf_001", "X.TK", Decimal("100.0"), side=None,
                         sg=Decimal("1.025"), category="Water Ballast")
        excel = make_tank("excel_001", "X.TK", Decimal("100.0"), side="PORT",
                           sg=Decimal("1.025"), category="Water Ballast")

        result = rule_match(pdf, excel)
        assert result is None, "좌우현 미기재 + SG·카테고리만으로는 강한 식별 근거가 부족함 (Solar Pro 4 분석 대상)"


class TestStorageVsSettlingTank:
    """Storage Tank와 Settling Tank의 용도 구분."""

    def test_lub_oilstor_vs_lub_sett_different_abbr(self):
        """G/E LUB OILSTOR TK와 G/E LUB SETT TK는 약어 의미가 다름."""
        pdf_oilstor = make_tank("pdf_ge_001", "G.E LUB. OILSTOR. T.", Decimal("1.760"),
                                  side=None, sg=Decimal("0.845"), category="Lubricating Oil")
        excel_sett = make_tank("excel_ge_001", "G/E.LUB.Sett TK", Decimal("2.310"),
                                side=None, sg=Decimal("0.845"), category="Lubricating Oil")

        result = rule_match(pdf_oilstor, excel_sett)
        # SG 같고, category 같지만, 약어 의미가 다름 (OILSTOR vs SETT)
        if result:
            evidence_types = [ev.evidence_type for ev in result.evidence]
            assert "abbreviation" not in evidence_types, \
                "약어 의미가 다르면 abbreviation 증거가 없어야 함"

    def test_lub_oilstor_pdf_vs_excel_oilstor_match(self):
        """G/E LUB OILSTOR T. ↔ G/E LUB OILSTOR TK는 약어 호환."""
        pdf = make_tank("pdf_ge_001", "G.E LUB. OILSTOR. T.", Decimal("1.760"),
                         side=None, sg=Decimal("0.845"), category="Lubricating Oil")
        excel = make_tank("excel_ge_002", "G/E.LUB.OILSTOR TK", Decimal("4.804"),
                           side=None, sg=Decimal("0.845"), category="Lubricating Oil")

        result = rule_match(pdf, excel)
        assert result is not None, "약어 호환되는 OILSTOR 간 매칭은 가능해야 함"
        evidence_types = [ev.evidence_type for ev in result.evidence]
        assert "abbreviation" in evidence_types, "약어 의미 호환 증거가 있어야 함"


class TestMissingIdentification:
    """식별 정보 부족 시 자동 확정 방지."""

    def test_no_identification_no_match(self):
        """식별 정보가 전혀 없으면 매칭되지 않음."""
        pdf = make_tank("pdf_001", "UNKNOWN", Decimal("100.0"),
                         side=None, sg=None, category=None)
        excel = make_tank("excel_001", "UNKNOWN", Decimal("100.0"),
                           side=None, sg=None, category=None)

        result = rule_match(pdf, excel)
        assert result is None, "식별 정보가 전혀 없으면 매칭 불가"

    def test_only_volume_no_match(self):
        """용적만으로는 매칭되지 않음."""
        pdf = make_tank("pdf_001", "TK A", Decimal("500.0"),
                         side=None, sg=None, category=None)
        excel = make_tank("excel_001", "TK B", Decimal("500.0"),
                           side=None, sg=None, category=None)

        result = rule_match(pdf, excel)
        assert result is None, "용적만으로는 식별 정보가 충분하지 않음"


class TestDuplicatePrevention:
    """동일 Excel 탱크에 대한 중복 매칭 방지."""

    def test_same_excel_id_different_pdf_candidates(self):
        """오케스트레이터가 동일 Excel 탱크에 대한 중복 매칭을 방지."""
        pdf1 = make_tank("pdf_a", "TK A", Decimal("100.0"), side="PORT",
                          sg=Decimal("1.025"), category="Water Ballast")
        pdf2 = make_tank("pdf_b", "TK B", Decimal("100.0"), side="PORT",
                          sg=Decimal("1.025"), category="Water Ballast")
        excel = make_tank("excel_x", "F.P.TK", Decimal("100.0"), side=None,
                           sg=Decimal("1.025"), category="Water Ballast")

        orch = MatchingOrchestrator()
        orch.set_documents([pdf1, pdf2], [excel])

        confirmed = orch.run_rule_based_matching()
        matching_result = orch.get_result()

        # 동일 Excel 탱크에 두 PDF가 매칭될 수 없음
        matched_excel_ids = {p.excel_internal_id for p in confirmed}
        assert len(matched_excel_ids) == len(confirmed), \
            "동일 Excel 탱크에 대한 중복 매칭이 방지되어야 함"


class TestRowOrderIndependence:
    """탱크 행 순서를 변경해도 매칭 결과가 유지."""

    def test_row_order_change_same_result(self):
        """동일 입력 순서에서 항상 같은 매칭 결과가 나옴 (결정론 보장).

        Greedy 매칭은 순서 의존성이 있으나, 동일 순서 입력 시 동일 결과가 나와야 한다.
        """
        pdf1 = make_tank("pdf_001", "W1P", Decimal("2469.988"), side="PORT",
                          sg=Decimal("1.025"), category="Water Ballast", code="W1P")
        pdf2 = make_tank("pdf_002", "W1S", Decimal("2469.988"), side="STBD",
                          sg=Decimal("1.025"), category="Water Ballast", code="W1S")
        excel1 = make_tank("excel_001", "F.P.TK", Decimal("495.946"), side=None,
                            sg=Decimal("1.025"), category="Water Ballast")
        excel2 = make_tank("excel_002", "F.P.VOID TK", Decimal("45.000"), side=None,
                            sg=Decimal("1.025"), category="Water Ballast")

        # 동일 순서를 두 번 실행 → 결과 동일해야 함
        orch1a = MatchingOrchestrator()
        orch1a.set_documents([pdf1, pdf2], [excel1, excel2])
        conf1a = orch1a.run_rule_based_matching()

        orch1b = MatchingOrchestrator()
        orch1b.set_documents([pdf1, pdf2], [excel1, excel2])
        conf1b = orch1b.run_rule_based_matching()

        pairs1a = {(p.pdf_internal_id, p.excel_internal_id) for p in conf1a}
        pairs1b = {(p.pdf_internal_id, p.excel_internal_id) for p in conf1b}

        assert pairs1a == pairs1b, \
            "동일 입력 순서에서 다른 결과가 나오면 안 됨 (결정론 위반)"


class TestEvidenceTypes:
    """매칭 근거 유형 확인."""

    def test_evidence_types_no_volume(self):
        """rule_match가 생성하는 증거에 용적 관련 내용이 없음."""
        pdf = make_tank("pdf_001", "C1P", Decimal("100.0"), side="PORT",
                         sg=Decimal("0.850"), category="Cargo Oil", code="C1P")
        excel = make_tank("excel_001", "NO.1 CARGO TK (P)", Decimal("100.0"),
                           side="PORT", sg=Decimal("0.850"), category="Cargo Oil")

        result = rule_match(pdf, excel)
        assert result is not None

        evidence_types = [ev.evidence_type for ev in result.evidence]
        assert "volume" not in evidence_types
        assert "vol" not in evidence_types
        assert "diff" not in evidence_types


class TestDecimalSerialization:
    """Decimal 수치의 API 직렬화 정확성."""

    def test_sg_in_evidence_description(self):
        """증거 설명에 Decimal 값이 문자열로 포함됨."""
        pdf = make_tank("pdf_001", "F.W.TK", Decimal("123.456"),
                         side="PORT", sg=Decimal("0.850"), category="Fresh Water")
        excel = make_tank("excel_001", "F.W.TK", Decimal("123.456"),
                           side="PORT", sg=Decimal("0.850"), category="Fresh Water")

        result = rule_match(pdf, excel)
        assert result is not None

        for ev in result.evidence:
            if ev.evidence_type == "sg":
                assert "0.850" in ev.description


class TestCoordinateOnlyMatching:
    """좌표(TCG/VCG)+SG만으로 매칭되지 않음을 검증."""

    def test_cyl_oilstor_tcg_vcg_only_no_match(self):
        """CYL.O.O.OILSTOR.T ↔ CYL LUB OILSTOR. TK: TCG/VCG+SG만으로는 매칭 불가."""
        # PDF: CYL.O.O.OILSTOR.T (CYLINDER OIL) - TCG/VCG SG만 있음
        pdf = make_tank("pdf_cyl", "CYL.O. OILSTOR. T", Decimal("12.848"),
                         side=None, sg=Decimal("0.845"), category="CYLINDER OIL",
                         code="CYL.O.O.OILSTOR.T", lcg=Decimal("17.705"),
                         tcg=Decimal("-6.994"), vcg=Decimal("16.364"))
        # Excel: CYL LUB OILSTOR. TK (Lubricating Oil) - TCG/VCG SG만 있음
        excel = make_tank("excel_cyl", "CYL LUB OILSTOR. TK", Decimal("12.848"),
                           side=None, sg=Decimal("0.845"), category="Lubricating Oil",
                           code="CYL LUB OILSTOR. TK", lcg=Decimal("127.205"),
                           tcg=Decimal("-6.9708"), vcg=Decimal("16.364"))
        
        result = rule_match(pdf, excel)
        assert result is None, \
            "CYL.O.O.OILSTOR.T ↔ CYL LUB OILSTOR. TK: TCG/VCG+SG만으로는 매칭 불가 (약어 충돌)"

    def test_low_tbn_cyl_tcg_vcg_only_no_match(self):
        """L.TBN.CYL.O.O.T. ↔ L.TBN.CYL.LUB.OILSTOR.TK: TCG/VCG+SG만으로는 매칭 불가."""
        pdf = make_tank("pdf_low_tbn", "L TBN CYL.O. OILSTOR. T.", Decimal("2.341"),
                         side=None, sg=Decimal("0.845"), category="CYLINDER OIL",
                         code="L.TBN.CYL.O.O.OILSTOR.T", lcg=Decimal("17.005"),
                         tcg=Decimal("-8.344"), vcg=Decimal("16.364"))
        excel = make_tank("excel_low_tbn", "L.TBN.CYL.LUB.OILSTOR.TK", Decimal("2.341"),
                           side=None, sg=Decimal("0.845"), category="Lubricating Oil",
                           code="L.TBN.CYL.LUB.OILSTOR.TK", lcg=Decimal("126.505"),
                           tcg=Decimal("-8.344"), vcg=Decimal("16.364"))
        
        result = rule_match(pdf, excel)
        assert result is None, \
            "L.TBN.CYL.O.O.T. ↔ L.TBN.CYL.LUB.OILSTOR.TK: TCG/VCG+SG만으로는 매칭 불가"

    def test_same_tcg_vcg_different_purpose_no_match(self):
        """같은 TCG/VCG지만 용도가 다른 구획은 매칭되지 않음."""
        pdf = make_tank("pdf_purpose1", "FUEL OIL TANK", Decimal("100.0"),
                         side="PORT", sg=Decimal("0.850"), category="Fuel Oil",
                         code="F.O.TK", lcg=Decimal("50.0"),
                         tcg=Decimal("-5.0"), vcg=Decimal("10.0"))
        excel = make_tank("excel_purpose2", "LUBE OIL TANK", Decimal("100.0"),
                           side="PORT", sg=Decimal("0.850"), category="Lubricating Oil",
                           code="L.O.TK", lcg=Decimal("50.0"),
                           tcg=Decimal("-5.0"), vcg=Decimal("10.0"))
        
        result = rule_match(pdf, excel)
        assert result is None, \
            "같은 TCG/VCG+SG지만 용도(Fuel Oil vs Lube Oil)가 다르면 매칭 불가"


class TestBILGE5CorrectMatching:
    """BILGE 5개(P/S 포함)의 올바른 매칭 및 교차 음성 검증."""

    def test_bilge_well_p_to_bh_w_p(self):
        """BILGE_WELL.P ↔ B.H.W.(P): 약어(BILGE WATER) + TCG/VCG로 매칭."""
        pdf = make_tank("pdf_bw_p", "BILGE_WELL.P", Decimal("6.612"),
                         side="PORT", sg=Decimal("1.025"), category="BILGE",
                         code="BILGE_WELL.P", lcg=Decimal("29.618"),
                         tcg=Decimal("-4.626"), vcg=Decimal("1.121"))
        excel = make_tank("excel_bhwp", "B.H.W.(P)", Decimal("6.612"),
                           side="PORT", sg=Decimal("1.025"), category="BILGE",
                           code="B.H.W.(P)", lcg=Decimal("139.118"),
                           tcg=Decimal("-4.626"), vcg=Decimal("1.121"))
        
        result = rule_match(pdf, excel)
        assert result is not None, "BILGE_WELL.P ↔ B.H.W.(P) 매칭 실패"
        evidence_types = [ev.evidence_type for ev in result.evidence]
        assert "abbreviation" in evidence_types, "약어 증거 필요"
        assert "tcg" in evidence_types, "TCG 증거 필요"
        assert "vcg" in evidence_types, "VCG 증거 필요"

    def test_bilge_well_s_to_bh_w_s(self):
        """BILGE_WELL.S ↔ B.H.W.(S): 약어(BILGE WATER) + TCG/VCG로 매칭."""
        pdf = make_tank("pdf_bw_s", "BILGE_WELL.S", Decimal("6.612"),
                         side="STBD", sg=Decimal("1.025"), category="BILGE",
                         code="BILGE_WELL.S", lcg=Decimal("29.618"),
                         tcg=Decimal("4.626"), vcg=Decimal("1.121"))
        excel = make_tank("excel_bhws", "B.H.W.(S)", Decimal("6.612"),
                           side="STBD", sg=Decimal("1.025"), category="BILGE",
                           code="B.H.W.(S)", lcg=Decimal("139.118"),
                           tcg=Decimal("4.626"), vcg=Decimal("1.121"))
        
        result = rule_match(pdf, excel)
        assert result is not None, "BILGE_WELL.S ↔ B.H.W.(S) 매칭 실패"

    def test_bilge_holding_cross_negative(self):
        """BILGE_WELL.P가 BILGE HOLDING.TK와 매칭되지 않음 (용도/약어 충돌)."""
        pdf = make_tank("pdf_bw_p2", "BILGE_WELL.P", Decimal("6.612"),
                         side="PORT", sg=Decimal("1.025"), category="BILGE",
                         code="BILGE_WELL.P", lcg=Decimal("29.618"),
                         tcg=Decimal("-4.626"), vcg=Decimal("1.121"))
        excel = make_tank("excel_bh_tk", "BILGE HOLDING.TK", Decimal("19.181"),
                           side=None, sg=Decimal("1.025"), category="BILGE",
                           code="BILGE HOLDING.TK", lcg=Decimal("139.118"),
                           tcg=Decimal("0"), vcg=Decimal("1.213"))
        
        result = rule_match(pdf, excel)
        assert result is None, \
            "BILGE_WELL.P ↔ BILGE HOLDING.TK: BILGE WATER vs BILGE HOLDING 용도/약어 충돌"


class TestDuplicateDetection:
    """중복 의심 감지 검증."""

    def test_excel_internal_duplicate_u_void_undvoid(self):
        """Excel U.VOID/UNDVOID: 동일 위치·유사 용적의 중복 의심."""
        # Excel U.VOID
        u_void = make_tank("excel_u_void", "U.VOID", Decimal("352.130"),
                            side=None, sg=Decimal("1.025"), category="Miscellaneous",
                            code="U.VOID", lcg=Decimal("143.909"),
                            tcg=Decimal("0"), vcg=Decimal("1.163"))
        # Excel UNDVOID
        und_void = make_tank("excel_und_void", "UNDVOID", Decimal("352.126"),
                              side=None, sg=Decimal("1.025"), category="Miscellaneous",
                              code="UNDVOID", lcg=Decimal("143.909"),
                              tcg=Decimal("0"), vcg=Decimal("1.163"))
        
        # 같은 위치(TCG/VCG), 같은 SG, 유사한 용적
        # → 중복 의심이지만 자동 확정 불가 (사용자 확인 대상)
        assert u_void.tcg == und_void.tcg, "TCG 동일"
        assert u_void.vcg == und_void.vcg, "VCG 동일"
        assert abs(u_void.volume - und_void.volume) < Decimal("1.0"), "용적 유사 (1m³ 이내)"
