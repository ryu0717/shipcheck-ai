"""보고서 생성 엔드포인트."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from ..reports.excel_report import generate_excel_report
from ..reports.pdf_report import generate_pdf_report
from ..models import ReportRequest
from .engineering_review import (
    analysis_fingerprint, _build_review_input, _review_ids, _validate_review_response,
)

logger = logging.getLogger(__name__)

router = APIRouter()


def _report_result(request: ReportRequest) -> dict[str, Any]:
    """AI를 호출하지 않고 현재 분석에 대응하는 검토 의견만 보고서로 전달한다."""
    result = dict(request.result)
    result.pop("engineering_review", None)
    result["engineering_review_notice"] = "현재 분석에 해당하는 AI 검토 결과가 포함되지 않았습니다."
    review = request.engineering_review
    if not isinstance(review, dict):
        return result
    if (review.get("upload_id") != request.upload_id
            or result.get("upload_id") != request.upload_id
            or review.get("analysis_fingerprint") != analysis_fingerprint(result)):
        result["engineering_review_notice"] = "현재 분석과 일치하지 않는 이전 AI 검토 결과는 제외했습니다."
        return result
    if review.get("status") not in ("success", "partial_success"):
        result["engineering_review_notice"] = "완료된 유효한 AI 검토 의견이 없어 포함하지 않았습니다."
        return result
    comparison = result.get("comparison") or {}
    review_input = _build_review_input(result, comparison.get("user_abs_threshold"),
                                      comparison.get("user_rel_threshold"))
    allowed = _review_ids(review_input)
    validated, excluded, errors = _validate_review_response(review, allowed)
    if not validated["findings"]:
        result["engineering_review_notice"] = "유효한 AI 검토 의견이 없어 포함하지 않았습니다."
        return result
    labels = {}
    for item in review_input["exceed_items"]:
        labels[item["finding_id"]] = " / ".join(str(item.get(k) or "미확인") for k in
                                                 ("excel_tank_name", "pdf_tank_name"))
    for item in review_input["unmatched_info"]:
        source = "Excel" if item.get("source_type") == "excel" else "PDF"
        labels[item["finding_id"]] = source + " · " + str(item.get("name") or "명칭 미확인")
    for item in review_input["duplicate_info"]:
        source = str(item.get("source") or "").lower()
        names = [str(r.get("name") or r.get("internal_id") or "미확인")
                 for r in item.get("original_records", [])]
        labels[item["finding_id"]] = ("Excel" if source == "excel" else "PDF") + " · " + " / ".join(names)
    for finding in validated["findings"]:
        finding["display_target"] = labels.get(finding["finding_id"], "검토 대상")
    partial = review.get("status") == "partial_success" or bool(excluded or errors)
    count = len(validated["findings"])
    total = len(allowed)
    validated.update({"status": "partial_success" if partial else "success",
                      "targets": {"total_targets": total}, "valid_count": count})
    result["engineering_review"] = validated
    result["engineering_review_notice"] = (
        f"AI 공학적 검토 {'부분 완료' if partial else '완료'}: 유효한 의견 {count}/{total}건 포함."
    )
    return result


@router.post("/report/excel", response_model=None)
async def report_excel(request: ReportRequest) -> Response:
    """Excel 보고서 생성 및 반환."""
    try:
        xlsx_bytes = generate_excel_report(_report_result(request))
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f"attachment; filename=shipcheck_report_{request.upload_id}.xlsx"
            },
        )
    except Exception as e:
        logger.exception(f"Excel 보고서 생성 오류: {e}")
        raise HTTPException(status_code=500, detail=f"Excel 보고서 생성 실패: {str(e)}")


@router.post("/report/pdf", response_model=None)
async def report_pdf(request: ReportRequest) -> Response:
    """PDF 보고서 생성 및 반환."""
    try:
        pdf_bytes = generate_pdf_report(_report_result(request))
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"attachment; filename=shipcheck_report_{request.upload_id}.pdf"
            },
        )
    except Exception as e:
        logger.exception(f"PDF 보고서 생성 오류: {e}")
        raise HTTPException(status_code=500, detail=f"PDF 보고서 생성 실패: {str(e)}")
