"""PDF 파싱 테스트.

실제 2026 ALL TANK.pdf 파일로 64개 구획 전체를 검증합니다.
- SG/충전율 없는 Category (LOD, VOI)
- Weight/IT 없는 데이터 행
- 페이지 간 Category 유지 (CYO: 페이지3→4)
- 여러 줄 탱크명 처리
- Total/Mainhull 제외
- 좌우현 판정
"""

from __future__ import annotations

import pytest
import io
from decimal import Decimal

from app.parsing.pdf_parser import parse_pdf_file

DATA_PDF = "data/private/2026 ALL TANK.pdf"


@pytest.fixture
def pdf_data():
    with open(DATA_PDF, "rb") as f:
        return f.read()


@pytest.fixture
def parsed(pdf_data):
    return parse_pdf_file(pdf_data, DATA_PDF)


class TestCategoryCount:
    """Category별 구획 수 검증 (기대: 64개 총무게)."""

    def test_total_compartments(self, parsed):
        total = sum(len(c.compartments) for c in parsed)
        assert total == 64, f"총 구획: {total} (기대: 64)"

    def test_b_water_ballast(self, parsed):
        cat = next(c for c in parsed if c.code == "B")
        assert len(cat.compartments) == 18

    def test_cot(self, parsed):
        cat = next(c for c in parsed if c.code == "COT")
        assert len(cat.compartments) == 12

    def test_fw(self, parsed):
        cat = next(c for c in parsed if c.code == "FW")
        assert len(cat.compartments) == 3

    def test_bg(self, parsed):
        cat = next(c for c in parsed if c.code == "BG")
        assert len(cat.compartments) == 3

    def test_lod(self, parsed):
        cat = next(c for c in parsed if c.code == "LOD")
        assert len(cat.compartments) == 1

    def test_mls(self, parsed):
        cat = next(c for c in parsed if c.code == "MLS")
        assert len(cat.compartments) == 1

    def test_mgo(self, parsed):
        cat = next(c for c in parsed if c.code == "MGO")
        assert len(cat.compartments) == 5

    def test_lfo(self, parsed):
        cat = next(c for c in parsed if c.code == "LFO")
        assert len(cat.compartments) == 5

    def test_voi(self, parsed):
        cat = next(c for c in parsed if c.code == "VOI")
        assert len(cat.compartments) == 8

    def test_lng(self, parsed):
        cat = next(c for c in parsed if c.code == "LNG")
        assert len(cat.compartments) == 2

    def test_cyo(self, parsed):
        cat = next(c for c in parsed if c.code == "CYO")
        assert len(cat.compartments) == 6


class TestSGAndFill:
    """SG/충전율 검증."""

    def test_b_sg(self, parsed):
        cat = next(c for c in parsed if c.code == "B")
        assert cat.sg == Decimal("1.025")
        assert cat.fill_percent == 0

    def test_lod_no_sg(self, parsed):
        """LOD는 SG/충전율 정보가 없음."""
        cat = next(c for c in parsed if c.code == "LOD")
        assert cat.sg is None
        assert cat.fill_percent is None

    def test_voi_no_sg(self, parsed):
        """VOI는 SG/충전율 정보가 없음."""
        cat = next(c for c in parsed if c.code == "VOI")
        assert cat.sg is None
        assert cat.fill_percent is None

    def test_cot_sg(self, parsed):
        cat = next(c for c in parsed if c.code == "COT")
        assert cat.sg == Decimal("0.850")


class TestWeightAndIT:
    """Weight/IT 열 없는 행 처리."""

    def test_lod_no_weight(self, parsed):
        """LOD 구획은 Weight가 없음."""
        cat = next(c for c in parsed if c.code == "LOD")
        comp = cat.compartments[0]
        assert comp.weight is None
        assert comp.volume == Decimal("20.017")
        assert comp.lcg == Decimal("16.404")

    def test_voi_no_weight(self, parsed):
        """VOI 구획은 Weight가 없음."""
        cat = next(c for c in parsed if c.code == "VOI")
        for comp in cat.compartments:
            assert comp.weight is None, f"{comp.code}: weight={comp.weight}"

    def test_voi_volume(self, parsed):
        cat = next(c for c in parsed if c.code == "VOI")
        fp_tk = next(c for c in cat.compartments if c.code == "FP.TK")
        assert fp_tk.volume == Decimal("495.946")


class TestVolumeExtraction:
    """용적 추출 정확성."""

    def test_cot_c1p_volume(self, parsed):
        cat = next(c for c in parsed if c.code == "COT")
        c1p = next(c for c in cat.compartments if c.code == "C1P")
        assert c1p.volume == Decimal("5591.130")

    def test_w1p_volume(self, parsed):
        cat = next(c for c in parsed if c.code == "B")
        w1p = next(c for c in cat.compartments if c.code == "W1P")
        assert w1p.volume == Decimal("2469.988")

    def test_g_e_lub_ot_volume(self, parsed):
        """CYO의 G/E.LUB.O.T.: 1.760 m³."""
        cat = next(c for c in parsed if c.code == "CYO")
        lub_ot = next(c for c in cat.compartments if "G/E.LUB.O.T" in c.code)
        assert lub_ot.volume == Decimal("1.760")

    def test_lng_tank_volume(self, parsed):
        cat = next(c for c in parsed if c.code == "LNG")
        lng_tkp = next(c for c in cat.compartments if c.code == "LNGTKP")
        assert lng_tkp.volume == Decimal("1804.819")


class TestSideDetection:
    """좌우현 판정."""

    def test_w1p_port(self, parsed):
        cat = next(c for c in parsed if c.code == "B")
        w1p = next(c for c in cat.compartments if c.code == "W1P")
        assert w1p.side == "PORT"

    def test_w1s_stbd(self, parsed):
        cat = next(c for c in parsed if c.code == "B")
        w1s = next(c for c in cat.compartments if c.code == "W1S")
        assert w1s.side == "STBD"

    def test_c1p_port(self, parsed):
        cat = next(c for c in parsed if c.code == "COT")
        c1p = next(c for c in cat.compartments if c.code == "C1P")
        assert c1p.side == "PORT"

    def test_lngtks_stbd(self, parsed):
        cat = next(c for c in parsed if c.code == "LNG")
        lngtks = next(c for c in cat.compartments if c.code == "LNGTKS")
        assert lngtks.side == "STBD"


class TestPageAndSource:
    """페이지 번호와 출처."""

    def test_page_numbers(self, parsed):
        for c in parsed:
            assert c.page_number is not None, f"{c.code}: page_number=None"
            assert 1 <= c.page_number <= 4

    def test_cyo_page3(self, parsed):
        """CYO Category는 페이지 3에서 시작."""
        cat = next(c for c in parsed if c.code == "CYO")
        assert cat.page_number == 3

    def test_source_file(self, parsed):
        for c in parsed:
            assert c.source_file is not None
            assert "2026 ALL TANK.pdf" in c.source_file


class TestMultiLineNames:
    """여러 줄 탱크명 처리."""

    def test_b_h_tk_name(self, parsed):
        """B.H.TK. : BILGE HOLDING TANK (두 줄)."""
        cat = next(c for c in parsed if c.code == "BG")
        bhtk = next(c for c in cat.compartments if c.code == "B.H.TK.")
        assert "BILGE" in bhtk.name
        assert "HOLDING" in bhtk.name

    def test_slg_t_name(self, parsed):
        """SLUDGE.T. : SLUDGE T. (두 줄)."""
        cat = next(c for c in parsed if c.code == "BG")
        sluge = next(c for c in cat.compartments if c.code == "SLUDGE.T.")
        assert "SLUDGE" in sluge.name


class TestTotalAndMainhullExcluded:
    """Total 행 및 Mainhull Envelope 제외."""

    def test_no_total_records(self, parsed):
        """구획 중 'Total'이라는 이름의 구획이 없음."""
        for c in parsed:
            for comp in c.compartments:
                assert "Total" not in comp.name, f"{comp.code}: {comp.name}"

    def test_no_mainhull(self, parsed):
        """REAL_A Envelope가 구획으로 추출되지 않음."""
        all_names = [comp.name for c in parsed for comp in c.compartments]
        assert "REAL_A" not in all_names or "Envelope" not in str(all_names)
