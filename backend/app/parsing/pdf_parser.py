"""PDF 일반화 파싱 모듈 (pypdf 사용) — v2.

페이지 간 Category 유지, 열 구성 일반화, Weight 없는 행 처리 포함.
"""

from __future__ import annotations

import logging
import re
import io
from decimal import Decimal, InvalidOperation
from typing import Any

from pypdf import PdfReader

from ..models import (
    ParsedTank,
    TankSourceInfo,
    PDFCategoryInfo,
)

logger = logging.getLogger(__name__)

# =============================================================================
# 정규식 패턴
# =============================================================================

# Category 헤더: "Category CODE - NAME (..." 또는 "Category CODE - NAME"
# SG/충전율 정보가 없는 Category(VOID SPACE, L.O Drain Tank 등)도 처리해야 함
CATEGORY_HEADER_RE = re.compile(
    r"Category\s+"
    r"(?P<code_part>[A-Z0-9_.\-]+)\s*-\s*"
    r"(?P<name_part>.+?)\s*"
    r"(?:\(|$)",  # "(" 앞 또는 문자열 끝에서 매칭 종료
    re.IGNORECASE,
)

# Total 행 (현재 Category 종료)
TOTAL_RE = re.compile(r"^\s*Total\s+[0-9]", re.IGNORECASE)

# Mainhull Envelope (무시)
MAINHULL_RE = re.compile(r"REAL_A\s*:", re.IGNORECASE)

# 구획 코드 행: "CODE :"
COMP_CODE_RE = re.compile(
    r"^(?P<code>[A-Z0-9_.\-/]+)\s*:\s*",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# 열 헤더 파서
# ---------------------------------------------------------------------------

def _parse_header_columns(header_lines: list[str]) -> dict[str, int]:
    """
    헤더 행들로부터 열 구성 파악.

    반환: {대문자 열이름: 순서(0-based)}
    예: {"VOLUME": 0, "WEIGHT": 1, "LCG": 2, "TCG": 3, "VCG": 4, "IT": 5}
    Weight/IT가 없으면 해당 키 없음.
    """
    columns: dict[str, int] = {}
    idx = 0

    for line in header_lines:
        up = line.upper()
        for col in ("VOLUME", "WEIGHT", "LCG", "TCG", "VCG", "IT"):
            if col in up and col not in columns:
                columns[col] = idx
                idx += 1

    return columns


def _detect_header_lines(
    lines: list[str],
    start_idx: int,
    category_code: str,
) -> tuple[list[str], int]:
    """
    Category 시작 직후 헤더 행들을 수집.

    반환: (헤더행 목록, 헤더 끝 다음 인덱스)
    """
    headers: list[str] = []
    i = start_idx

    while i < len(lines):
        stripped = lines[i].strip()

        if not stripped:
            i += 1
            continue

        # Category 헤더 재등장 → 헤더 수집 종료 (이전 Category)
        if CATEGORY_HEADER_RE.search(stripped):
            break

        # Total 행 → 헤더 수집 종료
        if TOTAL_RE.match(stripped):
            break

        # 열 이름 포함 행 → 헤더로 수집
        up = stripped.upper()
        if any(kw in up for kw in ("VOLUME", "WEIGHT", "LCG", "TCG", "VCG", "IT")):
            headers.append(stripped)
            i += 1
            continue

        # 첫 데이터 행(코드:) 등장 → 헤더 수집 종료
        if COMP_CODE_RE.match(stripped):
            break

        # 그 외 줄(Compartment 라벨 등)은 스킵하고 계속
        i += 1

    return headers, i


# ---------------------------------------------------------------------------
# 데이터 행 숫자 추출
# ---------------------------------------------------------------------------

def _extract_data_numbers(text: str, columns: dict[str, int]) -> tuple[list[Decimal | None], str]:
    """
    데이터 행 텍스트에서 열 구성에 맞춰 숫자 추출.
    이름이 여러 줄에 걸쳐 있는 경우에도, 코드+이름 부분 제거 후
    소수점 있는 첫 숫자부터 데이터로 인식한다.
    (예: "NO.1 WATER BALLAST TANK PORT  2469.988..." → "NO.1"의 1은 소수점이 없어 무시)
    
    반환: (숫자 리스트, 정제된 이름)
    """
    # 코드+이름 부분 제거
    code_m = COMP_CODE_RE.match(text)
    if code_m:
        text = text[code_m.end():]
    
    text = text.strip()
    
    # 소수점 있는 첫 숫자 위치 찾기 (이름의 정수 숫자는 제외)
    first_num = re.search(r"\d+\.\d+", text)
    if not first_num:
        return [None] * len(columns), text
    
    # 이름 부분: 첫 숫자 이전까지의 텍스트 (정제)
    name_part = text[:first_num.start()].strip()
    # 숫자로만 구성된 trailing 정리
    name_part = re.sub(r'\s+$', '', name_part)
    
    text = text[first_num.start():]
    
    # 모든 숫자 추출
    raw_numbers: list[Decimal | None] = []
    for m in re.finditer(r"[-]?\d+\.?\d*", text):
        try:
            raw_numbers.append(Decimal(m.group()))
        except (InvalidOperation, ValueError):
            raw_numbers.append(None)
    
    # 열 구성에 따라 매핑
    result: list[Decimal | None] = [None] * len(columns)
    for col_name, col_idx in columns.items():
        if col_idx < len(raw_numbers):
            result[col_idx] = raw_numbers[col_idx]
    
    return result, name_part


# ---------------------------------------------------------------------------
# 구획 생성
# ---------------------------------------------------------------------------

def _make_compartment(
    code: str,
    name: str,
    numbers: list[Decimal | None],
    columns: dict[str, int],
    category: PDFCategoryInfo,
    comp_counters: dict[str, int],
) -> ParsedTank:
    """숫incoming열과 열 구성으로 ParsedTank 생성."""

    def col(name: str) -> Decimal | None:
        idx = columns.get(name.upper())
        if idx is not None and idx < len(numbers):
            return numbers[idx]
        return None

    volume = col("Volume")
    weight = col("Weight")
    lcg = col("LCG")
    tcg = col("TCG")
    vcg = col("VCG")
    it = col("IT")

    side = _parse_side(name)

    cat_code = category.code
    comp_counters[cat_code] = comp_counters.get(cat_code, 0) + 1
    internal_id = (
        f"pdf_{cat_code.replace(' ', '_').replace('.', '_')}"
        f"_{comp_counters[cat_code]:04d}"
    )

    return ParsedTank(
        internal_id=internal_id,
        source=TankSourceInfo(
            file_name=category.source_file or "",
            location=f"Category: {category.code}, Code: {code}",
        ),
        name=name or code,
        category=category.name,
        code=code,
        frame_range=None,
        volume=volume,
        weight=weight,
        unit="m³",
        is_volume=True,
        side=side,
        sg=category.sg,
        lcg=lcg,
        tcg=tcg,
        vcg=vcg,
        fill_percent=category.fill_percent,
        additional_info={
            "raw_name": name or code,
            "category_code": category.code,
        },
    )


def _parse_side(name: str) -> str | None:
    """탱크명에서 좌우현 판정."""
    up = name.upper()
    
    # 명확한 좌우현 표기
    if "PORT" in up and "STBD" not in up:
        return "PORT"
    if "STBD" in up and "PORT" not in up:
        return "STBD"
    
    # (P)/(S) 표기
    if re.search(r"\(P\s*\)", up) or up.endswith("(P"):
        return "PORT"
    if re.search(r"\(S\s*\)", up) or up.endswith("(S"):
        return "STBD"
    
    # 약어 .P/.S 표기 (예: "SLOP.T.P", "F.W.TK(P)")
    # 단어 끝이나 구분자 뒤에 .P 또는 .S가 오는 경우
    if re.search(r'[\.\s]P[\s\.\)]', up) or re.search(r'\.P\s*$', up):
        # .P가 있지만 .S도 있는지 확인
        if not re.search(r'[\.\s]S[\s\.\)]', up) and not re.search(r'\.S\s*$', up):
            return "PORT"
    if re.search(r'[\.\s]S[\s\.\)]', up) or re.search(r'\.S\s*$', up):
        # .S가 있지만 .P도 있는지 확인
        if not re.search(r'[\.\s]P[\s\.\)]', up) and not re.search(r'\.P\s*$', up):
            return "STBD"
    
    # P/S 단독 표기 (단어 끝)
    has_p = " P " in up or up.endswith(" P") or " (P)" in up
    has_s = " S " in up or up.endswith(" S") or " (S)" in up
    if has_p and not has_s:
        return "PORT"
    if has_s and not has_p:
        return "STBD"
    
    return None


def _extract_sg_fill(text: str) -> tuple[Decimal | None, int | None]:
    """SG와 충전율 추출. 없으면 None."""
    sg = None
    fill = None

    sg_m = re.search(r"SG\s*=\s*([0-9]+\.?[0-9]*)", text)
    if sg_m:
        try:
            sg = Decimal(sg_m.group(1))
        except Exception:
            pass

    fill_m = re.search(r"([0-9]+)\s*%\s*full", text)
    if fill_m:
        try:
            fill = int(fill_m.group(1))
        except Exception:
            pass

    return sg, fill


# =============================================================================
# 메인 파싱
# =============================================================================

def parse_pdf_file(
    file_content: bytes,
    file_name: str,
) -> list[PDFCategoryInfo]:
    """PDF 파싱 — 페이지 간 Category 유지, 열 구성 일반화."""
    try:
        reader = PdfReader(io.BytesIO(file_content))
    except Exception as e:
        raise ValueError(f"PDF 로드 실패: {e}") from e

    if not reader.pages:
        raise ValueError("PDF에 페이지가 없습니다")

    page_texts: list[str] = []
    for p in reader.pages:
        try:
            page_texts.append(p.extract_text() or "")
        except Exception:
            page_texts.append("")

    categories = _process_pages(page_texts, file_name)

    logger.info(
        f"PDF 파싱 완료: {len(categories)}개 Category, "
        f"{sum(len(c.compartments) for c in categories)}개 구획"
    )
    return categories


def _process_pages(
    page_texts: list[str],
    file_name: str,
) -> list[PDFCategoryInfo]:
    """
    페이지별 순차 처리. Category를 페이지 간에 유지한다.

    상태:
    - current_category: 현재 처리 중인 Category (페이지 넘어도 유지)
    - pending: 현재 처리 중인 구획 (코드+이름+숫자 대기 중)
    - comp_counters: 카테고리별 구획 카운터 (internal_id 생성용)
    """
    categories: list[PDFCategoryInfo] = []
    current_cat: PDFCategoryInfo | None = None
    pending_code: str | None = None
    pending_name_parts: list[str] = []
    pending_numbers: list[Decimal | None] | None = None
    comp_counters: dict[str, int] = {}  # 카테고리 코드 → 현재 구획 수

    for page_num, text in enumerate(page_texts, start=1):
        lines = text.split("\n")

        for i, line in enumerate(lines):
            stripped = line.strip()

            # --- 페이지 헤더 스킵 ---
            if stripped in _PAGE_HEADER_SET:
                continue
            if stripped.startswith("19-Aug-2026"):
                continue
            if stripped.startswith("REAL_A_5"):
                continue
            if stripped == "Compartments":
                continue

            # --- 빈 줄: 보류 확정 ---
            if not stripped:
                if pending_code and pending_numbers is not None and current_cat is not None:
                    _commit(pending_code, " ".join(pending_name_parts),
                            pending_numbers, current_cat, categories, comp_counters)
                    pending_code = None
                    pending_name_parts = []
                    pending_numbers = None
                continue

            # --- Total 행: Category 종료 ---
            if TOTAL_RE.match(stripped):
                if current_cat is not None:
                    if pending_code and pending_numbers is not None:
                        _commit(pending_code, " ".join(pending_name_parts),
                                pending_numbers, current_cat, categories)
                        pending_code = None
                        pending_name_parts = []
                        pending_numbers = None
                    current_cat = None
                continue

            # --- Mainhull Envelope: 무시 ---
            if MAINHULL_RE.search(stripped):
                current_cat = None
                pending_code = None
                pending_name_parts = []
                pending_numbers = None
                continue

            # --- Category 헤더: 새 Category 시작 ---
            cat_m = CATEGORY_HEADER_RE.search(stripped)
            if cat_m:
                # 이전 보류 확정
                if pending_code and pending_numbers is not None and current_cat is not None:
                    _commit(pending_code, " ".join(pending_name_parts),
                            pending_numbers, current_cat, categories, comp_counters)
                    pending_code = None
                    pending_name_parts = []
                    pending_numbers = None

                code = cat_m.group("code_part").strip() if cat_m.group("code_part") else None
                name = cat_m.group("name_part").strip() if cat_m.group("name_part") else None

                # SG/충전율 추출 (현재 줄 + 이후 5줄)
                look = stripped
                for j in range(1, 6):
                    if i + j < len(lines):
                        look += " " + lines[i + j]

                sg, fill = _extract_sg_fill(look)

                current_cat = PDFCategoryInfo(
                    code=code or f"CAT_{len(categories):03d}",
                    name=name or f"Category {len(categories)}",
                    sg=sg,
                    fill_percent=fill,
                    compartments=[],
                    page_number=page_num,
                    source_file=file_name,
                )
                categories.append(current_cat)
                comp_counters[current_cat.code] = 0

                # 헤더 행 수집 (현재 줄 다음부터)
                headers, next_idx = _detect_header_lines(lines, i + 1, code or "")
                columns = _parse_header_columns(headers)
                current_cat._columns = columns

                # 범주 헤더는 데이터 행으로 처리하지 않고 다음 라인으로 이동
                continue

            # --- 현재 Category 없으면 스킵 ---
            if current_cat is None:
                continue

            # --- 구획 코드 행 ---
            code_m = COMP_CODE_RE.match(stripped)
            if code_m:
                # 이전 보류 확정
                if pending_code and pending_numbers is not None:
                    _commit(pending_code, " ".join(pending_name_parts),
                            pending_numbers, current_cat, categories, comp_counters)

                pending_code = code_m.group("code")
                # 콜론 뒤 텍스트에서 이름 부분 추출 (숫자 이전까지만)
                rest = stripped[code_m.end():].strip()
                _, name_from_data = _extract_data_numbers(rest, current_cat._columns or {})
                pending_name_parts = [name_from_data] if name_from_data else ([rest] if rest else [])
                pending_numbers = None

                # 같은 줄에 숫자 있는지 확인
                nums, _ = _extract_data_numbers(stripped, current_cat._columns or {})
                if nums and any(n is not None for n in nums):
                    _commit(pending_code, " ".join(pending_name_parts),
                            nums, current_cat, categories, comp_counters)
                    pending_code = None
                    pending_name_parts = []
                    pending_numbers = None
            else:
                # 이름 계속 또는 데이터 행
                nums, extracted_name = _extract_data_numbers(stripped, current_cat._columns or {})
                if nums and any(n is not None for n in nums):
                    # 데이터 행
                    if pending_code:
                        # pending_name_parts가 있으면 그것 사용, 없으면 추출된 이름 사용
                        name_to_use = " ".join(pending_name_parts) if pending_name_parts else extracted_name
                        _commit(pending_code, name_to_use, nums, current_cat, categories, comp_counters)
                        pending_code = None
                        pending_name_parts = []
                        pending_numbers = None
                    elif not pending_code and extracted_name:
                        # 코드 없이 이름+데이터만 있는 행 (예: "FWT Port   124.969...")
                        # 새 구획으로 처리
                        _commit(extracted_name, extracted_name, nums, current_cat, categories, comp_counters)
                elif pending_code and stripped:
                    # 이름 계속
                    pending_name_parts.append(stripped)
                elif not pending_code and stripped and not nums:
                    # 코드도 없고 숫자도 없는 행 - 이름 행일 수 있음 (후속 행에서 코드/데이터 예상)
                    # 임시로 이름 후보로만 저장 (추후 코드 행이 나오면 그때 확정)
                    pass

        # 페이지 끝: 보류 데이터가 있으면 다음 페이지로 Category 유지
        # (현재 Category가 살아있으면 보류 데이터는 다음 페이지에서도 처리)

    # 최종 보류 확정
    if pending_code and pending_numbers is not None and current_cat is not None:
        _commit(pending_code, " ".join(pending_name_parts),
                pending_numbers, current_cat, categories, comp_counters)

    return categories


# 페이지 헤더로 스킵할 문자열 집합
_PAGE_HEADER_SET = {
    "REAL_A_5 Tankplan General Particulars",
    "Compartments",
}


def _commit(
    code: str,
    name: str,
    numbers: list[Decimal | None],
    cat: PDFCategoryInfo,
    categories: list[PDFCategoryInfo],
    comp_counters: dict[str, int],
) -> None:
    """보류 구획을 현재 카테고리에 추가."""
    if cat is None:
        return
    if not categories or categories[-1] is not cat:
        return
    tank = _make_compartment(code, name, numbers, cat._columns or {}, cat, comp_counters)
    cat.compartments.append(tank)


def _process_data_line(
    data_line: str,
    cat: PDFCategoryInfo,
    categories: list[PDFCategoryInfo],
    page_num: int,
    lines: list[str],
    idx: int,
    pending_code: str | None,
    pending_name_parts: list[str],
    pending_numbers: list[Decimal | None] | None,
) -> None:
    """헤더 직후 데이터 행 처리. (현재 구현에서는 미사용, 구조 보존용)"""
    # 이 함수는 현재 로직에서 호출되지 않지만,
    # 필요시 확장 지점
    pass
