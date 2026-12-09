/**
 * 매칭 관리 탭 — 사용자 직접 매칭 관리.
 * 확정 해제, 후보 검색, 재매칭, 보류, 대응 없음, 실행 취소.
 */

import { useState, useCallback } from 'react'
import type { AnalysisData } from '../api/api'
import { API_BASE } from '../api/api'

interface Props {
  data: AnalysisData
  onMatchAction: (
    action: 'unmatch' | 'confirm' | 'reassign' | 'hold' | 'none',
    pdfId: string,
    excelId: string | null,
    newExcelId: string | null,
  ) => Promise<{ success: boolean; message: string; warning?: string; modified_matches?: any[] }>
  onUndo: () => Promise<{ success: boolean; message: string }>
  lastAction: {
    action: string
    pdfId: string
    excelId: string | null
    oldExcelId: string | null
  } | null
  onLastActionChange: (lastAction: Props['lastAction']) => void
}

type SearchSource = 'all' | 'pdf' | 'excel'

export default function MatchingManagement({
  data,
  onMatchAction,
  onUndo,
  lastAction,
  onLastActionChange,
}: Props) {
  const [searchQuery, setSearchQuery] = useState('')
  const [searchSource, setSearchSource] = useState<SearchSource>('all')
  const [searchResults, setSearchResults] = useState<any[]>([])
  const [selectedCandidate, setSelectedCandidate] = useState<any>(null)
  const [actionTarget, setActionTarget] = useState<{
    pdfId: string
    excelId: string | null
  } | null>(null)
  const [actionType, setActionType] = useState<
    'unmatch' | 'confirm' | 'reassign' | 'hold' | 'none' | null
  >(null)
  const [pendingReassignExcel, setPendingReassignExcel] = useState<string | null>(null)
  const [actionInProgress, setActionInProgress] = useState(false)
  const [showUnmatchConfirm, setShowUnmatchConfirm] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [duplicateGroupIndex, setDuplicateGroupIndex] = useState(0)
  const [duplicateDetail, setDuplicateDetail] = useState<any>(null)

  // 매칭 쌍 맵
  const matchedPairsMap = new Map<string, any>()
  for (const mp of data.matching?.matched_pairs || []) {
    if (mp.pdf_internal_id) {
      matchedPairsMap.set(mp.pdf_internal_id, mp)
    }
  }

  const handleSearch = useCallback(async () => {
    if (!searchQuery.trim()) {
      setSearchResults([])
      return
    }
    try {
      const res = await fetch(`${API_BASE}/matching/candidates`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          upload_id: data.upload_id,
          data: data as any,
          query: searchQuery,
          source: searchSource === 'all' ? null : searchSource,
        }),
      })
      const json = await res.json()
      if (json.candidates) {
        setSearchResults(json.candidates)
      }
    } catch (e) {
      setErrorMsg('후보 검색에 실패했습니다.')
    }
  }, [searchQuery, searchSource, data])

  const handleSelectCandidate = (candidate: any) => {
    setSelectedCandidate(candidate)
    if (candidate.source === 'pdf') {
      // PDF 항목 선택: 이미 매칭된 경우 연결된 Excel ID도 함께 설정
      const matched = data.matching?.matched_pairs?.find(
        m => m.pdf_internal_id === candidate.internal_id
      )
      setActionTarget({
        pdfId: candidate.internal_id,
        excelId: matched?.excel_internal_id ?? null,
      })
    } else {
      // Excel 항목 선택: 일치하는 PDF 찾기
      const matched = data.matching?.matched_pairs?.find(
        m => m.excel_internal_id === candidate.internal_id
      )
      setActionTarget({
        pdfId: matched?.pdf_internal_id ?? '',
        excelId: candidate.internal_id,
      })
    }
  }

  const handleActionClick = async (action: 'unmatch' | 'confirm' | 'hold' | 'none') => {
    if (!actionTarget) return
    setActionType(action)

    if (action === 'unmatch') {
      setShowUnmatchConfirm(true)
      return
    }

    setShowUnmatchConfirm(false)
    setActionInProgress(true)
    setErrorMsg(null)

    try {
      const result = await onMatchAction(
        action,
        actionTarget.pdfId,
        actionTarget.excelId,
        null
      )

      if (result.success) {
        onLastActionChange({
          action,
          pdfId: actionTarget.pdfId,
          excelId: actionTarget.excelId,
          oldExcelId: null,
        })
        // 데이터 업데이트는 App.tsx의 handleMatchAction이 처리함
        alert(result.message + (result.warning ? ('\n' + result.warning) : ''))
      } else {
        setErrorMsg(result.message || '작업 실패')
      }
    } catch (e) {
      setErrorMsg('작업 중 오류가 발생했습니다.')
    } finally {
      setActionInProgress(false)
    }
  }

  // 확인 후 실제 unmatch 실행 (modal의 "해제 확인" 버튼에서 사용)
  const handleConfirmUnmatch = async () => {
    setShowUnmatchConfirm(false)
    if (!actionTarget) return
    setActionInProgress(true)
    setErrorMsg(null)
    try {
      const result = await onMatchAction(
        'unmatch',
        actionTarget.pdfId,
        actionTarget.excelId,
        null,
      )
      if (result.success) {
        onLastActionChange({
          action: 'unmatch',
          pdfId: actionTarget.pdfId,
          excelId: actionTarget.excelId,
          oldExcelId: null,
        })
        alert(result.message + (result.warning ? ('\n' + result.warning) : ''))
      } else {
        setErrorMsg(result.message || '매칭 해제에 실패했습니다.')
      }
    } catch (e) {
      setErrorMsg('예기치 않은 오류가 발생했습니다.')
    } finally {
      setActionInProgress(false)
    }
  }

  const handleReassign = async () => {
    if (!actionTarget || !pendingReassignExcel) return
    setActionInProgress(true)
    setErrorMsg(null)

    try {
      const result = await onMatchAction(
        'reassign',
        actionTarget.pdfId,
        actionTarget.excelId,
        pendingReassignExcel
      )

      if (result.success) {
        const oldExcelId = actionTarget.excelId
        onLastActionChange({
          action: 'reassign',
          pdfId: actionTarget.pdfId,
          excelId: pendingReassignExcel,
          oldExcelId,
        })
        // 데이터 업데이트는 App.tsx의 handleMatchAction이 처리함
        alert(result.message + (result.warning ? ('\n' + result.warning) : ''))
      } else {
        setErrorMsg(result.message || '재매핑 실패')
      }
    } catch (e) {
      setErrorMsg('작업 중 오류가 발생했습니다.')
    } finally {
      setActionInProgress(false)
    }
  }

  const handleUndo = async () => {
    setActionInProgress(true)
    try {
      const result = await onUndo()
      if (result.success) {
        alert(result.message)
      } else {
        setErrorMsg(result.message || '실행 취소 실패')
      }
    } catch (e) {
      setErrorMsg('실행 취소 중 오류가 발생했습니다.')
    } finally {
      setActionInProgress(false)
    }
  }

  const handleDuplicateSelect = async (index: number) => {
    setDuplicateGroupIndex(index)
    try {
      const res = await fetch(`${API_BASE}/matching/duplicates`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          upload_id: data.upload_id,
          data: data as any,
          group_index: index,
        }),
      })
      const json = await res.json()
      if (json.group) {
        setDuplicateDetail(json)
      }
    } catch (e) {
      console.error('[MatchingManagement] 중복 상세 조회 오류:', e)
    }
  }

  return (
    <div className="matching-management">
      {/* ===== 액션 바 ===== */}
      <div className="mm-action-bar">
        <h3 className="mm-title">매칭 관리</h3>
        <div className="mm-action-buttons">
          <button
            className="btn-undo"
            onClick={handleUndo}
            disabled={!lastAction || actionInProgress}
          >
            ↩ 실행 취소
          </button>
        </div>
      </div>

      {lastAction && (
        <div className="mm-last-action">
          <span className="mm-last-label">최근 작업:</span>
          <span className="mm-last-value">
            {lastAction.action} — {lastAction.pdfId}
            {lastAction.excelId && ` ↔ ${lastAction.excelId}`}
          </span>
          {lastAction.oldExcelId && (
            <span className="mm-last-old">
              (이전: {lastAction.oldExcelId})
            </span>
          )}
        </div>
      )}

      {errorMsg && (
        <div className="mm-error">{errorMsg}</div>
      )}

      {/* ===== 후보 검색 ===== */}
      <div className="mm-section">
        <h4 className="mm-section-title">전체 레코드 검색</h4>
        <div className="mm-search-row">
          <input
            className="mm-search-input"
            placeholder="원본명, 코드, 또는 정규화명으로 검색 (예: CYL, OILSTOR, BILGE)"
            value={searchQuery}
            onChange={e => setSearchQuery(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && handleSearch()}
          />
          <select
            className="mm-search-select"
            value={searchSource}
            onChange={e => setSearchSource(e.target.value as SearchSource)}
          >
            <option value="all">전체</option>
            <option value="pdf">비교(PDF)만</option>
            <option value="excel">기준(Excel)만</option>
          </select>
          <button className="btn-search" onClick={handleSearch} disabled={actionInProgress}>
            검색
          </button>
        </div>

        {searchResults.length > 0 && (
          <div className="mm-search-results">
            <p className="mm-results-count">
              {searchResults.length}개 발견
              {searchResults.filter(r => r.is_in_matching).length > 0 && (
                <span className="mm-results-paired">
                  ({searchResults.filter(r => r.is_in_matching).length}개 이미 매칭됨)
                </span>
              )}
            </p>
            <div className="mm-candidate-list">
              {searchResults.map((candidate: any) => (
                <div
                  key={candidate.internal_id}
                  className={`mm-candidate-item ${candidate.is_in_matching ? 'mm-paired' : ''}`}
                  onClick={() => handleSelectCandidate(candidate)}
                >
                  <span className={`mm-candidate-source mm-source-${candidate.source}`}>
                    {candidate.source === 'pdf' ? '비교' : '기준'}
                  </span>
                  <span className="mm-candidate-name">{candidate.name}</span>
                  {candidate.code && (
                    <span className="mm-candidate-code">{candidate.code}</span>
                  )}
                  {candidate.side && (
                    <span className="mm-candidate-side">{candidate.side}</span>
                  )}
                  {candidate.volume && (
                    <span className="mm-candidate-volume num">
                      {parseFloat(candidate.volume).toFixed(3)} m³
                    </span>
                  )}
                  {candidate.is_in_matching && (
                    <span className="mm-candidate-paired chip-warn">
                      매칭됨 ↔ {candidate.matched_with}
                    </span>
                  )}
                  {!candidate.is_in_matching && (
                    <span className="mm-candidate-action">선택 →</span>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {selectedCandidate && (
          <div className="mm-selected-info">
            <h4 className="mm-selected-title">선택 항목</h4>
            <div className="mm-selected-row">
              <span>이름:</span>
              <strong>{selectedCandidate.name}</strong>
              {selectedCandidate.code && (
                <span className="mm-selected-code">코드: {selectedCandidate.code}</span>
              )}
            </div>
            {selectedCandidate.category && (
              <div className="mm-selected-row">
                <span>용도:</span>
                <span>{selectedCandidate.category}</span>
              </div>
            )}
            {selectedCandidate.side && (
              <div className="mm-selected-row">
                <span>좌우현:</span>
                <span>{selectedCandidate.side}</span>
              </div>
            )}
            {selectedCandidate.volume && (
              <div className="mm-selected-row">
                <span>용적:</span>
                <span>{parseFloat(selectedCandidate.volume).toFixed(3)} m³</span>
              </div>
            )}
            {selectedCandidate.is_in_matching && (
              <div className="mm-selected-row mm-selected-warning">
                <span>현재:</span>
                <span className="chip-warn">매칭됨 ↔ {selectedCandidate.matched_with}</span>
              </div>
            )}
          </div>
        )}
      </div>

      {/* ===== 액션 선택 ===== */}
      {actionTarget && (
        <div className="mm-section">
          <h4 className="mm-section-title">작업 선택</h4>
          <div className="mm-target-info">
            {actionTarget.pdfId && (
              <>
                <span className="mm-target-label">비교:</span>
                  <span className="mm-target-id">{actionTarget.pdfId}</span>
                </>
                )}
                {actionTarget.excelId && (
                <>
                  <span className="mm-target-label">기준:</span>
                  <span className="mm-target-id">{actionTarget.excelId}</span>
                </>
                )}
            {matchedPairsMap.get(actionTarget!.pdfId) && (
              <span className="mm-target-current chip-warn">
                현재 매칭: {matchedPairsMap.get(actionTarget!.pdfId)!.excel_internal_id}
              </span>
            )}
          </div>

          {actionType === 'reassign' ? (
            <div className="mm-reassign-section">
              <p className="mm-reassign-hint">
                비교(PDF) 탱크의 새 기준(Excel) 탱크를 선택하세요. 이미 다른 매칭에 사용 중인 항목은 선택할 수 없습니다.
              </p>
              <select
                className="mm-reassign-select"
                value={pendingReassignExcel || ''}
                onChange={e => setPendingReassignExcel(e.target.value)}
              >
                <option value="">— Excel 탱크 선택 —</option>
                {searchResults
                  .filter(r => r.source === 'excel' && !r.is_in_matching)
                  .map((c: any) => (
                    <option key={c.internal_id} value={c.internal_id}>
                      {c.name} {c.code && `(${c.code})`}
                      {c.side && ` / ${c.side}`}
                    </option>
                  ))}
              </select>
              <div className="mm-reassign-actions">
                <button
                  className="btn-action-confirm"
                  onClick={handleReassign}
                  disabled={!pendingReassignExcel || actionInProgress}
                >
                  재매핑 확정
                </button>
                <button
                  className="btn-action-cancel"
                  onClick={() => {
                    setActionType(null)
                    setPendingReassignExcel(null)
                  }}
                >
                  취소
                </button>
              </div>
            </div>
          ) : (
            <div className="mm-action-grid">
              <button
                className="btn-mm-unmatch"
                onClick={() => handleActionClick('unmatch')}
                disabled={actionInProgress}
              >
                매칭 해제
              </button>
              <button
                className="btn-mm-confirm"
                onClick={() => handleActionClick('confirm')}
                disabled={actionInProgress}
              >
                확정
              </button>
              <button
                className="btn-mm-reassign"
                onClick={() => {
                  setActionType('reassign')
                  setShowUnmatchConfirm(false)
                }}
                disabled={actionInProgress}
              >
                재매핑
              </button>
              <button
                className="btn-mm-hold"
                onClick={() => handleActionClick('hold')}
                disabled={actionInProgress}
              >
                보류
              </button>
              <button
                className="btn-mm-none"
                onClick={() => handleActionClick('none')}
                disabled={actionInProgress}
              >
                대응 없음
              </button>
            </div>
          )}
        </div>
      )}

      {showUnmatchConfirm && (
        <div className="mm-confirm-modal">
          <div className="mm-confirm-content">
            <h4>매칭 해제 확인</h4>
            <p>
              비교 <strong>{actionTarget!.pdfId}</strong>와
             {' '}
              {actionTarget!.excelId && `기준 ${actionTarget!.excelId}`}
              {' '}의 매칭 관계를 해제합니다.
            </p>
            <p className="mm-confirm-note">
              이 작업은 원본 파일 값을 수정하지 않으며, 이후 재계산 시에도 이 상태가 유지됩니다.
            </p>
            <div className="mm-confirm-actions">
              <button
                className="btn-mm-unmatch"
                onClick={handleConfirmUnmatch}
              >
                해제 확인
              </button>
              <button
                className="btn-action-cancel"
                onClick={() => setShowUnmatchConfirm(false)}
              >
                취소
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ===== 중복 검토 ===== */}
      <div className="mm-section">
        <h4 className="mm-section-title">중복 검토 그룹</h4>
        {data.matching?.duplicate_candidates?.length ? (
          <div className="mm-duplicate-tabs">
            {data.matching?.duplicate_candidates?.map((dc: any, i: number) => (
              <button
                key={i}
                className={`mm-dup-tab ${i === duplicateGroupIndex ? 'mm-dup-tab-active' : ''}`}
                onClick={() => handleDuplicateSelect(i)}
                disabled={actionInProgress}
              >
                그룹 {i + 1}
                {dc.is_same_name_separate_compartment !== undefined && dc.is_same_name_separate_compartment && (
                  <span className="mm-dup-separate">동명 별도</span>
                )}
              </button>
            ))}
          </div>
        ) : (
          <p className="mm-no-duplicates">중복 의심 그룹이 없습니다.</p>
        )}

        {duplicateDetail && (
          <div className="mm-duplicate-detail">
            <div className="mm-dup-header">
              <h5>{duplicateDetail.group.note}</h5>
              <span className="mm-dup-type">
                {duplicateDetail.group.is_same_name_separate_compartment
                  ? '동명 별도 구획 (물리적 중복 아님)'
                  : duplicateDetail.group.source === 'excel'
                  ? '물리적 중복 의심'
                  : 'PDF 내 동명 구획'}
              </span>
              {!duplicateDetail.group.is_resolved && (
                <span className="chip-warn">검토 대기</span>
              )}
              {duplicateDetail.group.is_resolved && (
                <span className="chip-ok">해결됨</span>
              )}
            </div>

            <div className="mm-dup-members">
              <h5>구성원 ({duplicateDetail.members.length}개)</h5>
              {duplicateDetail.members.map((m: any, i: number) => (
                <div key={i} className="mm-dup-member">
                  <span className="mm-dup-member-id">{m.internal_id}</span>
                  <span className={`mm-dup-member-source mm-source-${m.source}`}>
                    {m.source === 'pdf' ? '비교(PDF)' : '기준(Excel)'}
                  </span>
                  <span className="mm-dup-member-name">{m.name}</span>
                  {m.code && (
                    <span className="mm-dup-member-code">{m.code}</span>
                  )}
                  {m.side && (
                    <span className="mm-dup-member-side">{m.side}</span>
                  )}
                  {m.volume && (
                    <span className="mm-dup-member-volume num">
                      {parseFloat(m.volume).toFixed(3)} m³
                    </span>
                  )}
                  {m.matched_with && (
                    <span className="mm-dup-member-matched chip-neutral">
                      ↔ {m.matched_with}
                    </span>
                  )}
                </div>
              ))}
            </div>

            {duplicateDetail.competition_candidates.length > 0 && (
              <div className="mm-dup-competition">
                <h5>경쟁 후보 ({duplicateDetail.competition_candidates.length}개)</h5>
                {duplicateDetail.competition_candidates.map((c: any, i: number) => (
                  <div key={i} className="mm-dup-comp-item">
                    <span className="mm-dup-comp-id">{c.internal_id}</span>
                    <span className={`mm-dup-comp-source mm-source-${c.source}`}>
                      {c.source === 'pdf' ? '비교(PDF)' : '기준(Excel)'}
                    </span>
                    <span className="mm-dup-comp-name">{c.name}</span>
                    {c.code && (
                      <span className="mm-dup-comp-code">{c.code}</span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
