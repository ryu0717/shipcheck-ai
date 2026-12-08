"""규칙 기반 1차 매칭 모듈.

용적 및 용량 규모 범위를 모든 매칭 판단 근거에서 제거한다.
식별 정보(탱크 번호, 좌우현, 종류·용도, 약어 의미, 프레임, SG)만으로 매칭한다.
"""

from __future__ import annotations

import logging
import re
from decimal import Decimal
from typing import Any

from ..models import (
    MatchEvidence,
    MatchPair,
    ParsedTank,
    UnmatchedItem,
    ComparisonStatus,
)

logger = logging.getLogger(__name__)

# =============================================================================
# 약어 의미 사전 (식별 정보 해석용)
# =============================================================================

# 약어 → 의미 매핑 (식별 근거용, 확정적 의미가 아닐 수 있음)
ABBR_MEANINGS: dict[str, list[str]] = {
    "B.H.B.W": ["BILGE HOLDING BILGE WATER", "BILGE WATER"],
    "B.H.W": ["BILGE HOLDING WATER", "BILGE WATER"],
    "AP.B.W": ["AP.B.W", "BILGE WATER"],
    "BILGE.WELL": ["BILGE WELL", "BILGE WATER"],
    "BILGE_WELL": ["BILGE WELL", "BILGE WATER"],
    "BILGE.HOLDING.TK": ["BILGE HOLDING TANK", "BILGE HOLDING"],
    "B.H.TK": ["BILGE HOLDING TANK", "BILGE HOLDING"],
    "AP.T": ["AFTER PEAK TANK", "AP TANK"],
    "C.W.T": ["CLEAN WATER TANK", "FRESH WATER TANK", "FW TANK"],
    "F.W.TK": ["FRESH WATER TANK", "FW TANK"],
    "FWT": ["FRESH WATER TANK", "FW TANK"],
    "L.O.D.TK": ["L.O. DRAIN TANK", "L.O. DRAIN"],
    "M.E.L.O.S.T": ["M.E. L.O. SUMP TANK", "M.E. L.O. SUMP"],
    "M.E.L.O.SUM": ["M.E. L.O. SUMP TANK"],
    "SEWAGE": ["SEWAGE", "SEWAGE HOLD TANK"],
    "SLUDGE": ["SLUDGE", "SLUDGE TANK"],
    "L.TBN": ["L TBN", "LOW TOTAL BASE NUMBER"],
    "CYL.O": ["CYLINDER OIL", "CYL.O. OIL"],
    # CYL LUB OILSTOR 관련 (Excel "CYL LUB OILSTOR. TK" 대응)
    "CYL.LUB.OIL": ["CYLINDER LUBE OIL", "CYL LUB OIL"],
    "CYL.LUB.OILSTOR": ["CYLINDER LUBE OILSTOR TANK", "CYL LUB OILSTOR"],
    # STEERING GEAR ROOM
    "STEERING GEAR ROOM": ["STEERING GEAR ROOM"],
    "SGRM": ["STEERING GEAR ROOM"],
    # L.O. DRAIN TK (약어 변형)
    "L.O.DRAIN": ["L.O. DRAIN TANK", "L.O. DRAIN"],
    # M.E.L.O. SUMP. TK (약어 변형)
    "M.E.L.O.SUMP": ["M.E. L.O. SUMP TANK", "M/E L.O. SUMP"],
    "G/E.LUB": ["GE LUB OIL", "G/E LUBE OIL", "G/E LUB OILSTOR"],
    "G/E.LUB.O": ["G/E LUB OILSTOR", "G/E LUB OILSTOR TANK"],
    "G/E.LUB.SETT": ["GE LUB SETTLE TANK", "G/E LUB SETT"],
    "M/E.LUB": ["ME LUB OIL", "M/E LUBE OIL", "M/E LUB OILSTOR"],
    # OILSETT (Settling) vs OILSTOR (Storage) 구분
    "M/E.LUB.OILSETT": ["M/E LUB OIL SETTLE TANK", "SETTLE TANK"],
    # PDF 출력물 형식 (공백·마침표) 대응 약어
    "G.E.LUB": ["GE LUB OIL", "G/E LUBE OIL", "G/E LUB OILSTOR"],
    "G.E.LUB.O": ["G/E LUB OILSTOR", "G/E LUB OILSTOR TANK"],
    "M/E.L.O.SETT": ["ME L.O. SETTLE TANK", "M/E L.O. SETT", "SETTLE TANK"],
    "FP.B.W": ["FP.B.W", "FP BW"],
    "FP.VOID": ["FP VOID"],
    "FP.TK": ["FP TANK"],
    "SLOP": ["SLOP TANK", "SLOP"],
    "VOID": ["VOID SPACE", "VOID"],
    "LNG": ["LNG TANK", "LNG"],
    "CARGO": ["CARGO OIL TANK", "CARGO OIL"],
    "MGO": ["MGO", "MGO STOR", "MARINE GAS OIL"],
    "LFO": ["LFO", "LFO STOR", "LIGHT FUEL OIL"],
}


def _normalize_tank_number(name: str) -> int | None:
    """탱크 번호 정규화. NO.1 → 1, C1P → 1 등."""
    if not name:
        return None
    name_upper = name.upper()

    # NO.1, NO. 1, NO1 패턴
    m = re.search(r"NO\.?\s*([0-9]+)", name_upper)
    if m:
        return int(m.group(1))

    # C1P, C1S, W1P, W1S 등 알파벳+숫자 패턴
    m = re.search(r"^([A-Z]+)([0-9]+)", name_upper)
    if m:
        return int(m.group(2))

    # MGOTKP, MGOTKS 등 (뒤에 P/S가 붙는 경우)
    m = re.search(r"^(MGOTK)([PS])$", name_upper)
    if m:
        return 1  # MGOTK는 기본적으로 1번

    return None


def _parse_side_from_name(name: str) -> str | None:
    """명칭에서 좌우현 판별. 둘 다 없으면 None."""
    name_upper = name.upper()
    
    # 명확한 좌우현 표기
    if "PORT" in name_upper and "STBD" not in name_upper:
        return "PORT"
    if "STBD" in name_upper and "PORT" not in name_upper:
        return "STBD"
    
    # (P)/(S) 표기
    if re.search(r"\(P\s*\)", name_upper) or name_upper.endswith("(P"):
        return "PORT"
    if re.search(r"\(S\s*\)", name_upper) or name_upper.endswith("(S"):
        return "STBD"
    
    # 약어 .P/.S 표기 (예: "SLOP.T.P", "F.W.TK(P)")
    if re.search(r'[\\.\s]P[\s\.\)]', name_upper) or re.search(r'\.P\s*$', name_upper):
        if not re.search(r'[\\.\s]S[\s\.\)]', name_upper) and not re.search(r'\.S\s*$', name_upper):
            return "PORT"
    if re.search(r'[\\.\s]S[\s\.\)]', name_upper) or re.search(r'\.S\s*$', name_upper):
        if not re.search(r'[\\.\s]P[\s\.\)]', name_upper) and not re.search(r'\.P\s*$', name_upper):
            return "STBD"
    
    # P/S 단독 표기
    has_port = "(P)" in name_upper or " PORT" in name_upper or re.search(r"\(P\s*$\)", name_upper)
    has_stbd = "(S)" in name_upper or " STBD" in name_upper or re.search(r"\(S\s*$\)", name_upper)

    if has_port and not has_stbd:
        return "PORT"
    if has_stbd and not has_port:
        return "STBD"
    if has_port and has_stbd:
        # 둘 다 있으면 기본적으로 PORT 우선 (명시적 PORT 있다면)
        if " PORT" in name_upper or "(P)" in name_upper:
            return "PORT"
        return "STBD"
    return None  # 둘 다 없음 → None (일치 근거로 사용 안 함)


def _get_abbreviation_meanings(name: str) -> list[str] | None:
    """약어의 의미 후보 반환. 모르면 None.

    여러 약어가 매칭되면 가장 긴(약어 가장 구체적인) 약어의 의미를 반환한다.
    PDF 출력물 형식(공백·마침표)에 대응하기 위해 여러 정규화 형태를 시도한다.
    """
    name_upper = name.upper()
    
    # M.E → M/E, G.E → G/E 정규화 (PDF 출력물 형식 차이)
    name_upper_normalized = name_upper.replace('M.E', 'M/E').replace('G.E', 'G/E')
    
    # 기본 정규화: 공백·마침표를 구분자로 표준화
    parts = [p for p in re.split(r'[\s.]+', name_upper_normalized) if p]
    name_standardized = '.'.join(parts)
    
    # 점 붙은 약어 처리: 대문자 사이의 점 제거 (L.F.O → LFO, G.E → GE, M.E.L.O. → M/ELO)
    name_compressed = re.sub(r'(?<=[A-Z])\.', '', name_upper_normalized)
    # 공백도 제거: "L.F.O. TK" → "LFO TK"
    name_no_space = re.sub(r'\s+', '', name_compressed).strip()
    
    # 매칭된 약어 수집 (여러 형태 시도)
    matched_abbrs: list[tuple[str, list[str]]] = []
    for abbr, meanings in ABBR_MEANINGS.items():
        # 약어가 원본, 표준화, 압축 형태 중 하나에 포함되는지 확인
        if (abbr in name_upper_normalized or 
            abbr in name_standardized or 
            abbr in name_compressed or
            abbr in name_no_space):
            matched_abbrs.append((abbr, meanings))
        else:
            # 점 및 슬래시 제거 버전으로도 시도 (M.E.L.O.SUMP → MELOSUMP, M/E.L.O.SUMP → MELOSUMP)
            abbr_no_sep = abbr.replace('.', '').replace('/', '')
            name_no_sep = name_no_space.replace('/', '')
            if (abbr_no_sep in name_compressed or
                abbr_no_sep in name_no_space or
                abbr_no_sep in name_no_sep or
                name_no_sep.startswith(abbr_no_sep)):
                matched_abbrs.append((abbr, meanings))
    
    if not matched_abbrs:
        return None
    
    # 가장 긴 약어(더 구체적인) 선택
    matched_abbrs.sort(key=lambda x: len(x[0]), reverse=True)
    return matched_abbrs[0][1]


def _check_abbreviation_match(name1: str, name2: str) -> bool | None:
    """
    두 탱크명의 약어 의미 호환성 확인.
    - 의미가 호환되면 True
    - 둘 다 약어 의미가 없거나 의미 판단이 불확실하면 None (근거로 사용 안 함)
    """
    meanings1 = _get_abbreviation_meanings(name1)
    meanings2 = _get_abbreviation_meanings(name2)

    if meanings1 is None and meanings2 is None:
        return None  # 둘 다 약어 의미 불명확 → 근거 사용 안 함

    if meanings1 is None or meanings2 is None:
        # 한쪽만 약어 의미 있음 → 약어 일치 근거 불확실
        return None

    # 둘 다 약어 의미 있음 → 의미 집합의 교집합 확인
    set1 = set(m.upper() for m in meanings1)
    set2 = set(m.upper() for m in meanings2)
    
    # OILSTOR ↔ OILSETT 충돌 감지 (저장탱크 vs 세틀링탱크)
    # 한쪽은 OILSTOR, 다른 쪽은 OILSETT를 포함하면 서로 다른 용도 → 불일치
    has_oilstor1 = any("OILSTOR" in m for m in set1)
    has_oilsett1 = any("OILSETT" in m for m in set1)
    has_oilstor2 = any("OILSTOR" in m for m in set2)
    has_oilsett2 = any("OILSETT" in m for m in set2)
    
    if (has_oilstor1 and has_oilsett2) or (has_oilsett1 and has_oilstor2):
        return False  # OILSTOR와 OILSETT 충돌 → 다른 구획
    
    # 공통 의미가 하나라도 있으면 True
    common = set1 & set2
    if common:
        return True

    # 의미가 다르지만 둘 다 약어 의미가 명확한 경우 → 약어 불일치
    return False


def _check_abbreviation_match_with_code(
    pdf_name: str, pdf_code: str | None, excel_name: str
) -> bool | None:
    """
    PDF 이름·코드와 Excel 이름의 약어 의미 호환성 확인.
    - PDF 코드에도 약어 의미가 있을 수 있으므로 함께 확인
    - PDF 이름+코드 어느 한쪽과 Excel 이름 간 약어 호환성 확인
    - 명확 불일치 시 False, 불확실 시 None, 호환 시 True
    """
    excel_meanings = _get_abbreviation_meanings(excel_name)
    
    if excel_meanings is None:
        return None  # Excel 약어 의미 불명확
    
    # PDF 이름 약어 확인
    pdf_name_meanings = _get_abbreviation_meanings(pdf_name)
    if pdf_name_meanings is not None:
        result = _check_two_meanings(pdf_name_meanings, excel_meanings)
        if result is not None:
            return result
    
    # PDF 코드 약어 확인 (코드가 있고 이름이 약어 의미가 없는 경우)
    if pdf_code and pdf_name_meanings is None:
        # 코드에서 약어 추출 (예: "AP.B.W.P" → "AP.B.W")
        code_abbr = _extract_code_abbr(pdf_code)
        if code_abbr:
            code_meanings = _get_abbreviation_meanings(code_abbr)
            if code_meanings is not None:
                result = _check_two_meanings(code_meanings, excel_meanings)
                if result is not None:
                    return result
    
    # 양쪽 모두 약어 의미 불명확 또는 판단 불가
    return None


def _check_two_meanings(meanings1: list[str], meanings2: list[str]) -> bool | None:
    """두 약어 의미 목록 간 호환성 확인."""
    set1 = set(m.upper() for m in meanings1)
    set2 = set(m.upper() for m in meanings2)
    
    # OILSTOR ↔ OILSETT 충돌 감지
    has_oilstor1 = any("OILSTOR" in m for m in set1)
    has_oilsett1 = any("OILSETT" in m for m in set1)
    has_oilstor2 = any("OILSTOR" in m for m in set2)
    has_oilsett2 = any("OILSETT" in m for m in set2)
    
    if (has_oilstor1 and has_oilsett2) or (has_oilsett1 and has_oilstor2):
        return False
    
    common = set1 & set2
    if common:
        return True
    
    return None


def _extract_code_abbr(code: str) -> str | None:
    """
    구획 코드에서 약어 추출.
    예: "AP.B.W.P" → "AP.B.W", "B.H.B.W(P)" → "B.H.B.W"
    마지막 토큰(P/S 등 좌우현)은 제외하고 앞부분 반환.
    """
    # 코드와 괄호 분리
    code_clean = re.sub(r'[\(\)]', '', code)
    parts = [p for p in re.split(r'[\s.\/]+', code_clean) if p]
    
    if len(parts) >= 2:
        # 마지막 부분이 좌우현 표시(P/S 등)이면 제외
        last = parts[-1].upper()
        if last in ('P', 'S', 'PORT', 'STBD', 'L', 'R'):
            return '.'.join(parts[:-1])
        # 마지막 부분이 번호면 제외
        if len(last) <= 2 and last.isdigit():
            return '.'.join(parts[:-1])
    
    return '.'.join(parts) if parts else None


def _check_sg_match(sg1: Decimal | None, sg2: Decimal | None) -> bool | None:
    """
    SG 일치 여부.
    - 둘 다 SG가 있고 일치하면 True
    - 둘 중 하나라도 SG가 없으면 None (근거로 사용 안 함)
    - SG가 같다고 동일 탱크를 확정하지 않음 (단지 근거 중 하나)
    """
    if sg1 is None or sg2 is None:
        return None
    try:
        return sg1 == sg2
    except Exception:
        return None


def _check_category_match(cat1: str | None, cat2: str | None) -> bool | None:
    """
    종류·용도 일치 여부.
    - 둘 다 종류가 있고 같으면 True
    - 둘 중 하나라도 없으면 None
    - 종류가 같다고 동일 탱크를 확정하지 않음 (근거 중 하나)
    """
    if cat1 is None or cat2 is None:
        return None
    return cat1.upper() == cat2.upper()


def _check_frame_range_match(
    fr1: Any,
    fr2: Any,
) -> bool | None:
    """
    프레임 범위 유사성.
    - 양쪽 모두 프레임 범위가 있고 범위가 겹치거나 유사하면 True
    - 한쪽이라도 없으면 None
    - 프레임 범위 일치가 동일 탱크 확정의 단독 근거는 아님
    """
    if fr1 is None or fr2 is None:
        return None
    if not hasattr(fr1, 'from_frame') or not hasattr(fr2, 'from_frame'):
        return None

    f1_from = getattr(fr1, 'from_frame')
    f1_to = getattr(fr1, 'to_frame')
    f2_from = getattr(fr2, 'from_frame')
    f2_to = getattr(fr2, 'to_frame')

    if f1_from is None or f1_to is None or f2_from is None or f2_to is None:
        return None

    # 범위 겹침 확인
    overlap_start = max(f1_from, f2_from)
    overlap_end = min(f1_to, f2_to)
    if overlap_start <= overlap_end:
        return True

    return False


def _compartment_code_tokens_match(code: str, name: str) -> bool:
    """
    구획 코드가 탱크 이름과 의미 있게 일치하는지 토큰 기반으로 확인.
    
    - 코드 토큰을 "." 기준으로 분리 (괄호도 구분자로 처리)
    - 이름 토큰을 "."와 공백, 괄호 기준으로 분리
    - 코드 각 토큰이 이름 토큰 중 하나, 또는 연속된 이름 토큰들의 합산과 일치해야 함
    - 코드 토큰이 이름 토큰 조합에 포함될 때, 결합된 이름 토큰이 코드 토큰으로 시작해야 함 (우연 방지)
    - 코드의 모든 토큰이 매칭되어야 함
    - 1글자 코드는 이름 토큰이 허용된 확장(TK, OIL 등)일 때만 매칭
    - 이름에 매칭되지 않은 추가 토큰이 있으면, 그 토큰이 허용 가능한 유형 표시(TK, P, S 등)여야 함
    """
    # 코드 토큰 ↔ 허용 확장 이름 토큰 매핑
    # 1글자 코드가 특정 이름 토큰으로만 확장되도록 제한
    CODE_TOKEN_EXTENSIONS: dict[str, frozenset[str]] = {
        # T: TANK의 약어 → TK, TANK 등으로만 확장
        "T": frozenset({"TK", "TANK"}),
        # P: PORT의 약어 → P, PORT 등으로만 확장
        "P": frozenset({"P", "PORT"}),
        # S: STARBOARD의 약어 → S, STBD, STARBOARD 등으로만 확장
        "S": frozenset({"S", "STBD", "STARBOARD"}),
        # O: OIL의 약어 → OIL, OILSTOR, OILSETT 등으로만 확장
        "O": frozenset({"OIL", "OILSTOR", "OILSETT"}),
        # L: LUBRICANT/LUBE의 약어 → LUB, LUBE 등으로만 확장
        "L": frozenset({"LUB", "LUBE"}),
        # B: BILGE의 약어 → BILGE, BILGEHOLDING 등으로만 확장
        "B": frozenset({"BILGE", "BILGEHOLDING"}),
        # C: CYLINDER의 약어 → CYL, CYLINDER 등으로만 확장
        "C": frozenset({"CYL", "CYLINDER"}),
        # M: MAIN의 약어 (M/E) → M/E 등으로만 확장
        "M": frozenset({"M/E", "MAIN"}),
        # F: FRESH/FOAM의 약어 → FOAM, FRESH 등으로만 확장
        "F": frozenset({"FOAM", "FRESH"}),
        # E: ELECTRIC/ENG의 약어 → EL, ENGINE 등으로만 확장
        "E": frozenset({"EL", "ENGINE"}),
    }
    
    # 허용 가능한 추가 토큰 (구획 유형 표시, 1-2글자)
    APPROVED_EXTRA_TOKENS = frozenset({
        "TK", "P", "S", "B", "L", "M", "C", "A", "D", "R", "V",
    })
    
    code_upper = code.upper()
    name_upper = name.upper()
    
    # 코드 토큰화 (점 기준, 연속 중복 제거)
    raw_code_tokens = [t for t in code_upper.split('.') if t]
    code_tokens: list[str] = []
    for t in raw_code_tokens:
        if not code_tokens or t != code_tokens[-1]:
            code_tokens.append(t)
    
    # 이름 토큰화 (점, 공백, 괄호, 대문자-소문자 경계 기준)
    # 원본 대소문자를 유지하여 분할한 후, 각 토큰을 대문자로 변환
    name_tokens = [t.upper() for t in re.split(r'[.\s()]+|(?<=[A-Z])(?=[A-Z][a-z])', name) if t]
    
    if not code_tokens or not name_tokens:
        return False
    
    matched_name_indices: set[int] = set()
    for ci, ct in enumerate(code_tokens):
        found = False
        best_match_len = 0
        best_match_indices: set[int] = set()
        
        # 코드 토큰에 대해, 이름 토큰들의 연속된 조합이 일치하는지 확인
        for ni in range(len(name_tokens)):
            if ni in matched_name_indices:
                continue
            for nj in range(ni, len(name_tokens)):
                if any(idx in matched_name_indices for idx in range(ni, nj + 1)):
                    continue
                combined = ''.join(name_tokens[ni:nj + 1])
                
                # 정확한 일치
                if ct == combined:
                    span = set(range(ni, nj + 1))
                    if not found or len(span) < len(best_match_indices):
                        best_match_indices = span
                        best_match_len = len(span)
                        found = True
                    break  # 더 긴 조합 확인 불필요 (정확 일치)
                
                # 코드 토큰이 이름 토큰 조합에 포함되고, 결합된 이름 토큰이 코드 토큰으로 시작
                # (우연의 부분 문자열 매칭 방지)
                if ct in combined and combined.startswith(ct):
                    # 1글자 코드: 확장된 이름 토큰이 허용된 확장 목록에 있어야 함
                    if len(ct) == 1:
                        # 단일 name_token 또는 결합의 첫 토큰이 허용 확장인지 확인
                        first_token = name_tokens[ni]
                        if first_token not in CODE_TOKEN_EXTENSIONS.get(ct, frozenset()):
                            continue  # 이 name_token은 이 코드의 허용 확장이 아님
                    span = set(range(ni, nj + 1))
                    if not found or len(span) < len(best_match_indices):
                        best_match_indices = span
                        best_match_len = len(span)
                        found = True
                    # 더 긴 조합 확인 (더 많은 name_tokens를 매칭할 수 있지만, 짧은 것이 우선)
        
        if found:
            matched_name_indices.update(best_match_indices)
        else:
            return False
    
    # 코드의 모든 토큰이 매칭되어야 함
    if len(matched_name_indices) < len(code_tokens):
        return False
    
    # 이름에 매칭되지 않은 추가 토큰이 있는지 확인
    unmatched = set(range(len(name_tokens))) - matched_name_indices
    if not unmatched:
        return True
    
    # 추가 토큰이 허용 가능한 유형 표시인지 확인
    for idx in unmatched:
        if name_tokens[idx] not in APPROVED_EXTRA_TOKENS:
            return False
    
    return True


def _generate_evidence(
    pdf_tank: ParsedTank,
    excel_tank: ParsedTank,
) -> list[MatchEvidence]:
    """두 탱크 간 식별 정보 일치 근거 생성."""
    evidence: list[MatchEvidence] = []

    # 1. 탱크 번호
    pdf_no = _normalize_tank_number(pdf_tank.name)
    excel_no = _normalize_tank_number(excel_tank.name)
    if pdf_no is not None and excel_no is not None:
        if pdf_no == excel_no:
            evidence.append(MatchEvidence(
                evidence_type="tank_number",
                description=f"탱크 번호 일치: NO.{pdf_no}",
                is_bidirectional=True,
            ))
        else:
            # 탱크 번호가 다르면 충돌
            return []  # 충돌 → 매칭 금지

    # 2. 좌우현
    pdf_side = pdf_tank.side
    excel_side = excel_tank.side
    if pdf_side is not None and excel_side is not None:
        if pdf_side != excel_side:
            # 명확한 충돌: 좌우현이 다름 → 매칭 금지
            return []
        else:
            evidence.append(MatchEvidence(
                evidence_type="side",
                description=f"좌우현 일치: {pdf_side}",
                is_bidirectional=True,
            ))
    # 둘 중 하나라도 None이면 근거 사용 안 함 (일치/불일치 판단 안 함)

    # 3. 약어 의미 (PDF 이름·코드, Excel 이름)
    abbr_match = _check_abbreviation_match_with_code(
        pdf_tank.name, pdf_tank.code, excel_tank.name
    )
    
    # Excel 약어 의미 먼저 추출 (충돌 검사에 필요)
    excel_meanings = _get_abbreviation_meanings(excel_tank.name)
    
    # 코드_abbr과 Excel 의미 간 직접 충돌 검사 (PDF 이름에 약어 의미가 있어도 코드_abbr은 별도 의미 가질 수 있음)
    direct_conflict = False
    if pdf_tank.code and excel_meanings is not None:
        code_abbr = _extract_code_abbr(pdf_tank.code)
        if code_abbr:
            code_meanings = _get_abbreviation_meanings(code_abbr)
            if code_meanings:
                code_set = set(m.upper() for m in code_meanings)
                excel_set = set(m.upper() for m in excel_meanings)
                # OILSTOR/OILSETT 충돌 검사 (Storage vs Settling은 실제 충돌)
                has_oilstor_code = any("OILSTOR" in m for m in code_set)
                has_oilstor_excel = any("OILSTOR" in m for m in excel_set)
                has_oilsett_code = any("OILSETT" in m for m in code_set)
                has_oilsett_excel = any("OILSETT" in m for m in excel_set)
                if (has_oilstor_code and has_oilsett_excel) or (has_oilsett_code and has_oilstor_excel):
                    direct_conflict = True
                # NOTE: "OIL" vs "LUBE OILSTOR"는 충돌이 아님 - Cylinder Oil은 윤활유이며
                # 짧은 표현과 긴 표현의 차이일 뿐 실제 용도 충돌이 아님
                # 따라서 이 경우는 direct_conflict로 처리하지 않음
    
    if abbr_match is True and not direct_conflict:
        pdf_meanings = _get_abbreviation_meanings(pdf_tank.name)
        if pdf_meanings is None and pdf_tank.code:
            code_abbr = _extract_code_abbr(pdf_tank.code)
            if code_abbr:
                pdf_meanings = _get_abbreviation_meanings(code_abbr)
        if pdf_meanings and excel_meanings:
            common = set(m.upper() for m in pdf_meanings) & set(m.upper() for m in excel_meanings)
            evidence.append(MatchEvidence(
                evidence_type="abbreviation",
                description=f"약어 의미 호환: 공통 의미 {', '.join(sorted(common)) if common else '(추정)'}",
                is_bidirectional=True,
            ))
    elif abbr_match is False or direct_conflict:
        # 약어 불일치 또는 직접 충돌 → 추가 증거 생성 안 함 (매칭 가능성 차단)
        pass

    # 3.5. 구획 코드 기반 매칭
    # PDF 구획 코드가 Excel 탱크 이름에 포함되면 추가 근거
    if pdf_tank.code:
        code_upper = pdf_tank.code.upper()
        excel_name_upper = excel_tank.name.upper()
        
        # 점, 공백, 괄호 모두 제거한 버전 생성
        def strip_separators(s: str) -> str:
            return re.sub(r'[.\s()]+', '', s)
        
        code_stripped = strip_separators(code_upper)
        name_stripped = strip_separators(excel_name_upper)
        
        # 1. 전체 코드 포함 확인 (가장 강력한 매칭)
        if code_stripped in name_stripped:
            # 추가 검증: 코드 토큰이 이름 토큰에 모두 매칭되고, 이름에 불필요한 추가 토큰이 없는지 확인
            if _compartment_code_tokens_match(code_upper, excel_name_upper):
                evidence.append(MatchEvidence(
                    evidence_type="compartment_code",
                    description=f"구획 코드 일치: PDF code '{pdf_tank.code}'(정제:'{code_stripped}')가 Excel 명칭에 포함",
                    is_bidirectional=True,
                ))
        # 2. 점이 있는 경우, 토큰 기반 접두어 비교
        elif '.' in code_upper:
            if _compartment_code_tokens_match(code_upper, excel_name_upper):
                evidence.append(MatchEvidence(
                    evidence_type="compartment_code",
                    description=f"구획 코드 일치: PDF code '{pdf_tank.code}' 토큰이 Excel 명칭과 일치",
                    is_bidirectional=True,
                ))

    # 4. 종류·용도
    cat_match = _check_category_match(pdf_tank.category, excel_tank.category)
    if cat_match is True:
        evidence.append(MatchEvidence(
            evidence_type="category",
            description=f"종류·용도 일치: {pdf_tank.category}",
            is_bidirectional=False,  # 종류는 같지만 다른 탱크일 수도 있음
        ))

    # 4.5. TCG/VCG 좌표 일치 (보조 근거, LCG 오프셋 고려)
    # TCG/VCG가 일치(또는 미세 차이)하면 동일 위치 후보, LCG는 체계적 오프셋 가능
    # TCG/VCG는 0.5m 이내 차이를 동일 위치로 간주 (측정 오차/좌표계 차이)
    tcg_tolerance = Decimal("0.5")
    vcg_tolerance = Decimal("0.5")
    if (pdf_tank.tcg is not None and excel_tank.tcg is not None):
        tcg_diff = abs(pdf_tank.tcg - excel_tank.tcg)
        if tcg_diff <= tcg_tolerance:
            evidence.append(MatchEvidence(
                evidence_type="tcg",
                description=f"TCG 근사 일치: PDF {pdf_tank.tcg}, Excel {excel_tank.tcg} (차이 {tcg_diff})",
                is_bidirectional=True,
            ))
    if (pdf_tank.vcg is not None and excel_tank.vcg is not None):
        vcg_diff = abs(pdf_tank.vcg - excel_tank.vcg)
        if vcg_diff <= vcg_tolerance:
            evidence.append(MatchEvidence(
                evidence_type="vcg",
                description=f"VCG 근사 일치: PDF {pdf_tank.vcg}, Excel {excel_tank.vcg} (차이 {vcg_diff})",
                is_bidirectional=True,
            ))

    # 5. 프레임 범위
    frame_match = _check_frame_range_match(pdf_tank.frame_range, excel_tank.frame_range)
    if frame_match is True:
        evidence.append(MatchEvidence(
            evidence_type="frame_range",
            description="프레임 범위 겹침",
            is_bidirectional=True,
        ))

    # 6. SG
    sg_match = _check_sg_match(pdf_tank.sg, excel_tank.sg)
    if sg_match is True:
        evidence.append(MatchEvidence(
            evidence_type="sg",
            description=f"SG 일치: {pdf_tank.sg}",
            is_bidirectional=False,  # SG 같다고 동일 탱크 확정 안 함
        ))

    return evidence


def _has_strong_identification(evidence: list[MatchEvidence]) -> bool:
    """
    매칭에 충분한 강한 식별 근거가 있는지 확인.
    - tank_number, compartment_code, abbreviation, frame_range 중 하나 이상 → 강한 근거
    - side는 단독으로는 충분하지 않음 (compartment_code나 abbreviation과 함께 있어야 함)
    - category, sg, tcg, vcg는 보조 근거 (위치/물성 유사성만으로는 확정 불가)
    - 좌표(TCG/VCG)는 기준점/좌표계가 확인되지 않으면 확정 근거로 사용할 수 없음
    """
    strong_types = {"tank_number", "compartment_code", "abbreviation", "frame_range"}
    has_strong = any(ev.evidence_type in strong_types for ev in evidence)
    
    # side만 있고 다른 강한 근거가 없으면 불충분
    if not has_strong:
        return False
    
    return True


def rule_match(
    pdf_tank: ParsedTank,
    excel_tank: ParsedTank,
) -> MatchPair | None:
    """
    두 탱크 간 규칙 기반 매칭 시도.

    반환: 매칭 성공 시 MatchPair, 실패 시 None.
    - 용적/용량 규모는 매칭 판단에서 제외됨
    - 명확한 충돌(탱크 번호 상이, 좌우현 상이)이 있으면 None 반환
    - 식별 정보 근거가 전혀 없으면 None 반환
    - 근거는 생성되지만, 매칭 확정은 오케스트레이터에서 양방향 검증 후 결정
    """
    # 1. 충돌 확인 (명시적 식별 정보)
    pdf_no = _normalize_tank_number(pdf_tank.name)
    excel_no = _normalize_tank_number(excel_tank.name)
    if pdf_no is not None and excel_no is not None and pdf_no != excel_no:
        logger.debug(f"탱크 번호 충돌: PDF NO.{pdf_no} vs Excel NO.{excel_no} → 매칭 금지")
        return None

    pdf_side = pdf_tank.side
    excel_side = excel_tank.side
    if pdf_side is not None and excel_side is not None and pdf_side != excel_side:
        logger.debug(f"좌우현 충돌: PDF {pdf_side} vs Excel {excel_side} → 매칭 금지")
        return None

    # 3. 약어 의미 불일치 확인 (약어가 명확 불일치하면 충돌로 처리)
    # PDF 코드와 이름, Excel 이름 모두에서 약어 의미 확인
    abbr_match = _check_abbreviation_match_with_code(
        pdf_tank.name, pdf_tank.code, excel_tank.name
    )
    if abbr_match is False:
        # 약어 의미가 명확히 불일치 → 충돌로 처리 (매칭 금지)
        logger.debug(
            f"약어 의미 불일치: PDF '{pdf_tank.name}'(code={pdf_tank.code}) "
            f"vs Excel '{excel_tank.name}' → 매칭 금지"
        )
        return None

    # 4. 식별 정보 근거 생성
    evidence = _generate_evidence(pdf_tank, excel_tank)
    if not evidence:
        # 근거가 전혀 없으면 매칭 불가
        return None

    # 강한 식별 근거(탱크번호, 구획코드, 약어, 프레임)가 최소 1개 있어야 함
    # side는 단독으로는 충분하지 않음 (compartment_code나 abbreviation과 함께 있어야 함)
    # SG 등 약한 근거만으로는 매칭 후보 생성하지 않음 → Solar Pro 4 의미 분석 대상
    if not _has_strong_identification(evidence):
        return None

    # 3. 양방향 후보 관계 확인 (간단히: 각 탱크의 다른 후보도 확인)
    # 이 단계에서 양방향 검증은 오케스트레이터에서 전체 컨텍스트와 함께 수행
    # 여기서는 기본 매칭 후보만 생성

    # 4. 매칭 쌍 생성 (확정은 오케스트레이터에서)
    has_conflict = False  # 규칙 기반 단계에서 충돌 없음

    return MatchPair(
        pdf_internal_id=pdf_tank.internal_id,
        excel_internal_id=excel_tank.internal_id,
        pdf_tank=pdf_tank,
        excel_tank=excel_tank,
        match_method="rule",
        confidence="medium",  # 규칙 기반만으론 "높음" 아님 (양방향 검증 필요)
        evidence=evidence,
        has_conflict=has_conflict,
        bidirectional_verified=False,  # 오케스트레이터에서 설정
        multiple_candidates=False,     # 오케스트레이터에서 설정
        user_confirmed=False,
    )
