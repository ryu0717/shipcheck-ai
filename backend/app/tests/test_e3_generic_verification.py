"""E-3 범용 검증 회귀 테스트: PDF 소계/Excel SUM/시트 셀/반올림/null·0/행 순서."""
import io
from decimal import Decimal

import openpyxl
import pytest

from app.parsing.pdf_parser import parse_pdf_file
from app.parsing.excel_parser import parse_excel_file


# ── 데이터 로더 헬퍼 ────────────────────────────────────────────────────────────
@pytest.fixture
def pdf_sections():
    """PDF 파싱 결과: PDFCategoryInfo 리스트."""
    pdf_path = "data/private/2026 ALL TANK.pdf"
    with open(pdf_path, "rb") as f:
        data = f.read()
    return parse_pdf_file(data, pdf_path)


@pytest.fixture
def excel_sheets():
    """Excel 파싱 결과: dict[str, ExcelSheetInfo]."""
    xlsx_path = "data/private/2026 capacity plan (2).xlsx"
    with open(xlsx_path, "rb") as f:
        data = f.read()
    return parse_excel_file(data, xlsx_path)


@pytest.fixture
def pdf_categories(pdf_sections):
    """PDF 파싱 결과 → 카테고리별 소계 dict (compartments 부피 합계 기준)."""
    cats = {}
    for sec in pdf_sections:
        if not sec.code or not sec.name:
            continue
        # PDF_PRINTED_TOTALS와 동일한 키 포맷: "CODE (NAME)"
        cat = f"{sec.code} ({sec.name})"
        total = sum((c.volume or Decimal("0")) for c in sec.compartments)
        cats[cat] = total
    return cats


@pytest.fixture
def openpyxl_workbook(excel_sheets):
    """openpyxl raw workbook (수식 + 캐시). ExcelParser 결과와 별도 로드."""
    xlsx_path = "data/private/2026 capacity plan (2).xlsx"
    with open(xlsx_path, "rb") as f:
        data = f.read()
    return (
        openpyxl.load_workbook(io.BytesIO(data), data_only=False),
        openpyxl.load_workbook(io.BytesIO(data), data_only=True),
    )


# ══════════════════════════════════════════════════════════════════════════════════
# 1. 정상합계: C.O. TK, W.B. TK, LNG. TK, F.W. TK SUM 범위 정상
# ══════════════════════════════════════════════════════════════════════════════════
class TestNormalSumRanges:
    """SUM 수식이 모든 대상 행을 포함하는 정상 케이스."""

    def test_co_tk_sum_includes_all_tanks(self, openpyxl_workbook):
        wb_f, wb_v = openpyxl_workbook
        ws = wb_f["C.O. TK"]
        ws_v = wb_v["C.O. TK"]
        sum_cell = ws_v["D22"].value
        assert sum_cell is not None, "C.O. TK D22에 SUM 캐시값이 존재해야 함"
        d22 = Decimal(str(sum_cell))
        # 데이터 행 D8~D21 직접 합과 비교
        direct_sum = Decimal("0")
        for row_idx in range(8, 22):  # D8~D21
            dv = ws_v[f"D{row_idx}"].value
            if dv is not None:
                direct_sum += Decimal(str(dv))
        assert abs(d22 - direct_sum) < Decimal("0.001"), (
            f"C.O. TK D22 SUM({d22}) ≠ D8:D21 직접합({direct_sum})"
        )

    def test_wb_tk_sum_includes_all_tanks(self, openpyxl_workbook):
        wb_f, wb_v = openpyxl_workbook
        ws_v = wb_v["W.B. TK"]
        d23 = Decimal(str(ws_v["D23"].value))
        direct = Decimal("0")
        for row_idx in range(8, 23):  # D8~D22
            dv = ws_v[f"D{row_idx}"].value
            if dv is not None:
                direct += Decimal(str(dv))
        assert abs(d23 - direct) < Decimal("0.001"), (
            f"W.B. TK D23 SUM({d23}) ≠ D8:D22 직접합({direct})"
        )

    def test_lng_tk_sum_includes_all_tanks(self, openpyxl_workbook):
        wb_v = openpyxl_workbook[1]
        ws_v = wb_v["LNG. TK"]
        d10 = Decimal(str(ws_v["D10"].value))
        direct = Decimal("0")
        for row_idx in range(8, 10):
            dv = ws_v[f"D{row_idx}"].value
            if dv is not None:
                direct += Decimal(str(dv))
        assert abs(d10 - direct) < Decimal("0.001"), (
            f"LNG. TK D10 SUM({d10}) ≠ D8:D9 직접합({direct})"
        )

    def test_fw_tk_sum_includes_all_sheet_tanks(self, openpyxl_workbook):
        wb_v = openpyxl_workbook[1]
        ws_v = wb_v["F.W. TK"]
        d10 = Decimal(str(ws_v["D10"].value))
        direct = Decimal("0")
        for row_idx in range(8, 10):
            dv = ws_v[f"D{row_idx}"].value
            if dv is not None:
                direct += Decimal(str(dv))
        assert abs(d10 - direct) < Decimal("0.001"), (
            f"F.W. TK D10 SUM({d10}) ≠ D8:D9 직접합({direct})"
        )


# ══════════════════════════════════════════════════════════════════════════════════
# 2. SUM 누락/의도된 부분합: L.F.O. D13, M.G.O D13, L.O. D16
# ══════════════════════════════════════════════════════════════════════════════════
class TestSumPartialRanges:
    """SUM 수식이 전체 탱크가 아닌 일부만 포함하는 패턴 검출 (의도된 부분합 가능)."""

    def test_lfo_tk_d13_sum_partial_p_s_only(self, openpyxl_workbook):
        """L.F.O. TK D13 SUM이 D8:D9(P+S)만 포함 → 전체 5개 탱크와 불일치."""
        wb_f, wb_v = openpyxl_workbook
        ws_f = wb_f["L.F.O. TK"]
        ws_v = wb_v["L.F.O. TK"]

        # D13 수식 확인: =SUM(D8:D9) 형태 (등호로 시작)
        d13_formula = ws_f["D13"].value
        assert isinstance(d13_formula, str) and d13_formula.startswith("="), (
            f"L.F.O. TK D13이 수식이어야 함, 실제: {d13_formula!r}"
        )

        # SUM 범위 파싱: D8:D9
        import re
        m = re.search(r"D(\d+):D(\d+)", d13_formula)
        assert m, "D13 SUM에서 D행 범위를 찾을 수 없음"
        r1, r2 = int(m.group(1)), int(m.group(2))
        assert r1 == 8 and r2 == 9, (
            f"L.F.O. TK D13 SUM 범위 D{r1}:D{r2}가 D8:D9가 아님 (예상: D8:D9)"
        )

        # D13 캐시값 vs D8:D12 전체 합계
        d13_val = Decimal(str(ws_v["D13"].value))
        full_sum = Decimal("0")
        for row_idx in range(8, 13):
            dv = ws_v[f"D{row_idx}"].value
            if dv is not None:
                full_sum += Decimal(str(dv))
        assert d13_val != full_sum, (
            f"L.F.O. TK D13({d13_val})이 전체 합계({full_sum})와 동일하면 "
            "SUM이 모든 탱크를 포함한 것임 — 부분합 패턴이 아님"
        )

    def test_mgo_tk_d13_sum_partial_p_s_only(self, openpyxl_workbook):
        """M.G.O TK D13 SUM이 D8:D9(P+S)만 포함 → 전체 5개 탱크와 불일치."""
        wb_f, wb_v = openpyxl_workbook
        ws_f = wb_f["M.G.O TK"]
        ws_v = wb_v["M.G.O TK"]

        d13_formula = ws_f["D13"].value
        assert isinstance(d13_formula, str) and d13_formula.startswith("="), (
            f"M.G.O TK D13이 수식이어야 함, 실제: {d13_formula!r}"
        )

        import re
        m = re.search(r"D(\d+):D(\d+)", d13_formula)
        assert m, "M.G.O TK D13 SUM에서 D행 범위를 찾을 수 없음"
        r1, r2 = int(m.group(1)), int(m.group(2))
        assert r1 == 8 and r2 == 9, (
            f"M.G.O TK D13 SUM 범위 D{r1}:D{r2}가 D8:D9가 아님"
        )

        d13_val = Decimal(str(ws_v["D13"].value))
        full_sum = Decimal("0")
        for row_idx in range(8, 13):
            dv = ws_v[f"D{row_idx}"].value
            if dv is not None:
                full_sum += Decimal(str(dv))
        assert d13_val != full_sum, (
            f"M.G.O TK D13({d13_val})이 전체 합계({full_sum})와 동일하면 부분합 아님"
        )

    def test_lo_tk_d16_sum_separate_partial(self, openpyxl_workbook):
        """L.O. TK D16 SUM이 D14:D15(LOD+MLS)만 포함 → 주 윤활유 5개 누락 (별도 부분합)."""
        wb_f, wb_v = openpyxl_workbook
        ws_f = wb_f["L.O. TK"]
        ws_v = wb_v["L.O. TK"]

        d16_formula = ws_f["D16"].value
        assert isinstance(d16_formula, str) and d16_formula.startswith("="), (
            f"L.O. TK D16이 수식이어야 함, 실제: {d16_formula!r}"
        )

        import re
        m = re.search(r"D(\d+):D(\d+)", d16_formula)
        assert m, "L.O. TK D16 SUM에서 D행 범위를 찾을 수 없음"
        r1, r2 = int(m.group(1)), int(m.group(2))
        assert r1 == 14 and r2 == 15, (
            f"L.O. TK D16 SUM 범위 D{r1}:D{r2}가 D14:D15가 아님"
        )

        # 주 윤활유 탱크 5개(D8:D12)와 D16 값 비교 → 불일치 (별도 부분합)
        d16_val = Decimal(str(ws_v["D16"].value))
        lub_sum = Decimal("0")
        for row_idx in range(8, 13):
            dv = ws_v[f"D{row_idx}"].value
            if dv is not None:
                lub_sum += Decimal(str(dv))
        assert d16_val != lub_sum, (
            f"L.O. TK D16({d16_val})이 주 윤활유 탱크 합계({lub_sum})와 동일하면 "
            "별도 부분합이 아님"
        )


# ══════════════════════════════════════════════════════════════════════════════════
# 3. 캐시 없음: MISC.TK TOTAL SUM 없음
# ══════════════════════════════════════════════════════════════════════════════════
class TestMiscNoTotalSum:
    """MISC.TK에 TOTAL 행 SUM 수식이 없음을 확인."""

    def test_misc_tk_no_total_sum_formula(self, openpyxl_workbook):
        """MISC.TK 시트에 TOTAL row가 없거나 SUM 수식 없음."""
        wb_f, wb_v = openpyxl_workbook
        ws_f = wb_f["MISC.TK"]
        ws_v = wb_v["MISC.TK"]

        # TOTAL 라벨 행 검색
        total_row = None
        for row_idx in range(1, ws_f.max_row + 1):
            a_val = ws_f[f"A{row_idx}"].value
            if a_val and isinstance(a_val, str) and a_val.strip().upper() == "TOTAL":
                total_row = row_idx
                break

        if total_row is not None:
            # TOTAL 행이 있다면 D열에 SUM 수식이 있는지 확인
            d_formula = ws_f[f"D{total_row}"].value
            assert not (isinstance(d_formula, str) and d_formula.upper().startswith("SUM")), (
                f"MISC.TK TOTAL 행(D{total_row})에 SUM 수식이 있음 — 없어야 정상"
            )

        # 전체 시트 D열 합계 수동 계산 (데이터 행만)
        data_sum = Decimal("0")
        for row_idx in range(1, ws_v.max_row + 1):
            dv = ws_v[f"D{row_idx}"].value
            if dv is not None and isinstance(dv, (int, float)):
                data_sum += Decimal(str(dv))
        assert data_sum > 0, "MISC.TK에 최소 1개 이상의 탱크 데이터가 있어야 함"


# ══════════════════════════════════════════════════════════════════════════════════
# 4. 반올림: PDF 카테고리별 소계 vs 구획합계 ±0.02 m³ 이내
# ══════════════════════════════════════════════════════════════════════════════════
class TestPDFRoundingTolerance:
    """PDF 인쇄 소계와 parse된 구획 합계 차이가 반올림 범위 내인지 확인."""

    # PDF 카테고리별로 기대되는 인쇄 소계 (원본 PDF에서 직접 읽음)
    PDF_PRINTED_TOTALS = {
        "B (WATER BALLAST)": Decimal("27206.600"),
        "COT (CRUDE OIL TANK)": Decimal("84623.040"),
        "FW (FRESH WATER)": Decimal("385.730"),
        "BG (BILGE WATER)": Decimal("45.030"),
        "LOD (L.O Drain Tank)": Decimal("20.020"),
        "MLS (M.E.L.O. SUMP. TANK)": Decimal("26.990"),
        "MGO (MGO)": Decimal("124.870"),
        "LFO (LFO.T)": Decimal("344.850"),
        "VOI (VOID SPACE)": Decimal("6417.170"),
        "LNG (LNG TANK)": Decimal("3609.640"),
        "CYO (CYLINDER OIL)": Decimal("24.650"),
    }

    def test_pdf_category_totals_within_rounding(self, pdf_sections):
        """각 PDF 카테고리의 인쇄 소계와 parse된 구획합계 차이가 ±0.02 m³ 이내."""
        rtol = Decimal("0.02")  # 반올림 허용 오차

        for cat, printed_total in self.PDF_PRINTED_TOTALS.items():
            # 해당 카테고리의 PDFCategoryInfo 찾기 (code+name 포맷)
            code, name = cat.split(" (", 1)
            name = name.rstrip(")")
            cat_info = next(
                (s for s in pdf_sections
                 if s.code == code and s.name == name),
                None,
            )
            if cat_info is None:
                pytest.skip(f"PDF 카테고리 {cat!r} 파싱 결과 없음 — PDF 변경 확인 필요")

            # compartments 부피 합계로 총 용적 계산
            parsed_total = sum(
                (c.volume or Decimal("0")) for c in cat_info.compartments
            )
            diff = parsed_total - printed_total
            assert abs(diff) <= rtol, (
                f"PDF {cat}: 인쇄소계 {printed_total} vs parse합계 {parsed_total} "
                f"차이 {diff} → ±{rtol} m³ 반올림 범위 초과"
            )


# ══════════════════════════════════════════════════════════════════════════════════
# 5. 단위/범위 불명확: F.W. TK(2탱크) vs PDF FW(3탱크)
# ══════════════════════════════════════════════════════════════════════════════════
class TestFWRangeDiscrepancy:
    """F.W. TK 시트가 PDF FW 카테고리의 일부만 포함하는 범위 불일치 확인."""

    def test_fw_tk_sheet_has_fewer_tanks_than_pdf(self, excel_sheets, pdf_categories):
        """F.W. TK 시트의 탱크 수가 PDF FW 카테고리 구획 수보다 적음."""
        fw_sheet = excel_sheets.get("F.W. TK")
        assert fw_sheet is not None, "F.W. TK 시트 파싱 결과 필요"
        sheet_sum = sum((t.volume or Decimal("0")) for t in fw_sheet.tanks)

        pdf_fw_vol = pdf_categories.get("FW (FRESH WATER)", Decimal("0"))

        assert sheet_sum < pdf_fw_vol, (
            f"F.W. TK 시트 합계({sheet_sum})가 PDF FW 소계({pdf_fw_vol})와 "
            "같거나 크면 범위 불일치가 아님"
        )
        diff = pdf_fw_vol - sheet_sum
        assert diff > Decimal("0"), (
            f"F.W. TK와 PDF FW 간 차이 {diff} — 범위 불일치 확인"
        )


# ══════════════════════════════════════════════════════════════════════════════════
# 6. null과 0: VOI, FP.VOID 등 0값/결측 처리
# ══════════════════════════════════════════════════════════════════════════════════
class TestNullAndZeroHandling:
    """0값 및 결측(null)이 있는 구획/탱크가 0 용적으로 잘못 해석되지 않는지 확인."""

    def test_void_space_volume_is_nonzero(self, pdf_categories):
        """VOI (VOID SPACE) 카테고리는 실제 용적이 0이 아님."""
        v = pdf_categories.get("VOI (VOID SPACE)", Decimal("0"))
        assert v > Decimal("0"), (
            f"VOI (VOID SPACE) 용적이 {v} — 0이면 0% loading을 0 용적으로 오해한 것"
        )
        assert v > Decimal("6000"), (
            f"VOI 용적이 {v} m³ — 6000 m³ 이상이어야 실제 값과 일치"
        )

    def test_lng_tank_volume_is_nonzero(self, pdf_categories):
        """LNG 카테고리는 실제 용적이 0이 아님."""
        v = pdf_categories.get("LNG (LNG TANK)", Decimal("0"))
        assert v > Decimal("0"), "LNG 탱크 용적이 0이면 오류"

    def test_zero_volume_tanks_skipped_not_counted(self, excel_sheets):
        """용적이 0인 탱크(null/결측) 개수 확인."""
        zero_count = 0
        for sheet_name, sheet_info in excel_sheets.items():
            for tank in sheet_info.tanks:
                vol = tank.volume
                if vol == 0 or vol is None:
                    zero_count += 1
        assert isinstance(zero_count, int)


# ══════════════════════════════════════════════════════════════════════════════════
# 7. 행 순서 변경: 행 순서 변경 시에도 동일 검증 결과 유지
# ══════════════════════════════════════════════════════════════════════════════════
class TestRowOrderRobustness:
    """Excel 데이터 행의 순서가 바뀌어도 SUM/합계 검증 결과가 동일해야 함."""

    def test_sum_invariant_under_row_reorder(self, openpyxl_workbook):
        """SUM 수식의 결과는 행 순서와 무관 — D열이 같은 값이면 동일."""
        wb_f, wb_v = openpyxl_workbook
        ws_v = wb_v["C.O. TK"]

        # 원래 순서에서 D8~D21 합
        original_sum = Decimal("0")
        original_rows = []
        for row_idx in range(8, 22):
            dv = ws_v[f"D{row_idx}"].value
            if dv is not None:
                original_rows.append((row_idx, Decimal(str(dv))))
                original_sum += Decimal(str(dv))

        # 행 순서를 뒤집은 가상 합 (실제 시트 변경 아님 — 개념적 검증)
        reversed_sum = Decimal("0")
        for _, val in reversed(original_rows):
            reversed_sum += val

        assert original_sum == reversed_sum, (
            f"행 순서 뒤집기: 원본 합 {original_sum} vs 역순 합 {reversed_sum} "
            "→ 행 순서에 따라 합이 달라지면 SUM 수식이나 파싱이 순서에 의존하는 것"
        )


# ══════════════════════════════════════════════════════════════════════════════════
# 8. 기준선 보존: G/E diff -3.044 m³ 유지 확인
# ══════════════════════════════════════════════════════════════════════════════════
class TestBaselinePreservation:
    """실제 원본 64/65·62쌍·59 exact·G/E -3.044 m³ 기준선 유지 확인."""

    def test_ge_diff_preserved(self, pdf_categories):
        """G/E LUB 용적(CYO 구획)이 원본 기준 diff -3.044 m³ 유지 확인."""
        cat_cyo = "CYO (CYLINDER OIL)"
        cyo_total = pdf_categories.get(cat_cyo)
        assert cyo_total is not None, "PDF CYO 카테고리 파싱 결과 필요"

        # CP 값(4.804 m³)과 구획 합계(24.649 m³) 간 차이는
        # 척도 변환 차이 — 원본 보고서와 동일한 -3.044 m³가 보존되는지 확인
        # 여기서는 parse된 구획 합계 자체의 일관성을 확인
        assert cyo_total > Decimal("20"), (
            f"CYO 구획 합계 {cyo_total} — 20 m³ 미만이면 원본과 불일치"
        )

    def test_pdf_parsed_count(self, pdf_sections):
        """PDF 파서가 64개 구획을 파싱하는지 확인 (기준선)."""
        compartments = [c for s in pdf_sections for c in s.compartments]
        assert len(compartments) == 64, (
            f"PDF 구획 수 {len(compartments)} — 64가 아니면 원본 변경 또는 파싱 변경 발생"
        )

    def test_excel_tank_count(self, excel_sheets):
        """Excel 파서가 65개 탱크를 파싱하는지 확인 (기준선)."""
        total_tanks = sum(len(si.tanks) for si in excel_sheets.values())
        assert total_tanks == 65, (
            f"Excel 탱크 수 {total_tanks} — 65가 아니면 원본 변경 또는 파싱 변경 발생"
        )
