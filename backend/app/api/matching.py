"""매칭 관리 엔드포인트 — 사용자 직접 매칭 수정."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ..models import (
    deserialize_analysis_result,
    serialize_analysis_result,
    MatchingResult,
    MatchPair,
    ParsedTank,
    ComparisonResult,
    ComparisonStatus,
)
from ..matching.matching_orchestrator import MatchingOrchestrator
from ..comparison.comparator import create_comparison_result
from ..comparison.calculator import calculate_diff

logger = logging.getLogger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# 요청 모델
# ---------------------------------------------------------------------------

class MatchCorrectionRequest(BaseModel):
    """사용자 매칭 수정 요청."""
    upload_id: str
    data: dict[str, Any]           # 원본 분석 결과 (프론트에서 저장·전달)
    action: str                    # "unmatch" | "confirm" | "reassign" | "hold" | "none"
    pdf_internal_id: str | None = None
    excel_internal_id: str | None = None
    new_excel_internal_id: str | None = None
    notes: str | None = None


class UndoRequest(BaseModel):
    """실행 취소 요청."""
    upload_id: str
    data: dict[str, Any]           # 원본 분석 결과 + 현재 사용자 수정 상태


class CandidatesRequest(BaseModel):
    """후보 검색 요청."""
    upload_id: str
    data: dict[str, Any]
    query: str                     # 검색어 (원본명/코드/정규화명)
    source: str | None = None     # "pdf" | "excel" | None (전체)


class DuplicateDetailRequest(BaseModel):
    """중복 그룹 상세 요청."""
    upload_id: str
    data: dict[str, Any]
    group_index: int


# ---------------------------------------------------------------------------
# 응답 모델
# ---------------------------------------------------------------------------

class MatchCorrectionResponse(BaseModel):
    success: bool
    message: str
    modified_matches: list[ dict[str, Any] ]
    error: str | None = None
    warning: str | None = None
    user_modification_history: list[ dict[str, Any] ] = []


class UndoResponse(BaseModel):
    success: bool
    message: str
    restored_matches: list[dict[str, Any]]
    restored_unmatched_pdf: list[dict[str, Any]] = []
    restored_unmatched_excel: list[dict[str, Any]] = []
    restored_history: list[dict[str, Any]]


class CandidatesResponse(BaseModel):
    candidates: list[ dict[str, Any] ]
    query: str


class DuplicateDetailResponse(BaseModel):
    group: dict[str, Any]
    members: list[ dict[str, Any] ]
    competition_candidates: list[ dict[str, Any] ]


# ---------------------------------------------------------------------------
# 매칭 수정 적용 로직 (오케스트레이터 확장)
# ---------------------------------------------------------------------------

def _find_match_pair(
    pairs: list[MatchPair],
    pdf_id: str,
    excel_id: str | None = None,
) -> MatchPair | None:
    """매칭 쌍 검색."""
    for p in pairs:
        if p.pdf_internal_id == pdf_id:
            if excel_id is None or p.excel_internal_id == excel_id:
                return p
    return None


def _apply_user_modifications(
    data: dict[str, Any],
    action: str,
    pdf_internal_id: str | None,
    excel_internal_id: str | None,
    new_excel_internal_id: str | None,
    notes: str | None,
) -> tuple[list[dict[str, Any]], str | None, str | None, list[dict[str, Any]]]:
    """
    사용자 매칭 수정을 분석 결과 데이터에 적용한다.

    반환: (수정된 matched_pairs 목록, 오류 메시지 또는 None, 정보성 경고 메시지 또는 None)
    오류 메시지는 실제 실패 원인, 경고 메시지는 성공 시 부가 정보다.
    """
    from ..models import ParsedTank, MatchPair, MatchEvidence

    result = data.get("matching", {})
    comparison = data.get("comparison", {})
    aveva = data.get("aveva_tankplan", {})
    capacity = data.get("capacity_plan", {})

    # 원본 탱크 매핑 복원
    pdf_tanks: dict[str, ParsedTank] = {}
    excel_tanks: dict[str, ParsedTank] = {}

    for cat in aveva.get("categories", []):
        for t in cat.get("compartments", []):
            pdf_tanks[t["internal_id"]] = ParsedTank(
                internal_id=t["internal_id"],
                source=ParsedTank.__dataclass_fields__["source"].default,
                name=t["name"],
                category=t.get("category"),
                code=t.get("code"),
                frame_range=None,
                volume=Decimal(t["volume"]) if t.get("volume") else None,
                weight=Decimal(t["weight"]) if t.get("weight") else None,
                unit=t.get("unit"),
                is_volume=t.get("is_volume"),
                side=t.get("side"),
                sg=Decimal(t["sg"]) if t.get("sg") else None,
                lcg=Decimal(t["lcg"]) if t.get("lcg") else None,
                vcg=Decimal(t["vcg"]) if t.get("vcg") else None,
                tcg=Decimal(t["tcg"]) if t.get("tcg") else None,
                fill_percent=t.get("fill_percent"),
            )

    for sheet in capacity.get("sheets", []):
        for t in sheet.get("tanks", []):
            excel_tanks[t["internal_id"]] = ParsedTank(
                internal_id=t["internal_id"],
                source=ParsedTank.__dataclass_fields__["source"].default,
                name=t["name"],
                category=t.get("category"),
                code=t.get("code"),
                frame_range=None,
                volume=Decimal(t["volume"]) if t.get("volume") else None,
                weight=Decimal(t["weight"]) if t.get("weight") else None,
                unit=t.get("unit"),
                is_volume=t.get("is_volume"),
                side=t.get("side"),
                sg=Decimal(t["sg"]) if t.get("sg") else None,
                lcg=Decimal(t["lcg"]) if t.get("lcg") else None,
                vcg=Decimal(t["vcg"]) if t.get("vcg") else None,
                tcg=Decimal(t["tcg"]) if t.get("tcg") else None,
                fill_percent=t.get("fill_percent"),
            )

    # 현재 매칭 쌍 복원
    current_pairs: list[MatchPair] = []
    for mp_data in result.get("matched_pairs", []):
        pdf_t = pdf_tanks.get(mp_data["pdf_internal_id"])
        excel_t = excel_tanks.get(mp_data["excel_internal_id"])
        if pdf_t is None or excel_t is None:
            continue
        pair = MatchPair(
            pdf_internal_id=mp_data["pdf_internal_id"],
            excel_internal_id=mp_data["excel_internal_id"],
            pdf_tank=pdf_t,
            excel_tank=excel_t,
            match_method=mp_data.get("match_method", "rule"),
            confidence=mp_data.get("confidence", "high"),
            evidence=[],
            has_conflict=mp_data.get("has_conflict", False),
            bidirectional_verified=mp_data.get("bidirectional_verified", False),
            multiple_candidates=mp_data.get("multiple_candidates", False),
            user_confirmed=mp_data.get("user_confirmed", False),
        )
        current_pairs.append(pair)

    warning = None
    user_modification_history: list[ dict[str, Any] ] = []

    # 미매칭 목록 (원본, 액션 적용 전 상태)
    unmatched_pdf = list(result.get("unmatched_pdf", []))
    unmatched_excel = list(result.get("unmatched_excel", []))

    # 기존 이력 복원 (프론트에서 전달한 데이터가 있으면 유지)
    if data.get("user_modification_history"):
        user_modification_history = list(data["user_modification_history"])

    # ---- 액션 처리 ----
    elif action == "unmatch":
        # 매칭 해제: 해당 쌍을 제거
        target = _find_match_pair(current_pairs, pdf_internal_id, excel_internal_id)
        if target is None:
            return [], f"매칭 쌍(pdf={pdf_internal_id}, excel={excel_internal_id})을 찾을 수 없습니다.", None, []
        # 이력 기록: 해제 전 매칭 쌍 및 미매칭 목록 저장
        before_matches = [{
            "pdf_internal_id": p.pdf_internal_id,
            "excel_internal_id": p.excel_internal_id,
            "match_method": p.match_method,
            "confidence": p.confidence,
            "user_confirmed": p.user_confirmed,
            "has_conflict": p.has_conflict,
            "bidirectional_verified": p.bidirectional_verified,
            "multiple_candidates": p.multiple_candidates,
            "pdf_tank": {"internal_id": p.pdf_tank.internal_id, "name": p.pdf_tank.name},
            "excel_tank": {"internal_id": p.excel_tank.internal_id, "name": p.excel_tank.name},
        } for p in current_pairs]
        user_modification_history.append({
            "action": "unmatch",
            "pdf_internal_id": pdf_internal_id,
            "excel_internal_id": excel_internal_id,
            "old_excel_internal_id": None,
            "new_excel_internal_id": None,
            "before_matches": before_matches,
            "before_unmatched_pdf": list(result.get("unmatched_pdf", [])),
            "before_unmatched_excel": list(result.get("unmatched_excel", [])),
            "pdf_name": target.pdf_tank.name,
            "excel_name": target.excel_tank.name,
        })
        current_pairs = [p for p in current_pairs if p is not target]
        warning = f"'{target.pdf_tank.name}' ↔ '{target.excel_tank.name}' 매칭이 해제되었습니다."

    elif action == "confirm":
        # 기존 매칭 확정 (user_confirmed = True)
        target = _find_match_pair(current_pairs, pdf_internal_id, excel_internal_id)
        if target is None:
            return [], f"매칭 쌍(pdf={pdf_internal_id}, excel={excel_internal_id})을 찾을 수 없습니다.", None, []
        target.user_confirmed = True
        user_modification_history.append({
            "action": "confirm",
            "pdf_internal_id": pdf_internal_id,
            "excel_internal_id": excel_internal_id,
            "old_excel_internal_id": None,
            "new_excel_internal_id": None,
            "pdf_name": target.pdf_tank.name,
            "excel_name": target.excel_tank.name,
        })
        warning = f"'{target.pdf_tank.name}' ↔ '{target.excel_tank.name}' 매칭이 확정되었습니다."

    elif action == "reassign":
        # 재매칭: 기존 쌍 제거 + 새 쌍 추가
        if pdf_internal_id is None or new_excel_internal_id is None:
            return [], "reassign에는 pdf_internal_id와 new_excel_internal_id가 필요합니다.", None, []

        # 기존 쌍 제거
        old_target = _find_match_pair(current_pairs, pdf_internal_id, excel_internal_id)
        if old_target is not None:
            current_pairs = [p for p in current_pairs if p is not old_target]

        # 새 쌍 생성
        pdf_t = pdf_tanks.get(pdf_internal_id)
        new_excel_t = excel_tanks.get(new_excel_internal_id)
        if pdf_t is None or new_excel_t is None:
            return [], f"탱크를 찾을 수 없습니다: pdf={pdf_internal_id}, excel={new_excel_internal_id}", None, []

        # 이미 사용 중인 Excel인지 확인
        used_excel_ids = {p.excel_internal_id for p in current_pairs}
        if new_excel_internal_id in used_excel_ids:
            return [], f"선택한 Excel 탱크('{new_excel_t.name}')는 이미 다른 매칭에 사용 중입니다. 먼저 기존 매칭을 해제하세요.", None, []

        # 좌우현/번호 충돌 확인
        if pdf_t.side and new_excel_t.side and pdf_t.side != new_excel_t.side:
            return [], f"좌우현 충돌: PDF '{pdf_t.side}' vs Excel '{new_excel_t.side}'. 재매칭을 계속하려면 이 경고를 확인하세요.", None, []

        new_pair = MatchPair(
            pdf_internal_id=pdf_internal_id,
            excel_internal_id=new_excel_internal_id,
            pdf_tank=pdf_t,
            excel_tank=new_excel_t,
            match_method="user",
            confidence="medium",
            evidence=[MatchEvidence(
                evidence_type="user_reassignment",
                description=f"사용자가 '{old_target.excel_tank.name}'에서 '{new_excel_t.name}'으로 재매칭" if old_target else "사용자가 직접 매칭",
                is_bidirectional=False,
            )],
            has_conflict=False,
            user_confirmed=True,
        )
        current_pairs.append(new_pair)
        # 이력 기록: 재매칭 전후 상태 저장 (Undo 복원용)
        # 재매칭 전 미매칭 목록 저장 — 해제되었던 PDF/Excel이 재매칭으로 매칭되었으므로
        # Undo 시 해당 항목들을 미매칭으로 복원해야 함
        # before_unmatched_pdf/excel은 프론트에서 전달한 원본 미매칭 목록 (data.matching.before_unmatched_*)
        was_unmatched_pdf = (
            result.get("before_unmatched_pdf")
            if result.get("before_unmatched_pdf") is not None
            else ([u for u in unmatched_pdf if u.get("internal_id") == pdf_internal_id] if excel_internal_id else [])
        )
        was_unmatched_excel = (
            result.get("before_unmatched_excel")
            if result.get("before_unmatched_excel") is not None
            else ([u for u in unmatched_excel if u.get("internal_id") == excel_internal_id] if pdf_internal_id else [])
        )
        # 기존에 매칭되어 있던 Excel이었다가 재매칭으로 매칭됨 — undo 시 미매칭으로 복원
        old_excel_was_unmatched = [u for u in unmatched_excel if u.get("internal_id") == excel_internal_id] if excel_internal_id else []
        before_matches = [{
            "pdf_internal_id": p.pdf_internal_id,
            "excel_internal_id": p.excel_internal_id,
            "match_method": p.match_method,
            "confidence": p.confidence,
            "user_confirmed": p.user_confirmed,
            "has_conflict": p.has_conflict,
            "bidirectional_verified": p.bidirectional_verified,
            "multiple_candidates": p.multiple_candidates,
            "pdf_tank": {"internal_id": p.pdf_tank.internal_id, "name": p.pdf_tank.name},
            "excel_tank": {"internal_id": p.excel_tank.internal_id, "name": p.excel_tank.name},
        } for p in current_pairs if p.pdf_internal_id != pdf_internal_id]
        user_modification_history.append({
            "action": "reassign",
            "pdf_internal_id": pdf_internal_id,
            "excel_internal_id": excel_internal_id,
            "old_excel_internal_id": old_target.excel_internal_id if old_target else None,
            "new_excel_internal_id": new_excel_internal_id,
            "before_matches": before_matches,
            "before_unmatched_pdf": was_unmatched_pdf,
            "before_unmatched_excel": was_unmatched_excel,
            "pdf_name": pdf_t.name,
            "excel_name": new_excel_t.name,
        })
        warning = f"'{pdf_t.name}' → '{new_excel_t.name}'으로 재매칭되었습니다."

    elif action == "hold":
        # 보류: 미매칭 항목으로 이동 (matched_pairs에서 제거 + unmatched 추가)
        target = _find_match_pair(current_pairs, pdf_internal_id, excel_internal_id)
        if target is None:
            return [], f"매칭 쌍(pdf={pdf_internal_id}, excel={excel_internal_id})을 찾을 수 없습니다.", None, []
        before_matches = [{
            "pdf_internal_id": p.pdf_internal_id,
            "excel_internal_id": p.excel_internal_id,
            "match_method": p.match_method,
            "confidence": p.confidence,
            "user_confirmed": p.user_confirmed,
            "has_conflict": p.has_conflict,
            "bidirectional_verified": p.bidirectional_verified,
            "multiple_candidates": p.multiple_candidates,
            "pdf_tank": {"internal_id": p.pdf_tank.internal_id, "name": p.pdf_tank.name},
            "excel_tank": {"internal_id": p.excel_tank.internal_id, "name": p.excel_tank.name},
        } for p in current_pairs]
        user_modification_history.append({
            "action": "hold",
            "pdf_internal_id": pdf_internal_id,
            "excel_internal_id": excel_internal_id,
            "old_excel_internal_id": None,
            "new_excel_internal_id": None,
            "before_matches": before_matches,
            "pdf_name": target.pdf_tank.name,
            "excel_name": target.excel_tank.name,
        })
        current_pairs = [p for p in current_pairs if p is not target]
        warning = f"'{target.pdf_tank.name}' ↔ '{target.excel_tank.name}'이 보류 상태로 변경되었습니다."

    elif action == "none":
        # 대응 없음: 미매칭으로 표시 (matched_pairs에서 제거)
        target = _find_match_pair(current_pairs, pdf_internal_id, excel_internal_id)
        if target is None:
            return [], f"매칭 쌍(pdf={pdf_internal_id}, excel={excel_internal_id})을 찾을 수 없습니다.", None, []
        before_matches = [{
            "pdf_internal_id": p.pdf_internal_id,
            "excel_internal_id": p.excel_internal_id,
            "match_method": p.match_method,
            "confidence": p.confidence,
            "user_confirmed": p.user_confirmed,
            "has_conflict": p.has_conflict,
            "bidirectional_verified": p.bidirectional_verified,
            "multiple_candidates": p.multiple_candidates,
            "pdf_tank": {"internal_id": p.pdf_tank.internal_id, "name": p.pdf_tank.name},
            "excel_tank": {"internal_id": p.excel_tank.internal_id, "name": p.excel_tank.name},
        } for p in current_pairs]
        user_modification_history.append({
            "action": "none",
            "pdf_internal_id": pdf_internal_id,
            "excel_internal_id": excel_internal_id,
            "old_excel_internal_id": None,
            "new_excel_internal_id": None,
            "before_matches": before_matches,
            "pdf_name": target.pdf_tank.name,
            "excel_name": target.excel_tank.name,
        })
        current_pairs = [p for p in current_pairs if p is not target]
        warning = f"'{target.pdf_tank.name}' ↔ '{target.excel_tank.name}' 대응 없음 처리되었습니다."

    else:
        return [], f"알 수 없는 action: {action}", None, []

    # ---- 결과 직렬화 ----
    modified = []
    for p in current_pairs:
        modified.append({
            "pdf_internal_id": p.pdf_internal_id,
            "excel_internal_id": p.excel_internal_id,
            "match_method": p.match_method,
            "confidence": p.confidence,
            "user_confirmed": p.user_confirmed,
            "has_conflict": p.has_conflict,
            "bidirectional_verified": p.bidirectional_verified,
            "multiple_candidates": p.multiple_candidates,
            "pdf_tank": {
                "internal_id": p.pdf_tank.internal_id,
                "name": p.pdf_tank.name,
            },
            "excel_tank": {
                "internal_id": p.excel_tank.internal_id,
                "name": p.excel_tank.name,
            },
            "evidence": [
                {
                    "evidence_type": ev.evidence_type,
                    "description": ev.description,
                    "is_bidirectional": ev.is_bidirectional,
                }
                for ev in p.evidence
            ],
        })

    return modified, None, warning, user_modification_history


def _recompute_comparisons(
    data: dict[str, Any],
    modified_pairs: list[dict[str, Any]],
    user_abs_threshold: Decimal | None,
    user_rel_threshold: Decimal | None,
) -> list[dict[str, Any]]:
    """수정된 매칭 기준으로 비교 결과 재계산."""
    result = data.get("matching", {})
    aveva = data.get("aveva_tankplan", {})
    capacity = data.get("capacity_plan", {})

    # 원본 탱크 매핑
    pdf_tanks: dict[str, ParsedTank] = {}
    excel_tanks: dict[str, ParsedTank] = {}

    for cat in aveva.get("categories", []):
        for t in cat.get("compartments", []):
            pdf_tanks[t["internal_id"]] = ParsedTank(
                internal_id=t["internal_id"],
                source=ParsedTank.__dataclass_fields__["source"].default,
                name=t["name"],
                category=t.get("category"),
                code=t.get("code"),
                frame_range=None,
                volume=Decimal(t["volume"]) if t.get("volume") else None,
                weight=Decimal(t["weight"]) if t.get("weight") else None,
                unit=t.get("unit"),
                is_volume=t.get("is_volume"),
                side=t.get("side"),
                sg=Decimal(t["sg"]) if t.get("sg") else None,
                lcg=Decimal(t["lcg"]) if t.get("lcg") else None,
                vcg=Decimal(t["vcg"]) if t.get("vcg") else None,
                tcg=Decimal(t["tcg"]) if t.get("tcg") else None,
                fill_percent=t.get("fill_percent"),
            )

    for sheet in capacity.get("sheets", []):
        for t in sheet.get("tanks", []):
            excel_tanks[t["internal_id"]] = ParsedTank(
                internal_id=t["internal_id"],
                source=ParsedTank.__dataclass_fields__["source"].default,
                name=t["name"],
                category=t.get("category"),
                code=t.get("code"),
                frame_range=None,
                volume=Decimal(t["volume"]) if t.get("volume") else None,
                weight=Decimal(t["weight"]) if t.get("weight") else None,
                unit=t.get("unit"),
                is_volume=t.get("is_volume"),
                side=t.get("side"),
                sg=Decimal(t["sg"]) if t.get("sg") else None,
                lcg=Decimal(t["lcg"]) if t.get("lcg") else None,
                vcg=Decimal(t["vcg"]) if t.get("vcg") else None,
                tcg=Decimal(t["tcg"]) if t.get("tcg") else None,
                fill_percent=t.get("fill_percent"),
            )

    comparison_results: list[dict[str, Any]] = []

    for mp_data in modified_pairs:
        pdf_t = pdf_tanks.get(mp_data["pdf_internal_id"])
        excel_t = excel_tanks.get(mp_data["excel_internal_id"])
        if pdf_t is None or excel_t is None:
            continue

        # 임시 MatchPair 생성
        pair = MatchPair(
            pdf_internal_id=mp_data["pdf_internal_id"],
            excel_internal_id=mp_data["excel_internal_id"],
            pdf_tank=pdf_t,
            excel_tank=excel_t,
            match_method=mp_data.get("match_method", "rule"),
            confidence=mp_data.get("confidence", "high"),
            evidence=[],
            has_conflict=mp_data.get("has_conflict", False),
            user_confirmed=mp_data.get("user_confirmed", False),
        )

        comp = create_comparison_result(
            pair,
            user_abs_threshold=user_abs_threshold,
            user_rel_threshold=user_rel_threshold,
        )
        comparison_results.append(_comparison_to_dict(comp))

    # 미매칭 항목 추가
    matched_pdf_ids = {mp["pdf_internal_id"] for mp in modified_pairs}
    matched_excel_ids = {mp["excel_internal_id"] for mp in modified_pairs}

    for cat in aveva.get("categories", []):
        for t in cat.get("compartments", []):
            if t["internal_id"] not in matched_pdf_ids:
                comparison_results.append({
                    "pdf_internal_id": t["internal_id"],
                    "excel_internal_id": None,
                    "pdf_tank_name": t["name"],
                    "excel_tank_name": None,
                    "status": "unmatched",
                    "match_method": None,
                    "am_volume": t.get("volume"),
                    "cp_volume": None,
                    "signed_diff": None,
                    "abs_diff": None,
                    "rel_dev_pct": None,
                    "rel_dev_uncalculable": False,
                    "is_comparable": None,
                    "comparable_reason": "",
                    "above_abs_threshold": None,
                    "above_rel_threshold": None,
                    "sg_difference": None,
                })

    for sheet in capacity.get("sheets", []):
        for t in sheet.get("tanks", []):
            if t["internal_id"] not in matched_excel_ids:
                comparison_results.append({
                    "pdf_internal_id": None,
                    "excel_internal_id": t["internal_id"],
                    "pdf_tank_name": None,
                    "excel_tank_name": t["name"],
                    "status": "unmatched",
                    "match_method": None,
                    "am_volume": None,
                    "cp_volume": t.get("volume"),
                    "signed_diff": None,
                    "abs_diff": None,
                    "rel_dev_pct": None,
                    "rel_dev_uncalculable": False,
                    "is_comparable": None,
                    "comparable_reason": "",
                    "above_abs_threshold": None,
                    "above_rel_threshold": None,
                    "sg_difference": None,
                })

    return comparison_results


def _comparison_to_dict(comp: ComparisonResult) -> dict[str, Any]:
    """ComparisonResult → dict."""
    return {
        "pdf_internal_id": comp.pdf_internal_id,
        "excel_internal_id": comp.excel_internal_id,
        "pdf_tank_name": comp.match_pair.pdf_tank.name if comp.match_pair.pdf_tank else None,
        "excel_tank_name": comp.match_pair.excel_tank.name if comp.match_pair.excel_tank else None,
        "match_pair": {
            "pdf_internal_id": comp.match_pair.pdf_internal_id,
            "excel_internal_id": comp.match_pair.excel_internal_id,
            "match_method": comp.match_pair.match_method,
            "confidence": comp.match_pair.confidence,
        },
        "am_volume": str(comp.am_volume) if comp.am_volume is not None else None,
        "cp_volume": str(comp.cp_volume) if comp.cp_volume is not None else None,
        "is_comparable": comp.is_comparable,
        "comparable_reason": comp.comparable_reason,
        "signed_diff": str(comp.signed_diff) if comp.signed_diff is not None else None,
        "abs_diff": str(comp.abs_diff) if comp.abs_diff is not None else None,
        "rel_dev_pct": str(comp.rel_dev_pct) if comp.rel_dev_pct is not None else None,
        "rel_dev_uncalculable": comp.rel_dev_uncalculable,
        "status": comp.status,
        "above_abs_threshold": comp.above_abs_threshold,
        "above_rel_threshold": comp.above_rel_threshold,
        "sg_difference": comp.sg_difference,
    }


# ---------------------------------------------------------------------------
# 엔드포인트
# ---------------------------------------------------------------------------

@router.post("/matching/correct", response_model=MatchCorrectionResponse)
async def matching_correct(req: MatchCorrectionRequest) -> MatchCorrectionResponse:
    """사용자 매칭 수정: 해제, 확정, 재매칭, 보류, 대응 없음."""
    try:
        modified, error_msg, warning_msg, user_modification_history = _apply_user_modifications(
            req.data,
            req.action,
            req.pdf_internal_id,
            req.excel_internal_id,
            req.new_excel_internal_id,
            req.notes,
        )
        if error_msg:
            return MatchCorrectionResponse(
                success=False,
                message=error_msg,
                modified_matches=[],
                error=error_msg,
                warning=None,
                user_modification_history=[],
            )
        return MatchCorrectionResponse(
            success=True,
            message=f"매칭 수정 완료: {req.action}",
            modified_matches=modified,
            error=None,
            warning=warning_msg,
            user_modification_history=user_modification_history,
        )
    except Exception as e:
        logger.exception(f"매칭 수정 오류: {e}")
        raise HTTPException(status_code=500, detail=f"매칭 수정 실패: {str(e)}")


@router.post("/matching/undo", response_model=UndoResponse)
async def matching_undo(req: UndoRequest) -> UndoResponse:
    """실행 취소: 마지막 사용자 수정을 되돌림."""
    try:
        history = req.data.get("user_modification_history", [])
        if not history:
            return UndoResponse(
                success=True,
                message="실행 취소할 수정이 없습니다.",
                restored_matches=[],
                restored_history=[],
            )

        # 마지막 항목 복원
        last = history[-1]
        action = last.get("action", "")
        pdf_id = last.get("pdf_internal_id")
        excel_id = last.get("excel_internal_id")
        old_excel_id = last.get("old_excel_internal_id")

        # 되돌리기: 반대 액션 적용
        matching = req.data.get("matching", {})
        unmatched_pdf = list(matching.get("unmatched_pdf", []))
        unmatched_excel = list(matching.get("unmatched_excel", []))

        if action == "unmatch":
            # unmatch 되돌리기 = confirm (원래 매칭 복원)
            # history에 저장된 before_matches에서 원본 쌍 찾기 (전체 반환)
            before_matches = last.get("before_matches", [])
            restored = before_matches
            # 복원 전 미매칭 목록 복원
            restored_unmatched_pdf = last.get("before_unmatched_pdf", unmatched_pdf)
            restored_unmatched_excel = last.get("before_unmatched_excel", unmatched_excel)
            return UndoResponse(
                success=True,
                message=f"'{pdf_id}' 매칭 해제 취소",
                restored_matches=restored,
                restored_unmatched_pdf=restored_unmatched_pdf,
                restored_unmatched_excel=restored_unmatched_excel,
                restored_history=history[:-1],
            )

        elif action == "reassign":
            # reassign 되돌리기
            pairs = matching.get("matched_pairs", [])
            # 이력에서 저장한 재매칭 전 미매칭 목록 사용
            restored_unmatched_pdf = last.get("before_unmatched_pdf", unmatched_pdf)
            restored_unmatched_excel = last.get("before_unmatched_excel", unmatched_excel)

            if old_excel_id:
                # 기존 매칭으로 복원 (원래 Excel과 재연결)
                # before_matches에서 원본 쌍을 가져온다 (현재 pairs는 재매칭 후 상태이므로 사용 불가)
                before_matches = last.get("before_matches", [])
                restored = [mp for mp in before_matches if mp.get("pdf_internal_id") == pdf_id
                            and mp.get("excel_internal_id") == old_excel_id]
                return UndoResponse(
                    success=True,
                    message=f"재매칭 취소 (원래 Excel로 복원)",
                    restored_matches=restored,
                    restored_unmatched_pdf=restored_unmatched_pdf,
                    restored_unmatched_excel=restored_unmatched_excel,
                    restored_history=history[:-1],
                )
            else:
                # 이전에 미매칭이었던 PDF → 현재 매칭 제거 후 미매칭으로 복원
                new_excel_id = last.get("new_excel_internal_id")
                restored_pairs = [mp for mp in pairs if not (mp["pdf_internal_id"] == pdf_id and mp.get("excel_internal_id") == new_excel_id)]
                # pdf_name 찾기: 이력 또는 현재 데이터에서
                pdf_name = last.get("pdf_name") or last.get("pdf_tank", {}).get("name")
                if not pdf_name:
                    for mp in pairs:
                        if mp.get("pdf_internal_id") == pdf_id:
                            pdf_name = mp.get("pdf_tank", {}).get("name")
                            break
                # 미매칭 복원: 이전 unmatched_pdf에서 제거하지 않고, 명시적으로 추가
                # (reassign 시 unmatched_pdf가 업데이트되지 않았을 수 있으므로)
                restored_unmatched = [u for u in unmatched_pdf if u.get("internal_id") != pdf_id]
                if pdf_name:
                    restored_unmatched.append({"internal_id": pdf_id, "name": pdf_name})
                return UndoResponse(
                    success=True,
                    message=f"재매칭 취소 (미매칭으로 복원)",
                    restored_matches=restored_pairs,
                    restored_unmatched_pdf=restored_unmatched,
                    restored_unmatched_excel=restored_unmatched_excel,
                    restored_history=history[:-1],
                )

    except Exception as e:
        logger.exception(f"실행 취소 오류: {e}")
        raise HTTPException(status_code=500, detail=f"실행 취소 실패: {str(e)}")


@router.post("/matching/candidates", response_model=CandidatesResponse)
async def matching_candidates(req: CandidatesRequest) -> CandidatesResponse:
    """양쪽 전체 레코드에서 후보 검색 (기존 연결 항목 및 추천 외 포함)."""
    try:
        data = req.data
        query = req.query.strip().upper()
        source_filter = req.source

        aveva = data.get("aveva_tankplan", {})
        capacity = data.get("capacity_plan", {})

        candidates: list[dict[str, Any]] = []

        # PDF 후보
        if source_filter is None or source_filter == "pdf" or source_filter == "all":
            for cat in aveva.get("categories", []):
                for t in cat.get("compartments", []):
                    name = t.get("name", "")
                    code = t.get("code") or ""
                    norm = (name + " " + code).upper()
                    if not query or query in norm:
                        # 기존 매칭에 포함되었는지 확인
                        matching = data.get("matching", {})
                        paired = False
                        for mp in matching.get("matched_pairs", []):
                            if mp["pdf_internal_id"] == t["internal_id"]:
                                paired = True
                                break
                        candidates.append({
                            "internal_id": t["internal_id"],
                            "source": "pdf",
                            "name": name,
                            "code": code,
                            "category": t.get("category"),
                            "side": t.get("side"),
                            "volume": t.get("volume"),
                            "is_in_matching": paired,
                            "matched_with": next(
                                (mp["excel_internal_id"] for mp in matching.get("matched_pairs", [])
                                 if mp["pdf_internal_id"] == t["internal_id"]),
                                None,
                            ),
                        })

        # Excel 후보
        if source_filter is None or source_filter == "excel" or source_filter == "all":
            for sheet in capacity.get("sheets", []):
                for t in sheet.get("tanks", []):
                    name = t.get("name", "")
                    code = t.get("code") or ""
                    norm = (name + " " + code).upper()
                    if not query or query in norm:
                        matching = data.get("matching", {})
                        paired = False
                        for mp in matching.get("matched_pairs", []):
                            if mp["excel_internal_id"] == t["internal_id"]:
                                paired = True
                                break
                        candidates.append({
                            "internal_id": t["internal_id"],
                            "source": "excel",
                            "name": name,
                            "code": code,
                            "category": t.get("category"),
                            "side": t.get("side"),
                            "volume": t.get("volume"),
                            "is_in_matching": paired,
                            "matched_with": next(
                                (mp["pdf_internal_id"] for mp in matching.get("matched_pairs", [])
                                 if mp["excel_internal_id"] == t["internal_id"]),
                                None,
                            ),
                        })

        return CandidatesResponse(candidates=candidates, query=query)

    except Exception as e:
        logger.exception(f"후보 검색 오류: {e}")
        raise HTTPException(status_code=500, detail=f"후보 검색 실패: {str(e)}")


@router.post("/matching/duplicates", response_model=DuplicateDetailResponse)
async def duplicate_detail(req: DuplicateDetailRequest) -> DuplicateDetailResponse:
    """중복 그룹 상세 정보."""
    try:
        data = req.data
        group_index = req.group_index

        dup_candidates = data.get("matching", {}).get("duplicate_candidates", [])
        if group_index < 0 or group_index >= len(dup_candidates):
            raise HTTPException(status_code=404, detail="중복 그룹을 찾을 수 없습니다.")

        dc = dup_candidates[group_index]
        member_ids = dc.get("internal_ids", [])

        aveva = data.get("aveva_tankplan", {})
        capacity = data.get("capacity_plan", {})

        members: list[dict[str, Any]] = []
        all_tanks: list[dict[str, Any]] = []

        for cat in aveva.get("categories", []):
            for t in cat.get("compartments", []):
                all_tanks.append({**t, "source": "pdf", "sheet_or_category": cat.get("name")})

        for sheet in capacity.get("sheets", []):
            for t in sheet.get("tanks", []):
                all_tanks.append({**t, "source": "excel", "sheet_or_category": sheet.get("name")})

        for tid in member_ids:
            for t in all_tanks:
                if t.get("internal_id") == tid:
                    members.append({
                        "internal_id": t["internal_id"],
                        "source": t.get("source"),
                        "name": t.get("name"),
                        "code": t.get("code"),
                        "category": t.get("category"),
                        "side": t.get("side"),
                        "volume": t.get("volume"),
                        "location": t.get("source", {}).get("location") if isinstance(t.get("source"), dict) else None,
                        "sheet_or_category": t.get("sheet_or_category"),
                        "matched_with": next(
                            (mp["excel_internal_id"] for mp in data.get("matching", {}).get("matched_pairs", [])
                             if mp.get("pdf_internal_id") == tid),
                            next(
                                (mp["pdf_internal_id"] for mp in data.get("matching", {}).get("matched_pairs", [])
                                 if mp.get("excel_internal_id") == tid),
                                None,
                            ),
                        ),
                    })
                    break

        # 경쟁 후보: 같은 이름의 다른 소스 항목
        group_name = members[0].get("name", "") if members else ""
        competition_candidates: list[dict[str, Any]] = []
        for t in all_tanks:
            if t.get("internal_id") in member_ids:
                continue
            if t.get("name", "").upper() == group_name.upper():
                competition_candidates.append({
                    "internal_id": t["internal_id"],
                    "source": t.get("source"),
                    "name": t.get("name"),
                    "code": t.get("code"),
                    "is_in_group": False,
                })

        return DuplicateDetailResponse(
            group={
                "index": group_index,
                "note": dc.get("note"),
                "source": dc.get("source"),
                "is_same_name_separate_compartment": dc.get("is_same_name_separate_compartment", False),
                "is_resolved": dc.get("is_resolved", False),
                "member_count": len(member_ids),
            },
            members=members,
            competition_candidates=competition_candidates,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"중복 상세 오류: {e}")
        raise HTTPException(status_code=500, detail=f"중복 상세 실패: {str(e)}")
