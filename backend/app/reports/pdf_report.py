"""PDF 보고서 생성 모듈 — reportlab 기반 실제 PDF 생성."""

from __future__ import annotations

import io
import logging
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm, cm
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

logger = logging.getLogger(__name__)

try:
    KST = ZoneInfo("Asia/Seoul")
except Exception:
    KST = None  # zoneinfo 미지원 환경에서 폴백


def _fallback_kst() -> datetime:
    """zoneinfo 미지원 시 UTC 기준 KST 표기용 폴백."""
    from datetime import timedelta
    return datetime.now(timezone(timedelta(hours=9)))


# ── 한글 폰트 ────────────────────────────────────────────────────────────────
# 재배포 가능한 OFL 라이선스 폰트(NotoSansKR VF)를 프로젝트 내 assets/fonts/에
# 포함하고 상대 경로로 등록한다. Windows 시스템 폰트 경로는 사용하지 않는다.
# 라이선스 불명 폰트는 절대 복사·포함하지 않는다.
#
# 참고:
#   - NotoSansKR VF (SIL OFL 1.1): https://github.com/notofonts/noto-cjk
#   - OFL 라이선스 전문: app/reports/assets/fonts/OFL.txt
_FONTS_DIR = os.path.join(os.path.dirname(__file__), "assets", "fonts")

def _register_korean_fonts() -> tuple[str, str]:
    """한글 폰트를 등록하고 (regular, bold) 폰트명을 반환.

    정적 인스턴스(NotoSansKR-Regular.ttf, NotoSansKR-Bold.ttf)를 우선 사용하고,
    둘 다 없으면 가변 폰트(NotoSansKR-VF.ttf)로 fallback한다.
    """
    reg_local = os.path.join(_FONTS_DIR, "NotoSansKR-Regular.ttf")
    bold_local = os.path.join(_FONTS_DIR, "NotoSansKR-Bold.ttf")
    vf_local = os.path.join(_FONTS_DIR, "NotoSansKR-VF.ttf")

    # 1순위: 정적 인스턴스 (fontTools로 VF에서 생성, weight 400/700)
    if os.path.isfile(reg_local) and os.path.isfile(bold_local):
        try:
            pdfmetrics.registerFont(TTFont("NotoSansKR-Regular", reg_local))
            pdfmetrics.registerFont(TTFont("NotoSansKR-Bold", bold_local))
            logger.info(
                "한글 폰트 등록 성공: NotoSansKR-Regular/Bold "
                "(OFL 1.1 정적 인스턴스, weight 400/700)"
            )
            return ("NotoSansKR-Regular", "NotoSansKR-Bold")
        except Exception:
            logger.warning("NotoSansKR 정적 인스턴스 등록 실패", exc_info=True)

    # 2순위: 가변 폰트 (하나의 파일을 두 폰트명으로 매핑)
    if os.path.isfile(vf_local):
        try:
            pdfmetrics.registerFont(TTFont("NotoSansKR", vf_local))
            pdfmetrics.registerFont(TTFont("NotoSansKR-Bold", vf_local))
            logger.info(
                "한글 폰트 등록 성공: NotoSansKR-VF "
                "(OFL 1.1 가변 폰트, 하나의 파일을 두 이름으로 등록)"
            )
            return ("NotoSansKR", "NotoSansKR-Bold")
        except Exception:
            logger.warning("NotoSansKR-VF 등록 실패, Helvetica fallback")

    # 폰트 파일 없음 → Helvetica fallback (한글 미지원, 경고만)
    logger.warning(
        "한글 폰트 파일 없음 — "
        "Vercel 배포 전 app/reports/assets/fonts/에 포함해야 함"
    )
    return ("Helvetica", "Helvetica-Bold")

_FONT_NAME, _FONT_BOLD = _register_korean_fonts()

# ── 스타일 ──────────────────────────────────────────────────────────────────
_styles = getSampleStyleSheet()

TITLE_STYLE = ParagraphStyle(
    "KRTitle", parent=_styles["Title"],
    fontName=_FONT_BOLD, fontSize=21, leading=26,
    spaceAfter=5 * mm,
    textColor=colors.HexColor("#FFFFFF"),
)
H2_STYLE = ParagraphStyle(
    "KRH2", parent=_styles["Heading2"],
    fontName=_FONT_BOLD, fontSize=13, leading=17,
    spaceBefore=7 * mm, spaceAfter=3 * mm, keepWithNext=True,
    textColor=colors.HexColor("#1a1a2e"),
)
BODY_STYLE = ParagraphStyle(
    "KRBody", parent=_styles["Normal"],
    fontName=_FONT_NAME, fontSize=10, leading=14,
)
CELL_STYLE = ParagraphStyle(
    "KRCell", parent=_styles["Normal"],
    fontName=_FONT_NAME, fontSize=9, leading=12,
)
CELL_NUM_STYLE = ParagraphStyle(
    "KRCellNum", parent=CELL_STYLE,
    alignment=TA_RIGHT,
)
CELL_HEAD_STYLE = ParagraphStyle(
    "KRCellHead", parent=CELL_STYLE,
    fontName=_FONT_BOLD, fontSize=9, leading=12,
    textColor=colors.white,
    alignment=TA_CENTER,
)
FOOTNOTE_STYLE = ParagraphStyle(
    "Footnote", parent=_styles["Normal"],
    fontName=_FONT_NAME, fontSize=8, leading=11,
    textColor=colors.HexColor("#666666"),
)
# 네이비 제목 영역용 배경 스타일
NAVY_TITLE_BG = colors.HexColor("#16365C")
NAVY_TITLE_STYLE = ParagraphStyle(
    "KRNavTitle", parent=BODY_STYLE,
    fontName=_FONT_BOLD, fontSize=21, leading=26,
    textColor=colors.white,
    alignment=TA_LEFT,
)
NAVY_SUBTITLE_STYLE = ParagraphStyle(
    "KRNavSub", parent=BODY_STYLE,
    fontName=_FONT_NAME, fontSize=10, leading=14,
    textColor=colors.HexColor("#CCD9E8"),
)


# ── helpers ──────────────────────────────────────────────────────────────────

def _fmt_num(v: Any, default: str = "") -> str:
    """Decimal/float/int을 문자열로 포맷. None이면 default 반환.

    작은 비영 값도 0으로 표시하지 않고 실제 값을 표시한다.
    정확한 0은 '0'으로, 비교 불가(None)는 caller가 지정한 default로 구분된다.
    매우 작은 값(< 0.0001)은 과학적 표기법으로 표시한다.
    """
    if v is None:
        return default
    try:
        d = Decimal(str(v))
        if d == 0:
            return "0"
        abs_d = abs(d)
        # 값에 따라 유효 자릿수를 늘려 작은 값도 0으로 반올림되지 않도록 함
        if abs_d >= 1000:
            return f"{d:,.3f}"
        elif abs_d >= 0.01:
            return f"{d:.3f}"
        elif abs_d >= 0.001:
            return f"{d:.4f}".rstrip("0").rstrip(".")
        elif abs_d >= 0.0001:
            return f"{d:.6f}".rstrip("0").rstrip(".")
        else:
            # 매우 작은 값: 과학적 표기법으로 0 오인을 방지
            return f"{d:.4e}"
    except Exception:
        return str(v)


def _fmt_pct(v: Any) -> str:
    """상대편차(%) 포맷. None이면 '—'.

    0이 아닌 작은 값도 0.00% 또는 -0.00%로 표시되지 않도록
    유효 자릿수를 늘려 실제 값을 표시한다.
    정확한 0은 '0.00%', 비교 불가(None)는 '—'로 구분된다.
    매우 작은 값(< 0.0001%)은 과학적 표기법으로 표시한다.
    """
    if v is None:
        return "—"
    try:
        d = Decimal(str(v))
        if d == 0:
            return "0.00%"
        abs_d = abs(d)
        if abs_d >= 100:
            return f"{d:+.2f}%"
        elif abs_d >= 1:
            return f"{d:+.2f}%"
        elif abs_d >= 0.01:
            return f"{d:+.3f}%"
        elif abs_d >= 0.0001:
            return f"{d:+.5f}%"
        else:
            return f"{d:+.4e}%"
    except Exception:
        return str(v)


def _cell(text: Any, bold: bool = False, align: Any = TA_LEFT,
          color: Any = None, size: float = 7.5) -> Paragraph:
    """테이블 셀 Paragraph 생성."""
    if text is None:
        text = ""
    style = ParagraphStyle(
        f"cell_{id(text)}", parent=CELL_STYLE,
        fontName=_FONT_BOLD if bold else _FONT_NAME,
        fontSize=size, leading=size + 2.5,
        alignment=align,
    )
    if color:
        style = ParagraphStyle(
            f"cell_c_{id(text)}", parent=style,
            textColor=color,
        )
    return Paragraph(str(text), style)


def _hdr_cell(text: str) -> Paragraph:
    """테이블 헤더 셀."""
    return Paragraph(str(text), CELL_HEAD_STYLE)


def _num_cell(v: Any, default: str = "") -> Paragraph:
    """숫자 셀 (우측 정렬)."""
    return _cell(_fmt_num(v, default), align=TA_RIGHT)


def _pct_cell(v: Any) -> Paragraph:
    """퍼센트 셀 (우측 정렬)."""
    return _cell(_fmt_pct(v), align=TA_RIGHT)


# ── 색상 팔레트 ──────────────────────────────────────────────────────────────

_HEADER_BG = colors.HexColor("#2c3e50")
_HEADER_FG = colors.white
_ROW_ALT = colors.HexColor("#f5f6fa")
_ROW_WARN = colors.HexColor("#fff3cd")   # 주의 (비교 불가 등)
_ROW_DANGER = colors.HexColor("#ffe0e0") # 위험 (편차 초과)
_ROW_INFO = colors.HexColor("#e8f4fd")   # 정보 (매칭)
_BORDER = colors.HexColor("#cccccc")
_BORDER_STRONG = colors.HexColor("#888888")


def _build_table_style(n_cols: int, n_rows: int,
                       highlight_rows: dict[int, colors.Color] | None = None
                       ) -> TableStyle:
    """기본 테이블 스타일 생성. highlight_rows: {행 인덱스(0기준 데이터행): 색상}"""
    cmds: list[Any] = [
        ("BACKGROUND", (0, 0), (-1, 0), _HEADER_BG),
        ("TEXTCOLOR", (0, 0), (-1, 0), _HEADER_FG),
        ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
        ("LINEBELOW", (0, 0), (-1, 0), 1.2, _BORDER_STRONG),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]
    for r in range(1, n_rows + 1):
        if r % 2 == 0:
            cmds.append(("BACKGROUND", (0, r), (-1, r), _ROW_ALT))
    if highlight_rows:
        for r, col in highlight_rows.items():
            cmds.append(("BACKGROUND", (0, r + 1), (-1, r + 1), col))
    return TableStyle(cmds)


# ── 메인 PDF 생성 함수 ───────────────────────────────────────────────────────

def _add_page_number(canvas, doc):
    """페이지 번호 추가."""
    canvas.saveState()
    canvas.setFont(_FONT_NAME, 8)
    canvas.setFillColor(colors.HexColor("#666666"))
    canvas.drawCentredString(
        A4[0] / 2, 10 * mm,
        f"- {doc.page} -"
    )
    canvas.restoreState()


def generate_pdf_report(analysis_result: dict[str, Any]) -> bytes:
    """
    분석 결과를 실제 PDF 보고서로 생성 (reportlab 기반).

    반환: %PDF- 로 시작하는 bytes (application/pdf)
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=15 * mm, bottomMargin=18 * mm,
        title="ShipCheck AI 검토 결과 보고서",
        author="ShipCheck AI",
    )

    story: list[Any] = []
    _add_title_page(story, analysis_result)
    _add_summary(story, analysis_result)
    _add_matching_table(story, analysis_result)
    _add_comparison_table(story, analysis_result)
    _add_unmatched_section(story, analysis_result)
    _add_source_page(story, analysis_result)
    _add_ai_review_section(story, analysis_result)

    doc.build(story, onFirstPage=_add_page_number, onLaterPages=_add_page_number)
    buf.seek(0)
    data = buf.read()
    buf.close()
    return data


def _card_label(text: str, small: bool = False) -> Paragraph:
    """핵심 지표 카드 라벨."""
    style = ParagraphStyle(
        f"card_l_{id(text)}", parent=CELL_STYLE,
        fontName=_FONT_BOLD, fontSize=9 if not small else 8,
        leading=12, alignment=TA_CENTER,
        textColor=colors.white,
    )
    return Paragraph(text, style)


def _card_value(text: str, small: bool = False) -> Paragraph:
    """핵심 지표 카드 값."""
    style = ParagraphStyle(
        f"card_v_{id(text)}", parent=CELL_STYLE,
        fontName=_FONT_BOLD if not small else _FONT_NAME,
        fontSize=14 if not small else 11,
        leading=17 if not small else 13,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#16365C") if not small else colors.HexColor("#333333"),
    )
    return Paragraph(text, style)


def _navy_title_block(cp: dict, am: dict) -> Table:
    """네이비 배경의 제목 영역 블록."""
    ts = datetime.now(timezone.utc).astimezone(KST) if KST else _fallback_kst()
    ts_str = ts.strftime("%Y-%m-%d %H:%M KST")

    cp_name = cp.get("file_name", "N/A")
    am_name = am.get("file_name", "N/A")

    data = [
        [Paragraph("ShipCheck AI", NAVY_TITLE_STYLE)],
        [Paragraph("설계 자료 용적 비교 검토 결과 보고서", NAVY_SUBTITLE_STYLE)],
        [Spacer(1, 3 * mm)],
        [Paragraph(f"<b>Capacity Plan:</b> {cp_name}", NAVY_SUBTITLE_STYLE)],
        [Paragraph(f"<b>AVEVA Marine Tankplan:</b> {am_name}", NAVY_SUBTITLE_STYLE)],
        [Spacer(1, 2 * mm)],
        [Paragraph(f"<i>생성 일시: {ts_str}</i>", NAVY_SUBTITLE_STYLE)],
    ]

    t = Table(data, colWidths=[180 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY_TITLE_BG),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return t


def _key_metrics_cards(matching: dict, summary: dict,
                       user_abs: str | None, user_rel: str | None) -> Table:
    """핵심 지표 카드 (6+6 격자)."""
    pdf_count = matching.get("pdf_count", 0)
    excel_count = matching.get("excel_count", 0)
    matched = summary.get("confirmed_match_count", len(matching.get("matched_pairs", [])))
    ne = summary.get("numerically_equal_count", 0)
    wt = summary.get("within_threshold_count", 0)
    at = summary.get("above_threshold_count", 0)
    tns = summary.get("threshold_not_set_count", 0)
    unc = summary.get("comparison_condition_unclear_count", 0)
    nc = summary.get("not_comparable_count", 0)
    ump = summary.get("unmatched_pdf_count", 0)
    ue = summary.get("unmatched_excel_count", 0)
    dup = summary.get("duplicate_candidate_count", 0)

    threshold_set = user_abs is not None or user_rel is not None

    # 허용오차 미설정 시 '허용오차 이내'는 '해당 없음'으로 표시
    wt_label = str(wt) if threshold_set else ("해당 없음" if wt == 0 else str(wt))
    at_label = str(at) if threshold_set else ("해당 없음" if at == 0 else str(at))

    labels1 = ["PDF 구획", "Excel 탱크", "매칭 쌍", "수치 일치",
               "허용오차 이내", "판정 보류"]
    values1 = [str(pdf_count), str(excel_count), str(matched),
               str(ne), wt_label, str(tns)]

    labels2 = ["기준 초과", "비교 조건\n불명확", "비교 불가",
               "PDF\n미매칭", "Excel\n미매칭", "중복 후보"]
    values2 = [at_label, str(unc), str(nc), str(ump), str(ue), str(dup)]

    data = [
        [_card_label(l) for l in labels1],
        [_card_value(v) for v in values1],
        [_card_label(l, small=True) for l in labels2],
        [_card_value(v, small=True) for v in values2],
    ]

    t = Table(data, colWidths=[30 * mm] * 6)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY_TITLE_BG),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#e8edf3")),
        ("BACKGROUND", (0, 2), (-1, 2), _HEADER_BG),      # labels2: 네이비 배경
        ("TEXTCOLOR", (0, 2), (-1, 2), colors.white),
        ("BACKGROUND", (0, 3), (-1, 3), colors.HexColor("#e8edf3")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#bdbdbd")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def _analysis_context(cp: dict, am: dict,
                      user_abs: str | None, user_rel: str | None) -> list:
    """분석 대상·비교 기준 섹션."""
    items = []
    items.append(Paragraph("분석 대상 및 비교 기준", H2_STYLE))
    items.append(Paragraph(
        "Capacity Plan(Excel)의 100% FULL 용적을 기준으로, "
        "AVEVA Marine Tankplan(PDF) 구획의 산출 용적을 비교합니다.",
        BODY_STYLE,
    ))
    items.append(Spacer(1, 2 * mm))

    if user_abs is not None or user_rel is not None:
        parts = []
        if user_abs is not None:
            parts.append(f"절대 허용오차: {user_abs} m³")
        if user_rel is not None:
            parts.append(f"상대 허용오차: {user_rel}%")
        items.append(Paragraph(
            f"<b>적용된 허용오차:</b> {', '.join(parts)}",
            BODY_STYLE,
        ))
    else:
        items.append(Paragraph(
            "<b>적용된 허용오차:</b> 미설정 — 기준 초과 여부는 판정하지 않습니다.",
            BODY_STYLE,
        ))
    return items


def _key_findings(matching: dict, summary: dict,
                  result: dict) -> list:
    """주요 검토 사항 (기준 초과·미매칭·중복 우선)."""
    items = []
    comp_results = result.get("comparison", {}).get("results", [])
    above_items = [r for r in comp_results if r.get("status") == "above_threshold"]
    tns_items = [r for r in comp_results if r.get("status") == "threshold_not_set"]
    ump = summary.get("unmatched_pdf_count", 0)
    ue = summary.get("unmatched_excel_count", 0)
    dup = summary.get("duplicate_candidate_count", 0)

    if above_items:
        items.append(Paragraph(
            f"<b>기준 초과:</b> {len(above_items)}건 — "
            f"허용오차 범위를 벗어난 용적 편차.",
            BODY_STYLE,
        ))
        for r in above_items[:5]:
            ename = _find_tank_name(result, "excel", r.get("excel_internal_id"))
            pname = _find_tank_name(result, "pdf", r.get("pdf_internal_id"))
            diff = r.get("signed_diff")
            rel = r.get("rel_dev_pct")
            if ename:
                items.append(Paragraph(
                    f"• {ename} / {pname}: 차이 {_fmt_num(diff)} m³, "
                    f"상대편차 {_fmt_pct(rel)}",
                    BODY_STYLE,
                ))

    if tns_items:
        # 최대 절대편차 항목으로 대표 예시 표시 (초과로 단정하지 않음)
        def _to_dec(v):
            if v is None:
                return Decimal(0)
            if isinstance(v, Decimal):
                return v
            try:
                return Decimal(str(v))
            except Exception:
                return Decimal(0)

        max_abs_item = max(tns_items,
                            key=lambda r: abs(_to_dec(r.get("abs_diff"))))
        ename = _find_tank_name(result, "excel", max_abs_item.get("excel_internal_id"))
        pname = _find_tank_name(result, "pdf", max_abs_item.get("pdf_internal_id"))
        diff = _to_dec(max_abs_item.get("signed_diff"))
        rel = _to_dec(max_abs_item.get("rel_dev_pct"))
        items.append(Paragraph(
            f"<b>판정 보류:</b> {len(tns_items)}건 — 허용오차 미설정으로 기준 초과 여부 미판정. "
            f"대표 항목: {ename} / {pname}, 차이 {_fmt_num(diff)} m³, "
            f"상대편차 {_fmt_pct(rel)} (허용오차 설정 시 검토 필요).",
            BODY_STYLE,
        ))

    if ump > 0 or ue > 0:
        items.append(Paragraph(
            f"<b>미매칭:</b> PDF {ump}건, Excel {ue}건 — "
            f"규칙 기반 매칭 후보 없음 또는 충돌로 보류.",
            BODY_STYLE,
        ))

    if dup > 0:
        items.append(Paragraph(
            f"<b>중복 검토 후보:</b> {dup}그룹 — "
            f"동일 명칭 또는 동일 위치·유사 용적의 중복 의심.",
            BODY_STYLE,
        ))

    if (not above_items and not tns_items
            and ump == 0 and ue == 0 and dup == 0):
        items.append(Paragraph(
            "특이 사항 없음 — 모든 매칭 항목이 허용오차 범위 이내 또는 수치 일치.",
            BODY_STYLE,
        ))

    return items


def _disclaimer(result: dict[str, Any]) -> list:
    """보고서 한계 및 면책."""
    items = []
    items.append(Spacer(1, 3 * mm))
    items.append(Paragraph("보고서의 한계", H2_STYLE))
    items.append(Paragraph(
        "본 보고서는 설계 자료 간 용적 비교 검토를 보조하는 도구이며, "
        "선박 인증·법적 효력을 대체하지 않습니다. "
        "미확정 AI 추천은 확정 비교 결과·합계·통계에서 제외됩니다. "
        "최종 설계 값은 원본 설계 문서와 승인된 계산 결과를 기준으로 합니다.",
        BODY_STYLE,
    ))
    items.append(Paragraph(
        escape(str(result.get("engineering_review_notice") or
                   ("AI 공학적 검토 의견이 포함되었습니다." if
                    isinstance(result.get("engineering_review"), dict) and result["engineering_review"].get("findings")
                    else "현재 분석에 해당하는 AI 검토 결과가 포함되지 않았습니다."))),
        FOOTNOTE_STYLE,
    ))
    return items


def _add_title_page(story: list[Any], result: dict[str, Any]) -> None:
    """첫 페이지: 네이비 제목 영역 + 분석 대상 + 핵심 지표 + 주요 검토 사항."""
    matching = result.get("matching", {})
    comp = result.get("comparison", {})
    summary = comp.get("summary", {})
    user_abs = comp.get("user_abs_threshold")
    user_rel = comp.get("user_rel_threshold")
    cp = result.get("capacity_plan", {})
    am = result.get("aveva_tankplan", {})

    # 1. 네이비 제목 영역
    story.append(_navy_title_block(cp, am))
    story.append(Spacer(1, 5 * mm))

    # 2. 분석 대상·비교 기준
    for item in _analysis_context(cp, am, user_abs, user_rel):
        story.append(item)
    story.append(Spacer(1, 4 * mm))

    # 3. 핵심 지표 카드
    story.append(Paragraph("핵심 지표", H2_STYLE))
    story.append(_key_metrics_cards(matching, summary, user_abs, user_rel))
    story.append(Spacer(1, 5 * mm))

    # 4. 주요 검토 사항
    story.append(Paragraph("주요 검토 사항", H2_STYLE))
    for item in _key_findings(matching, summary, result):
        story.append(item)
    story.append(Spacer(1, 3 * mm))

    # 5. 보고서 한계
    for item in _disclaimer(result):
        story.append(item)

    story.append(PageBreak())


def _add_summary(story: list[Any], result: dict[str, Any]) -> None:
    """요약 통계 테이블 — 세부 수치는 매칭표·비교표 뒤에서 확인."""
    story.append(Paragraph("요약 통계", H2_STYLE))

    matching = result.get("matching", {})
    summary = result.get("comparison", {}).get("summary", {})
    comp = result.get("comparison", {})
    unset = all(comp.get(k) is None for k in ("user_abs_threshold", "user_rel_threshold"))

    rows = [
        ["항목", "값", "비고"],
        ["수치 일치", str(summary.get("numerically_equal_count", 0)),
         "용적 편차 없음"],
        ["허용오차 이내", "해당 없음" if unset else str(summary.get("within_threshold_count", 0)),
         "설정된 허용오차를 모두 충족"],
        ["기준 초과", "해당 없음" if unset else str(summary.get("above_threshold_count", 0)),
         "허용오차 범위 초과"],
        ["판정 보류", str(summary.get("threshold_not_set_count", 0)),
         "허용오차 미설정으로 기준 초과 여부 미판정"],
        ["비교 조건 불명확", str(summary.get("comparison_condition_unclear_count", 0)),
         "범주 상이 등"],
        ["비교 불가", str(summary.get("not_comparable_count", 0)),
         "데이터 누락 등"],
        ["PDF 미매칭", str(summary.get("unmatched_pdf_count", 0)),
         "규칙 기반 매칭 후보 없음·충돌"],
        ["Excel 미매칭", str(summary.get("unmatched_excel_count", 0)),
         "규칙 기반 매칭 후보 없음·충돌"],
        ["중복 검토 후보", str(summary.get("duplicate_candidate_count", 0)),
         "동일 명칭·동일 위치·유사 용적"],
    ]

    col_widths = [55 * mm, 18 * mm, 70 * mm]
    table = Table(
        [[_hdr_cell(c) if r == 0 else _cell(c) for c in row] for r, row in enumerate(rows)],
        colWidths=col_widths,
        repeatRows=1,
    )
    table.setStyle(_build_table_style(3, len(rows) - 1))
    story.append(table)
    story.append(Spacer(1, 3 * mm))


def _find_tank_name(result: dict[str, Any], source: str,
                    internal_id: str | None) -> str | None:
    """내부 ID → 사용자 표시용 탱크명. 없으면 내부 ID 자체 반환."""
    if internal_id is None:
        return None
    if source == "pdf":
        for cat in result.get("aveva_tankplan", {}).get("categories", []):
            for t in cat.get("compartments", []):
                if t.get("internal_id") == internal_id:
                    return t.get("name") or internal_id
    elif source == "excel":
        for sheet in result.get("capacity_plan", {}).get("sheets", []):
            for t in sheet.get("tanks", []):
                if t.get("internal_id") == internal_id:
                    return t.get("name") or internal_id
    return internal_id  # 찾지 못하면 ID 그대로 표시


def _add_matching_table(story: list[Any], result: dict[str, Any]) -> None:
    """매칭 결과 테이블."""
    story.append(Paragraph("매칭 결과", H2_STYLE))

    matches = result.get("matching", {}).get("matched_pairs", [])
    if not matches:
        story.append(Paragraph("매칭된 구획/탱크가 없습니다.", BODY_STYLE))
        return

    headers = ["Excel 명칭", "PDF 명칭", "매칭 방식", "매칭 신뢰도", "매칭 충돌", "양방향 검증", "비고"]
    col_widths = [30 * mm, 30 * mm, 22 * mm, 14 * mm, 14 * mm, 16 * mm, 31 * mm]

    data_rows = [
        [_hdr_cell(h) for h in headers],
    ]
    highlights: dict[int, colors.Color] = {}

    # 신뢰도 매핑: 퍼센트 대신 높음/중간/낮음으로 표시 (매칭 범위를 정확도로 표현하지 않음)
    _conf_label = {"high": "높음", "medium": "중간", "low": "낮음"}

    for i, m in enumerate(matches):
        pdf_name = _find_tank_name(result, "pdf", m.get("pdf_internal_id"))
        excel_name = _find_tank_name(result, "excel", m.get("excel_internal_id"))
        method = m.get("match_method", "unknown") or "unknown"
        method_map = {"rule": "규칙 기반", "rule_based": "규칙 기반", "semantic": "AI 기반", "user": "사용자 확인"}
        method = method_map.get(method, method)
        conf = m.get("confidence")
        has_conflict = m.get("has_conflict")
        bidir = m.get("bidirectional_verified")
        ai_suggested = m.get("ai_suggested", False)
        user_conf = m.get("user_confirmed", False)

        conf_str = _conf_label.get(conf, conf) if conf is not None else "-"
        conflict_str = "미확인" if has_conflict is None else ("있음" if has_conflict else "없음")
        bidir_str = "예" if bidir else "아니오"

        note_parts: list[str] = []
        if ai_suggested:
            note_parts.append("AI 추천" + (" (사용자 확정)" if user_conf else " (미확정)"))
        if m.get("multiple_candidates"):
            note_parts.append("복수 후보")
        if m.get("match_method") == "uncertain":
            note_parts.append("불확실 매칭")

        note = ", ".join(note_parts) if note_parts else "-"

        row = [
            _cell(excel_name or "-"),
            _cell(pdf_name or "-"),
            _cell(method),
            _cell(conf_str, align=TA_RIGHT),
            _cell(conflict_str, align=TA_CENTER,
                  color=colors.red if has_conflict else None),
            _cell(bidir_str, align=TA_CENTER),
            _cell(note),
        ]
        data_rows.append(row)
        if has_conflict:
            highlights[i] = _ROW_DANGER
        elif ai_suggested and not user_conf:
            highlights[i] = _ROW_WARN

    table = Table(data_rows, colWidths=col_widths, repeatRows=1)
    table.setStyle(_build_table_style(7, len(data_rows) - 1, highlights))
    story.append(table)
    story.append(Spacer(1, 1 * mm))
    story.append(Paragraph(
        "※ AI 추천(연노란색 배경)은 사용자 확정 전 상태로, 확정 비교 결과/합계에 포함되지 않습니다.",
        FOOTNOTE_STYLE,
    ))


def _add_comparison_table(story: list[Any], result: dict[str, Any]) -> None:
    """비교 결과 테이블 — Excel 기준, PDF 비교."""
    story.append(Paragraph("비교 결과", H2_STYLE))
    story.append(Paragraph(
        "기준: Excel 100% FULL 용량 (CP)  |  비교: PDF 구획 용량 (AM)  |  "
        "차이 = PDF − Excel  |  상대편차 = 차이 / Excel × 100",
        FOOTNOTE_STYLE,
    ))
    story.append(Spacer(1, 2 * mm))

    comparisons = result.get("comparison", {}).get("results", [])
    if not comparisons:
        story.append(Paragraph("비교할 매칭 쌍이 없습니다.", BODY_STYLE))
        return

    headers = [
        "Excel 명칭", "PDF 명칭",
        "Excel 용적\n(m³)", "PDF 용적\n(m³)",
        "차이\n(m³)", "절대 차이\n(m³)",
        "상대편차\n(%)", "비교 상태",
        "비중 차이", "비교\n가능",
    ]
    col_widths = [
        22 * mm, 22 * mm,   # 명칭
        19 * mm, 19 * mm,   # 용적
        18 * mm, 18 * mm,   # 차이
        22 * mm,            # 상대편차 (작은 과학적 표기법 수용)
        20 * mm,            # 상태
        12 * mm, 10 * mm,   # 비중/비교가능
    ]

    data_rows = [[_hdr_cell(h) for h in headers]]
    highlights: dict[int, colors.Color] = {}

    for i, c in enumerate(comparisons):
        excel_name = _find_tank_name(result, "excel", c.get("excel_internal_id"))
        pdf_name = _find_tank_name(result, "pdf", c.get("pdf_internal_id"))

        am_vol = c.get("am_volume")
        cp_vol = c.get("cp_volume")
        # unmatched 항목은 comparison.results에 용적이 없을 수 있으므로
        # matching.unmatched_*에서 실제 용적을 보충 (중복 추가 아님)
        if c.get("status") == "unmatched":
            unmatched_pdf = result.get("matching", {}).get("unmatched_pdf", [])
            unmatched_excel = result.get("matching", {}).get("unmatched_excel", [])
            if c.get("pdf_internal_id") and am_vol is None:
                for u in unmatched_pdf:
                    if u.get("internal_id") == c.get("pdf_internal_id"):
                        am_vol = u.get("volume")
                        break
            if c.get("excel_internal_id") and cp_vol is None:
                for u in unmatched_excel:
                    if u.get("internal_id") == c.get("excel_internal_id"):
                        cp_vol = u.get("volume")
                        break
        signed_diff = c.get("signed_diff")
        abs_diff = c.get("abs_diff")
        rel_dev = c.get("rel_dev_pct")
        status = c.get("status", "unknown") or "unknown"
        sg_diff = c.get("sg_difference")
        is_comparable = c.get("is_comparable")
        comparable_reason = c.get("comparable_reason")

        status_display = {
            "equal": "수치 일치",
            "numerically_equal": "수치 일치",
            "comparison_condition_unclear": "조건 불명확",
            "match_confirmation_needed": "매칭 확인 필요",
            "within_threshold": "허용 범위 내",
            "above_threshold": "허용 범위 초과",
            "threshold_not_set": "판정 보류",
            "not_comparable": "비교 불가",
            "unclear": "조건 불명확",
            "comparison_unclear": "조건 불명확",
            "unmatched": "매칭 보류",
        }.get(status, "상태 확인 필요")

        sg_display = {
            True: "있음",
            False: "없음",
            None: "미확인",
        }.get(sg_diff, str(sg_diff))

        comp_display = {
            True: "가능",
            False: "불가",
            None: "확인 필요",
        }.get(is_comparable, str(is_comparable))

        # 상대편차 계산 불가 상태 표시
        rel_dev_display = _fmt_pct(rel_dev)
        if c.get("rel_dev_uncalculable"):
            rel_dev_display = "계산 불가"

        row = [
            _cell(excel_name or "-"),
            _cell(pdf_name or "-"),
            _num_cell(cp_vol, "—"),
            _num_cell(am_vol, "—"),
            _num_cell(signed_diff, "—"),
            _num_cell(abs_diff, "—"),
            _cell(rel_dev_display, align=TA_RIGHT,
                  color=colors.red if (status == "above_threshold") else None),
            _cell(status_display, align=TA_CENTER),
            _cell(sg_display, align=TA_CENTER),
            _cell(comp_display, align=TA_CENTER),
        ]
        data_rows.append(row)

        if status == "above_threshold":
            highlights[i] = _ROW_DANGER
        elif status in ("not_comparable", "unclear", "comparison_unclear"):
            highlights[i] = _ROW_WARN
        elif i % 2 == 1:
            pass  # 기본 교차 색칠은 _build_table_style에서 처리

    table = Table(data_rows, colWidths=col_widths, repeatRows=1)
    table.setStyle(_build_table_style(10, len(data_rows) - 1, highlights))
    story.append(table)
    story.append(Spacer(1, 1 * mm))
    story.append(Paragraph(
        "※ 기준 용적이 0인 구획은 상대편차를 계산할 수 없어 '계산 불가'로 표시됩니다.",
        FOOTNOTE_STYLE,
    ))
    story.append(Paragraph(
        "※ AI 미확정 추천 항목은 확정 비교 결과·합계·통계에 포함되지 않습니다.",
        FOOTNOTE_STYLE,
    ))


def _add_unmatched_section(story: list[Any], result: dict[str, Any]) -> None:
    """미매칭 및 중복 항목."""
    story.append(Paragraph("미매칭 및 중복 의심", H2_STYLE))

    unmatched_pdf = result.get("matching", {}).get("unmatched_pdf", [])
    unmatched_excel = result.get("matching", {}).get("unmatched_excel", [])
    dup_cands = result.get("matching", {}).get("duplicate_candidates", [])

    if not unmatched_pdf and not unmatched_excel and not dup_cands:
        story.append(Paragraph("해당사항 없음.", BODY_STYLE))
        return

    # 공통 헤더/너비 (모든 하위 테이블에서 사용)
    _um_headers = ["내부 ID", "명칭", "용적 (m³)", "출처", "사유"]
    _um_widths = [22 * mm, 38 * mm, 18 * mm, 42 * mm, 35 * mm]

    # PDF 미매칭
    if unmatched_pdf:
        story.append(Paragraph("PDF 매칭 보류 구획", ParagraphStyle(
            "sub", parent=BODY_STYLE, fontName=_FONT_BOLD, fontSize=9,
            spaceBefore=2 * mm, spaceAfter=1 * mm, keepWithNext=True,
        )))
        rows = [[_hdr_cell(h) for h in _um_headers]]
        for u in unmatched_pdf:
            vol = u.get("volume")
            rows.append([
                _cell(u.get("internal_id") or "-"),
                _cell(u.get("name") or "-"),
                _cell(_fmt_num(vol, "-") if vol is not None else "-"),
                _cell(u.get("source") or "-"),
                _cell(u.get("reason") or "-"),
            ])
        table = Table(rows, colWidths=_um_widths, repeatRows=1)
        table.setStyle(_build_table_style(3, len(rows) - 1))
        story.append(table)
        story.append(Spacer(1, 2 * mm))

    # Excel 미매칭
    if unmatched_excel:
        story.append(Paragraph("Excel 매칭 보류 탱크", ParagraphStyle(
            "sub2", parent=BODY_STYLE, fontName=_FONT_BOLD, fontSize=9,
            spaceBefore=2 * mm, spaceAfter=1 * mm, keepWithNext=True,
        )))
        rows = [[_hdr_cell(h) for h in _um_headers]]
        for u in unmatched_excel:
            vol = u.get("volume")
            rows.append([
                _cell(u.get("internal_id") or "-"),
                _cell(u.get("name") or "-"),
                _cell(_fmt_num(vol, "-") if vol is not None else "-"),
                _cell(u.get("source") or "-"),
                _cell(u.get("reason") or "-"),
            ])
        table = Table(rows, colWidths=_um_widths, repeatRows=1)
        table.setStyle(_build_table_style(3, len(rows) - 1))
        story.append(table)
        story.append(Spacer(1, 2 * mm))

    # 중복 후보
    if dup_cands:
        story.append(Paragraph("중복 검토 후보", ParagraphStyle(
            "sub3", parent=BODY_STYLE, fontName=_FONT_BOLD, fontSize=9,
            spaceBefore=2 * mm, spaceAfter=1 * mm, keepWithNext=True,
        )))
        dup_headers = ["내부 ID 목록", "출처", "검토 사유"]
        dup_widths = [50 * mm, 25 * mm, 80 * mm]
        rows = [[_hdr_cell(h) for h in dup_headers]]
        for dc in dup_cands:
            ids = ", ".join(dc.get("internal_ids", [])) or "-"
            rows.append([
                _cell(ids),
                _cell(dc.get("source") or "-"),
                _cell(dc.get("note") or "-"),
            ])
        table = Table(rows, colWidths=dup_widths, repeatRows=1)
        table.setStyle(_build_table_style(3, len(rows) - 1))
        story.append(table)

    # 남은 페이지 공간을 사용하고 원본 출처 제목은 다음 표와 함께 배치한다.
    story.append(Spacer(1, 3 * mm))


def _add_source_page(story: list[Any], result: dict[str, Any]) -> None:
    """출처 및 원본 정보."""
    story.append(Paragraph("원본 출처", H2_STYLE))

    cp = result.get("capacity_plan", {})
    am = result.get("aveva_tankplan", {})
    summary = result.get("comparison", {}).get("summary", {})

    rows = [
        ["항목", "값"],
        ["Capacity Plan 파일명", cp.get("file_name", "N/A")],
        ["Capacity Plan 시트 수", str(len(cp.get("sheets", [])))],
        ["Capacity Plan 탱크 총수 (기준)", str(summary.get("total_excel_tanks", "미확인"))],
        ["AVEVA Marine 파일명", am.get("file_name", "N/A")],
        ["AVEVA Marine 구획 총수 (비교)", str(summary.get("total_pdf_compartments", "미확인"))],
        ["PDF 페이지 수", str(am.get("page_count", 0))],
        ["PDF 생성 방식", "PDF 직접 파싱"],
        ["비교 기준", "Excel 100% FULL (CP) vs PDF 구획 (AM)"],
        ["차이 계산식", "차이 = PDF 용적 − Excel 용적"],
        ["상대편차 계산식", "상대편차 = 차이 / Excel 용적 × 100 (Excel=0 시 계산 불가)"],
        ["AI 추천 상태", "미확정 추천은 확정 비교·합계·통계에서 제외"],
        ["생성 일시", (datetime.now(timezone.utc).astimezone(KST)
                        if KST else _fallback_kst()).strftime("%Y-%m-%d %H:%M KST")],
    ]
    col_widths = [50 * mm, 105 * mm]
    table = Table(
        [[_hdr_cell(c) if r == 0 else _cell(c) for c in row] for r, row in enumerate(rows)],
        colWidths=col_widths,
        repeatRows=1,
    )
    table.setStyle(_build_table_style(2, len(rows) - 1))
    story.append(table)

    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph(
        "<i>면책: 본 보고서는 설계 자료 간 용적 비교 검토 보조 도구이며, "
        "선박 인증·법적 효력을 대체하지 않습니다. "
        "최종 설계 값은 원본 설계 문서와 승인된 계산 결과를 기준으로 합니다.</i>",
        FOOTNOTE_STYLE,
    ))


def _add_ai_review_section(story: list[Any], result: dict[str, Any]) -> None:
    """현재 분석의 유효한 AI 검토 의견만 출력한다."""
    from xml.sax.saxutils import escape
    from reportlab.platypus import Spacer
    story.append(Paragraph("AI 공학적 검토", H2_STYLE))
    notice = result.get("engineering_review_notice") or "현재 분석에 해당하는 AI 검토 결과가 포함되지 않았습니다."
    story.append(_cell(escape(str(notice)), size=10))
    review = result.get("engineering_review")
    if not isinstance(review, dict) or not review.get("findings"):
        return
    category = {"exceed_threshold": "기준 초과", "unmatched": "매칭 보류", "duplicate_suspect": "중복 검토 후보"}
    severity = {"high": "높음", "medium": "중간", "low": "낮음", "unknown": "미확인"}
    def paragraph(value, bold=False, keep=False):
        style = ParagraphStyle("AIReviewHeading" if bold else "AIReviewBody",
            parent=BODY_STYLE, fontName=_FONT_BOLD if bold else _FONT_NAME,
            fontSize=9.5, leading=13.5, spaceBefore=3 if bold else 0,
            spaceAfter=2, keepWithNext=bold or keep,
            textColor=NAVY_TITLE_BG if bold else colors.HexColor("#202830"))
        story.append(Paragraph(escape(str(value)), style))
    paragraph("AI 검토 의견은 참고용이며 설계 오류, 안전성 또는 규정 적합성을 확정하지 않습니다.")
    if review.get("summary"):
        paragraph("검토 요약", True)
        paragraph(review["summary"])
    for idx, finding in enumerate(review["findings"], 1):
        story.append(Spacer(1, 8))
        title = category.get(finding.get("category"), "검토 의견")
        paragraph(f"{idx}. {title} | {finding.get('display_target', '검토 대상')}", True)
        paragraph("AI 검토 우선도(참고): " + severity.get(finding.get("severity_assessment"), "미확인"), keep=True)
        paragraph(finding.get("explanation", ""))
        for label, key in (("가능한 원인", "possible_causes"), ("확인 절차", "verification_steps")):
            if finding.get(key):
                paragraph(label, True)
                for n, value in enumerate(finding[key], 1):
                    paragraph(f"{n}) {value}")
    if review.get("limitations"):
        story.append(Spacer(1, 8))
        paragraph("검토의 한계", True)
        for n, value in enumerate(review["limitations"], 1):
            paragraph(f"{n}) {value}")
