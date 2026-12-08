"""Excel 파싱 테스트.

실제 2026 capacity plan (2).xlsx 파일로 65개 탱크 전체를 검증합니다.
- 시트별 탱크 수
- 100% FULL 용적 열 식별
- SG 추출
- 좌우현 판정
- 출처 기록
"""

from __future__ import annotations

import pytest
from decimal import Decimal

from app.parsing.excel_parser import parse_excel_file

DATA_XLSX = "data/private/2026 capacity plan (2).xlsx"


@pytest.fixture
def excel_data():
    with open(DATA_XLSX, "rb") as f:
        return f.read()


@pytest.fixture
def parsed(excel_data):
    return parse_excel_file(excel_data, DATA_XLSX)


class TestSheetCount:
    """시트 수 및 시트별 탱크 수."""

    def test_sheet_count(self, parsed):
        assert len(parsed) == 8, f"시트 수: {len(parsed)} (기대: 8)"

    def test_total_tanks(self, parsed):
        total = sum(len(s.tanks) for s in parsed.values())
        assert total == 65, f"총 탱크: {total} (기대: 65)"

    def test_c_o_tk(self, parsed):
        s = parsed.get("C.O. TK")
        assert s is not None
        assert s.category == "Cargo Oil"
        assert len(s.tanks) == 14

    def test_w_b_tk(self, parsed):
        s = parsed.get("W.B. TK")
        assert s is not None
        assert s.category == "Water Ballast"
        assert s.sg == Decimal("1.025")
        assert len(s.tanks) == 15

    def test_lng_tk(self, parsed):
        s = parsed.get("LNG. TK")
        assert s is not None
        assert s.category == "LNG"
        assert s.sg is None  # SG 미검출
        assert len(s.tanks) == 2

    def test_l_o_tk(self, parsed):
        s = parsed.get("L.O. TK")
        assert s is not None
        assert s.category == "Lubricating Oil"
        assert s.sg == Decimal("0.845")
        assert len(s.tanks) == 8


class TestVolumeExtraction:
    """용적 추출 정확성."""

    def test_c_o_tk_c1p_volume(self, parsed):
        s = parsed["C.O. TK"]
        c1p = next(t for t in s.tanks if "NO.1 CARGO TK (P)" in t.name)
        assert c1p.volume == Decimal("5591.13")

    def test_w_b_tk_fptk_volume(self, parsed):
        s = parsed["W.B. TK"]
        fptk = next(t for t in s.tanks if t.name == "F.P.TK")
        assert fptk.volume == Decimal("495.946")

    def test_g_e_lub_oilstor_volume(self, parsed):
        """L.O. TK의 G/E.LUB.OILSTOR TK: 4.804 m³."""
        s = parsed["L.O. TK"]
        lub = next(t for t in s.tanks if "G/E.LUB.OILSTOR" in t.name)
        assert lub.volume == Decimal("4.804")

    def test_lng_tk_volume(self, parsed):
        s = parsed["LNG. TK"]
        lng = next(t for t in s.tanks if "LNG. TK(P)" in t.name)
        assert lng.volume == Decimal("1804.819")


class TestUnitAndIsVolume:
    """단위 및 용적 여부."""

    def test_all_m3(self, parsed):
        for s in parsed.values():
            for t in s.tanks:
                assert t.unit == "m³", f"{t.name}: unit={t.unit}"
                assert t.is_volume is True, f"{t.name}: is_volume={t.is_volume}"

    def test_vol_col_meaning(self, parsed):
        for s in parsed.values():
            assert s.vol_col_meaning == "CAPACITIES", f"{s.name}: vol_col_meaning={s.vol_col_meaning}"


class TestSideDetection:
    """좌우현 판정."""

    def test_c_o_tk_c1p_port(self, parsed):
        s = parsed["C.O. TK"]
        c1p = next(t for t in s.tanks if "NO.1 CARGO TK (P)" in t.name)
        assert c1p.side == "PORT"

    def test_c_o_tk_c1s_stbd(self, parsed):
        s = parsed["C.O. TK"]
        c1s = next(t for t in s.tanks if "NO.1 CARGO TK (S)" in t.name)
        assert c1s.side == "STBD"

    def test_w_b_tk_fpport_stbd(self, parsed):
        s = parsed["W.B. TK"]
        fptk = next(t for t in s.tanks if t.name == "F.P.TK")
        # F.P.TK는 좌우현 구분 없음
        assert fptk.side is None


class TestSourceTracking:
    """출처 기록."""

    def test_source_format(self, parsed):
        for s in parsed.values():
            for t in s.tanks:
                assert t.source.location is not None
                assert "!" in t.source.location  # 시트명!셀위치 형식

    def test_source_file(self, parsed):
        for s in parsed.values():
            for t in s.tanks:
                assert t.source.file_name is not None
                assert "capacity plan" in t.source.file_name.lower()
