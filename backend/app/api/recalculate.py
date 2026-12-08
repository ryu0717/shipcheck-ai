"""재계산 엔드포인트.

클라이언트에서 수정된 매칭 및 편차 기준을 받아
비교 연산을 다시 수행하고 업데이트된 결과를 반환한다.
서버 측에서 데이터를 검증한다.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from ..models import (
    RecalculateRequest,
    AnalysisResultResponse,
)
from ..comparison.comparator import create_comparison_result
from ..comparison.calculator import calculate_diff
from ..models import ParsedTank, MatchPair

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/recalculate", response_model=AnalysisResultResponse)
async def recalculate(request: RecalculateRequest) -> AnalysisResultResponse:
    # 함수 진입 확인 마커
    import datetime as _dt2
    with open("/tmp/recalc_entry.log", "a") as _f2:
        _f2.write(f"[{_dt2.datetime.now()}] recalculate ENTER\n")
        _f2.flush()
    """
    사용자 수정 사항 반영 후 재계산.

    - 수정된 매칭 쌍 (추가/제거/변경)
    - 편차 기준 변경
    - 재계산된 비교 결과 반환
    """
    validated = request

    # 디버깅: request에서 파싱된 user_rel_threshold 확인
    with open("/tmp/recalc_entry.log", "a") as _f3:
        _f3.write(f"  request.user_rel_threshold={request.user_rel_threshold!r}, type={type(request.user_rel_threshold)}\n")
        _f3.flush()

    # 수정된 매칭 검증
    _validate_modified_matches(validated)

    # 기존 비교 결과 가져오기 및 인덱싱
    existing_results = validated.data.get("comparison", {}).get("results", [])
    existing_by_key: dict[tuple, dict] = {}
    for r in existing_results:
        key = (r.get("pdf_internal_id"), r.get("excel_internal_id"))
        if key[0] is not None or key[1] is not None:
            existing_by_key[key] = r

    # 수정된 매칭으로 비교 재계산
    modified_comparisons: list[dict[str, Any]] = []
    processed_keys: set[tuple] = set()

    for match_pair_data in validated.modified_matches:
        if match_pair_data.get("remove"):
            # 제거 표시 - 해당 키의 기존 결과를 제거 상태로 대체
            pdf_id = match_pair_data.get("pdf_internal_id")
            excel_id = match_pair_data.get("excel_internal_id")
            key = (pdf_id, excel_id)
            modified_comparisons.append({
                "pdf_internal_id": pdf_id,
                "excel_internal_id": excel_id,
                "status": "manually_removed",
                "comparison_detail": "사용자가 매칭을 제거했습니다.",
            })
            existing_by_key[key] = modified_comparisons[-1]
            processed_keys.add(key)
            continue

        # 새 매칭 또는 기존 매칭 수정
        pdf_id = match_pair_data.get("pdf_internal_id")
        excel_id = match_pair_data.get("excel_internal_id")

        if pdf_id is None or excel_id is None:
            logger.warning(f"재계산: ID 누락 - PDF:{pdf_id}, Excel:{excel_id}")
            modified_comparisons.append({
                "pdf_internal_id": pdf_id,
                "excel_internal_id": excel_id,
                "status": "missing_id",
                "comparison_detail": "매칭 항목에 내부 ID가 필요합니다.",
            })
            existing_by_key[(pdf_id, excel_id)] = modified_comparisons[-1]
            processed_keys.add((pdf_id, excel_id))
            continue

        # 원본 데이터에서 매칭 쌍 찾기 (클라이언트가 전달한 data 참조)
        pdf_tank = _find_tank_by_id(validated.data, "pdf", pdf_id)
        excel_tank = _find_tank_by_id(validated.data, "excel", excel_id)

        if pdf_tank is None or excel_tank is None:
            logger.warning(f"재계산: 탱크를 찾을 수 없음 - PDF:{pdf_id}, Excel:{excel_id}")
            modified_comparisons.append({
                "pdf_internal_id": pdf_id,
                "excel_internal_id": excel_id,
                "status": "tank_not_found",
                "comparison_detail": "참조된 탱크가 데이터에 없습니다.",
            })
            existing_by_key[(pdf_id, excel_id)] = modified_comparisons[-1]
            processed_keys.add((pdf_id, excel_id))
            continue

        # 비교 재계산 — _find_tank_by_id는 직렬화된 dict를 반환하므로 volume은 문자열.
        # calculate_diff는 Decimal를 기대하므로 여기서 변환한다.
        am_volume_raw = pdf_tank.get("volume") if isinstance(pdf_tank, dict) else (
            pdf_tank.volume if hasattr(pdf_tank, "volume") else None
        )
        cp_volume_raw = excel_tank.get("volume") if isinstance(excel_tank, dict) else (
            excel_tank.volume if hasattr(excel_tank, "volume") else None
        )
        am_volume = Decimal(am_volume_raw) if am_volume_raw not in (None, "") else None
        cp_volume = Decimal(cp_volume_raw) if cp_volume_raw not in (None, "") else None

        calc = calculate_diff(am_volume, cp_volume)

        # 비교 상태
        abs_diff = calc.get("abs_diff")
        rel_dev_pct = calc.get("rel_dev_pct")

        # 디버깅: 타입 확인 및 비교 결과 출력 (파일로 기록)
        import datetime
        _debug_log = (
            f"[{datetime.datetime.now()}] DEBUG recalculate: "
            f"user_abs={validated.user_abs_threshold!r} type={type(validated.user_abs_threshold)}, "
            f"abs_diff={abs_diff!r} type={type(abs_diff)}, "
            f"user_rel={validated.user_rel_threshold!r} type={type(validated.user_rel_threshold)}, "
            f"rel_dev_pct={rel_dev_pct!r} type={type(rel_dev_pct)}\n"
        )
        if abs_diff is not None and validated.user_abs_threshold is not None:
            _debug_log += (
                f"  [{datetime.datetime.now()}] DEBUG: {abs_diff} > {validated.user_abs_threshold} = "
                f"{abs_diff > validated.user_abs_threshold}\n"
            )
        if rel_dev_pct is not None and validated.user_rel_threshold is not None:
            _debug_log += (
                f"  [{datetime.datetime.now()}] DEBUG: abs({rel_dev_pct}) > {validated.user_rel_threshold} = "
                f"{abs(rel_dev_pct) > validated.user_rel_threshold}\n"
            )
        with open("/tmp/debug_recalc.log", "a") as _f:
            _f.write(_debug_log)
            _f.flush()

        above_abs = (
            validated.user_abs_threshold is not None
            and abs_diff is not None
            and abs_diff > validated.user_abs_threshold
        )
        above_rel = (
            validated.user_rel_threshold is not None
            and rel_dev_pct is not None
            and abs(rel_dev_pct) > validated.user_rel_threshold
        )

        if above_abs or above_rel:
            status = "above_threshold"
        elif calc.get("rel_dev_uncalculable"):
            status = "comparison_condition_unclear"
        elif abs_diff == 0:
            status = "numerically_equal"
        elif validated.user_abs_threshold is None and validated.user_rel_threshold is None:
            status = "threshold_not_set"
        else:
            status = "within_threshold"

        new_result = {
            "pdf_internal_id": pdf_id,
            "excel_internal_id": excel_id,
            "pdf_tank_name": pdf_tank.get("name") if isinstance(pdf_tank, dict) else (
                pdf_tank.name if hasattr(pdf_tank, "name") else None
            ),
            "excel_tank_name": excel_tank.get("name") if isinstance(excel_tank, dict) else (
                excel_tank.name if hasattr(excel_tank, "name") else None
            ),
            "am_volume": str(am_volume) if am_volume is not None else None,
            "cp_volume": str(cp_volume) if cp_volume is not None else None,
            "signed_diff": str(calc.get("signed_diff")) if calc.get("signed_diff") is not None else None,
            "abs_diff": str(abs_diff) if abs_diff is not None else None,
            "rel_dev_pct": str(rel_dev_pct) if rel_dev_pct is not None else None,
            "rel_dev_uncalculable": calc.get("rel_dev_uncalculable", False),
            "is_comparable": calc.get("rel_dev_uncalculable") is False,
            "status": status,
            "above_abs_threshold": above_abs,
            "above_rel_threshold": above_rel,
            "match_method": match_pair_data.get("match_method"),
            "user_confirmed": match_pair_data.get("user_confirmed", False),
            "comparison_detail": None,
        }
        modified_comparisons.append(new_result)
        existing_by_key[(pdf_id, excel_id)] = new_result
        processed_keys.add((pdf_id, excel_id))

    # 전체 결과 구성: 기존 결과에서 수정된 항목만 교체
    final_results: list[dict[str, Any]] = []
    for r in existing_results:
        key = (r.get("pdf_internal_id"), r.get("excel_internal_id"))
        if key in existing_by_key:
            final_results.append(existing_by_key[key])
        else:
            final_results.append(r)

    # 임계값 변경 시 모든 항목의 상태를 재계산 (modified_matches에 없어도)
    # modified_matches가 비어있을 때 임계값 변경에 따른 상태 갱신 누락 방지
    if validated.user_abs_threshold is not None or validated.user_rel_threshold is not None:
        import datetime as _dt3
        with open("/tmp/debug_recalc2.log", "a") as _f2b:
            _f2b.write(f"[{_dt3.datetime.now()}] SECOND_LOOP: thresholds set, existing_results={len(existing_results)}\n")
            _f2b.flush()
        for r in existing_results:
            key = (r.get("pdf_internal_id"), r.get("excel_internal_id"))
            if key in processed_keys:
                continue
            pdf_id, excel_id = key
            pdf_tank = _find_tank_by_id(validated.data, "pdf", pdf_id) if pdf_id else None
            excel_tank = _find_tank_by_id(validated.data, "excel", excel_id) if excel_id else None
            if pdf_tank is None or excel_tank is None:
                with open("/tmp/debug_recalc2.log", "a") as _f2c:
                    _f2c.write(f"[{_dt3.datetime.now()}] SECOND_LOOP: tank not found for {key}\n")
                    _f2c.flush()
                continue
            am_volume_raw = pdf_tank.get("volume") if isinstance(pdf_tank, dict) else (
                pdf_tank.volume if hasattr(pdf_tank, "volume") else None
            )
            cp_volume_raw = excel_tank.get("volume") if isinstance(excel_tank, dict) else (
                excel_tank.volume if hasattr(excel_tank, "volume") else None
            )
            am_volume = Decimal(am_volume_raw) if am_volume_raw not in (None, "") else None
            cp_volume = Decimal(cp_volume_raw) if cp_volume_raw not in (None, "") else None
            if am_volume is None or cp_volume is None:
                continue
            calc = calculate_diff(am_volume, cp_volume)
            abs_diff = calc.get("abs_diff")
            rel_dev_pct = calc.get("rel_dev_pct")
            above_abs = (
                validated.user_abs_threshold is not None
                and abs_diff is not None
                and abs_diff > validated.user_abs_threshold
            )
            above_rel = (
                validated.user_rel_threshold is not None
                and rel_dev_pct is not None
                and abs(rel_dev_pct) > validated.user_rel_threshold
            )
            if above_abs or above_rel:
                new_status = "above_threshold"
            elif calc.get("rel_dev_uncalculable"):
                new_status = "comparison_condition_unclear"
            elif abs_diff == 0:
                new_status = "numerically_equal"
            elif validated.user_abs_threshold is None and validated.user_rel_threshold is None:
                new_status = "threshold_not_set"
            else:
                new_status = "within_threshold"
            # 기존 항목을 업데이트된 상태로 교체
            updated = dict(r)
            updated["status"] = new_status
            updated["above_abs_threshold"] = above_abs
            updated["above_rel_threshold"] = above_rel
            updated["user_abs_threshold"] = str(validated.user_abs_threshold) if validated.user_abs_threshold is not None else None
            updated["user_rel_threshold"] = str(validated.user_rel_threshold) if validated.user_rel_threshold is not None else None
            if abs_diff is not None:
                updated["abs_diff"] = str(abs_diff)
            if rel_dev_pct is not None:
                updated["rel_dev_pct"] = str(rel_dev_pct)
            if am_volume is not None:
                updated["am_volume"] = str(am_volume)
            if cp_volume is not None:
                updated["cp_volume"] = str(cp_volume)
            existing_by_key[key] = updated
            final_results = [
                updated if (item.get("pdf_internal_id"), item.get("excel_internal_id")) == key else item
                for item in final_results
            ]

    # 처리되지 않은 새 항목 추가 (기존 결과에 없던 새 매칭)
    for key, new_r in existing_by_key.items():
        if key not in {(r.get("pdf_internal_id"), r.get("excel_internal_id")) for r in existing_results}:
            final_results.append(new_r)

    # 임계값 미설정 시 existing_by_key의 within_threshold 항목들을 threshold_not_set으로 변경
    if validated.user_abs_threshold is None and validated.user_rel_threshold is None:
        for key, item in existing_by_key.items():
            if item.get("status") in ("within_threshold", "above_threshold"):
                updated = dict(item)
                updated["status"] = "threshold_not_set"
                updated["above_abs_threshold"] = None
                updated["above_rel_threshold"] = None
                updated["user_abs_threshold"] = None
                updated["user_rel_threshold"] = None
                existing_by_key[key] = updated
                # final_results도 함께 갱신
                for i, r in enumerate(final_results):
                    if (r.get("pdf_internal_id"), r.get("excel_internal_id")) == key:
                        final_results[i] = updated
                        break

    # 수정된 결과로 summary 재계산
    from ..comparison.comparator import create_summary_stats
    from ..models import MatchingResult

    # 요약 통계 재계산을 위한 임시 MatchingResult 구성
    class TempMatchingResult:
        def __init__(self, matching_data: dict):
            self.pdf_count = matching_data.get("pdf_count", 0)
            self.excel_count = matching_data.get("excel_count", 0)
            self.match_count = len(matching_data.get("matched_pairs", []))
            self.confirmed_match_count = sum(
                1 for mp in matching_data.get("matched_pairs", [])
                if mp.get("user_confirmed")
                or (not mp.get("ai_suggested", False)
                    and (mp.get("match_method") != "uncertain"
                         or float(mp.get("confidence", "0") or "0") >= 0.7))
            )
            self.unmatched_pdf = matching_data.get("unmatched_pdf", [])
            self.unmatched_excel = matching_data.get("unmatched_excel", [])
            self.duplicate_candidates = matching_data.get("duplicate_candidates", [])

    temp_matching = TempMatchingResult(validated.data.get("matching", {}))
    for item in final_results:
        for kind, threshold in (("abs", validated.user_abs_threshold), ("rel", validated.user_rel_threshold)):
            item[f"user_{kind}_threshold"] = str(threshold) if threshold is not None else None
            if threshold is None:
                item[f"above_{kind}_threshold"] = None
    new_summary = create_summary_stats(temp_matching, final_results)

    # 전체 결과 구성 (원본 data + 수정된 비교)
    # 디버깅: validated.user_rel_threshold 확인
    with open("/tmp/recalc_entry.log", "a") as _f4:
        _f4.write(f"  validated.user_rel_threshold={validated.user_rel_threshold!r}\n")
        _f4.write(f"  str(validated.user_rel_threshold)={str(validated.user_rel_threshold)!r}\n")
        _f4.flush()
    result = {
        "upload_id": validated.upload_id,
        "capacity_plan": validated.data.get("capacity_plan"),
        "aveva_tankplan": validated.data.get("aveva_tankplan"),
        "matching": {
            "pdf_count": validated.data.get("matching", {}).get("pdf_count", 0),
            "excel_count": validated.data.get("matching", {}).get("excel_count", 0),
            "matched_pairs": validated.data.get("matching", {}).get("matched_pairs", []),
            "unmatched_pdf": validated.data.get("matching", {}).get("unmatched_pdf", []),
            "unmatched_excel": validated.data.get("matching", {}).get("unmatched_excel", []),
            "duplicate_candidates": validated.data.get("matching", {}).get("duplicate_candidates", []),
        },
        "comparison": {
            "user_abs_threshold": str(validated.user_abs_threshold) if validated.user_abs_threshold is not None else None,
            "user_rel_threshold": str(validated.user_rel_threshold) if validated.user_rel_threshold is not None else None,
            "results": final_results,
            "summary": {
                "total_pdf_compartments": new_summary.total_pdf_compartments,
                "total_excel_tanks": new_summary.total_excel_tanks,
                "matched_count": new_summary.matched_count,
                "confirmed_match_count": new_summary.confirmed_match_count,
                "unmatched_pdf_count": new_summary.unmatched_pdf_count,
                "unmatched_excel_count": new_summary.unmatched_excel_count,
                "duplicate_candidate_count": new_summary.duplicate_candidate_count,
                "numerically_equal_count": new_summary.numerically_equal_count,
                "within_threshold_count": new_summary.within_threshold_count,
                "above_threshold_count": new_summary.above_threshold_count,
                "threshold_not_set_count": new_summary.threshold_not_set_count,
                "comparison_condition_unclear_count": new_summary.comparison_condition_unclear_count,
                "not_comparable_count": new_summary.not_comparable_count,
                "match_confirmation_needed_count": new_summary.match_confirmation_needed_count,
            },
        },
        "solar_status": validated.data.get("solar_status", "api_not_available"),
        "solar_call_details": validated.data.get("solar_call_details"),
        "user_modification_history": validated.data.get("user_modification_history", []),
    }

    # 디버깅: 최종 result의 user_rel_threshold 확인
    with open("/tmp/recalc_entry.log", "a") as _f5:
        _f5.write(f"  result.comparison.user_rel_threshold={result['comparison']['user_rel_threshold']!r}\n")
        _f5.write(f"  result.comparison.user_abs_threshold={result['comparison']['user_abs_threshold']!r}\n")
        _f5.flush()

    return AnalysisResultResponse(result=result)


def _validate_modified_matches(request: RecalculateRequest) -> None:
    """수정된 매칭 검증."""
    for m in request.modified_matches:
        pdf_id = m.get("pdf_internal_id")
        excel_id = m.get("excel_internal_id")

        if pdf_id is None and excel_id is None:
            raise HTTPException(
                status_code=400,
                detail="수정된 매칭 항목에는 pdf_internal_id 또는 excel_internal_id가 필요합니다.",
            )


def _find_tank_by_id(data: dict[str, Any], source: str, internal_id: str) -> dict | None:
    """데이터에서 내부 ID로 탱크 찾기.

    analyze 응답의 data 키 구조:
      - data['capacity_plan']  = Excel 데이터 (sheets[].tanks[] 구조, Excel internal_id 사용)
      - data['aveva_tankplan'] = PDF 데이터 (categories[].compartments[] 구조, PDF internal_id 사용)
    source 파라미터:
      - 'pdf'   → PDF 원문 탱크 → data['aveva_tankplan'].categories[].compartments[]에서 pdf_internal_id 검색
      - 'excel' → Excel 원문 탱크 → data['capacity_plan'].sheets[].tanks[]에서 excel_internal_id 검색
    """
    if source == "pdf":
        for cat in data.get("aveva_tankplan", {}).get("categories", []):
            for t in cat.get("compartments", []):
                if t.get("internal_id") == internal_id:
                    return t
    elif source == "excel":
        for sheet in data.get("capacity_plan", {}).get("sheets", []):
            for t in sheet.get("tanks", []):
                if t.get("internal_id") == internal_id:
                    return t
    return None
