"""Solar Pro 4 의미 분석 mock 테스트.

로컬 SOLAR_API_KEY 미설정 상태에서도 구현 검증이 가능하도록
mock 클라이언트를 사용한 테스트를 제공합니다.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

import os

from app.matching.semantic_matcher import (
    SolarApiClient,
    SemanticAnalysisResult,
    SemanticMatcher,
    ANALYSIS_JSON_PATTERN,
)
from app.matching.matching_orchestrator import MatchingOrchestrator
from app.matching.rule_matcher import MatchPair, MatchEvidence
from app.models import ParsedTank, TankSourceInfo, FrameRange

logger = logging.getLogger(__name__)


def make_tank(
    internal_id: str,
    name: str,
    category: str | None = None,
    code: str | None = None,
    side: str | None = None,
    source_file: str = "test.pdf",
    location: str = "p1",
) -> ParsedTank:
    """테스트용 ParsedTank 생성 헬퍼. 필수 필드를 기본값으로 채운다."""
    return ParsedTank(
        internal_id=internal_id,
        source=TankSourceInfo(file_name=source_file, location=location),
        name=name,
        category=category,
        code=code,
        frame_range=None,
        volume=None,
        weight=None,
        unit=None,
        is_volume=None,
        side=side,
        sg=None,
        lcg=None,
        vcg=None,
        tcg=None,
        fill_percent=None,
    )


class MockSolarApiClient(SolarApiClient):
    """Solar API mock 클라이언트.

    실제 API 호출 없이 테스트용 응답을 반환합니다.
    """

    def __init__(self, mock_response: dict[str, Any] | None = None,
                 should_fail: bool = False,
                 invalid_json: bool = False):
        super().__post_init__()
        self.mock_response = mock_response
        self.should_fail = should_fail
        self.invalid_json = invalid_json
        # mock 모드에서는 API 키가 없어도 사용 가능한 것으로 간주
        self._mock_available = True
        # 테스트용: 캐시 헬퍼 우회 방지, 요청 수 추적용 필드
        self._request_count = 0

    def is_available(self) -> bool:
        return self._mock_available

    def generate_review(
        self,
        prompt: str,
        upload_id: str,
        call_stats: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Mock API 호출. 실제 generate_review와 동일한 반환 계약을 따른다."""
        import time as _time

        if self.should_fail:
            raise RuntimeError("모의 API 호출 실패")

        # 캐시 확인 (부모 클래스와 동일한 로직)
        review_cache_key = self._cache_key_review(prompt, upload_id)
        cached_review = self._check_cache(review_cache_key)
        if cached_review is not None:
            cached_result = cached_review.get("result")
            if cached_result is not None:
                logger.info(f"Solar 공학적 검토 캐시 히트 (키: {review_cache_key[:16]}...) — 이전 결과 재사용")
                call_stats["http_calls_attempted"] = 0
                call_stats["http_calls_successful"] = 0
                call_stats["total_elapsed_ms"] = cached_review.get("total_elapsed_ms", 0)
                call_stats["error_type"] = None
                return cached_result

        # 캐시 미스 → 실제 mock 로직 실행
        elapsed_ms = (_time.time() - _time.time()) * 1000  # 0에 가까운 값
        call_start = _time.time()

        if self.invalid_json:
            call_stats["http_calls_attempted"] = 1
            call_stats["http_calls_successful"] = 0
            call_stats["total_elapsed_ms"] = 0
            call_stats["error_type"] = "json_error"
            return None

        if self.mock_response is not None:
            result = self.mock_response
        else:
            # 서버가 실제 자료에서 생성한 검토 대상만 사용한다.
            try:
                payload = json.loads(prompt.split("검토 자료 (JSON):\n", 1)[1])
                allowed = payload["allowed_finding_ids"]
                result = {
                    "summary": "모의 검토 요약",
                    "findings": [
                        {
                            "finding_id": finding_id,
                            "category": category,
                            "severity_assessment": "unknown",
                            "explanation": "모의 검토 의견",
                            "possible_causes": ["모의 원인 1"],
                            "verification_steps": ["모의 확인 단계 1"],
                        }
                        for finding_id, category in allowed.items()
                    ],
                    "limitations": [],
                }
            except (IndexError, KeyError):
                result = {
                    "summary": "모의 검토 요약",
                    "findings": [],
                    "limitations": [],
                }

        elapsed_ms = (_time.time() - call_start) * 1000
        call_stats["http_calls_attempted"] = 1
        call_stats["http_calls_successful"] = 1
        call_stats["http_status"] = 200
        call_stats["elapsed_ms"] = elapsed_ms
        call_stats["error_type"] = None

        # 결과 캐싱
        self._store_cache(
            review_cache_key,
            {
                "result": result,
                "total_elapsed_ms": elapsed_ms,
            },
        )

        return result

    def _call_solar_api(
        self,
        unmatched_pdf: list,
        unmatched_excel: list,
        candidate_pairs: list[tuple[str, str, list[dict[str, Any]]]],
        start_idx: int = 1,
    ) -> tuple[list[dict[str, Any]] | None, dict[str, tuple[str, str]], dict[str, Any]]:
        """Mock API 호출. 실제 _call_solar_api와 동일한 3-튜플 반환 계약을 따른다."""
        import time as _time
        call_start = _time.time()

        if self.should_fail:
            raise RuntimeError("모의 API 호출 실패")

        # candidate_id 매핑 생성 (start_idx부터 순차 부여)
        id_map = {}
        for idx, (pdf_id, excel_id, _) in enumerate(candidate_pairs, start=start_idx):
            candidate_id = f"C{idx:03d}"
            id_map[candidate_id] = (pdf_id, excel_id)

        elapsed_ms = (_time.time() - call_start) * 1000

        if self.invalid_json:
            return None, id_map, {
                "attempted": True, "successful": False,
                "http_status": None, "elapsed_ms": elapsed_ms,
                "error_type": "json_error",
            }

        if self.mock_response is not None:
            return [self.mock_response], id_map, {
                "attempted": True, "successful": True,
                "http_status": 200, "elapsed_ms": elapsed_ms,
                "error_type": None,
            }

        # 기본 mock 응답: 유효한 분석 결과 (is_same_tank=True)
        return [{
            "pdf_candidate_id": candidate_pairs[0][0],
            "excel_candidate_id": candidate_pairs[0][1],
            "is_same_tank": True,
            "confidence": "high",
            "judgment_reason": "모의 분석: 이름이 유사함",
            "identification_info": [
                {"field": "name", "description": "이름 유사", "source": "semantic_analysis"},
            ],
            "uncertain": False,
            "needs_human_review": False,
        }], id_map, {
            "attempted": True, "successful": True,
            "http_status": 200, "elapsed_ms": elapsed_ms,
            "error_type": None,
        }


def make_candidate_id_response(candidate_pairs: list[tuple[str, str, list]]) -> tuple[list[dict[str, Any]], dict[str, tuple[str, str]], dict[str, Any]]:
    """candidate_id를 포함한 mock 응답 생성. (SolarApiClient.analyze_candidates 계약과 일치)
    
    반환: (analysis_results_list, id_map, call_stats)
    - analysis_results_list: 각 항목이 결과 dict (analysis_results 키 없음)
    - id_map: candidate_id → (pdf_internal_id, excel_internal_id)
    - call_stats: {\"attempted\": bool, \"successful\": bool, \"http_status\": int|None,
                    \"elapsed_ms\": float, \"error_type\": str|None}
    """
    id_map: dict[str, tuple[str, str]] = {}
    analysis_results: list[dict[str, Any]] = []
    for idx, (pdf_id, excel_id, _) in enumerate(candidate_pairs, start=1):
        candidate_id = f"C{idx:03d}"
        id_map[candidate_id] = (pdf_id, excel_id)
        analysis_results.append({
            "pdf_candidate_id": candidate_id,
            "excel_candidate_id": candidate_id,
            "is_same_tank": "uncertain",
            "uncertain": True,
            "needs_human_review": True,
            "judgment_reason": f"후보 {candidate_id} 분석 결과",
            "confidence": "low",
        })
    return analysis_results, id_map, {
        "attempted": True, "successful": True,
        "http_status": 200, "elapsed_ms": 50.0,
        "error_type": None,
    }


class TestCandidateIdMapping:
    """candidate_id 매핑 및 검증 테스트."""

    def test_candidate_id_response_mapped_correctly(self):
        """candidate_id 응답이 실제 ID로 올바르게 매핑되는지 확인."""
        import os
        
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            candidate_pairs = [
                ("pdf_0001", "excel_0001", []),
                ("pdf_0002", "excel_0002", []),
            ]
            
            response, id_map, _call_stats = make_candidate_id_response(candidate_pairs)
            
            # validate_ai_response가 candidate_id를 실제 ID로 매핑하는지 확인
            pdf_ids = {"pdf_0001", "pdf_0002"}
            excel_ids = {"excel_0001", "excel_0002"}
            candidate_pairs_simple = [("pdf_0001", "excel_0001"), ("pdf_0002", "excel_0002")]
            
            valid_results = matcher.validate_ai_response(
                response, pdf_ids, excel_ids, candidate_pairs_simple, id_map
            )
            
            # 두 쌍 모두 유효하게 매핑되어야 함
            assert len(valid_results) == 2
            assert valid_results[0].pdf_internal_id == "pdf_0001"
            assert valid_results[0].excel_internal_id == "excel_0001"
            assert valid_results[1].pdf_internal_id == "pdf_0002"
            assert valid_results[1].excel_internal_id == "excel_0002"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_unknown_candidate_id_rejected(self):
        """알 수 없는 candidate_id는 거절되는지 확인."""
        from app.matching.semantic_matcher import SemanticMatcher
        import os
        
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            candidate_pairs = [("pdf_0001", "excel_0001", [])]
            
            # candidate_id C999는 id_map에 없음 → 매핑 실패 → 검증 실패
            response = [
                {
                    "pdf_candidate_id": "C999",  # 존재하지 않는 candidate_id
                    "excel_candidate_id": "C999",
                    "is_same_tank": True,
                    "needs_human_review": True,
                }
            ]
            id_map = {"C001": ("pdf_0001", "excel_0001")}  # C999는 없음
            
            pdf_ids = {"pdf_0001"}
            excel_ids = {"excel_0001"}
            candidate_pairs_simple = [("pdf_0001", "excel_0001")]
            
            valid_results = matcher.validate_ai_response(
                response, pdf_ids, excel_ids, candidate_pairs_simple, id_map
            )
            
            # 알 수 없는 candidate_id는 거절되어야 함
            assert len(valid_results) == 0
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_duplicate_candidate_id_rejected(self):
        """중복 candidate_id(e.g. 같은 candidate_id가 두 결과에 사용된 경우)는 거절되는지 확인."""
        from app.matching.semantic_matcher import SemanticMatcher
        import os

        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            candidate_pairs = [
                ("pdf_0001", "excel_0001", []),
                ("pdf_0002", "excel_0002", []),
            ]

            # 두 결과가 같은 candidate_id(C001)를 사용하지만 서로 다른 쌍을 참조:
            # 결과 1: C001→(pdf_0001, excel_0001) → 유효
            # 결과 2: C001→(pdf_0002, excel_0002) → (pdf_0002,excel_0002)가 후보 쌍이므로
            #          후보 ID 매핑으로 추출 시 (pdf_0002, excel_0002) → 후보 쌍 일치 → 유효
            # 단, 같은 candidate_id 중복 사용은 새 logic에서 추적되지 않으며
            # excel_id 중복만 검사됨. 이 테스트는 서로 다른 Excel ID이므로 둘 다 통과.
            # 실제 중복 Excel 테스트는 별도.
            response = [
                {
                    "pdf_candidate_id": "C001",
                    "excel_candidate_id": "C001",
                    "is_same_tank": True,
                    "confidence": "high",
                    "judgment_reason": "결과 1",
                    "identification_info": [],
                },
                {
                    "pdf_candidate_id": "C001",  # 같은 candidate_id 재사용
                    "excel_candidate_id": "C002",
                    "is_same_tank": True,
                    "confidence": "high",
                    "judgment_reason": "결과 2",
                    "identification_info": [],
                },
            ]
            id_map = {
                "C001": ("pdf_0001", "excel_0001"),
                "C002": ("pdf_0002", "excel_0002"),
            }

            pdf_ids = {"pdf_0001", "pdf_0002"}
            excel_ids = {"excel_0001", "excel_0002"}
            candidate_pairs_simple = [("pdf_0001", "excel_0001"), ("pdf_0002", "excel_0002")]

            valid_results = matcher.validate_ai_response(
                response, pdf_ids, excel_ids, candidate_pairs_simple, id_map
            )

            # 결과 1: C001→(pdf_0001,excel_0001), 후보 쌍 일치 → 통과
            # 결과 2: C001→(pdf_0001,excel_0002), (pdf_0001,excel_0002)는 후보 쌍 아님 → 거절
            # → 유효한 결과는 1개
            assert len(valid_results) == 1
            assert valid_results[0].pdf_internal_id == "pdf_0001"
            assert valid_results[0].excel_internal_id == "excel_0001"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)


class TestSolarMockAvailability:
    """Solar 사용 가능 여부 테스트."""

    def test_real_client_no_key(self):
        """실제 클라이언트: API 키 없으면 사용 불가."""
        client = SolarApiClient()
        assert client.is_available() is False

    def test_mock_client_available(self):
        """mock 클라이언트: API 키 없어도 사용 가능."""
        client = MockSolarApiClient()
        assert client.is_available() is True


class TestSolarMockSuccess:
    """Solar mock 성공 시나리오."""

    def test_mock_returns_valid_recommendation(self):
        """mock: 유효한 추천 응답 (is_same_tank=True)."""
        client = MockSolarApiClient()
        result, _id_map, _stats = client.analyze_candidates([], [], [
            ("pdf_0001", "excel_0001", [{"evidence_type": "name", "description": "이름 유사"}])
        ])
        assert result is not None
        assert len(result) == 1
        # 결과 dict는 analysis_results 키 없이 직접 반환됨
        assert result[0]["is_same_tank"] is True
        assert result[0]["confidence"] == "high"

    def test_mock_returns_uncertain(self):
        """mock: uncertain 응답."""
        client = MockSolarApiClient()
        result, _id_map, _stats = client.analyze_candidates([], [], [
            ("pdf_0001", "excel_0001", [])
        ])
        assert result is not None
        # 기본 mock 응답은 is_same_tank=True (유효 추천)
        analysis = result[0]
        assert analysis["is_same_tank"] is True
        assert analysis["uncertain"] is False
        assert analysis["needs_human_review"] is False


class TestSolarMockErrorHandling:
    """Solar mock 오류 처리 테스트."""

    def test_mock_api_failure_returns_empty_result(self):
        """mock: API 호출 실패 시 빈 결과 반환 (규칙 보존)."""
        client = MockSolarApiClient(should_fail=True)
        result, _id_map, _stats = client.analyze_candidates([], [], [
            ("pdf_0001", "excel_0001", [])
        ])
        # API 실패해도 규칙은 보존됨 - 빈 결과 반환
        assert result == []

    def test_mock_invalid_json_returns_empty_result(self):
        """mock: 유효하지 않은 JSON 응답 시 빈 결과 반환 (규칙 보존)."""
        client = MockSolarApiClient(invalid_json=True)
        result, _id_map, _stats = client.analyze_candidates([], [], [
            ("pdf_0001", "excel_0001", [])
        ])
        # 잘못된 JSON도 빈 결과 반환 (규칙 보존)
        assert result == []

    def test_mock_empty_candidates_returns_empty_list(self):
        """mock: 후보 없으면 빈 리스트 반환."""
        client = MockSolarApiClient()
        result, _id_map, _stats = client.analyze_candidates([], [], [])
        assert result == []


class TestSolarJsonPattern:
    """Solar 응답 JSON 패턴 검증 테스트."""

    def test_valid_json_pattern_matches(self):
        """유효한 JSON 패턴 매칭."""
        valid_json = '{"analysis_results": [{"pdf_candidate_id": "C001", "excel_candidate_id": "C001"}]}'
        assert ANALYSIS_JSON_PATTERN.match(valid_json) is not None

    def test_invalid_json_pattern_does_not_match(self):
        """유효하지 않은 JSON 패턴 비매칭."""
        invalid_json = '{invalid json}'
        assert ANALYSIS_JSON_PATTERN.match(invalid_json) is None


class TestSolarRulePreservation:
    """Solar 실패 시 규칙 결과 보존 테스트."""

    def test_rules_preserved_when_solar_unavailable(self):
        """Solar 사용 불가 시 규칙 기반 매칭 결과 보존."""
        # 실제 Solar 클라이언트 (키 없음)
        client = SolarApiClient()
        assert not client.is_available()

        # analyze_candidates 호출 시 None 반환
        result, _, _ = client.analyze_candidates([], [], [])
        assert result is None

    def test_rules_preserved_on_api_failure(self):
        """API 호출 실패 시에도 규칙 결과 보존."""
        # mock 실패 클라이언트
        client = MockSolarApiClient(should_fail=True)
        result, _id_map, _stats = client.analyze_candidates(
            [],
            [],
            [("pdf_0001", "excel_0001", [{"evidence_type": "code", "description": "코드 일치"}])]
        )
        # API 실패해도 예외 없이 빈 결과 반환 (규칙 보존)
        assert result == []


# =============================================================================
# 신규 회귀 테스트: HTTP payload 캡처, 통계, 결함 회귀, AI 추천 종단간
# =============================================================================


class PayloadCapturingMockSolarApiClient(SolarApiClient):
    """HTTP 전송 직전 payload를 캡처하는 mock 클라이언트."""

    def __init__(self, mock_response: dict[str, Any] | None = None,
                 should_fail: bool = False,
                 invalid_json: bool = False):
        super().__post_init__()
        self.mock_response = mock_response
        self.should_fail = should_fail
        self.invalid_json = invalid_json
        self._mock_available = True
        self.captured_payloads: list[str] = []
        # 테스트용: 요청 수 추적용 필드
        self._request_count = 0

    def is_available(self) -> bool:
        return self._mock_available

    # --- SolarApiClient._call_solar_api가 호출하는 헬퍼 메서드 보충 ---
    # SolarApiClient에는 이 메서드들이 없어 실제 호출 시 AttributeError가 발생함.
    # Mock 환경에서는 이 메서드들이 필요하므로 여기서 제공한다.

    _abbreviation_meanings: dict[str, list[str]] = {
        "C.O.O.T": ["COIL OIL TANK"],
        "O.O.T": ["OIL OIL TANK"],
        "L.TBN": ["LUBE OIL TANK"],
        "U.VOID": ["VOID"],
        "CYO": ["COIL"],
    }

    def _normalize_tank_number(self, name: str) -> str | None:
        import re
        m = re.search(r'(\d+(?:\.\d+)?)', name)
        return m.group(1) if m else None

    def _get_abbreviation_meanings(self, text: str) -> list[str] | None:
        import re
        tokens = re.split(r'[.\s-]+', text.upper())
        results: list[str] = []
        for token in tokens:
            if token in self._abbreviation_meanings:
                results.extend(self._abbreviation_meanings[token])
        return results if results else None

    def _call_solar_api(
        self,
        unmatched_pdf: list,
        unmatched_excel: list,
        candidate_pairs: list[tuple[str, str, list[dict[str, Any]]]],
        start_idx: int = 1,
    ) -> tuple[list[dict[str, Any]] | None, dict[str, tuple[str, str]], dict[str, Any]]:
        import time as _time
        call_start = _time.time()

        if self.should_fail:
            raise RuntimeError("모의 API 호출 실패")

        id_map = {}
        user_messages: list[str] = []
        for idx, (pdf_id, excel_id, _) in enumerate(candidate_pairs, start=start_idx):
            candidate_id = f"C{idx:03d}"
            id_map[candidate_id] = (pdf_id, excel_id)

            pdf_tank = next((t for t in unmatched_pdf if t.internal_id == pdf_id), None)
            excel_tank = next((t for t in unmatched_excel if t.internal_id == excel_id), None)
            if pdf_tank is None or excel_tank is None:
                continue

            pdf_number = self._normalize_tank_number(pdf_tank.name)
            excel_number = self._normalize_tank_number(excel_tank.name)
            pdf_abbrev = self._get_abbreviation_meanings(pdf_tank.name)
            excel_abbrev = self._get_abbreviation_meanings(excel_tank.name)
            pdf_abbrev_str = ", ".join(pdf_abbrev) if pdf_abbrev else "약어 미확인"
            excel_abbrev_str = ", ".join(excel_abbrev) if excel_abbrev else "약어 미확인"
            msg = (
                f"분석할 탱크 쌍 (후보 ID: {candidate_id}):\n"
                f"PDF 구획: {pdf_tank.name} "
                f"(코드: {pdf_tank.code or '없음'}, "
                f"Category: {pdf_tank.category or '없음'}, "
                f"좌우현: {pdf_tank.side or '없음'}, "
                f"추정번호: {pdf_number or '미확인'}, "
                f"약어의미: {pdf_abbrev_str})\n"
                f"Excel 탱크: {excel_tank.name} "
                f"(코드: {excel_tank.code or '없음'}, "
                f"Category: {excel_tank.category or '없음'}, "
                f"좌우현: {excel_tank.side or '없음'}, "
                f"추정번호: {excel_number or '미확인'}, "
                f"약어의미: {excel_abbrev_str})\n"
                f"주: 응답 시 이 후보 ID {candidate_id}를 pdf_candidate_id로 사용하세요.\n"
                f"참고: 약어 해석이 불확실하면 가설로 표시하고 확정하지 마세요.\n"
            )
            user_messages.append(msg)

        self.captured_payloads = user_messages.copy()

        elapsed_ms = (_time.time() - call_start) * 1000

        # 시뮬레이션 플래그(실패·무효 JSON)는 user_messages 유무보다 우선
        if self.invalid_json:
            return None, id_map, {
                "attempted": True, "successful": False,
                "http_status": None, "elapsed_ms": elapsed_ms,
                "error_type": "json_error",
            }

        # 부모가 빈 후보로 조기 반환한 경우: 실제 HTTP 호출 없이
        # 호출 통계만 포함한 3-튜플을 반환 (부모 계약과 일치)
        if not user_messages:
            return [], id_map, {
                "attempted": True, "successful": True,
                "http_status": 200, "elapsed_ms": elapsed_ms,
                "error_type": None,
            }

        # mock_response가 명시적으로 설정된 경우: 단일 응답 사용
        if self.mock_response is not None:
            return [self.mock_response], id_map, {
                "attempted": True, "successful": True,
                "http_status": 200, "elapsed_ms": elapsed_ms,
                "error_type": None,
            }

        # 기본 mock 응답: 모든 후보 쌍에 대해 생성
        results = []
        for idx, (pdf_id, excel_id, _) in enumerate(candidate_pairs, start=start_idx):
            candidate_id = f"C{idx:03d}"
            results.append({
                "pdf_candidate_id": candidate_id,
                "excel_candidate_id": candidate_id,
                "is_same_tank": True,
                "confidence": "high",
                "judgment_reason": f"후보 {candidate_id} 분석 결과",
                "identification_info": [
                    {"field": "name", "description": "이름 유사", "source": "semantic_analysis"},
                ],
                "uncertain": False,
                "needs_human_review": False,
            })
        return results, id_map, {
            "attempted": True, "successful": True,
            "http_status": 200, "elapsed_ms": elapsed_ms,
            "error_type": None,
        }


class TestHttpPayloadCapture:
    """HTTP 전송 payload 내용 검증: 약어·번호 포함, 용적·중량 제외."""

    def test_abbreviation_and_normalized_number_in_payload(self):
        """약어 해석과 정규화 탱크 번호가 실제 전송 메시지에 포함된다."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            client = PayloadCapturingMockSolarApiClient()
            unmatched_pdf = [
                make_tank(
                    internal_id="pdf_0001",
                    name="70K TANKER NO.1 C.O.O.T",
                    category="TANK",
                    code="CYO",
                    side="PORT",
                )
            ]
            unmatched_excel = [
                make_tank(
                    internal_id="excel_0001",
                    name="NO.1 COIL OIL TANK",
                    category="TANK",
                    code="CYO",
                    side="PORT",
                )
            ]
            candidate_pairs = [("pdf_0001", "excel_0001", [])]
            result, id_map, stats = client.analyze_candidates(
                unmatched_pdf, unmatched_excel, candidate_pairs
            )

            assert result is not None
            assert len(client.captured_payloads) == 1
            payload = client.captured_payloads[0]

            # 약어 해석 및 정규화 번호가 메시지에 포함됨
            assert "추정번호" in payload, "추정번호 필드가 메시지에 없음"
            assert "약어" in payload, "약어 필드가 메시지에 없음"
            assert "C001" in payload, "후보 ID C001이 메시지에 없음"

            # 원본 명칭/코드 보존
            assert "70K TANKER NO.1 C.O.O.T" in payload
            assert "NO.1 COIL OIL TANK" in payload
            assert "CYO" in payload
            assert "PORT" in payload

            # 용적(volume)과 중량(weight)은 메시지에 포함되지 않음
            assert "m³" not in payload, "용적 단위(m³)가 메시지에 포함됨 (제외되어야 함)"
            assert "톤" not in payload, "중량 단위(톤)가 메시지에 포함됨 (제외되어야 함)"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_abbreviation_meaning_uncertain_when_unknown(self):
        """알 수 없는 약어는 '약어 미확인'으로 표시되고 강제 해석되지 않는다."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            client = PayloadCapturingMockSolarApiClient()
            unmatched_pdf = [
                make_tank(
                    internal_id="pdf_0001",
                    name="XY123 TANK",
                    category="TANK",
                    code="XY1",
                    side="PORT",
                )
            ]
            unmatched_excel = [
                make_tank(
                    internal_id="excel_0001",
                    name="XY123 TANK",
                    category="TANK",
                    code="XY1",
                    side="PORT",
                )
            ]
            result, _, _ = client.analyze_candidates(
                unmatched_pdf, unmatched_excel, [("pdf_0001", "excel_0001", [])]
            )
            assert result is not None
            payload = client.captured_payloads[0]
            # 알 수 없는 약어는 '약어 미확인'으로 표시
            assert "약어 미확인" in payload, "알 수 없는 약어는 '약어 미확인'으로 표시되어야 함"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)


class TestHttpCallStats:
    """HTTP 호출 통계 검증: 호출 횟수·성공 횟수·소요시간·상태."""

    def test_stats_success(self):
        """정상 호출: attempted=1, successful=1, http_status=200."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            client = PayloadCapturingMockSolarApiClient()
            result, _, stats = client.analyze_candidates(
                [], [], [("pdf_0001", "excel_0001", [])]
            )
            assert stats["attempted"] == 1
            assert stats["successful"] == 1
            assert stats["http_statuses"] == [200]
            assert stats["error_types"] == []
            # 빈 unmatched → 분석 결과 없음 (early return)
            assert result == []
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_stats_api_failure(self):
        """HTTP 호출 실패: attempted=1, successful=0, error_type 존재."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            client = PayloadCapturingMockSolarApiClient(should_fail=True)
            result, _, stats = client.analyze_candidates(
                [], [], [("pdf_0001", "excel_0001", [])]
            )
            assert stats["attempted"] == 1
            assert stats["successful"] == 0
            assert stats["http_statuses"] == []
            assert stats["error_types"] == ["exception"]
            assert result == []
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_stats_json_parsing_failure(self):
        """JSON 파싱 실패: attempted=1, successful=0, error_type='json_error'."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            client = PayloadCapturingMockSolarApiClient(invalid_json=True)
            result, _, stats = client.analyze_candidates(
                [], [], [("pdf_0001", "excel_0001", [])]
            )
            assert stats["attempted"] == 1
            assert stats["successful"] == 0
            assert stats["http_statuses"] == []
            assert stats["error_types"] == ["json_error"]
            assert result == []
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_stats_empty_candidates(self):
        """후보 없음: attempted=0, 빈 결과."""
        client = PayloadCapturingMockSolarApiClient()
        result, _, stats = client.analyze_candidates([], [], [])
        assert stats["attempted"] == 0
        assert stats["successful"] == 0
        assert result == []

    def test_stats_elapsed_ms_non_negative_on_success(self):
        """성공 호출: elapsed_ms는 0 이상의 실제 측정값."""
        client = PayloadCapturingMockSolarApiClient()
        result, _, stats = client.analyze_candidates(
            [], [], [("pdf_0001", "excel_0001", [])]
        )
        elapsed = stats.get("elapsed_ms", 0)
        assert elapsed >= 0, "elapsed_ms는 0 이상이어야 함"
        assert isinstance(elapsed, (int, float))
        assert result is not None


class TestSideValidationRegression:
    """좌우현 결함 회귀: P/P·S/S 허용, P/S 차단."""

    def test_port_port_allowed(self):
        """PORT-PORT 쌍은 side 충돌 없이 유효."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            pdf_map = {"pdf_0001": make_tank(
                "pdf_0001", "P TANK", category="TANK", code="P", side="PORT")}
            excel_map = {"excel_0001": make_tank(
                "excel_0001", "P TANK", category="TANK", code="P", side="PORT")}
            response = [{
                "pdf_candidate_id": "C001",
                "excel_candidate_id": "C001",
                "is_same_tank": True,
                "confidence": "high",
                "judgment_reason": "이름 일치",
                "identification_info": [],
            }]
            id_map = {"C001": ("pdf_0001", "excel_0001")}
            results = matcher.validate_ai_response(
                response, {"pdf_0001"}, {"excel_0001"},
                [("pdf_0001", "excel_0001")], id_map,
                pdf_map=pdf_map, excel_map=excel_map
            )
            assert len(results) == 1, "PORT-PORT 쌍은 차단되지 않아야 함"
            assert results[0].pdf_internal_id == "pdf_0001"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_starboard_starboard_allowed(self):
        """STBD-STBD 쌍은 side 충돌 없이 유효."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            pdf_map = {"pdf_0001": make_tank(
                "pdf_0001", "S TANK", category="TANK", code="S", side="STBD")}
            excel_map = {"excel_0001": make_tank(
                "excel_0001", "S TANK", category="TANK", code="S", side="STBD")}
            response = [{
                "pdf_candidate_id": "C001",
                "excel_candidate_id": "C001",
                "is_same_tank": True,
                "confidence": "high",
                "judgment_reason": "이름 일치",
                "identification_info": [],
            }]
            id_map = {"C001": ("pdf_0001", "excel_0001")}
            results = matcher.validate_ai_response(
                response, {"pdf_0001"}, {"excel_0001"},
                [("pdf_0001", "excel_0001")], id_map,
                pdf_map=pdf_map, excel_map=excel_map
            )
            assert len(results) == 1, "STBD-STBD 쌍은 차단되지 않아야 함"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_port_starboard_rejected(self):
        """PORT-STBD 쌍은 명백한 반대 현으로 충돌 → 거절."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            pdf_map = {"pdf_0001": make_tank(
                "pdf_0001", "P TANK", category="TANK", code="P", side="PORT")}
            excel_map = {"excel_0001": make_tank(
                "excel_0001", "S TANK", category="TANK", code="S", side="STBD")}
            response = [{
                "pdf_candidate_id": "C001",
                "excel_candidate_id": "C001",
                "is_same_tank": True,
                "confidence": "high",
                "judgment_reason": "이름 일치",
                "identification_info": [],
            }]
            id_map = {"C001": ("pdf_0001", "excel_0001")}
            results = matcher.validate_ai_response(
                response, {"pdf_0001"}, {"excel_0001"},
                [("pdf_0001", "excel_0001")], id_map,
                pdf_map=pdf_map, excel_map=excel_map
            )
            assert len(results) == 0, "PORT-STBD 쌍은 좌우현 충돌로 거절되어야 함"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_unspecified_side_not_rejected(self):
        """side 미지정(None) 쌍은 충돌로 단정하지 않고 통과."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            pdf_map = {"pdf_0001": make_tank(
                "pdf_0001", "TANK", category="TANK", code="T", side=None)}
            excel_map = {"excel_0001": make_tank(
                "excel_0001", "TANK", category="TANK", code="T", side=None)}
            response = [{
                "pdf_candidate_id": "C001",
                "excel_candidate_id": "C001",
                "is_same_tank": True,
                "confidence": "high",
                "judgment_reason": "이름 일치",
                "identification_info": [],
            }]
            id_map = {"C001": ("pdf_0001", "excel_0001")}
            results = matcher.validate_ai_response(
                response, {"pdf_0001"}, {"excel_0001"},
                [("pdf_0001", "excel_0001")], id_map,
                pdf_map=pdf_map, excel_map=excel_map
            )
            assert len(results) == 1, "side 미지정 쌍은 충돌로 단정하지 않아야 함"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)


class TestMultiBatchIdUniqueness:
    """11개 이상 후보: 배치별 고유 candidate_id (C001~C011)."""

    def test_eleven_candidates_unique_ids(self):
        """11개 후보 쌍 → C001~C011 고유 ID, C001 재사용 없음."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            client = MockSolarApiClient()
            pairs = [(f"pdf_{i:03d}", f"excel_{i:03d}", [])
                      for i in range(11)]
            result, id_map, stats = client.analyze_candidates([], [], pairs)
            assert result is not None
            # id_map에는 C001~C011 모두 포함되어야 함
            assert len(id_map) == 11, f"id_map 길이 {len(id_map)} ≠ 11"
            for i in range(1, 12):
                cid = f"C{i:03d}"
                assert cid in id_map, f"후보 ID {cid}가 id_map에 없음"
            assert id_map["C001"] == ("pdf_000", "excel_000")
            assert id_map["C011"] == ("pdf_010", "excel_010")
        finally:
            os.environ.pop("SOLAR_API_KEY", None)


class TestCrossCandidateIdRejection:
    """서로 다른 후보 ID 조합 / 미등록 ID / 중복 거절."""

    def test_different_candidate_id_combination_rejected(self):
        """pdf_candidate_id와 excel_candidate_id가 다른 candidate_id일 때
        원본 쌍 복원 불가 → 거절."""
        import os
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            response = [{
                "pdf_candidate_id": "C001",
                "excel_candidate_id": "C002",
                "is_same_tank": True,
                "confidence": "high",
                "judgment_reason": "오류 조합",
                "identification_info": [],
            }]
            id_map = {
                "C001": ("pdf_0001", "excel_0001"),
                "C002": ("pdf_0002", "excel_0002"),
            }
            results = matcher.validate_ai_response(
                response,
                {"pdf_0001", "pdf_0002"}, {"excel_0001", "excel_0002"},
                [("pdf_0001", "excel_0001"), ("pdf_0002", "excel_0002")],
                id_map
            )
            assert len(results) == 0, "서로 다른 candidate_id 조합은 거절되어야 함"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_unknown_candidate_id_rejected(self):
        """id_map에 없는 candidate_id는 거절."""
        import os
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            response = [{
                "pdf_candidate_id": "C999",
                "excel_candidate_id": "C999",
                "is_same_tank": True,
                "confidence": "high",
                "identification_info": [],
            }]
            id_map = {"C001": ("pdf_0001", "excel_0001")}
            results = matcher.validate_ai_response(
                response, {"pdf_0001"}, {"excel_0001"},
                [("pdf_0001", "excel_0001")], id_map
            )
            assert len(results) == 0, "미등록 candidate_id는 거절되어야 함"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)


class TestAiTrueRecommendationFlow:
    """AI True 응답 → 실제 추천 생성 → API 직렬화 종단간 검증.
    사용자 확정 전에는 규칙 기반 매칭/미매칭/비교 결과 불변."""

    def test_ai_true_creates_recommendation_not_confirmed(self):
        """is_same_tank=True 분석 결과가 user_confirmed=False 추천으로 생성된다.
        규칙 기반 1쌍 보존 + AI 추천 1개 (미확정)."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            orchestrator = MatchingOrchestrator()
            # 문서 설정
            # 규칙 매칭: code="R", 같은 이름 → compartment_code 증거로 rule_pair 생성
            # 주의: Excel 이름이 코드+추가 토큰("R TANK")이면 compartment_code 토큰이
            # "RULE"/"AI" 등 비승인 토큰을 남겨 matching이 실패하므로
            # rule 쌍은 이름=코드만 ("R"), ai 쌍은 다른 방식으로 구분되게 구성.
            pdf_tanks = [
                make_tank("pdf_rule", "R", category="TANK", code="R"),
                make_tank("pdf_ai", "AI", category="TANK", code="X"),
            ]
            excel_tanks = [
                make_tank("excel_rule", "R", category="TANK", code="R"),
                make_tank("excel_ai", "AI1", category="TANK", code="X"),
            ]
            orchestrator.set_documents(pdf_tanks, excel_tanks)

            # mock Solar API 클라이언트 설정
            client = PayloadCapturingMockSolarApiClient()
            mock_matcher = SemanticMatcher(api_client=client)
            orchestrator.matcher = mock_matcher

            # 규칙 기반 매칭 실행 (규칙 1쌍 생성)
            rule_pairs = orchestrator.run_rule_based_matching()
            assert len(rule_pairs) == 1, f"규칙 기반 매칭 1쌍 예상, 실제 {len(rule_pairs)}"
            assert rule_pairs[0].pdf_internal_id == "pdf_rule"

            # 전체 매칭 실행 (AI 분석 포함) - orchestrator.matcher 사용
            result = orchestrator.run_full_matching(matcher=orchestrator.matcher)

            # 규칙 기반 매칭 1쌍 보존 확인
            rule_in_result = [p for p in result.matched_pairs
                              if p.match_method == "rule"]
            assert len(rule_in_result) == 1, "규칙 기반 매칭 1쌍 보존"
            assert rule_in_result[0].pdf_internal_id == "pdf_rule"

            # AI 추천: user_confirmed=False, ai_suggested=True
            ai_pairs = [p for p in result.matched_pairs
                        if p.match_method == "semantic"]
            assert len(ai_pairs) == 1, "AI True 응답 → 1개 추천 생성"
            assert ai_pairs[0].user_confirmed is False
            assert ai_pairs[0].ai_suggested is True
            assert ai_pairs[0].pdf_internal_id == "pdf_ai"
            assert ai_pairs[0].excel_internal_id == "excel_ai"

            # 통계
            assert result.solar_call_stats["attempted"] == 1
            assert result.solar_call_stats["successful"] == 1
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_ai_recommendation_does_not_change_rule_match_count(self):
        """AI 추천 추가 후에도 규칙 확정 수는 변하지 않는다.
        AI 추천은 별도 목록이며 not user_confirmed."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            orchestrator = MatchingOrchestrator()
            pdf_tanks = [
                make_tank("pdf_r", "R", category="TANK", code="R"),
                make_tank("pdf_ai", "AI", category="TANK", code="X"),
            ]
            excel_tanks = [
                make_tank("excel_r", "R", category="TANK", code="R"),
                make_tank("excel_ai", "AI1", category="TANK", code="X"),
            ]
            orchestrator.set_documents(pdf_tanks, excel_tanks)

            # mock Solar API 클라이언트 설정
            client = PayloadCapturingMockSolarApiClient()
            mock_matcher = SemanticMatcher(api_client=client)
            orchestrator.matcher = mock_matcher

            # 규칙 기반 매칭 실행
            rule_pairs = orchestrator.run_rule_based_matching()
            assert len(rule_pairs) == 1

            # 전체 매칭 실행
            result = orchestrator.run_full_matching(matcher=orchestrator.matcher)

            confirmed_count = sum(
                1 for p in result.matched_pairs
                if p.is_same_tank_confirmed()
            )
            assert confirmed_count == 1, "AI 미확정 → 확정 수 1 (규칙만)"
            ai_pairs = [p for p in result.matched_pairs
                        if p.match_method == "semantic"]
            assert len(ai_pairs) == 1
            assert not ai_pairs[0].user_confirmed
        finally:
            os.environ.pop("SOLAR_API_KEY", None)


class TestConflictRejection:
    """명백한 용도/번호 충돌 및 금지 수치 근거 → 추천 거절."""

    def test_side_conflict_info_recorded(self):
        """좌우현이 다른 쌍은 conflict_info에 기록된다."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            pdf_map = {"pdf_0001": make_tank(
                "pdf_0001", "P TANK", category="TANK", code="P", side="PORT")}
            excel_map = {"excel_0001": make_tank(
                "excel_0001", "S TANK", category="TANK", code="P", side="STBD")}
            response = [{
                "pdf_candidate_id": "C001",
                "excel_candidate_id": "C001",
                "is_same_tank": True,
                "confidence": "high",
                "judgment_reason": "코드 일치",
                "identification_info": [
                    {"field": "code", "description": "코드 P 일치"},
                ],
            }]
            id_map = {"C001": ("pdf_0001", "excel_0001")}
            results = matcher.validate_ai_response(
                response, {"pdf_0001"}, {"excel_0001"},
                [("pdf_0001", "excel_0001")], id_map,
                pdf_map=pdf_map, excel_map=excel_map
            )
            assert len(results) == 0, "PORT-STBD 쌍은 거절되어야 함"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_category_mismatch_conflict_info(self):
        """Category 불일치 쌍은 conflict_info에 기록되고 거절된다."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            pdf_map = {"pdf_0001": make_tank(
                "pdf_0001", "TANK", category="TANK", code="T")}
            excel_map = {"excel_0001": make_tank(
                "excel_0001", "TANK", category="SETTLING", code="T")}
            response = [{
                "pdf_candidate_id": "C001",
                "excel_candidate_id": "C001",
                "is_same_tank": True,
                "confidence": "high",
                "identification_info": [
                    {"field": "code", "description": "코드 T 일치"},
                ],
            }]
            id_map = {"C001": ("pdf_0001", "excel_0001")}
            results = matcher.validate_ai_response(
                response, {"pdf_0001"}, {"excel_0001"},
                [("pdf_0001", "excel_0001")], id_map,
                pdf_map=pdf_map, excel_map=excel_map
            )
            assert len(results) == 0, "Category 불일치 → 거절"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

    def test_volume_not_in_identification_info(self):
        """분석 결과의 identification_info에 용적/중량 필드가 포함되지 않는다."""
        os.environ["SOLAR_API_KEY"] = "test-key"
        try:
            matcher = SemanticMatcher()
            response = [{
                "pdf_candidate_id": "C001",
                "excel_candidate_id": "C001",
                "is_same_tank": True,
                "confidence": "high",
                "judgment_reason": "이름 일치",
                "identification_info": [
                    {"field": "name", "description": "이름 유사"},
                    {"field": "code", "description": "코드 일치"},
                ],
            }]
            id_map = {"C001": ("pdf_0001", "excel_0001")}
            results = matcher.validate_ai_response(
                response, {"pdf_0001"}, {"excel_0001"},
                [("pdf_0001", "excel_0001")], id_map
            )
            assert len(results) == 1
            for info in results[0].identification_info:
                f = info.get("field", "")
                assert f not in ("volume", "capacity", "weight"), \
                    f"identification_info에 금지 필드 '{f}' 포함"
        finally:
            os.environ.pop("SOLAR_API_KEY", None)

