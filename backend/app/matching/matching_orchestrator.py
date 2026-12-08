"""매칭 오케스트레이터.

규칙 기반 매칭과 Solar Pro 4 의미 분석 매칭을 조율하고,
전체 매칭 관계를 검증하여 일대일 대응을 유지한다.
"""

from __future__ import annotations

import logging
from typing import Any

from ..models import (
    MatchPair,
    MatchingResult,
    ParsedTank,
    UnmatchedItem,
    DuplicateCandidate,
    ComparisonStatus,
)


def _normalize_side(side: str | None) -> str | None:
    """좌우현 값을 표준화: P→PORT, S→STARBOARD, 그 외 대문자화."""
    if not side:
        return None
    s = side.strip().upper()
    if s in ('P', 'PORT'):
        return 'PORT'
    if s in ('S', 'STBD', 'STARBOARD'):
        return 'STARBOARD'
    return s


def _sides_are_opposite(side_a: str | None, side_b: str | None) -> bool:
    """두 좌우현이 명백히 반대 현인지 확인 (PORT↔STARBOARD)."""
    a = _normalize_side(side_a)
    b = _normalize_side(side_b)
    if not a or not b:
        return False
    if a == 'NONE' or b == 'NONE':
        return False
    return (a == 'PORT' and b == 'STARBOARD') or (a == 'STARBOARD' and b == 'PORT')

logger = logging.getLogger(__name__)

# =============================================================================
# 매칭 오케스트레이터
# =============================================================================

class MatchingOrchestrator:
    """
    전체 매칭 프로세스 조율.

    동작 순서:
    1. 규칙 기반 1차 매칭 (용적 제외 식별 정보 기반)
    2. 양방향 후보 관계 검증 (하나의 후보가 여러 구획의 유력 후보인지 확인)
    3. 일대일 매칭 확정 (충돌 해결)
    4. 잔여 항목에 대해 Solar Pro 4 의미 분석 2차 매칭
    5. 중복·충돌·미매칭 처리
    """

    def __init__(self):
        self._pdf_tanks: dict[str, ParsedTank] = {}
        self._excel_tanks: dict[str, ParsedTank] = {}
        self._rule_candidates: dict[str, list[tuple[str, str, list[MatchPair]]]] = {}  # pdf_id → [(pdf_id, excel_id, match)]
        self._match_pairs: dict[str, MatchPair] = {}  # pdf_internal_id → MatchPair
        self.matcher: SemanticMatcher | None = None

    def set_documents(
        self,
        pdf_tanks: list[ParsedTank],
        excel_tanks: list[ParsedTank],
    ) -> None:
        """문서 데이터 설정."""
        self._pdf_tanks = {t.internal_id: t for t in pdf_tanks}
        self._excel_tanks = {t.internal_id: t for t in excel_tanks}
        self._rule_candidates = {}
        self._match_pairs = {}

    def run_rule_based_matching(self) -> list[MatchPair]:
        """
        규칙 기반 1차 매칭 수행.

        각 PDF 구획에 대해 모든 Excel 탱크를 검사하고,
        용적 제외 식별 정보로 매칭 후보를 생성한다.

        반환: 확정된 매칭 쌍 목록 (일대일 검증 완료).
        """
        candidates_by_pdf: dict[str, list[tuple[str, str, list[MatchPair]]]] = {}

        for pdf_id, pdf_tank in self._pdf_tanks.items():
            pdf_candidates: list[tuple[str, str, list[MatchPair]]] = []

            for excel_id, excel_tank in self._excel_tanks.items():
                # 이미 매칭된 Excel 탱크는 제외 (나중에 일대일 검증 시 처리)
                pair = self._try_rule_match(pdf_tank, excel_tank)
                if pair is not None:
                    pdf_candidates.append((pdf_id, excel_id, [pair]))

            candidates_by_pdf[pdf_id] = pdf_candidates

        self._rule_candidates = candidates_by_pdf
        confirmed, _, _, _ = self._resolve_rule_matches()
        return confirmed

    def _try_rule_match(self, pdf_tank: ParsedTank, excel_tank: ParsedTank) -> MatchPair | None:
        """규칙 기반 매칭 시도. 충돌 시 None 반환."""
        from ..matching.rule_matcher import rule_match
        return rule_match(pdf_tank, excel_tank)

    def _resolve_rule_matches(self) -> tuple[list[MatchPair], list[UnmatchedItem], list[UnmatchedItem], list[DuplicateCandidate]]:
        """
        규칙 기반 매칭 후보에서 일대일 매칭 확정.

        전체 후보 관계를 고려하여 순서 의존적이지 않은 매칭을 수행한다.
        양방향 검증이 명확하고 충분한 식별 근거가 있는 매칭만 자동 확정한다.

        반환: (확정된 매칭 목록, 미매칭 PDF 목록, 미매칭 Excel 목록, 중복 후보 목록)
        """
        confirmed: list[MatchPair] = []
        used_pdf: set[str] = set()
        used_excel: set[str] = set()
        unresolved_pdf: set[str] = set()
        unresolved_excel: set[str] = set()
        duplicate_candidates: list[DuplicateCandidate] = []

        # 단계 1: 모든 후보 쌍을 전역적으로 수집 및 정렬
        # (pdf_id, excel_id, evidence_count) 형태로 수집
        all_candidates: list[tuple[str, str, int]] = []
        pdf_candidates_sorted_by_best: dict[str, list[tuple[str, str, int]]] = {}
        excel_candidates_sorted_by_best: dict[str, list[tuple[str, str, int]]] = {}

        for pdf_id, candidates in self._rule_candidates.items():
            best_cands = []
            for pdf_id_c, excel_id_c, pairs in candidates:
                evidence_count = len(pairs[0].evidence) if pairs else 0
                conflict = pairs[0].has_conflict if pairs else False
                if not conflict:
                    all_candidates.append((pdf_id_c, excel_id_c, evidence_count))
                    best_cands.append((pdf_id_c, excel_id_c, evidence_count))
            best_cands.sort(key=lambda x: -x[2])
            if best_cands:
                pdf_candidates_sorted_by_best[pdf_id] = best_cands

        # Excel 기준 후보 정렬 (역방향)
        excel_cands_map: dict[str, list[tuple[str, str, int]]] = {}
        for pdf_id, candidates in self._rule_candidates.items():
            for pdf_id_c, excel_id_c, pairs in candidates:
                evidence_count = len(pairs[0].evidence) if pairs else 0
                conflict = pairs[0].has_conflict if pairs else False
                if not conflict:
                    if excel_id_c not in excel_cands_map:
                        excel_cands_map[excel_id_c] = []
                    excel_cands_map[excel_id_c].append((pdf_id_c, excel_id_c, evidence_count))

        for excel_id, cands in excel_cands_map.items():
            cands.sort(key=lambda x: -x[2])
            excel_candidates_sorted_by_best[excel_id] = cands

        # PDF 기준 후보 정렬 (정방향, excel_cands_map과 동일한 구조)
        pdf_cands_map: dict[str, list[tuple[str, str, int]]] = {}
        for pdf_id, candidates in self._rule_candidates.items():
            for pdf_id_c, excel_id_c, pairs in candidates:
                evidence_count = len(pairs[0].evidence) if pairs else 0
                conflict = pairs[0].has_conflict if pairs else False
                if not conflict:
                    if pdf_id_c not in pdf_cands_map:
                        pdf_cands_map[pdf_id_c] = []
                    pdf_cands_map[pdf_id_c].append((pdf_id_c, excel_id_c, evidence_count))

        for pdf_id, cands in pdf_cands_map.items():
            cands.sort(key=lambda x: -x[2])

        # 증거 수 기준 내림차순 정렬 (전역적 우선순위)
        all_candidates.sort(key=lambda x: -x[2])

        # 단계 2: 양방향 명확 매칭 확정
        # - PDF와 Excel이 모두 사용 가능하고
        # - Excel이 다른 PDF의 최고 후보가 아니며 (또는 가장 높은 evidence의 PDF와 매칭)
        # - PDF가 다른 Excel의 최고 후보가 아닌 경우만 확정
        for pdf_id, excel_id, ev_count in all_candidates:
            if pdf_id in used_pdf or excel_id in used_excel:
                continue

            # Excel이 다른 PDF의 최고 후보인지 확인
            # → Excel이 여러 PDF의 최고 후보이면, 가장 높은 evidence를 가진 PDF와 우선 매칭
            excel_best_pdf_for_this_excel = None
            excel_best_ev = -1
            excel_is_best_for_other_pdf = False
            for other_pdf_id, other_cands in pdf_cands_map.items():
                if other_pdf_id == pdf_id or other_pdf_id in used_pdf:
                    continue
                if other_cands and other_cands[0][1] == excel_id:
                    # 이 Excel이 other_pdf의 최고 후보
                    other_ev = other_cands[0][2]
                    if other_ev > excel_best_ev:
                        excel_best_ev = other_ev
                        excel_best_pdf_for_this_excel = other_pdf_id
                        excel_is_best_for_other_pdf = True
            
            if excel_is_best_for_other_pdf:
                # 이 Excel이 여러 PDF의 최고 후보: 가장 높은 evidence의 PDF와 매칭 시도
                # 현재 pdf_id와의 evidence보다 다른 PDF와의 evidence가 높으면 보류
                if excel_best_pdf_for_this_excel is not None and excel_best_ev > ev_count:
                    continue  # 더 높은 evidence의 PDF와 우선 매칭되어야 함
                # 현재 pdf_id와의 evidence가 가장 높거나 같으면 계속 진행

            # PDF가 다른 Excel의 최고 후보인지 확인 (역방향)
            # → PDF가 여러 Excel의 최고 후보이면, 가장 높은 evidence를 가진 Excel과 우선 매칭
            pdf_best_excel_for_this_pdf = None
            pdf_best_ev = -1
            pdf_is_best_for_other_excel = False
            for other_excel_id, other_cands in excel_cands_map.items():
                if other_excel_id == excel_id or other_excel_id in used_excel:
                    continue
                if other_cands and other_cands[0][1] == pdf_id:
                    # 이 PDF가 other_excel의 최고 후보
                    other_ev = other_cands[0][2]
                    if other_ev > pdf_best_ev:
                        pdf_best_ev = other_ev
                        pdf_best_excel_for_this_pdf = other_excel_id
                        pdf_is_best_for_other_excel = True
            
            if pdf_is_best_for_other_excel:
                # 이 PDF가 여러 Excel의 최고 후보: 가장 높은 evidence의 Excel과 매칭 시도
                # 현재 excel_id와의 evidence보다 다른 Excel과의 evidence가 높으면 보류
                if pdf_best_excel_for_this_pdf is not None and pdf_best_ev > ev_count:
                    continue  # 더 높은 evidence의 Excel과 우선 매칭되어야 함
                # 현재 excel_id와의 evidence가 가장 높거나 같으면 계속 진행

            # 매칭 확정
            matched_excel_id = excel_id
            pdf_tank = self._pdf_tanks[pdf_id]
            excel_tank = self._excel_tanks[matched_excel_id]

            # 규칙 기반 매칭 쌍 찾기
            rule_pair = None
            for _, _, pairs in self._rule_candidates.get(pdf_id, []):
                for p in pairs:
                    if p.excel_internal_id == matched_excel_id:
                        rule_pair = p
                        break
                if rule_pair:
                    break

            if rule_pair is None:
                from ..matching.rule_matcher import rule_match
                rule_pair = rule_match(pdf_tank, excel_tank)

            if rule_pair:
                rule_pair.bidirectional_verified = True
                rule_pair.multiple_candidates = False
                rule_pair.confidence = "high"
                self._match_pairs[pdf_id] = rule_pair
                confirmed.append(rule_pair)
                used_pdf.add(pdf_id)
                used_excel.add(matched_excel_id)
            else:
                unresolved_pdf.add(pdf_id)

        # 단계 3: 미매칭 처리
        unmatched_pdf_list: list[UnmatchedItem] = []
        for pdf_id in unresolved_pdf:
            if pdf_id not in used_pdf:
                pdf_tank = self._pdf_tanks[pdf_id]
                unmatched_pdf_list.append(UnmatchedItem(
                    internal_id=pdf_tank.internal_id,
                    source="pdf",
                    tank=pdf_tank,
                    reason="규칙 기반 매칭 후보 없음 또는 충돌로 보류 (Solar Pro 4 의미 분석 대상)",
                ))

        unmatched_excel_list: list[UnmatchedItem] = []
        for excel_id in self._excel_tanks:
            if excel_id not in used_excel:
                excel_tank = self._excel_tanks[excel_id]
                unmatched_excel_list.append(UnmatchedItem(
                    internal_id=excel_tank.internal_id,
                    source="excel",
                    tank=excel_tank,
                    reason="규칙 기반 매칭에서 선택되지 않음 (Solar Pro 4 의미 분석 대상 또는 미매칭)",
                ))

        # 중복 후보 탐지
        dup_cands = self._detect_duplicate_candidates()

        return confirmed, unmatched_pdf_list, unmatched_excel_list, dup_cands

    def _detect_duplicate_candidates(self) -> list[DuplicateCandidate]:
        """중복 후보 탐지."""
        duplicates: list[DuplicateCandidate] = []

        # PDF 내에서 같은 이름의 탱크 (이름 유사 but 다른 내부 ID)
        pdf_name_groups: dict[str, list[str]] = {}
        for pdf_id, pdf_tank in self._pdf_tanks.items():
            name_key = pdf_tank.name.upper().strip()
            if name_key not in pdf_name_groups:
                pdf_name_groups[name_key] = []
            pdf_name_groups[name_key].append(pdf_id)

        for name, ids in pdf_name_groups.items():
            if len(ids) > 1:
                # 코드/좌우현이 다르면 동명 별도 구획 가능성 높음
                is_separate = False
                if len(ids) >= 2:
                    tanks = [self._pdf_tanks[pid] for pid in ids]
                    codes = set(t.code for t in tanks if t.code)
                    sides = set(t.side for t in tanks if t.side)
                    # 코드가 다르거나 좌우현이 다르면 별도 구획
                    if len(codes) > 1 or len(sides) > 1:
                        is_separate = True
                
                duplicates.append(DuplicateCandidate(
                    internal_ids=ids,
                    source="pdf",
                    note=f"PDF 내 동일/유사 명칭 탱크: '{self._pdf_tanks[ids[0]].name}' ({len(ids)}개)",
                    is_same_name_separate_compartment=is_separate,
                ))

        # Excel 내 중복 (이름 기반)
        excel_name_groups: dict[str, list[str]] = {}
        for excel_id, excel_tank in self._excel_tanks.items():
            name_key = excel_tank.name.upper().strip()
            if name_key not in excel_name_groups:
                excel_name_groups[name_key] = []
            excel_name_groups[name_key].append(excel_id)

        for name, ids in excel_name_groups.items():
            if len(ids) > 1:
                # 코드/좌우현이 다르면 동명 별도 구획 가능성 높음
                is_separate = False
                if len(ids) >= 2:
                    tanks = [self._excel_tanks[pid] for pid in ids]
                    codes = set(t.code for t in tanks if t.code)
                    sides = set(t.side for t in tanks if t.side)
                    if len(codes) > 1 or len(sides) > 1:
                        is_separate = True
                
                duplicates.append(DuplicateCandidate(
                    internal_ids=ids,
                    source="excel",
                    note=f"Excel 내 동일/유사 명칭 탱크: '{self._excel_tanks[ids[0]].name}' ({len(ids)}개)",
                    is_same_name_separate_compartment=is_separate,
                ))

        # 위치 기반 중복 감지 (Excel 내)
        # 같은 LCG/TCG/VCG + 유사한 용적의 탱크는 중복 의심
        excel_by_position: dict[tuple, list[str]] = {}
        for excel_id, excel_tank in self._excel_tanks.items():
            if (excel_tank.lcg is not None and excel_tank.tcg is not None 
                and excel_tank.vcg is not None):
                pos_key = (str(excel_tank.lcg), str(excel_tank.tcg), str(excel_tank.vcg))
                if pos_key not in excel_by_position:
                    excel_by_position[pos_key] = []
                excel_by_position[pos_key].append(excel_id)

        for pos_key, ids in excel_by_position.items():
            if len(ids) > 1:
                # 같은 위치의 탱크들 간 용적 차이가 작은지 확인
                tanks = [self._excel_tanks[pid] for pid in ids]
                volumes = [t.volume for t in tanks if t.volume is not None]
                if len(volumes) >= 2:
                    from decimal import Decimal
                    max_vol = max(volumes)
                    min_vol = min(volumes)
                    vol_diff = abs(max_vol - min_vol)
                    # 용적 차이가 5m³ 이내면 중복 의심 (동일 위치 + 유사 용적)
                    if vol_diff <= Decimal("5"):
                        names = [self._excel_tanks[pid].name for pid in ids]
                        duplicates.append(DuplicateCandidate(
                            internal_ids=ids,
                            source="excel",
                            note=f"Excel 내 동일 위치(LCG/TCG/VCG 일치)·유사 용적 중복 의심: {', '.join(names)} ({len(ids)}개, 용적 차이 {vol_diff}m³)",
                        ))

        return duplicates

    def get_result(self) -> MatchingResult:
        """매칭 결과 반환."""
        confirmed, unmatched_pdf, unmatched_excel, dup_cands = self._resolve_rule_matches()

        return MatchingResult(
            pdf_count=len(self._pdf_tanks),
            excel_count=len(self._excel_tanks),
            matched_pairs=confirmed,
            unmatched_pdf=unmatched_pdf,
            unmatched_excel=unmatched_excel,
            duplicate_candidates=dup_cands,
        )

    def run_full_matching(self, matcher: SemanticMatcher | None = None) -> MatchingResult:
        """규칙 기반 + Solar Pro 4 의미 분석 전체 매칭 수행.
        
        matcher: 테스트용 SemanticMatcher를 주입할 수 있음.
            미지정 시 내부에서 새 SemanticMatcher를 생성.
        """
        # 1. 규칙 기반 매칭
        confirmed = self.run_rule_based_matching()

        # 2. Solar Pro 4 의미 분석
        confirmed_pdf_ids = {m.pdf_internal_id for m in confirmed}
        confirmed_excel_ids = {m.excel_internal_id for m in confirmed}

        candidate_pairs = self.get_candidate_pairs_for_semantic(
            confirmed_pdf_ids, confirmed_excel_ids
        )

        # Solar 호출 통계 초기화 (호출 없으면 빈 통계)
        call_stats: dict[str, Any] = {
            "attempted": 0, "successful": 0, "total_elapsed_ms": 0.0,
            "http_statuses": [], "error_types": []
        }

        if candidate_pairs:
            logger.info(f"Solar Pro 4 의미 분석 대상: {len(candidate_pairs)}개 후보 쌍")

            unmatched_pdf_tanks = [
                t for t in self._pdf_tanks.values() if t.internal_id not in confirmed_pdf_ids
            ]
            unmatched_excel_tanks = [
                t for t in self._excel_tanks.values() if t.internal_id not in confirmed_excel_ids
            ]

            if matcher is not None:
                semantic_matcher = matcher
            else:
                from ..matching.semantic_matcher import SemanticMatcher
                semantic_matcher = SemanticMatcher()
            semantic_results, call_stats = semantic_matcher.analyze_unmatched_items(
                unmatched_pdf_tanks,
                unmatched_excel_tanks,
                candidate_pairs,
            )

            ai_recommendations: list[MatchPair] = []
            if semantic_results:
                logger.info(f"Solar Pro 4 분석 완료: {len(semantic_results)}개 결과")
                for result in semantic_results:
                    if result.is_same_tank is not True:
                        continue
                    # 중복 확인
                    if result.pdf_internal_id in confirmed_pdf_ids or result.excel_internal_id in confirmed_excel_ids:
                        continue
                    # MatchPair 생성 (식별 정보를 MatchEvidence로 변환)
                    from ..models import MatchEvidence
                    from ..matching.rule_matcher import MatchPair

                    evidence = [
                        MatchEvidence(
                            evidence_type=info.get("field", "semantic"),
                            description=info.get("description", ""),
                            is_bidirectional=info.get("is_bidirectional", False),
                        )
                        for info in result.identification_info
                    ]
                    pair = MatchPair(
                        pdf_internal_id=result.pdf_internal_id,
                        excel_internal_id=result.excel_internal_id,
                        pdf_tank=self._pdf_tanks[result.pdf_internal_id],
                        excel_tank=self._excel_tanks[result.excel_internal_id],
                        match_method="semantic",
                        confidence=result.confidence,
                        evidence=evidence,
                        has_conflict=len(result.conflict_info) > 0,
                        bidirectional_verified=False,
                        multiple_candidates=False,
                        user_confirmed=False,
                        ai_suggested=True,
                        ai_confidence=result.confidence,
                        ai_reasoning=result.judgment_reason or None,
                    )
                    # AI 추천은 확정 목록에 포함하지 않음 (사용자 확인 전)
                    ai_recommendations.append(pair)
                    confirmed_pdf_ids.add(result.pdf_internal_id)
                    confirmed_excel_ids.add(result.excel_internal_id)

        # 3. 결과 구성
        matched_pdf_ids = {m.pdf_internal_id for m in confirmed}
        matched_excel_ids = {m.excel_internal_id for m in confirmed}

        unmatched_pdf = [
            UnmatchedItem(
                internal_id=t.internal_id,
                source="pdf",
                tank=t,
                reason="규칙 기반 매칭 후보 없음 또는 충돌로 보류 (Solar Pro 4 의미 분석 대상)",
            )
            for t in self._pdf_tanks.values()
            if t.internal_id not in matched_pdf_ids
        ]

        unmatched_excel = [
            UnmatchedItem(
                internal_id=t.internal_id,
                source="excel",
                tank=t,
                reason="규칙 기반 매칭에서 선택되지 않음 (Solar Pro 4 의미 분석 대상 또는 미매칭)",
            )
            for t in self._excel_tanks.values()
            if t.internal_id not in matched_excel_ids
        ]

        dup_cands = self._detect_duplicate_candidates()

        return MatchingResult(
            pdf_count=len(self._pdf_tanks),
            excel_count=len(self._excel_tanks),
            matched_pairs=confirmed + ai_recommendations,
            unmatched_pdf=unmatched_pdf,
            unmatched_excel=unmatched_excel,
            duplicate_candidates=dup_cands,
            solar_call_stats=call_stats,
        )

    def get_candidate_pairs_for_semantic(
        self, confirmed_pdf_ids: set[str], confirmed_excel_ids: set[str]
    ) -> list[tuple[str, str, list[dict[str, Any]]]]:
        """Solar Pro 4 분석을 위한 후보 쌍 반환. 이미 매칭된 항목 제외."""
        pairs: list[tuple[str, str, list[dict[str, Any]]]] = []
        
        # 1. 기존 규칙 후보에서 미매칭 항목 추출
        for pdf_id, candidates in self._rule_candidates.items():
            if pdf_id in confirmed_pdf_ids:
                continue
            for _, excel_id, match_pairs in candidates:
                if excel_id in confirmed_excel_ids:
                    continue
                evidence: list[dict[str, Any]] = []
                for p in match_pairs:
                    evidence.extend(p.evidence)
                pairs.append((pdf_id, excel_id, evidence))
        
        # 2. 규칙 후보가 전혀 없는 미매칭 PDF → 모든 미매칭 Excel과 연결
        unmatched_pdf_ids = set()
        for pdf_id in self._pdf_tanks:
            if pdf_id not in confirmed_pdf_ids:
                unmatched_pdf_ids.add(pdf_id)
        
        unmatched_excel_ids = set()
        for excel_id in self._excel_tanks:
            if excel_id not in confirmed_excel_ids:
                unmatched_excel_ids.add(excel_id)
        
        # 규칙 후보가 없는 PDF 항목 찾기
        pdf_with_no_candidates = []
        for pdf_id in unmatched_pdf_ids:
            if pdf_id not in self._rule_candidates or not self._rule_candidates[pdf_id]:
                pdf_with_no_candidates.append(pdf_id)
        
        # 규칙 후보가 없는 Excel 항목 찾기
        excel_with_no_candidates = []
        for excel_id in unmatched_excel_ids:
            # Excel이 규칙 후보에서 전혀 등장하지 않는지 확인
            found_as_candidate = False
            for pdf_id, candidates in self._rule_candidates.items():
                for _, e_id, _ in candidates:
                    if e_id == excel_id:
                        found_as_candidate = True
                        break
                if found_as_candidate:
                    break
            if not found_as_candidate:
                excel_with_no_candidates.append(excel_id)
        
        # 규칙 후보가 없는 PDF → 미매칭 Excel 모두와 연결 (증거 없음)
        for pdf_id in pdf_with_no_candidates:
            pdf_tank = self._pdf_tanks.get(pdf_id)
            if not pdf_tank:
                continue
            # 좌우현 명백한 충돌 제외: 반대 현(PORT↔STARBOARD)만 제외
            for excel_id in unmatched_excel_ids:
                excel_tank = self._excel_tanks.get(excel_id)
                if not excel_tank:
                    continue
                if _sides_are_opposite(pdf_tank.side, excel_tank.side):
                    continue
                pairs.append((pdf_id, excel_id, []))
        
        # 규칙 후보가 없는 Excel → 미매칭 PDF 모두와 연결 (증거 없음)
        # 단, 이미 위에서 추가된 쌍은 중복 방지
        existing_pairs = {(p[0], p[1]) for p in pairs}
        for excel_id in excel_with_no_candidates:
            excel_tank = self._excel_tanks.get(excel_id)
            if not excel_tank:
                continue
            for pdf_id in unmatched_pdf_ids:
                if (pdf_id, excel_id) in existing_pairs:
                    continue
                pdf_tank = self._pdf_tanks.get(pdf_id)
                if not pdf_tank:
                    continue
                if _sides_are_opposite(pdf_tank.side, excel_tank.side):
                    continue
                pairs.append((pdf_id, excel_id, []))
        
        return pairs
