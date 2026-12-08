"""공통 데이터 모델 정의.

모든 수치는 Decimal로 표현하여 정밀 연산을 보장한다.
원본 자료의 무결성을 유지하기 위해 파싱 결과에 고유 내부 ID를 부여한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


# =============================================================================
# 기본 타입 및 이름 상수
# =============================================================================

# 비교 상태 8가지
class ComparisonStatus:
    NUMERICALLY_EQUAL = "numerically_equal"        # 수치상 일치
    WITHIN_THRESHOLD = "within_threshold"          # 편차 기준 이내
    THRESHOLD_NOT_SET = "threshold_not_set"        # 임계값 미설정 (기준 판단 불가)
    ABOVE_THRESHOLD = "above_threshold"            # 편차 기준 초과
    COMPARISON_CONDITION_UNCLEAR = "comparison_condition_unclear"  # 비교 조건 불명확
    NOT_COMPARABLE = "not_comparable"              # 비교 불가
    MATCH_CONFIRMATION_NEEDED = "match_confirmation_needed"  # 매칭 확인 필요
    UNMATCHED = "unmatched"                         # 미매칭
    DUPLICATE_CANDIDATE = "duplicate_candidate"    # 중복 후보


# =============================================================================
# 고유 ID 생성 헬퍼
# =============================================================================

def _make_id(prefix: str, index: int) -> str:
    """고유 내부 ID 생성: 접두사 + 순번."""
    return f"{prefix}_{index:04d}"


# =============================================================================
# 파싱 결과 모델
# =============================================================================

@dataclass
class FrameRange:
    """프레임 범위 (FROM-TO)."""
    from_frame: int | None = None
    to_frame: int | None = None


@dataclass
class TankSourceInfo:
    """원본 출처 정보."""
    file_name: str
    # Excel: 시트명!셀범위, PDF: 페이지+카테고리
    location: str
    row_index: int | None = None  # 원본에서의 행 번호 (참조용)


@dataclass
class ParsedTank:
    """
    파싱된 단일 탱크/구획.

    모든 탱크 행과 PDF 구획에 고유 내부 ID가 부여된다.
    이름이 같거나 유사해도 원본 레코드를 임의로 삭제하거나 합치지 않는다.
    """
    internal_id: str                  # 고유 내부 ID (예: "excel_TK_0001", "pdf_CAT_0042")
    source: TankSourceInfo            # 원본 출처
    name: str                         # 탱크명/약어 (원본 표기 그대로)
    category: str | None              # 종류·용도 (해석된 값, 없으면 None)
    code: str | None                  # PDF 코드 등 식별자 (있으면)
    frame_range: FrameRange | None    # 프레임 범위
    volume: Decimal | None            # 용적 (m³). 없으면 None.
    weight: Decimal | None            # 중량 (t). 있으면, 없으면 None.
    unit: str | None                  # 단위 (예: "m³", "ton"). 확인되면, 모르면 None.
    is_volume: bool | None            # 물리량이 용적인지 여부. 확인되면 True/False, 모르면 None.
    side: str | None                  # 좌우현 ("PORT", "STBD", None)
    sg: Decimal | None                # 비중
    lcg: Decimal | None               # Longitudinal Center of Gravity
    vcg: Decimal | None              # Vertical Center of Gravity
    tcg: Decimal | None               # Transverse Center of Gravity
    fill_percent: int | None          # 충전율 (0% full, 98% full 등). 확인되면, 모르면 None.
    additional_info: dict[str, Any] = field(default_factory=dict)  # 기타 파싱 정보

    def __post_init__(self):
        # Decimal 타입 보장
        for attr in ("volume", "weight", "sg", "lcg", "vcg", "tcg"):
            val = getattr(self, attr)
            if val is not None and not isinstance(val, Decimal):
                setattr(self, attr, Decimal(str(val)))


@dataclass
class ExcelSheetInfo:
    """Excel 시트 파싱 결과."""
    sheet_name: str
    category: str | None = None       # 해석된 종류·용도
    sg: Decimal | None = None         # 시트 SG
    vol_col_meaning: str | None = None  # 용적 열의 의미 (헤더 기반 설명)
    total_formula_range: str | None = None  # TOTAL 행의 SUM 수식 범위 (예: "D8:D21")
    tanks: list[ParsedTank] = field(default_factory=list)
    raw_rows: list[dict[str, Any]] = field(default_factory=list)  # 파싱되지 않은 원시 행 (디버깅용)


@dataclass
class PDFCategoryInfo:
    """PDF Category 파싱 결과."""
    code: str
    name: str
    sg: Decimal | None = None
    fill_percent: int | None = None   # 충전율
    compartments: list[ParsedTank] = field(default_factory=list)
    page_number: int | None = None    # PDF 페이지 번호
    source_file: str | None = None    # 원본 파일명 (출처 추적용)
    _columns: dict[str, int] | None = None  # 열 구성 (내부 사용)


@dataclass
class ParsedDocuments:
    """파싱 완료된 두 문서 전체."""
    capacity_plan: dict[str, ExcelSheetInfo]  # 시트명 → ExcelSheetInfo
    capacity_plan_file_name: str
    avereva_tankplan: list[PDFCategoryInfo]    # Category 목록
    avereva_tankplan_file_name: str
    pdf_page_count: int


# =============================================================================
# 매칭 모델
# =============================================================================

@dataclass
class MatchEvidence:
    """매칭 근거 항목."""
    evidence_type: str               # "tank_number", "side", "category", "abbreviation", "frame_range", "sg", "keyword" 등
    description: str                 # 근거 설명
    is_bidirectional: bool = False   # 양방향 후보 관계 확인 여부


@dataclass
class MatchPair:
    """
    매칭된 탱크 쌍.

    동일 탱크 여부와 수치 불일치 여부는 독립적으로 처리한다.
    매칭이 결정된 후 용적은 독립적으로 비교한다.
    """
    # 매칭에 사용된 원본 ID
    pdf_internal_id: str
    excel_internal_id: str

    # 원본 참조
    pdf_tank: ParsedTank
    excel_tank: ParsedTank

    # 매칭 방법 및 신뢰도
    match_method: str                # "rule", "semantic", "user"
    confidence: str                  # "high", "medium", "low"
    evidence: list[MatchEvidence]   # 매칭 근거 목록

    # AI 관련 (의미 분석 매칭인 경우)
    ai_suggested: bool = False
    ai_confidence: str | None = None   # Solar Pro 4 자체 평가 (참고용, 단독 결정 근거 아님)
    ai_reasoning: str | None = None

    # 충돌 및 검증 상태
    has_conflict: bool = False             # 명확한 충돌 존재 여부
    bidirectional_verified: bool = False   # 양방향 후보 관계 검증 여부
    multiple_candidates: bool = False      # 복수 후보 존재 여부
    user_confirmed: bool = False           # 사용자 확인 여부

    def is_same_tank_confirmed(self) -> bool:
        """동일 탱크 여부가 확정되었는지.

        AI 추천(ai_suggested=True)은 사용자 확인(user_confirmed) 전까지
        미확정으로 간주한다. 규칙 기반 매칭은 기존대로 confidence 기준으로
        확정 여부를 판단한다.
        """
        if self.ai_suggested:
            return not self.has_conflict and self.confidence in ("high", "medium") and self.user_confirmed
        return not self.has_conflict and self.confidence in ("high", "medium")


@dataclass
class UnmatchedItem:
    """매칭되지 않은 항목."""
    internal_id: str
    source: str                      # "pdf" 또는 "excel"
    tank: ParsedTank
    reason: str | None = None       # 미매칭 사유
    candidates: list[MatchPair] = field(default_factory=list)  # 고려된 후보 (사용자 확인용)


@dataclass
class DuplicateCandidate:
    """중복 후보 정보."""
    internal_ids: list[str]         # 중복 의심 ID 목록
    source: str                     # "pdf" 또는 "excel"
    note: str                       # 중복 의심 사유
    is_resolved: bool = False       # 사용자 해결 여부
    is_same_name_separate_compartment: bool = False  # 동명 별도 구획 여부 (물리적 중복 아님)


@dataclass
class MatchingResult:
    """매칭 전체 결과."""
    pdf_count: int                  # PDF 구획 수
    excel_count: int                # Excel 탱크 행 수
    matched_pairs: list[MatchPair] = field(default_factory=list)
    unmatched_pdf: list[UnmatchedItem] = field(default_factory=list)
    unmatched_excel: list[UnmatchedItem] = field(default_factory=list)
    duplicate_candidates: list[DuplicateCandidate] = field(default_factory=list)
    solar_call_stats: dict[str, Any] = field(default_factory=dict)  # Solar API 호출 통계

    @property
    def match_count(self) -> int:
        return len(self.matched_pairs)

    @property
    def confirmed_match_count(self) -> int:
        return sum(1 for m in self.matched_pairs if m.is_same_tank_confirmed())


# =============================================================================
# 비교 모델
# =============================================================================

@dataclass
class ComparisonResult:
    """
    두 탱크 간 용적 비교 결과.

    부호: AM 산출 용적 − Capacity Plan 기준 용적 (통일).
    AM = AVEVA Marine (PDF Volume), CP = Capacity Plan (Excel 100% FULL Volume)
    """
    pdf_internal_id: str
    excel_internal_id: str
    match_pair: MatchPair

    # 원본 용적
    am_volume: Decimal | None = None    # PDF Volume (AM)
    cp_volume: Decimal | None = None    # Excel 100% FULL Volume (CP)

    # 비교 조건 검증
    is_comparable: bool | None = None       # 비교 가능 여부 (None = 확인 필요)
    comparable_reason: str = ""             # 비교 가능/불가 사유

    # 수치 계산 결과 (CP가 0이 아니고 양쪽 값이 있을 때만)
    signed_diff: Decimal | None = None      # 부호가 있는 용적 차이 (AM − CP)
    abs_diff: Decimal | None = None         # 절대 용적 차이
    rel_dev_pct: Decimal | None = None     # 상대 편차 (%)
    rel_dev_uncalculable: bool = False     # CP=0 등으로 계산 불가

    # 비교 상태 (8가지)
    status: str = ComparisonStatus.UNMATCHED

    # 사용자 지정 편차 기준 초과 여부
    above_abs_threshold: bool | None = None
    above_rel_threshold: bool | None = None

    # 추가 정보
    sg_difference: bool | None = None       # SG 차이 여부 (별도 확인 사항)
    notes: list[str] = field(default_factory=list)


@dataclass
class TotalComparison:
    """합계 비교 결과."""
    compare_type: str                       # "same_range_direct", "range_difference", "cannot_compare"
    pdf_calculated_sum: Decimal | None = None
    excel_calculated_sum: Decimal | None = None
    calculated_diff: Decimal | None = None
    document_pdf_total: Decimal | None = None    # PDF에 기재된 Total 값
    document_excel_total: Decimal | None = None  # Excel TOTAL 행 값
    range_difference_note: str = ""
    cannot_compare_reason: str = ""


@dataclass
class SummaryStats:
    """전체 요약 통계."""
    total_pdf_compartments: int
    total_excel_tanks: int
    matched_count: int
    confirmed_match_count: int
    unmatched_pdf_count: int
    unmatched_excel_count: int
    duplicate_candidate_count: int
    numerically_equal_count: int
    within_threshold_count: int
    above_threshold_count: int
    threshold_not_set_count: int          # 허용오차 미설정으로 판정 보류된 항목
    comparison_condition_unclear_count: int
    not_comparable_count: int
    match_confirmation_needed_count: int


# =============================================================================
# API 요청/응답 모델 (Pydantic)
# =============================================================================

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = "ok"
    message: str = "ShipCheck AI backend is running"


class FileUploadResponse(BaseModel):
    upload_id: str
    capacity_plan_file: str
    avereva_tankplan_file: str
    capacity_plan_size: int
    avereva_tankplan_size: int


class AnalyzeRequest(BaseModel):
    """분석 요청 — 실제로는multipart 파일 업로드로 처리."""
    pass


class MatchCorrection(BaseModel):
    """사용자 매칭 수정."""
    match_pair_id: str               # 식별된 매칭 쌍 (pdf_internal_id + excel_internal_id)
    action: str                      # "confirm", "unconfirm", "reassign", "unmatch"
    new_excel_internal_id: str | None = None  # 재매칭 시 새 Excel ID
    notes: str | None = None


class RecalculateRequest(BaseModel):
    """재계산 요청. 클라이언트에서 분석 결과 전체 + 수정사항을 전달."""

    upload_id: str
    data: dict[str, Any]  # 원본 분석 결과 (프론트엔드에서 저장·전달)
    modified_matches: list[dict[str, Any]]  # 수정된 매칭 목록
    user_abs_threshold: Decimal | None = None
    user_rel_threshold: Decimal | None = None


class AnalysisResultResponse(BaseModel):
    """분석 결과 응답."""
    result: dict[str, Any]  # 직렬화 가능한 AnalysisResult


class ReportRequest(BaseModel):
    """보고서 생성 요청."""
    result: dict[str, Any]  # 분석 결과
    upload_id: str
    engineering_review: dict[str, Any] | None = None


# =============================================================================
# 직렬화 헬퍼
# =============================================================================

def serialize_analysis_result(result: dict[str, Any]) -> str:
    """분석 결과를 JSON 문자열로 직렬화.
    Decimal은 문자열로 변환하여 부동소수점 오차 방지.
    """
    import json
    from decimal import Decimal

    def default_serializer(obj):
        if isinstance(obj, Decimal):
            return str(obj)
        if isinstance(obj, bytes):
            return obj.hex()
        raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

    return json.dumps(result, default=default_serializer, ensure_ascii=False)


def deserialize_analysis_result(json_str: str) -> dict[str, Any]:
    """JSON 문자열에서 분석 결과 역직렬화.
    Decimal 문자열은 다시 Decimal로 변환.
    """
    import json
    from decimal import Decimal

    def decimal_hook(obj):
        result = {}
        for key, value in obj.items():
            if isinstance(value, str):
                # Decimal로 변환 시도 ( vol_* 필드의 경우 )
                try:
                    result[key] = Decimal(value)
                    continue
                except Exception:
                    pass
            result[key] = value
        return result

    return json.loads(json_str, object_hook=decimal_hook)
