"""메인 분석 엔드포인트.

두 파일(Excel+PDF)을 하나의 multipart 요청으로 받아
파싱 → 매칭 → 비교 → 결과 반환을 한 번에 수행한다.
분석 결과는 브라우저 메모리에서 관리하며, 재계산·보고서 생성 시
검증된 요청 구조로 전달한다.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any, Optional

from fastapi import APIRouter, UploadFile, File, HTTPException, Query
from pydantic import ValidationError

from ..models import (
    AnalysisResultResponse,
    RecalculateRequest,
    ReportRequest,
    FileUploadResponse,
)
from ..parsing.excel_parser import parse_excel_file
from ..parsing.pdf_parser import parse_pdf_file
from ..matching.matching_orchestrator import MatchingOrchestrator
from ..matching.semantic_matcher import SolarApiClient
from ..comparison.comparator import create_comparison_result, create_summary_stats
from ..comparison.calculator import calculate_diff
from ..reports.excel_report import generate_excel_report
from ..reports.pdf_report import generate_pdf_report
from ..models import (
    serialize_analysis_result,
    deserialize_analysis_result,
    ParsedTank,
    ParsedDocuments,
    MatchingResult,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/analyze", response_model=AnalysisResultResponse)
async def analyze(
    capacity_plan: UploadFile = File(...),
    avereva_tankplan: UploadFile = File(...),
    user_abs_threshold: Optional[Decimal] = Query(default=None, alias="user_abs_threshold"),
    user_rel_threshold: Optional[Decimal] = Query(default=None, alias="user_rel_threshold"),
) -> AnalysisResultResponse:
    """
    두 설계자료 파일을 분석하여 전체 검토 결과를 반환한다.

    동작 순서:
    1. 파일 파싱 (Excel + PDF)
    2. 규칙 기반 매칭
    3. 비교 계산
    4. 결과 직렬화 후 반환

    분석 결과는 클라이언트가 브라우저 메모리에서 관리하며,
    재계산·보고서 생성 시 필요 데이터를 전달한다.
    """
    # 파일 검증
    _validate_files(capacity_plan, avereva_tankplan)

    # 파일 읽기
    cp_content = await capacity_plan.read()
    am_content = await avereva_tankplan.read()

    try:
        # 1. 파싱
        excel_sheets = parse_excel_file(cp_content, capacity_plan.filename)
        pdf_categories = parse_pdf_file(am_content, avereva_tankplan.filename)

        # 파싱 결과 평탄화 (탱크 목록)
        all_excel_tanks: list[ParsedTank] = []
        for sname, sheet_info in excel_sheets.items():
            all_excel_tanks.extend(sheet_info.tanks)

        all_pdf_tanks: list[ParsedTank] = []
        for cat_info in pdf_categories:
            all_pdf_tanks.extend(cat_info.compartments)

        # 2. 매칭
        orchestrator = MatchingOrchestrator()
        orchestrator.set_documents(all_pdf_tanks, all_excel_tanks)
        matching_result = orchestrator.run_full_matching()
        confirmed_matches = matching_result.matched_pairs

        # 3. 비교 계산
        comparison_results: list[dict[str, Any]] = []
        for match_pair in confirmed_matches:
            comp_result = create_comparison_result(
                match_pair,
                user_abs_threshold=user_abs_threshold,
                user_rel_threshold=user_rel_threshold,
            )
            comparison_results.append(_comparison_to_dict(comp_result))

        # 미매칭 항목도 비교 결과로 추가 (상태: unmatched)
        for un_matched in matching_result.unmatched_pdf:
            tank = un_matched.tank
            comparison_results.append({
                "pdf_internal_id": un_matched.internal_id,
                "excel_internal_id": None,
                "pdf_tank_name": tank.name,
                "excel_tank_name": "",
                "pdf_volume": str(tank.volume) if tank.volume is not None else None,
                "excel_volume": None,
                "pdf_source": tank.source.file_name,
                "excel_source": None,
                "status": "unmatched",
                "match_method": None,
                "comparison_detail": None,
            })
        for un_matched in matching_result.unmatched_excel:
            tank = un_matched.tank
            comparison_results.append({
                "pdf_internal_id": None,
                "excel_internal_id": un_matched.internal_id,
                "pdf_tank_name": "",
                "excel_tank_name": tank.name,
                "pdf_volume": None,
                "excel_volume": str(tank.volume) if tank.volume is not None else None,
                "pdf_source": None,
                "excel_source": tank.source.file_name,
                "status": "unmatched",
                "match_method": None,
                "comparison_detail": None,
            })

        # 중복 후보
        duplicate_candidates = [
            {
                "internal_ids": dc.internal_ids,
                "source": dc.source,
                "note": dc.note,
                "is_resolved": dc.is_resolved,
            }
            for dc in matching_result.duplicate_candidates
        ]

        # 요약 통계
        summary = create_summary_stats(matching_result, comparison_results)

        # Solar Pro 4 의미 분석 상태 확인
        # run_full_matching 내부에서 Solar 호출 여부 확인
        solar_status = "not_called"
        semantic_match_count = 0
        for pair in confirmed_matches:
            if pair.match_method == "semantic":
                semantic_match_count += 1
        
        # 실제 의미 분석 후보 수 (get_candidate_pairs_for_semantic 결과)
        confirmed_pdf_ids = {m.pdf_internal_id for m in confirmed_matches}
        confirmed_excel_ids = {m.excel_internal_id for m in confirmed_matches}
        semantic_candidate_pairs = orchestrator.get_candidate_pairs_for_semantic(
            confirmed_pdf_ids, confirmed_excel_ids
        )
        solar_candidate_count = len(semantic_candidate_pairs)
        
        # 미매칭 항목 수
        unmatched_pdf_count = len(matching_result.unmatched_pdf)
        unmatched_excel_count = len(matching_result.unmatched_excel)
        
        # Solar API 클라이언트 가용성 확인
        solar_client = SolarApiClient()
        solar_api_available = solar_client.is_available()
        
        # Solar 호출 상태 판단
        # 실제 호출 통계는 orchestrator → MatchingResult.solar_call_stats로 전달됨
        call_stats = matching_result.solar_call_stats or {}
        calls_attempted = call_stats.get("attempted", 0)
        calls_successful = call_stats.get("successful", 0)
        error_types = call_stats.get("error_types", [])
        had_api_error = any(e in ("http_error", "url_error", "json_error", "exception", "unknown_error")
                           for e in error_types)

        if semantic_match_count > 0:
            solar_status = "called_with_results"
        elif calls_attempted > 0 and had_api_error:
            # 호출했으나 HTTP/파싱 오류로 결과 없음 — API 키 미설정과 구분 필요
            solar_status = "call_failed"
        elif solar_api_available and solar_candidate_count > 0:
            # Solar API 키가 있고 의미 분석 후보가 있음 → 호출 시도됨
            # semantic_match_count == 0이면 호출됐으나 유효한 추천이 없거나 전부 검증 탈락
            solar_status = "called_no_results"
        elif not solar_api_available:
            solar_status = "api_not_available"
        elif solar_candidate_count > 0:
            solar_status = "no_candidates"
        else:
            solar_status = "not_called"

        # Solar 호출 상세 정보 (실제 호출 통계 포함)
        solar_call_details = {
            "model": "solar-pro-4",
            "api_endpoint": "https://api.upstage.ai/v1/chat/completions",
            "candidate_count": solar_candidate_count,
            "semantic_match_count": semantic_match_count,
            "api_available": solar_api_available,
            "status": solar_status,
            "http_calls_attempted": calls_attempted,
            "http_calls_successful": calls_successful,
            "total_elapsed_ms": int(call_stats.get("total_elapsed_ms", 0.0)),
            "error_types": error_types,
        }

        # 4. 결과 구성
        result = {
            "upload_id": _generate_upload_id(),
            "capacity_plan": {
                "file_name": capacity_plan.filename,
                "sheets": [
                    {
                        "name": sname,
                        "category": info.category,
                        "sg": str(info.sg) if info.sg is not None else None,
                        "vol_col_meaning": info.vol_col_meaning,
                        "total_formula_range": info.total_formula_range,
                        "tank_count": len(info.tanks),
                        "tanks": [
                            {
                                "internal_id": t.internal_id,
                                "name": t.name,
                                "category": t.category,
                                "code": t.code,
                                "frame_from": t.frame_range.from_frame if t.frame_range else None,
                                "frame_to": t.frame_range.to_frame if t.frame_range else None,
                                "volume": str(t.volume) if t.volume is not None else None,
                                "weight": str(t.weight) if t.weight is not None else None,
                                "unit": t.unit,
                                "is_volume": t.is_volume,
                                "side": t.side,
                                "sg": str(t.sg) if t.sg is not None else None,
                                "lcg": str(t.lcg) if t.lcg is not None else None,
                                "vcg": str(t.vcg) if t.vcg is not None else None,
                                "tcg": str(t.tcg) if t.tcg is not None else None,
                                "fill_percent": t.fill_percent,
                                "source": {
                                    "file_name": t.source.file_name,
                                    "location": t.source.location,
                                    "row_index": t.source.row_index,
                                },
                            }
                            for t in info.tanks
                        ],
                    }
                    for sname, info in excel_sheets.items()
                ],
            },
            "aveva_tankplan": {
                "file_name": avereva_tankplan.filename,
                "page_count": len(pdf_categories),  # 단순 추정
                "categories": [
                    {
                        "code": cat.code,
                        "name": cat.name,
                        "sg": str(cat.sg) if cat.sg is not None else None,
                        "fill_percent": cat.fill_percent,
                        "compartment_count": len(cat.compartments),
                        "compartments": [
                            {
                                "internal_id": t.internal_id,
                                "name": t.name,
                                "category": t.category,
                                "code": t.code,
                                "volume": str(t.volume) if t.volume is not None else None,
                                "weight": str(t.weight) if t.weight is not None else None,
                                "unit": t.unit,
                                "is_volume": t.is_volume,
                                "side": t.side,
                                "sg": str(t.sg) if t.sg is not None else None,
                                "lcg": str(t.lcg) if t.lcg is not None else None,
                                "vcg": str(t.vcg) if t.vcg is not None else None,
                                "tcg": str(t.tcg) if t.tcg is not None else None,
                                "fill_percent": t.fill_percent,
                                "source": {
                                    "file_name": t.source.file_name,
                                    "location": t.source.location,
                                },
                            }
                            for t in cat.compartments
                        ],
                    }
                    for cat in pdf_categories
                ],
            },
            "matching": {
                "pdf_count": matching_result.pdf_count,
                "excel_count": matching_result.excel_count,
                "matched_pairs": [
                    {
                        "pdf_internal_id": mp.pdf_internal_id,
                        "excel_internal_id": mp.excel_internal_id,
                        "match_method": mp.match_method,
                        "confidence": mp.confidence,
                        "evidence": [
                            {
                                "evidence_type": ev.evidence_type,
                                "description": ev.description,
                                "is_bidirectional": ev.is_bidirectional,
                            }
                            for ev in mp.evidence
                        ],
                        "has_conflict": mp.has_conflict,
                        "bidirectional_verified": mp.bidirectional_verified,
                        "multiple_candidates": mp.multiple_candidates,
                        "user_confirmed": mp.user_confirmed,
                        "pdf_tank": {
                            "internal_id": mp.pdf_tank.internal_id,
                            "name": mp.pdf_tank.name,
                        },
                        "excel_tank": {
                            "internal_id": mp.excel_tank.internal_id,
                            "name": mp.excel_tank.name,
                        },
                    }
                    for mp in confirmed_matches
                ],
                "unmatched_pdf": [
                    {
                        "internal_id": u.internal_id,
                        "name": u.tank.name,
                        "category": u.tank.category,
                        "code": u.tank.code,
                        "volume": str(u.tank.volume) if u.tank.volume is not None else None,
                        "reason": u.reason,
                        "source": u.tank.source.file_name,
                    }
                    for u in matching_result.unmatched_pdf
                ],
                "unmatched_excel": [
                    {
                        "internal_id": u.internal_id,
                        "name": u.tank.name,
                        "category": u.tank.category,
                        "volume": str(u.tank.volume) if u.tank.volume is not None else None,
                        "reason": u.reason,
                        "source": u.tank.source.file_name,
                    }
                    for u in matching_result.unmatched_excel
                ],
                "duplicate_candidates": duplicate_candidates,
            },
            "comparison": {
                "user_abs_threshold": str(user_abs_threshold) if user_abs_threshold is not None else None,
                "user_rel_threshold": str(user_rel_threshold) if user_rel_threshold is not None else None,
                "results": comparison_results,
                "summary": {
                    "total_pdf_compartments": summary.total_pdf_compartments,
                    "total_excel_tanks": summary.total_excel_tanks,
                    "matched_count": summary.matched_count,
                    "confirmed_match_count": summary.confirmed_match_count,
                    "unmatched_pdf_count": summary.unmatched_pdf_count,
                    "unmatched_excel_count": summary.unmatched_excel_count,
                    "duplicate_candidate_count": summary.duplicate_candidate_count,
                    "numerically_equal_count": summary.numerically_equal_count,
                    "within_threshold_count": summary.within_threshold_count,
                    "above_threshold_count": summary.above_threshold_count,
                    "threshold_not_set_count": summary.threshold_not_set_count,
                    "comparison_condition_unclear_count": summary.comparison_condition_unclear_count,
                    "not_comparable_count": summary.not_comparable_count,
                    "match_confirmation_needed_count": summary.match_confirmation_needed_count,
                },
            },
            "parsing_unparsed": {
                "excel_unparsed_rows": [
                    {
                        "sheet": info.sheet_name,
                        "row": raw.get("row"),
                        "value": raw.get("a_value"),
                        "reason": raw.get("reason"),
                    }
                    for info in excel_sheets.values()
                    for raw in info.raw_rows
                ],
            },
            "user_modification_history": [],
            "solar_status": solar_status,
            "solar_candidate_count": solar_candidate_count,
            "semantic_match_count": semantic_match_count,
            "solar_call_details": solar_call_details,
        }

        return AnalysisResultResponse(result=result)

    except ValueError as e:
        logger.error(f"파싱 오류: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception(f"예상치 못한 오류: {e}")
        raise HTTPException(status_code=500, detail=f"내부 오류: {str(e)}")


def _validate_files(cp_file: UploadFile, am_file: UploadFile) -> None:
    """파일 형식 검증."""
    cp_ext = cp_file.filename.rsplit(".", 1)[-1].lower() if "." in cp_file.filename else ""
    am_ext = am_file.filename.rsplit(".", 1)[-1].lower() if "." in am_file.filename else ""

    if cp_ext not in ["xlsx"]:
        raise HTTPException(
            status_code=400,
            detail=f"Capacity Plan은 .xlsx 파일만 지원합니다. 업로드된 파일: {cp_file.filename}",
        )
    if am_ext not in ["pdf"]:
        raise HTTPException(
            status_code=400,
            detail=f"AVEVA Marine Tankplan은 .pdf 파일만 지원합니다. 업로드된 파일: {am_file.filename}",
        )

    # 파일 크기 검증
    if cp_file.size and cp_file.size > 4 * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail="Capacity Plan 파일이 4MB를 초과합니다.",
        )
    if am_file.size and am_file.size > 4 * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail="AVEVA Marine Tankplan 파일이 4MB를 초과합니다.",
        )


def _generate_upload_id() -> str:
    """업로드 ID 생성."""
    import uuid
    return str(uuid.uuid4())[:8]


def _comparison_to_dict(comp_result: Any) -> dict[str, Any]:
    """ComparisonResult를 dict로 변환."""
    pdf_tank = comp_result.match_pair.pdf_tank
    excel_tank = comp_result.match_pair.excel_tank
    return {
        "pdf_internal_id": comp_result.pdf_internal_id,
        "excel_internal_id": comp_result.excel_internal_id,
        "pdf_tank_name": pdf_tank.name if pdf_tank else None,
        "excel_tank_name": excel_tank.name if excel_tank else None,
        "match_pair": {
            "pdf_internal_id": comp_result.match_pair.pdf_internal_id,
            "excel_internal_id": comp_result.match_pair.excel_internal_id,
            "match_method": comp_result.match_pair.match_method,
            "confidence": comp_result.match_pair.confidence,
        },
        "am_volume": str(comp_result.am_volume) if comp_result.am_volume is not None else None,
        "cp_volume": str(comp_result.cp_volume) if comp_result.cp_volume is not None else None,
        "is_comparable": comp_result.is_comparable,
        "comparable_reason": comp_result.comparable_reason,
        "signed_diff": str(comp_result.signed_diff) if comp_result.signed_diff is not None else None,
        "abs_diff": str(comp_result.abs_diff) if comp_result.abs_diff is not None else None,
        "rel_dev_pct": str(comp_result.rel_dev_pct) if comp_result.rel_dev_pct is not None else None,
        "rel_dev_uncalculable": comp_result.rel_dev_uncalculable,
        "status": comp_result.status,
        "above_abs_threshold": comp_result.above_abs_threshold,
        "above_rel_threshold": comp_result.above_rel_threshold,
        "sg_difference": comp_result.sg_difference,
    }
