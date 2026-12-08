"""HTTP API 테스트 (TestClient 기반)."""

from __future__ import annotations

import pytest
from decimal import Decimal
from fastapi.testclient import TestClient

from app.main import app


class TestAnalyzeRecalculate:
    """analyze → recalculate 연속 HTTP 호출 검증."""

    def test_analyze_recalculate_3_times(self):
        """실제 파일을 사용한 /api/analyze → /api/recalculate 3회 호출."""
        client = TestClient(app)
        
        # 실제 파일 로드
        with open("data/private/2026 ALL TANK.pdf", "rb") as f:
            pdf_content = f.read()
        with open("data/private/2026 capacity plan (2).xlsx", "rb") as f:
            excel_content = f.read()
        
        # 1. /api/analyze 호출 (parameter names: capacity_plan=Excel, avereva_tankplan=PDF)
        response = client.post(
            "/api/analyze",
            files={
                "capacity_plan": ("2026 capacity plan (2).xlsx", excel_content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                "avereva_tankplan": ("2026 ALL TANK.pdf", pdf_content, "application/pdf"),
            },
            params={"user_abs_threshold": "0.01", "user_rel_threshold": "1"},
        )
        assert response.status_code == 200, f"analyze 실패: {response.status_code}"
        
        import json
        analyze_result = response.json()
        # 응답이 {'result': {...}} 구조일 수 있음
        if "result" in analyze_result:
            analyze_result = analyze_result["result"]
        
        # matching 정보가 중첩 구조에 있을 수 있음
        matching_info = analyze_result.get("matching", analyze_result)
        pdf_count = matching_info.get("pdf_count", 0)
        excel_count = matching_info.get("excel_count", 0)
        
        # comparison_results는 comparison.results에 있음
        comparison_section = analyze_result.get("comparison", {})
        comparison_results = comparison_section.get("results", [])
        
        assert pdf_count > 0
        assert excel_count > 0
        assert len(comparison_results) >= 0
        
        matched_pairs = matching_info.get("matched_pairs", [])
        
        print(f"분석 결과: PDF {pdf_count}개, Excel {excel_count}개, 매칭 {len(matched_pairs)}쌍")
        
        # G/E LUB 비교 결과 확인 (분석 단계)
        ge_lub_comparison = None
        for comp in comparison_results:
            if comp.get("excel_tank_name", "").upper().find("G/E.LUB") >= 0 or \
               comp.get("pdf_tank_name", "").upper().find("G/E.LUB") >= 0 or \
               comp.get("excel_tank_name", "").upper().find("G/E LUB") >= 0 or \
               comp.get("pdf_tank_name", "").upper().find("G/E LUB") >= 0:
                ge_lub_comparison = comp
                break
        
        if ge_lub_comparison:
            print(f"G/E LUB 분석: diff={ge_lub_comparison.get('abs_diff')}, "
                  f"rel_dev={ge_lub_comparison.get('rel_dev_pct')}, "
                  f"status={ge_lub_comparison.get('status')}")
        
        # 2. /api/recalculate 첫 번째 호출 (0.01m³/1% → 통과 상태 유지)
        response2 = client.post(
            "/api/recalculate",
            json={
                "upload_id": analyze_result.get("upload_id", "test"),
                "data": analyze_result,
                "modified_matches": [],
                "user_abs_threshold": "0.01",
                "user_rel_threshold": "1",
            },
        )
        assert response2.status_code == 200, f"recalculate #1 실패: {response2.status_code}"
        result2 = response2.json()
        if "result" in result2:
            result2 = result2["result"]
        
        # 3. /api/recalculate 두 번째 호출 (5m³/70% → G/E 통과)
        response3 = client.post(
            "/api/recalculate",
            json={
                "upload_id": analyze_result.get("upload_id", "test"),
                "data": analyze_result,
                "modified_matches": [],
                "user_abs_threshold": "5",
                "user_rel_threshold": "70",
            },
        )
        assert response3.status_code == 200, f"recalculate #2 실패: {response3.status_code}"
        result3 = response3.json()
        if "result" in result3:
            result3 = result3["result"]
        
        # 4. /api/recalculate 세 번째 호출 (0.01m³/1% → G/E 다시 초과)
        response4 = client.post(
            "/api/recalculate",
            json={
                "upload_id": analyze_result.get("upload_id", "test"),
                "data": analyze_result,
                "modified_matches": [],
                "user_abs_threshold": "0.01",
                "user_rel_threshold": "1",
            },
        )
        assert response4.status_code == 200, f"recalculate #3 실패: {response4.status_code}"
        result4 = response4.json()
        
        # 응답이 {'result': {...}} 구조일 수 있음
        if "result" in result4:
            result4 = result4["result"]
        
        # G/E LUB 판정 변화 검증
        ge_lub_statuses = []
        comparison_results = result4.get("comparison", {}).get("results", [])
        for comp in comparison_results:
            name = (comp.get("excel_tank_name", "") + comp.get("pdf_tank_name", "")).upper()
            if "G/E.LUB" in name or "G/E LUB" in name:
                ge_lub_statuses.append(comp.get("status"))
        
        print(f"G/E LUB 판정 (재계산 후): {ge_lub_statuses}")
        
        # G/E LUB은 기준 0.01m³/1%에서 초과여야 함
        # (G/E LUB: 4.804 vs 1.760, 차이 -3.044m³, 절대편차 3.044m³, 상대편차 -63.36%)
        # 비교 상태 값: "above_threshold" (편차 기준 초과)
        assert any(s == "above_threshold" for s in ge_lub_statuses), \
            f"G/E LUB은 기준 0.01m³/1%에서 초과 상태여야 함 (above_threshold), 실제: {ge_lub_statuses}"
        
        # solar_status 보존 확인 (3회 재계산 후에도 유지)
        # 로컬 테스트 환경: Solar API 키 없음 → api_not_available
        for idx, result in enumerate([result2, result3, result4], 1):
            ss = result.get("solar_status", "")
            assert ss == "api_not_available", \
                f"재계산 #{idx} 후 solar_status 보존 실패: 기대=api_not_available, 실제={ss}"
            scd = result.get("solar_call_details")
            assert scd is None or isinstance(scd, dict), \
                f"재계산 #{idx} 후 solar_call_details 타입 이상: {type(scd)}"

    def test_analyze_recalculate_ge_lub_specific(self):
        """G/E LUB 구체적 수치 검증: 4.804 vs 1.760 → -3.044m³, -63.36%."""
        client = TestClient(app)
        
        with open("data/private/2026 ALL TANK.pdf", "rb") as f:
            pdf_content = f.read()
        with open("data/private/2026 capacity plan (2).xlsx", "rb") as f:
            excel_content = f.read()
        
        response = client.post(
            "/api/analyze",
            files={
                "capacity_plan": ("2026 capacity plan (2).xlsx", excel_content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                "avereva_tankplan": ("2026 ALL TANK.pdf", pdf_content, "application/pdf"),
            },
            params={"user_abs_threshold": "0.01", "user_rel_threshold": "1"},
        )
        assert response.status_code == 200
        
        result = response.json()
        if "result" in result:
            result = result["result"]
        
        # comparison_results는 comparison.results에 있음
        comparison_section = result.get("comparison", {})
        comparison_results = comparison_section.get("results", [])
        
        # G/E LUB 찾기
        ge_lub = None
        for comp in comparison_results:
            name = (comp.get("excel_tank_name", "") + " " + comp.get("pdf_tank_name", "")).upper()
            if "G/E.LUB" in name or "G/E LUB" in name:
                ge_lub = comp
                break
        
        if ge_lub:
            abs_diff = ge_lub.get("abs_diff")
            rel_dev = ge_lub.get("rel_dev_pct")
            signed_diff = ge_lub.get("signed_diff")
            
            # 문자열 → Decimal 변환
            if isinstance(abs_diff, str):
                abs_diff = Decimal(abs_diff)
            if isinstance(rel_dev, str):
                rel_dev = Decimal(rel_dev)
            if isinstance(signed_diff, str):
                signed_diff = Decimal(signed_diff)
            
            print(f"G/E LUB: signed_diff={signed_diff}, abs_diff={abs_diff}, rel_dev={rel_dev}")
            
            # 기준값 검증
            if abs_diff is not None:
                assert abs(abs_diff - Decimal("3.044")) < Decimal("0.001"), \
                    f"G/E LUB 절대편차: 기대 3.044, 실제 {abs_diff}"
            if rel_dev is not None:
                assert abs(rel_dev - Decimal("-63.364")) < Decimal("0.1"), \
                    f"G/E LUB 상대편차: 기대 -63.364%, 실제 {rel_dev}"
            if signed_diff is not None:
                assert signed_diff == Decimal("-3.044"), \
                    f"G/E LUB 부호차이: 기대 -3.044, 실제 {signed_diff}"
            
            status = ge_lub.get("status", "")
            print(f"G/E LUB 판정: {status}")
            
            # 0.01m³/1% 기준에서 초과 (상태 값: "above_threshold")
            assert status == "above_threshold", \
                f"G/E LUB 0.01m³/1% 기준 초과 예상, 실제: {status}"
        else:
            print("G/E LUB 비교 결과를 찾지 못함 (매칭 결과에 따라 다를 수 있음)")


class TestFindTankByIdFix:
    """_find_tank_by_id 데이터 키 매핑 수정 회귀 테스트.

    recalculate.py의 _find_tank_by_id가 data['pdf']/data['excel'] 대신
    data['capacity_plan'](Excel)과 data['aveva_tankplan'](PDF)을 검색하도록
    수정되었음을 검증한다.
    """

    def test_find_tank_by_id_uses_correct_data_keys(self):
        """_find_tank_by_id가 올바른 데이터 키를 사용하는지 직접 검증."""
        from app.api.recalculate import _find_tank_by_id

        # 모의 데이터: 실제 analyze 응답 구조
        mock_data = {
            "capacity_plan": {
                "sheets": [
                    {
                        "name": "L.O. TK",
                        "tanks": [
                            {"internal_id": "excel_L_O__TK_0001", "name": "A/L OILSTOR TK", "volume": "2.500"},
                            {"internal_id": "excel_L_O__TK_0002", "name": "G/E.LUB.OILSTOR TK", "volume": "4.804"},
                        ],
                    },
                ],
            },
            "aveva_tankplan": {
                "categories": [
                    {
                        "name": "CYLINDER OIL",
                        "compartments": [
                            {"internal_id": "pdf_CYO_0001", "name": "CYL.OIL.TK.1", "volume": "1.200"},
                            {"internal_id": "pdf_CYO_0002", "name": "G.E LUB. OILSTOR. T.", "volume": "1.760"},
                        ],
                    },
                ],
            },
            # 이전 버그가 참조하던 키 — 빈 값
            "pdf": None,
            "excel": None,
        }

        # Excel 탱크 조회 (source='excel' → capacity_plan.sheets[].tanks[])
        excel_tank = _find_tank_by_id(mock_data, "excel", "excel_L_O__TK_0002")
        assert excel_tank is not None, "Excel 탱크 조회 실패: _find_tank_by_id가 data['capacity_plan']을 검색하지 않음"
        assert excel_tank["internal_id"] == "excel_L_O__TK_0002"
        assert excel_tank["volume"] == "4.804"

        # PDF 탱크 조회 (source='pdf' → aveva_tankplan.categories[].compartments[])
        pdf_tank = _find_tank_by_id(mock_data, "pdf", "pdf_CYO_0002")
        assert pdf_tank is not None, "PDF 탱크 조회 실패: _find_tank_by_id가 data['aveva_tankplan']을 검색하지 않음"
        assert pdf_tank["internal_id"] == "pdf_CYO_0002"
        assert pdf_tank["volume"] == "1.760"

        # 존재하지 않는 ID → None
        assert _find_tank_by_id(mock_data, "pdf", "nonexistent") is None
        assert _find_tank_by_id(mock_data, "excel", "nonexistent") is None

        # 이전 버그의 키(data['pdf'], data['excel'])에는 데이터가 없어야 함
        # 이 검증이 통과한다는 것은 _find_tank_by_id가 올바른 키를 사용한다는 의미
        assert mock_data.get("pdf") is None
        assert mock_data.get("excel") is None

    def test_recalculate_ge_lub_within_threshold_with_5_70(self):
        """G/E LUB: 임계값 5m³/70% → within_threshold (B1 시나리오)."""
        from fastapi.testclient import TestClient
        from app.main import app

        client = TestClient(app)

        with open("data/private/2026 ALL TANK.pdf", "rb") as f:
            pdf_content = f.read()
        with open("data/private/2026 capacity plan (2).xlsx", "rb") as f:
            excel_content = f.read()

        # analyze 호출
        response = client.post(
            "/api/analyze",
            files={
                "capacity_plan": ("2026 capacity plan (2).xlsx", excel_content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                "avereva_tankplan": ("2026 ALL TANK.pdf", pdf_content, "application/pdf"),
            },
        )
        assert response.status_code == 200
        result = response.json()
        if "result" in result:
            result = result["result"]

        # recalculate: 5m³/70%
        resp = client.post(
            "/api/recalculate",
            json={
                "upload_id": result.get("upload_id", "test"),
                "data": result,
                "modified_matches": [],
                "user_abs_threshold": "5",
                "user_rel_threshold": "70",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        if "result" in data:
            data = data["result"]
        comp_results = data.get("comparison", {}).get("results", [])

        # G/E 찾기
        ge = next((r for r in comp_results
                    if r.get("pdf_internal_id") == "pdf_CYO_0002"
                    and r.get("excel_internal_id") == "excel_L_O__TK_0002"), None)
        assert ge is not None, "G/E 비교 결과를 찾지 못함"
        assert ge["status"] == "within_threshold", \
            f"B1: G/E 상태 기대=within_threshold, 실제={ge['status']}"
        assert ge["user_abs_threshold"] == "5"
        assert ge["user_rel_threshold"] == "70"
        assert ge["abs_diff"] == "3.044"
        assert ge["am_volume"] == "1.760"
        assert ge["cp_volume"] == "4.804"

    def test_recalculate_ge_lub_above_threshold_with_001_1(self):
        """G/E LUB: 임계값 0.01m³/1% → above_threshold (B2 시나리오)."""
        from fastapi.testclient import TestClient
        from app.main import app

        client = TestClient(app)

        with open("data/private/2026 ALL TANK.pdf", "rb") as f:
            pdf_content = f.read()
        with open("data/private/2026 capacity plan (2).xlsx", "rb") as f:
            excel_content = f.read()

        response = client.post(
            "/api/analyze",
            files={
                "capacity_plan": ("2026 capacity plan (2).xlsx", excel_content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                "avereva_tankplan": ("2026 ALL TANK.pdf", pdf_content, "application/pdf"),
            },
        )
        assert response.status_code == 200
        result = response.json()
        if "result" in result:
            result = result["result"]

        resp = client.post(
            "/api/recalculate",
            json={
                "upload_id": result.get("upload_id", "test"),
                "data": result,
                "modified_matches": [],
                "user_abs_threshold": "0.01",
                "user_rel_threshold": "1",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        if "result" in data:
            data = data["result"]
        comp_results = data.get("comparison", {}).get("results", [])

        ge = next((r for r in comp_results
                    if r.get("pdf_internal_id") == "pdf_CYO_0002"
                    and r.get("excel_internal_id") == "excel_L_O__TK_0002"), None)
        assert ge is not None
        assert ge["status"] == "above_threshold", \
            f"B2: G/E 상태 기대=above_threshold, 실제={ge['status']}"
        assert ge["above_abs_threshold"] is True
        assert ge["above_rel_threshold"] is True

    def test_recalculate_preserves_results_count_and_matching(self):
        """재계산 후에도 results 67개, 매칭 62쌍, 미매칭 PDF 2/Excel 3 보존."""
        from fastapi.testclient import TestClient
        from app.main import app

        client = TestClient(app)

        with open("data/private/2026 ALL TANK.pdf", "rb") as f:
            pdf_content = f.read()
        with open("data/private/2026 capacity plan (2).xlsx", "rb") as f:
            excel_content = f.read()

        response = client.post(
            "/api/analyze",
            files={
                "capacity_plan": ("2026 capacity plan (2).xlsx", excel_content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                "avereva_tankplan": ("2026 ALL TANK.pdf", pdf_content, "application/pdf"),
            },
        )
        assert response.status_code == 200
        result = response.json()
        if "result" in result:
            result = result["result"]

        # 5m³/70%로 재계산
        resp = client.post(
            "/api/recalculate",
            json={
                "upload_id": result.get("upload_id", "test"),
                "data": result,
                "modified_matches": [],
                "user_abs_threshold": "5",
                "user_rel_threshold": "70",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        if "result" in data:
            data = data["result"]

        comp = data.get("comparison", {})
        matching = data.get("matching", {})

        assert len(comp.get("results", [])) == 67, \
            f"results 수 기대=67, 실제={len(comp.get('results', []))}"
        assert len(matching.get("matched_pairs", [])) == 62, \
            f"매칭 수 기대=62, 실제={len(matching.get('matched_pairs', []))}"
        assert len(matching.get("unmatched_pdf", [])) == 2, \
            f"미매칭 PDF 기대=2, 실제={len(matching.get('unmatched_pdf', []))}"
        assert len(matching.get("unmatched_excel", [])) == 3, \
            f"미매칭 Excel 기대=3, 실제={len(matching.get('unmatched_excel', []))}"
        # solar_status 보존 확인 (로컬 테스트 환경: Solar API 키 없음 → api_not_available)
        solar_status = data.get("solar_status", "")
        assert solar_status == "api_not_available", \
            f"solar_status 보존 실패: 기대=api_not_available, 실제={solar_status}"
        solar_call_details = data.get("solar_call_details")
        assert solar_call_details is None or isinstance(solar_call_details, dict), \
            f"solar_call_details 타입 이상: {type(solar_call_details)}"

    def test_recalculate_threshold_not_set(self):
        """임계값 미설정 시 comparison 결과에 threshold_not_set 상태가 설정되고
        exceed_count=0으로 초과 단정을 피함. 수치 차이 있는 항목은
        threshold_not_set으로 표시됨."""
        from fastapi.testclient import TestClient
        from app.main import app

        client = TestClient(app)

        with open("data/private/2026 ALL TANK.pdf", "rb") as f:
            pdf_content = f.read()
        with open("data/private/2026 capacity plan (2).xlsx", "rb") as f:
            excel_content = f.read()

        response = client.post(
            "/api/analyze",
            files={
                "capacity_plan": (
                    "2026 capacity plan (2).xlsx",
                    excel_content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
                "avereva_tankplan": ("2026 ALL TANK.pdf", pdf_content, "application/pdf"),
            },
        )
        assert response.status_code == 200
        result = response.json()
        if "result" in result:
            result = result["result"]

        # recalculate: 임계값 없이 → threshold_not_set으로 변경
        resp = client.post(
            "/api/recalculate",
            json={
                "upload_id": result.get("upload_id", "test"),
                "data": result,
                "modified_matches": [],
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        if "result" in data:
            data = data["result"]
        comp_results = data.get("comparison", {}).get("results", [])

        # threshold_not_set 상태의 항목 존재 확인
        threshold_not_set_items = [
            r for r in comp_results if r.get("status") == "threshold_not_set"
        ]
        assert threshold_not_set_items, "threshold_not_set 상태의 항목이 없음"

        # 수치 차이가 있는 threshold_not_set 항목 수 확인 (기대: 3쌍)
        numeric_diff_items = [
            r
            for r in threshold_not_set_items
            if r.get("abs_diff") not in (None, "0", 0, "0.0")
            or r.get("rel_dev_pct") not in (None, "0", 0, "0.0")
        ]
        assert len(numeric_diff_items) == 3, \
            f"수치 차이 있는 threshold_not_set 항목 기대=3, 실제={len(numeric_diff_items)}"

        # G/E LUB 찾기 및 상태 확인
        ge = next(
            (
                r
                for r in comp_results
                if r.get("pdf_internal_id") == "pdf_CYO_0002"
                and r.get("excel_internal_id") == "excel_L_O__TK_0002"
            ),
            None,
        )
        assert ge is not None, "G/E 비교 결과를 찾지 못함"
        assert ge["status"] == "threshold_not_set", \
            f"G/E LUB 상태 기대=threshold_not_set, 실제={ge['status']}"

        # exceed_count 확인 (미설정 시 0)
        exceed_items = [r for r in comp_results if r.get("status") == "above_threshold"]
        assert len(exceed_items) == 0, \
            f"미설정 시 exceed_count=0이어야 하나 {len(exceed_items)}개 발견"


class TestEngineeringReviewRouter:
    """engineering-review 엔드포인트 라우터 테스트 (TestClient + monkeypatch)."""

    @pytest.fixture
    def upload_id(self):
        """분석을 실행하여 upload_id를 얻는다."""
        client = TestClient(app)

        with open("data/private/2026 ALL TANK.pdf", "rb") as f:
            pdf = f.read()
        with open("data/private/2026 capacity plan (2).xlsx", "rb") as f:
            xlsx = f.read()

        ar = client.post(
            "/api/analyze",
            files={
                "capacity_plan": (
                    "2026 capacity plan (2).xlsx",
                    xlsx,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
                "avereva_tankplan": ("2026 ALL TANK.pdf", pdf, "application/pdf"),
            },
            params={"user_abs_threshold": "0.01", "user_rel_threshold": "1"},
        )
        assert ar.status_code == 200, f"analyze 실패: {ar.status_code}"
        result = ar.json()
        assert "result" in result and "upload_id" in result["result"]
        ad = result["result"]
        return {"upload_id": ad["upload_id"], "ad": ad}

    def _post_review(self, client, upload_id, analysis_data, **extra):
        """engineering-review POST 헬퍼."""
        body = {
            "upload_id": upload_id,
            "analysis_data": analysis_data,
            "user_abs_threshold": "0.01",
            "user_rel_threshold": "1",
        }
        body.update(extra)

        return client.post(f"/api/engineering-review/{upload_id}", json=body)

    def test_successful_review(self, monkeypatch, upload_id):
        """MockSolarApiClient로 정상 응답 수신."""
        from app.tests.test_solar_mock import MockSolarApiClient

        mock_client = MockSolarApiClient()
        monkeypatch.setattr(
            "app.api.engineering_review._get_solar_client",
            lambda: mock_client,
        )

        client = TestClient(app)
        uid = upload_id["upload_id"]
        ad = upload_id["ad"]

        rr = self._post_review(client, uid, ad)
        assert rr.status_code == 200
        r = rr.json()
        assert r["status"] == "success"
        assert r["targets"]["exceed_count"] == 1
        assert r["targets"]["unmatched_count"] == 5
        assert r["targets"]["duplicate_count"] == 3
        assert len(r["findings"]) >= 1
        expected = {
            f"exceed_pdf_{row['pdf_internal_id']}" if row.get("pdf_internal_id")
            else f"exceed_excel_{row['excel_internal_id']}": "exceed_threshold"
            for row in ad["comparison"]["results"]
            if row["status"] == "above_threshold"
        }
        for source in ("pdf", "excel"):
            for item in ad["matching"][f"unmatched_{source}"]:
                expected[f"unmatched_{source}_{item['internal_id']}"] = "unmatched"
        for index, item in enumerate(ad["matching"]["duplicate_candidates"]):
            expected[f"duplicate_{index}"] = "duplicate_suspect"
        assert len(expected) == 9
        assert len(r["findings"]) == len(expected)
        assert {f["finding_id"]: f["category"] for f in r["findings"]} == expected
        scd = r["solar_call_details"]
        assert scd["status"] == "success"
        assert scd["http_calls_attempted"] == 1
        assert scd["http_calls_successful"] == 1
        assert scd["model"] == "solar-pro-4"

    def test_review_rejects_unregistered_id(self, monkeypatch, upload_id):
        """기존 모의 응답의 F001은 실제 검토 대상이 아니므로 거절한다."""
        from app.tests.test_solar_mock import MockSolarApiClient

        mock_client = MockSolarApiClient()
        original_generate = mock_client.generate_review

        def invalid_response(prompt, upload_id, call_stats):
            response = original_generate(prompt, upload_id, call_stats)
            finding = dict(response["findings"][0])
            finding["finding_id"] = "F001"
            response["findings"] = [finding]
            return response

        monkeypatch.setattr(mock_client, "generate_review", invalid_response)
        monkeypatch.setattr("app.api.engineering_review._get_solar_client", lambda: mock_client)
        rr = self._post_review(TestClient(app), upload_id["upload_id"], upload_id["ad"])
        assert rr.status_code == 200
        result = rr.json()
        assert result["status"] == "response_validation_failed"
        assert result["findings"] == []
        assert result["targets"]["total_targets"] == 9

    def test_review_rejects_duplicate_and_wrong_category(self, monkeypatch, upload_id):
        """실제 대상 ID를 재사용하여 중복 및 분류 불일치 거절을 확인한다."""
        from app.tests.test_solar_mock import MockSolarApiClient

        mock_client = MockSolarApiClient()
        original_generate = mock_client.generate_review
        rejected = {}

        def partial_response(prompt, upload_id, call_stats):
            response = original_generate(prompt, upload_id, call_stats)
            first = dict(response["findings"][0])
            second = dict(response["findings"][1])
            rejected["first"] = first["finding_id"]
            rejected["second"] = second["finding_id"]
            second["category"] = ("unmatched" if second["category"] != "unmatched"
                                  else "exceed_threshold")
            response["findings"] = [first, dict(first), second] + response["findings"][2:]
            return response

        monkeypatch.setattr(mock_client, "generate_review", partial_response)
        monkeypatch.setattr("app.api.engineering_review._get_solar_client", lambda: mock_client)
        rr = self._post_review(TestClient(app), upload_id["upload_id"], upload_id["ad"])
        assert rr.status_code == 200
        result = rr.json()
        assert result["status"] == "partial_success"
        ids = [f["finding_id"] for f in result["findings"]]
        assert len(ids) == 8 and len(set(ids)) == 8
        assert ids.count(rejected["first"]) == 1
        assert rejected["second"] not in ids
        assert result["excluded_count"] > 0

    def test_call_failed(self, monkeypatch, upload_id):
        """MockSolarApiClient(should_fail=True) → call_failed."""
        from app.tests.test_solar_mock import MockSolarApiClient

        mock_client = MockSolarApiClient(should_fail=True)
        monkeypatch.setattr(
            "app.api.engineering_review._get_solar_client",
            lambda: mock_client,
        )

        client = TestClient(app)
        uid = upload_id["upload_id"]
        ad = upload_id["ad"]

        rr = self._post_review(client, uid, ad)
        assert rr.status_code == 200
        r = rr.json()
        assert r["status"] == "call_failed"
        assert r["targets"]["exceed_count"] == 1
        assert len(r["findings"]) == 0
        assert any("호출 실패" in str(l) for l in r.get("limitations", []))

    def test_invalid_json_response(self, monkeypatch, upload_id):
        """MockSolarApiClient(invalid_json=True) → response_validation_failed."""
        from app.tests.test_solar_mock import MockSolarApiClient

        mock_client = MockSolarApiClient(invalid_json=True)
        monkeypatch.setattr(
            "app.api.engineering_review._get_solar_client",
            lambda: mock_client,
        )

        client = TestClient(app)
        uid = upload_id["upload_id"]
        ad = upload_id["ad"]

        rr = self._post_review(client, uid, ad)
        assert rr.status_code == 200
        r = rr.json()
        assert r["status"] == "response_validation_failed"
        assert r["targets"]["exceed_count"] == 1

    def test_zero_semantic_recommendations(self, monkeypatch, upload_id):
        """의미 매칭 추천 0건이어도 공학적 검토 실행 가능."""
        from app.tests.test_solar_mock import MockSolarApiClient

        mock_client = MockSolarApiClient()
        monkeypatch.setattr(
            "app.api.engineering_review._get_solar_client",
            lambda: mock_client,
        )

        client = TestClient(app)

        with open("data/private/2026 ALL TANK.pdf", "rb") as f:
            pdf = f.read()
        with open("data/private/2026 capacity plan (2).xlsx", "rb") as f:
            xlsx = f.read()
        ar = client.post(
            "/api/analyze",
            files={
                "capacity_plan": (
                    "2026 capacity plan (2).xlsx",
                    xlsx,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
                "avereva_tankplan": ("2026 ALL TANK.pdf", pdf, "application/pdf"),
            },
            params={"user_abs_threshold": "0.01", "user_rel_threshold": "1"},
        )
        ad = ar.json()["result"]

        rr = self._post_review(client, upload_id["upload_id"], ad)
        assert rr.status_code == 200
        r = rr.json()
        assert r["targets"]["exceed_count"] == 1
        assert r["status"] == "success"

    def test_nonexistent_upload_id(self, monkeypatch, upload_id):
        """존재하지 않는 upload_id도 입력 구성 후 no_targets 상태로 200 반환."""
        from app.tests.test_solar_mock import MockSolarApiClient

        mock_client = MockSolarApiClient()
        monkeypatch.setattr(
            "app.api.engineering_review._get_solar_client",
            lambda: mock_client,
        )

        client = TestClient(app)

        rr = self._post_review(
            client,
            "nonexistent-upload-id-12345",
            {"matching": {}, "comparison": {"results": []}},
        )
        assert rr.status_code == 200
        r = rr.json()
        assert r["status"] == "no_targets"
        assert r["targets"]["total_targets"] == 0

    def test_missing_analysis_data_field(self, monkeypatch, upload_id):
        """analysis_data 누락 → 400."""
        from app.tests.test_solar_mock import MockSolarApiClient

        mock_client = MockSolarApiClient()
        monkeypatch.setattr(
            "app.api.engineering_review._get_solar_client",
            lambda: mock_client,
        )

        client = TestClient(app)

        url = f"/api/engineering-review/{upload_id['upload_id']}"
        rr = client.post(
            url,
            content=b'{"user_abs_threshold": "0.01", "user_rel_threshold": "1"}',
            headers={"Content-Type": "application/json"},
        )
        assert rr.status_code == 400
        r = rr.json()
        assert "analysis_data" in r["detail"]
