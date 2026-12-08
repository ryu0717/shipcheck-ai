"""Excel 보고서 생성 모듈."""
from __future__ import annotations

import io
import math
from datetime import datetime, timezone, timedelta
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

NAVY = "16365C"
TEAL = "0D9488"
MUTED = "64748B"
INK = "16365C"
PALE = "F4F6F9"
LINE = "D9E1EA"
FONT = "맑은 고딕"
NUM = "#,##0.000"
STATUS = {
    "equal": "수치 일치", "numerically_equal": "수치 일치",
    "within_threshold": "허용 범위 내", "above_threshold": "허용 범위 초과",
    "threshold_not_set": "판정 보류", "not_comparable": "비교 불가",
    "unclear": "조건 불명확", "comparison_unclear": "조건 불명확",
    "comparison_condition_unclear": "조건 불명확",
    "match_confirmation_needed": "매칭 확인 필요", "unmatched": "매칭 보류",
}
METHOD = {"rule": "규칙 기반", "rule_based": "규칙 기반", "semantic": "AI 기반",
          "ai": "AI 기반", "user": "사용자 확인", "user_confirmed": "사용자 확인",
          "manual": "사용자 확인", "uncertain": "확인 필요"}
CONF = {"high": "높음", "medium": "중간", "low": "낮음"}


def _first(*values):
    return next((v for v in values if v is not None and v != ""), None)


def _number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _put(ws, row, col, value):
    c = ws.cell(row=row, column=col, value=value)
    # 외부 자료의 문자열이 Excel 수식으로 실행되지 않게 보존한다.
    if isinstance(value, str):
        c.data_type = "s"
    return c


def _num(ws, row, col, value, pct=False):
    n = _number(value)
    c = _put(ws, row, col, n)
    if pct:
        # API의 상대편차는 이미 % 단위다. 100을 다시 곱하지 않는다.
        c.number_format = ('0.0000E+00"%"' if n and abs(n) < 0.0001
                           else '0.00000"%"' if n and abs(n) < 0.01
                           else '0.00"%"')
    else:
        c.number_format = "0.0000E+00" if n and abs(n) < 0.001 else NUM
    return c


def _title(ws, text, widths, subtitle=None):
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = NAVY
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(widths))
    c = _put(ws, 1, 1, text)
    c.font = Font(name=FONT, bold=True, size=16, color="FFFFFF")
    c.fill = PatternFill("solid", fgColor=NAVY)
    c.alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[1].height = 34
    if subtitle:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(widths))
        c = _put(ws, 2, 1, subtitle)
        c.font = Font(name=FONT, size=10, color=MUTED)
        c.alignment = Alignment(vertical="center", wrap_text=True, indent=1)
        ws.row_dimensions[2].height = 26


def _header(ws, row, headers):
    for col, value in enumerate(headers, 1):
        c = _put(ws, row, col, value)
        c.font = Font(name=FONT, bold=True, size=10, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=NAVY)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 32


def _style_row(ws, row, cols, status=None, status_col=None, height=30):
    for col in range(1, cols + 1):
        c = ws.cell(row, col)
        c.font = Font(name=FONT, size=10, color=INK)
        c.fill = PatternFill("solid", fgColor="FFFFFF" if row % 2 else PALE)
        c.border = Border(bottom=Side(style="hair", color=LINE))
        c.alignment = Alignment(vertical="center", horizontal="right" if c.data_type == "n" and c.value is not None else "left", wrap_text=True)
        if status == "above_threshold":
            c.fill = PatternFill("solid", fgColor="FDECEC")
        if col == status_col:
            color = {"above_threshold": "B91C1C", "within_threshold": "16865C", "threshold_not_set": "9A6700", "unmatched": "9A6700", "comparison_condition_unclear": "9A6700", "not_comparable": "9A6700"}.get(status, INK)
            c.font = Font(name=FONT, size=10, bold=True, color=color)
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = height


def _table_end(ws, header_row, cols, last, freeze="A4"):
    ws.freeze_panes = freeze
    ws.auto_filter.ref = f"A{header_row}:{get_column_letter(cols)}{max(header_row, last)}"


def _records(result, source):
    if source == "excel":
        return {t["internal_id"]: t for s in result.get("capacity_plan", {}).get("sheets", [])
                for t in s.get("tanks", []) if t.get("internal_id")}
    return {t["internal_id"]: t for s in result.get("aveva_tankplan", {}).get("categories", [])
            for t in s.get("compartments", []) if t.get("internal_id")}


def _find_tank_name(result, source, internal_id):
    if internal_id is None:
        return None
    return _records(result, source).get(internal_id, {}).get("name") or internal_id


def _flag(value, yes="있음", no="없음"):
    return yes if value is True else no if value is False else "미확인"


def _write_overview(ws, result):
    comp = result.get("comparison", {})
    s = comp.get("summary", {})
    a, r = comp.get("user_abs_threshold"), comp.get("user_rel_threshold")
    unset = a is None and r is None
    _title(ws, "ShipCheck AI | 설계 자료 정합성 검토 보고서", [34, 40, 48], "분석 개요 | Excel 기준 · PDF 비교")
    rows = {
        3: ("기준 설계 자료 (Excel)", result.get("capacity_plan", {}).get("file_name"), "Capacity Plan"),
        4: ("비교 대상 자료 (PDF)", result.get("aveva_tankplan", {}).get("file_name"), "AVEVA Marine Tankplan"),
        7: ("PDF 구획 수", s.get("total_pdf_compartments"), "개"),
        8: ("Excel 탱크 수", s.get("total_excel_tanks"), "개"),
        9: ("확정 매칭", s.get("confirmed_match_count"), "쌍"),
        11: ("수치 일치", s.get("numerically_equal_count"), "용적 편차 없음"),
        12: ("허용오차 이내", "해당 없음" if unset else s.get("within_threshold_count"), "기준 미설정" if unset else "설정된 허용오차를 모두 충족"),
        13: ("기준 초과", "해당 없음" if unset else s.get("above_threshold_count"), "기준 미설정" if unset else "설정된 허용오차 중 하나 이상 초과"),
        14: ("매칭 확인 필요", s.get("match_confirmation_needed_count"), "추가 확인 필요"),
        15: ("비교 조건 불명확", s.get("comparison_condition_unclear_count"), "비교 조건 확인 필요"),
        16: ("비교 불가", s.get("not_comparable_count"), "비교할 수 없는 항목"),
        17: ("미매칭 합계", (s["unmatched_pdf_count"] + s["unmatched_excel_count"]) if s.get("unmatched_pdf_count") is not None and s.get("unmatched_excel_count") is not None else None, "PDF 및 Excel 미매칭 항목 합계"),
        18: ("중복 검토 후보", s.get("duplicate_candidate_count"), "그룹 · 중복 확정 아님"),
        19: ("판정 보류", s.get("threshold_not_set_count"), "허용오차 미설정으로 기준 초과 여부 미판정"),
        20: ("PDF 미매칭", s.get("unmatched_pdf_count"), "개"),
        21: ("Excel 미매칭", s.get("unmatched_excel_count"), "개"),
        23: ("절대 허용오차 (m³)", "미설정" if a is None else _number(a), "실제 적용된 기준"),
        24: ("상대 허용오차 (%)", "미설정" if r is None else _number(r), "실제 적용된 기준"),
    }
    _header(ws, 6, ["항목", "값", "설명"])
    for row, vals in rows.items():
        for col, val in enumerate(vals, 1):
            _put(ws, row, col, "미확인" if val is None else val)
        _style_row(ws, row, 3, height=36 if row in (3,4,19) else 25)
        ws.cell(row, 1).font = Font(name=FONT, size=10, color=INK, bold=True)
    for row, color in [(9, NAVY), (11, NAVY), (13, "B91C1C"), (19, "9A6700")]:
        cell = ws.cell(row, 2)
        cell.font = Font(name=FONT, size=13, bold=True, color=color if isinstance(cell.value, (int,float)) and cell.value else INK)
    _header(ws, 22, ["적용 허용오차", "값", "설명"])
    for row in (23, 24):
        if isinstance(ws.cell(row, 2).value, (int, float)):
            n = ws.cell(row, 2).value
            ws.cell(row, 2).number_format = '0.0000E+00' if n and abs(n) < 0.000001 else '0.######'
    _header(ws, 26, ["매칭 범위", "비율", "확정 매칭 / 전체 항목"])
    for row, total_key, label in [(27,"total_excel_tanks","Excel"),(28,"total_pdf_compartments","PDF")]:
        total, matched = s.get(total_key), s.get("confirmed_match_count")
        _put(ws,row,1,label)
        c = _put(ws,row,2,matched/total if matched is not None and total else None)
        c.number_format = "0.00%"
        _put(ws,row,3,f"{matched} / {total}" if matched is not None and total else "미확인")
        _style_row(ws,row,3,height=25)
    for row, msg in [(30,"매칭 범위는 분석 정확도를 의미하지 않습니다."),(31,"본 보고서는 설계 검토를 지원하며 선박 승인 또는 인증을 대체하지 않습니다."),(32,result.get("engineering_review_notice", "현재 분석에 해당하는 AI 검토 결과가 포함되지 않았습니다."))]:
        ws.merge_cells(start_row=row,start_column=1,end_row=row,end_column=3)
        c = _put(ws,row,1,msg)
        c.font = Font(name=FONT,size=10,color=MUTED)
        c.alignment = Alignment(wrap_text=True,vertical="center")
        ws.row_dimensions[row].height = 26
    ws.freeze_panes = "A7"


def _write_matching_result(ws, result):
    headers = ["Excel 내부 ID", "Excel 명칭", "PDF 내부 ID", "PDF 코드/명칭", "매칭 방식", "매칭 신뢰도", "매칭 충돌", "양방향 검증", "복수 후보", "PDF 구획 코드"]
    _title(ws,"매칭 결과",[23,31,23,31,17,15,14,15,14,19],"Excel 기준 → PDF 비교 | 매칭 신뢰도는 정확도를 의미하지 않습니다.")
    _header(ws,3,headers)
    ex, pdf = _records(result,"excel"), _records(result,"pdf")
    matches = result.get("matching",{}).get("matched_pairs",[])
    for row,m in enumerate(matches,4):
        e,p = m.get("excel_internal_id"),m.get("pdf_internal_id")
        et,pt = ex.get(e,{}),pdf.get(p,{})
        vals = [e,_first(et.get("name"),(m.get("excel_tank") or {}).get("name"),e),p,
                _first(pt.get("name"),(m.get("pdf_tank") or {}).get("name"),p),
                METHOD.get(m.get("match_method"),"확인 필요"),CONF.get(m.get("confidence"),"미확인"),
                _flag(m.get("has_conflict")),_flag(m.get("bidirectional_verified"),"예","아니오"),
                _flag(m.get("multiple_candidates")),_first(pt.get("code"),(m.get("pdf_tank") or {}).get("code"))]
        for col,val in enumerate(vals,1): _put(ws,row,col,val)
        _style_row(ws,row,len(headers),height=32)
    _table_end(ws,3,len(headers),3+len(matches),"C4")


def _write_comparison_result(ws,result):
    headers = ["Excel 내부 ID","Excel 명칭","PDF 내부 ID","PDF 명칭","Excel 용적(m³)","PDF 용적(m³)","용적 차이(m³)","절대 차이(m³)","상대 편차(%)","비교 상태","비중 차이","비교 가능 여부","사유","PDF 구획 코드"]
    _title(ws,"비교 결과",[23,31,23,31,18,18,18,18,21,21,14,17,45,19],"차이 = PDF − Excel | 상대편차 = 차이 / Excel × 100 | 빈 숫자 셀: 비교값 없음")
    _header(ws,3,headers)
    matching = result.get("matching",{})
    ex,pdf = _records(result,"excel"),_records(result,"pdf")
    ux = {t.get("internal_id"):t for t in matching.get("unmatched_excel",[])}
    up = {t.get("internal_id"):t for t in matching.get("unmatched_pdf",[])}
    comparisons = result.get("comparison",{}).get("results",[])
    for row,c in enumerate(comparisons,4):
        e,p = c.get("excel_internal_id"),c.get("pdf_internal_id")
        st = c.get("status")
        et,pt = ex.get(e,{}),pdf.get(p,{})
        for col,val in enumerate([e,_first(et.get("name"),c.get("excel_tank_name"),ux.get(e,{}).get("name"),e),p,
                                  _first(pt.get("name"),c.get("pdf_tank_name"),up.get(p,{}).get("name"),p)],1):
            _put(ws,row,col,val)
        ev,pv = _first(c.get("cp_volume"),c.get("excel_volume")),_first(c.get("am_volume"),c.get("pdf_volume"))
        if st == "unmatched":
            ev = _first(ev,ux.get(e,{}).get("volume"))
            pv = _first(pv,up.get(p,{}).get("volume"))
        for col,val in enumerate([ev,pv,c.get("signed_diff"),c.get("abs_diff")],5): _num(ws,row,col,val)
        if c.get("rel_dev_uncalculable"):
            _put(ws,row,9,"계산 불가")
        else: _num(ws,row,9,c.get("rel_dev_pct"),pct=True)
        _put(ws,row,10,STATUS.get(st,"상태 확인 필요"))
        _put(ws,row,11,_flag(c.get("sg_difference")))
        _put(ws,row,12,_flag(c.get("is_comparable"),"가능","불가") if c.get("is_comparable") is not None else "확인 필요")
        _put(ws,row,13,c.get("comparable_reason") or "")
        _put(ws,row,14,pt.get("code"))
        _style_row(ws,row,len(headers),st,10,height=42)
    _table_end(ws,3,len(headers),3+len(comparisons),"C4")


def _write_unmatched(ws,result):
    _title(ws,"미매칭 및 중복 검토",[18,25,36,18,45,60],"중복 검토 후보는 중복 확정이 아니며 자동 삭제하지 않습니다.")
    matching = result.get("matching",{})
    headers = ["출처","내부 ID","명칭","용적(m³)","원본 파일","사유"]
    _header(ws,3,headers)
    row=4
    for source,key,doc in [("Excel","unmatched_excel","capacity_plan"),("PDF","unmatched_pdf","aveva_tankplan")]:
        for u in matching.get(key,[]):
            for col,val in enumerate([source,u.get("internal_id"),u.get("name"),None,result.get(doc,{}).get("file_name"),u.get("reason")],1): _put(ws,row,col,val)
            _num(ws,row,4,u.get("volume"))
            _style_row(ws,row,6,height=46)
            row+=1
    # 필터는 미매칭 표에만 적용하고 중복 후보 표는 별도로 둔다.
    _table_end(ws,3,6,row-1,"A4")
    row+=2
    _header(ws,row,["출처","내부 ID 목록","검토 사유","","",""])
    ws.merge_cells(start_row=row,start_column=3,end_row=row,end_column=6)
    for d in matching.get("duplicate_candidates",[]):
        row+=1
        ws.merge_cells(start_row=row,start_column=3,end_row=row,end_column=6)
        src = {"pdf":"PDF","excel":"Excel"}.get(d.get("source"),"미확인")
        _put(ws,row,1,src); _put(ws,row,2,", ".join(d.get("internal_ids",[]))); _put(ws,row,3,d.get("note"))
        _style_row(ws,row,6,height=62)


def _write_source(ws,result):
    ex,pdf = result.get("capacity_plan",{}),result.get("aveva_tankplan",{})
    _title(ws,"원본 출처",[35,48,20,18],"원본 파일과 구획 분류를 기준으로 추적합니다.")
    rows=[("기준 파일 (Excel)",ex.get("file_name")),("비교 파일 (PDF)",pdf.get("file_name")),
          ("Excel 시트 수",len(ex.get("sheets",[]))),("비교 기준","Excel 100% FULL 용적 / PDF 구획 용적"),
          ("용적 차이","PDF − Excel"),("상대편차 (%)","차이 / Excel × 100"),
          ("생성 일시 (KST)",datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S")),
          ("AI 검토 결과",result.get("engineering_review_notice", "현재 분석에 해당하는 AI 검토 결과가 포함되지 않았습니다."))]
    for row,(label,val) in enumerate(rows,3):
        _put(ws,row,1,label); _put(ws,row,2,val); _style_row(ws,row,4,height=30)
    row=12
    _header(ws,row,["PDF 분류 코드","분류 명칭","비중 (SG)","구획 수"])
    for cat in pdf.get("categories",[]):
        row+=1
        _put(ws,row,1,cat.get("code")); _put(ws,row,2,cat.get("name"))
        _num(ws,row,3,cat.get("sg")); _put(ws,row,4,_first(cat.get("compartment_count"),len(cat.get("compartments",[]))))
        _style_row(ws,row,4,height=28)
    row+=2
    _header(ws,row,["Excel 시트 명칭","원본 탱크 수","",""])
    for sheet in ex.get("sheets",[]):
        row+=1
        _put(ws,row,1,_first(sheet.get("sheet_name"),sheet.get("name"),"미확인"))
        _put(ws,row,2,len(sheet.get("tanks",[]))); _style_row(ws,row,4,height=28)
    ws.freeze_panes="A3"


def _write_ai_review(ws, result):
    review = result["engineering_review"]
    widths = [8, 19, 37, 16, 65, 50, 55]
    _title(ws, "AI 공학적 검토", widths, result["engineering_review_notice"])
    category = {"exceed_threshold": "기준 초과", "unmatched": "매칭 보류", "duplicate_suspect": "중복 검토 후보"}
    severity = {"high": "높음", "medium": "중간", "low": "낮음", "unknown": "미확인"}
    _header(ws, 3, ["번호", "분류", "검토 대상", "AI 검토 우선도(참고)", "검토 의견", "가능한 원인", "확인 절차"])
    def numbered(items):
        return "\n".join(f"{i}) {v}" for i,v in enumerate(items,1))
    for row, finding in enumerate(review["findings"], 4):
        values = [row-3, category.get(finding.get("category"), "검토 의견"),
                  finding.get("display_target"), severity.get(finding.get("severity_assessment"), "미확인"),
                  finding.get("explanation"), numbered(finding.get("possible_causes", [])),
                  numbered(finding.get("verification_steps", []))]
        for col,value in enumerate(values,1):
            _put(ws,row,col,value)
        # 한국어의 문자 폭과 명시적 줄바꿈을 고려해 충분한 행 높이를 확보한다.
        estimated = max(sum(max(1, math.ceil(len(line)/max(8, int(widths[col-1]*0.52))))
                            for line in str(values[col-1] or "").split("\n"))
                        for col in range(1,8))
        _style_row(ws,row,7,height=min(400,max(64,18*estimated+12)))
    last = 3+len(review["findings"])
    _table_end(ws,3,7,last,"C4")
    row=last+2
    for label,value in [("검토 요약",review.get("summary","")),
                        ("검토의 한계",numbered(review.get("limitations",[]))),
                        ("유의 사항","AI 검토 의견은 참고용이며 설계 오류, 안전성 및 규정 적합성을 확정하지 않습니다.")]:
        _put(ws,row,1,label)
        ws.merge_cells(start_row=row,start_column=2,end_row=row,end_column=7)
        _put(ws,row,2,value)
        _style_row(ws,row,7,height=min(400,max(42,18*(len(str(value))//100+str(value).count("\n")+2))))
        row+=1


def generate_excel_report(analysis_result: dict[str, Any]) -> bytes:
    wb=Workbook()
    ws=wb.active
    if ws is None: raise RuntimeError("분석 개요 시트 생성 실패")
    ws.title="분석 개요"
    _write_overview(ws,analysis_result)
    for name,writer in [("매칭 결과",_write_matching_result),("비교 결과",_write_comparison_result),("미매칭 및 중복",_write_unmatched),("원본 출처",_write_source)]:
        writer(wb.create_sheet(name),analysis_result)
    if (analysis_result.get("engineering_review") or {}).get("findings"):
        _write_ai_review(wb.create_sheet("AI 공학적 검토"),analysis_result)
    out=io.BytesIO(); wb.save(out); return out.getvalue()
