"""의미 분석 후보 생성 테스트 - 미매칭 항목 포함 확인."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app


class TestSemanticCandidateGeneration:
    """의미 분석 후보 생성 테스트 - 미매칭 항목 포함 확인."""
    
    def test_cyl_items_included_as_semantic_candidates(self):
        """CYL.O.O.T와 CYL LUB OILSTOR. TK가 의미 분석 후보에 포함되는지 확인"""
        client = TestClient(app)
        
        # 테스트 파일 업로드
        with open('data/private/2026 capacity plan (2).xlsx', 'rb') as f:
            excel_content = f.read()
        with open('data/private/2026 ALL TANK.pdf', 'rb') as f:
            pdf_content = f.read()
        
        response = client.post(
            '/api/analyze',
            files={
                'capacity_plan': ('test.xlsx', excel_content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                'avereva_tankplan': ('test.pdf', pdf_content, 'application/pdf'),
            },
            data={
                'abs_threshold': '0.01',
                'rel_threshold': '1',
            },
        )
        assert response.status_code == 200
        data = response.json()
        result = data['result']
        
        # 기본 매칭 결과 확인
        matching = result.get('matching', {})
        assert len(matching.get('matched_pairs', [])) == 62
        assert len(matching.get('unmatched_pdf', [])) == 2
        assert len(matching.get('unmatched_excel', [])) == 3
        
        # solar_candidate_count가 실제 후보 수를 반영하는지 확인
        solar_candidate_count = result.get('solar_candidate_count', 0)
        assert solar_candidate_count >= 2, f"CYL 관련 후보가 포함되어야 함, 현재: {solar_candidate_count}"
        
        # solar_status가 api_not_available인지 확인 (로컬에 키 없음)
        solar_status = result.get('solar_status', '')
        assert solar_status == 'api_not_available', f"예상: api_not_available, 실제: {solar_status}"
    
    def test_unmatched_items_generate_semantic_candidates(self):
        """규칙 매칭에서 떨어진 항목들이 의미 분석 후보를 생성하는지 확인"""
        client = TestClient(app)
        
        with open('data/private/2026 capacity plan (2).xlsx', 'rb') as f:
            excel_content = f.read()
        with open('data/private/2026 ALL TANK.pdf', 'rb') as f:
            pdf_content = f.read()
        
        response = client.post(
            '/api/analyze',
            files={
                'capacity_plan': ('test.xlsx', excel_content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                'avereva_tankplan': ('test.pdf', pdf_content, 'application/pdf'),
            },
            data={
                'abs_threshold': '0.01',
                'rel_threshold': '1',
            },
        )
        assert response.status_code == 200
        data = response.json()
        result = data['result']
        
        # 미매칭 항목 확인
        matching = result.get('matching', {})
        unmatched_pdf = matching.get('unmatched_pdf', [])
        unmatched_excel = matching.get('unmatched_excel', [])
        
        # CYL.O.O.T (pdf_CYO_0001)이 미매칭 PDF에 있는지 확인
        cyl_pdf_unmatched = any('CYL' in u.get('name', '').upper() for u in unmatched_pdf)
        assert cyl_pdf_unmatched, "CYL.O.O.T가 미매칭 PDF에 포함되어야 함"
        
        # CYL LUB OILSTOR. TK (excel_L_O__TK_0001)이 미매칭 Excel에 있는지 확인
        cyl_excel_unmatched = any('CYL' in u.get('name', '').upper() and 'LUB' in u.get('name', '').upper() for u in unmatched_excel)
        assert cyl_excel_unmatched, "CYL LUB OILSTOR. TK가 미매칭 Excel에 포함되어야 함"
        
        # 의미 분석 후보가 존재하는지 확인
        solar_candidate_count = result.get('solar_candidate_count', 0)
        assert solar_candidate_count > 0, "의미 분석 후보가 0개여서는 안 됨"
