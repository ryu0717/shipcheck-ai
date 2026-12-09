import { useState, useEffect, useRef } from 'react'
import type { AnalysisData, EngineeringReviewResponse } from '../api/api'
import DetailPanel from './DetailPanel'
import EngineeringReviewPanel from './EngineeringReviewPanel'
import MatchingManagement from './MatchingManagement'
import { TOLERANCE_PRESETS } from '../tolerance-presets'

interface Props {
  data: AnalysisData
  onRecalculate: () => void
  onDownloadExcel: () => void
  onDownloadPdf: () => void
  onNewAnalysis: () => void
  loading: boolean
  loadingMessage: string
  absThreshold: string
  relThreshold: string
  thresholdPreset: string
  onThresholdChange: (abs: string, rel: string) => void
  onApplyPreset: (presetId: string) => void
  onMatchAction: (
    action: 'unmatch' | 'confirm' | 'reassign' | 'hold' | 'none',
    pdfId: string,
    excelId: string | null,
    newExcelId: string | null,
  ) => Promise<{ success: boolean; message: string; warning?: string; modified_matches?: any[] }>
  onUndo: () => Promise<{ success: boolean; message: string }>
  onSelectedChange: (comparison: any) => void
  activeTab?: 'dashboard' | 'all' | 'review' | 'matching' | 'ai'
  onTabChange?: (tab: 'dashboard' | 'all' | 'review' | 'matching' | 'ai') => void
  reviewState: {
    loading: boolean
    result: EngineeringReviewResponse | null
    error: string | null
    generated: boolean
    snapshotId: string
  } | null
  snapshotId: string
  onGenerateReview: () => void
}

function translateMatchMethod(method: string | undefined): string {
  const map: Record<string, string> = {
    rule_based: '규칙 기반 자동 매칭',
    semantic: 'Solar Pro 4',
    uncertain: '미확정',
    manually_confirmed: '사용자 확인',
  }
  return map[method || ''] || method || '-'
}

function formatNum(v: string | null | undefined, showZeroDiff?: boolean): string {
  if (v === null || v === undefined || v === '') return '-'
  const n = parseFloat(v)
  if (isNaN(n)) return v ?? '-'
  if (n === 0) return showZeroDiff ? '0.000' : '0'
  if (Math.abs(n) < 0.0001) return n.toExponential(2)
  if (Math.abs(n) < 0.01) return n.toFixed(4)
  const s = n.toLocaleString('ko-KR', { minimumFractionDigits: 2, maximumFractionDigits: 3 })
  if (s === '-0.000') return '0.000'
  return s
}

function StatusChip({ status }: { status: string | undefined }) {
  const config: Record<string, { label: string; cls: string }> = {
    numerically_equal: { label: '수치 일치', cls: 'chip-ok' },
    within_threshold: { label: '기준 이내', cls: 'chip-ok' },
    above_threshold: { label: '기준 초과', cls: 'chip-alert' },
    threshold_not_set: { label: '기준 미설정', cls: 'chip-neutral' },
    comparison_condition_unclear: { label: '조건 불명확', cls: 'chip-warn' },
    not_comparable: { label: '비교 불가', cls: 'chip-neutral' },
    unmatched: { label: '매칭 보류', cls: 'chip-warn' },
    duplicate_candidate: { label: '중복 검토', cls: 'chip-warn' },
    match_confirmation_needed: { label: '확인 필요', cls: 'chip-warn' },
  }
  const c = config[status || ''] || { label: status || '-', cls: 'chip-neutral' }
  return <span className={`status-chip ${c.cls}`}>{c.label}</span>
}

export default function AnalysisResult({
  data,
  onRecalculate,
  onDownloadExcel,
  onDownloadPdf,
  onNewAnalysis,
  loading,
  loadingMessage,
  absThreshold,
  relThreshold,
  thresholdPreset,
  onThresholdChange,
  onApplyPreset,
  onMatchAction,
  onUndo,
  onSelectedChange,
  activeTab: propActiveTab,
  onTabChange,
  reviewState,
  snapshotId,
  onGenerateReview,
}: Props) {
  type TabType = 'dashboard' | 'all' | 'review' | 'matching' | 'ai'
  const [internalActiveTab, setInternalActiveTab] = useState<TabType>('all')
  const activeTab: TabType = propActiveTab !== undefined ? propActiveTab : internalActiveTab
  const setActiveTab = (tab: TabType) => {
    if (onTabChange) onTabChange(tab)
    else setInternalActiveTab(tab)
  }
  const [selectedComparison, setSelectedComparison] = useState<any>(null)
  const selectedIdRef = useRef<{ pdf: string | null; excel: string | null }>({ pdf: null, excel: null })
  const [lastAction, setLastAction] = useState<{
    action: string
    pdfId: string
    excelId: string | null
    oldExcelId: string | null
  } | null>(null)
  const [sortBy, setSortBy] = useState<string>('abs_diff_desc')
  const cpFile = data?.capacity_plan?.file_name || 'N/A'
  const amFile = data?.aveva_tankplan?.file_name || 'N/A'
  const summary = data?.comparison?.summary
  const matches = data?.matching?.matched_pairs || []
  const comparisons = data?.comparison?.results || []
  const unmatchedPdf = data?.matching?.unmatched_pdf || []
  const unmatchedExcel = data?.matching?.unmatched_excel || []
  const duplicateCands = data?.matching?.duplicate_candidates || []
  const canTriggerAiAnalysis = data?.solar_status === 'not_called' || data?.solar_status === 'no_candidates'
  const sortedComparisons = (() => {
    const arr = [...comparisons]
    switch (sortBy) {
      case 'abs_diff_desc':
        arr.sort((a, b) => (parseFloat(a.abs_diff ?? '0') || 0) - (parseFloat(b.abs_diff ?? '0') || 0))
        arr.reverse()
        break
      case 'abs_diff_asc':
        arr.sort((a, b) => (parseFloat(a.abs_diff ?? '0') || 0) - (parseFloat(b.abs_diff ?? '0') || 0))
        break
      case 'signed_desc':
        arr.sort((a, b) => (parseFloat(a.signed_diff ?? '0') || 0) - (parseFloat(b.signed_diff ?? '0') || 0))
        arr.reverse()
        break
      case 'signed_asc':
        arr.sort((a, b) => (parseFloat(a.signed_diff ?? '0') || 0) - (parseFloat(b.signed_diff ?? '0') || 0))
        break
      case 'rel_desc':
        arr.sort((a, b) => (parseFloat(a.rel_dev_pct ?? '0') || 0) - (parseFloat(b.rel_dev_pct ?? '0') || 0))
        arr.reverse()
        break
      case 'rel_asc':
        arr.sort((a, b) => (parseFloat(a.rel_dev_pct ?? '0') || 0) - (parseFloat(b.rel_dev_pct ?? '0') || 0))
        break
      case 'cp_desc':
        arr.sort((a, b) => (parseFloat(a.cp_volume ?? a.excel_volume ?? '0') || 0) - (parseFloat(b.cp_volume ?? b.excel_volume ?? '0') || 0))
        arr.reverse()
        break
      case 'cp_asc':
        arr.sort((a, b) => (parseFloat(a.cp_volume ?? a.excel_volume ?? '0') || 0) - (parseFloat(b.cp_volume ?? b.excel_volume ?? '0') || 0))
        break
      case 'pdf_name':
        arr.sort((a, b) => (a.pdf_tank_name || '').localeCompare(b.pdf_tank_name || ''))
        break
      default:
        break
    }
    return arr
  })()
  const sortLabel = (() => {
    const map: Record<string, string> = {
      abs_diff_desc: '절대편차 큰 순',
      abs_diff_asc: '절대편차 작은 순',
      signed_desc: 'PDF−Excel 차이 큰 순 (PDF 초과 우선)',
      signed_asc: 'PDF−Excel 차이 작은 순 (PDF 부족 우선)',
      rel_desc: '상대편차 큰 순',
      rel_asc: '상대편차 작은 순',
      cp_desc: 'Excel 용량 큰 순',
      cp_asc: 'Excel 용량 작은 순',
      pdf_name: 'PDF 명칭 가나다순',
    }
    return map[sortBy] || '편차 큰 순 (절대값)'
  })()
  const matchedCount = matches.length
  const aboveCount = summary?.above_threshold_count || 0

  const handleRecalculate = () => {
    onRecalculate()
    if (selectedComparison) {
      const pdfId = selectedComparison.pdf_internal_id
      const excelId = selectedComparison.excel_internal_id
      const match = comparisons.find(
        (c: any) => c.pdf_internal_id === pdfId && c.excel_internal_id === excelId,
      )
      if (match) {
        setSelectedComparison(match)
        onSelectedChange(match)
      } else {
        setSelectedComparison(null)
      }
    }
  }

  useEffect(() => {
    const pdfId = selectedIdRef.current.pdf
    const excelId = selectedIdRef.current.excel
    if (pdfId && excelId && comparisons.length > 0) {
      const match = comparisons.find(
        (c: any) => c.pdf_internal_id === pdfId && c.excel_internal_id === excelId,
      )
      if (match) {
        setSelectedComparison(match)
        onSelectedChange(match)
      } else {
        setSelectedComparison(null)
        selectedIdRef.current = { pdf: null, excel: null }
      }
    }
  }, [comparisons, onSelectedChange])

  return (
    <div className="result-page">
      <section className="result-header">
        <div className="header-top">
          <div className="result-title-group">
            <h2>비교 검토</h2>
            <span className="result-date">
              분석 시각: {new Date().toLocaleString('ko-KR')}
            </span>
          </div>
          <button className="btn-new-analysis" onClick={onNewAnalysis}>
            새 분석
          </button>
        </div>

        <div className="file-badges">
          <div className="file-badge file-badge-reference">
            <span className="badge-label">기준 설계자료 (Excel 용량계획)</span>
            <span className="badge-value">{cpFile}</span>
            <span className="badge-count">{data?.matching?.excel_count || 0}개 탱크</span>
          </div>
          <div className="file-badge file-badge-comparison">
            <span className="badge-label">비교 대상 자료 (PDF 설계도면)</span>
            <span className="badge-value">{amFile}</span>
            <span className="badge-count">{data?.matching?.pdf_count || 0}개 구획</span>
          </div>
        </div>

        <div className="result-actions" style={{ paddingTop: 0, borderTop: 'none', marginTop: 0 }}>
          <div style={{ display: 'flex', gap: 10 }}>
            <div className="threshold-inputs compact">
              <label>
                절대 (m³):
                <input
                  type="text"
                  inputMode="decimal"
                  step="0.001"
                  value={absThreshold}
                  onChange={(e) => onThresholdChange(e.target.value, relThreshold)}
                  placeholder="기준 미설정"
                />
                {absThreshold === '' && <span className="threshold-hint">기준 미설정</span>}
              </label>
              <label>
                상대 (%):
                <input
                  type="text"
                  inputMode="decimal"
                  step="0.1"
                  value={relThreshold}
                  onChange={(e) => onThresholdChange(absThreshold, e.target.value)}
                  placeholder="기준 미설정"
                />
                {relThreshold === '' && <span className="threshold-hint">기준 미설정</span>}
              </label>
              <button
                className="btn-apply-threshold"
                onClick={handleRecalculate}
                disabled={loading}
              >
                {loading ? (loadingMessage || '재계산 중...') : '기준 적용'}
              </button>
              <div className="threshold-presets">
                <div className="threshold-presets-label">기준 선택:</div>
                <div className="threshold-presets-list">
                  {TOLERANCE_PRESETS.map(preset => (
                    <button
                      key={preset.id}
                      className={`threshold-preset-btn ${thresholdPreset === preset.id ? 'threshold-preset-active' : ''}`}
                      onClick={() => onApplyPreset(preset.id)}
                      title={preset.source}
                    >
                      <span className="threshold-preset-name">{preset.label}</span>
                      {thresholdPreset === preset.id && <span className="threshold-preset-check">✓</span>}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {propActiveTab === undefined && (
        <section className="tab-navigation">
          <button
            className={`tab-btn ${activeTab === 'all' ? 'active' : ''}`}
            onClick={() => setActiveTab('all')}
          >
            전체 결과
          </button>
          <button
            className={`tab-btn ${activeTab === 'review' ? 'active' : ''}`}
            onClick={() => setActiveTab('review')}
          >
            우선 검토
            {aboveCount > 0 && <span className="tab-badge alert">{aboveCount}</span>}
          </button>
          <button
            className={`tab-btn ${activeTab === 'matching' ? 'active' : ''}`}
            onClick={() => setActiveTab('matching')}
          >
            매칭 관리
            {(unmatchedPdf.length + unmatchedExcel.length) > 0 && (
              <span className="tab-badge warn">{unmatchedPdf.length + unmatchedExcel.length}</span>
            )}
          </button>
          <button
            className={`tab-btn ${activeTab === 'ai' ? 'active' : ''}`}
            onClick={() => setActiveTab('ai')}
          >
            AI 분석
            {data.solar_status === 'not_called' && <span className="tab-badge neutral">미실행</span>}
            {data.solar_status === 'called_with_results' && (
              <span className="tab-badge ok">실행 완료 ({data.semantic_match_count || 0}개 추천)</span>
            )}
            {data.solar_status === 'called_no_results' && (
              <span className="tab-badge warn">실행했으나 추천 없음</span>
            )}
            {data.solar_status === 'api_not_available' && (
              <span className="tab-badge warn">API 사용 불가</span>
            )}
            {data.solar_status === 'call_failed' && (
              <span className="tab-badge warn">호출 실패</span>
            )}
            {data.solar_status === 'no_candidates' && (
              <span className="tab-badge neutral">후보 없음</span>
            )}
            {!data.solar_status && <span className="tab-badge neutral">미실행</span>}
          </button>
        </section>
      )}

      <section className="result-content">
        {activeTab === 'all' && (
          <>
            <div className="data-table-section">
              <h3>비교 결과표</h3>
              <div className="table-controls">
                <input
                  type="text"
                  className="search-input"
                  placeholder="탱크명/코드로 검색..."
                />
                <select className="filter-select">
                  <option value="">전체 상태</option>
                  <option value="numerically_equal">수치 일치</option>
                  <option value="within_threshold">편차 기준 이내</option>
                  <option value="above_threshold">편차 기준 초과</option>
                  <option value="not_comparable">비교 불가</option>
                  <option value="comparison_condition_unclear">조건 불명확</option>
                  <option value="unmatched">매칭 보류</option>
                </select>
                <select className="sort-select" value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
                  <option value="abs_diff_desc">절대편차 큰 순</option>
                  <option value="abs_diff_asc">절대편차 작은 순</option>
                  <option value="signed_desc">PDF 초과 순 (부호)</option>
                  <option value="signed_asc">PDF 부족 순 (부호)</option>
                  <option value="rel_desc">상대편차 큰 순</option>
                  <option value="rel_asc">상대편차 작은 순</option>
                  <option value="cp_desc">Excel 용적 큰 순</option>
                  <option value="cp_asc">Excel 용적 작은 순</option>
                  <option value="pdf_name">PDF 명칭순</option>
                </select>
              </div>
              <p className="sort-note">정렬: {sortLabel}</p>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Excel 탱크명 (기준)</th>
                      <th>PDF 탱크명 (비교)</th>
                      <th className="num">Excel 용적 (m³)</th>
                      <th className="num">PDF 용적 (m³)</th>
                      <th className="num">차이 (PDF−Excel) (m³)</th>
                      <th className="num">절대편차 (m³)</th>
                      <th className="num">상대편차 (%)</th>
                      <th>상태</th>
                      <th>비교 가능</th>
                      <th>상세</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sortedComparisons.map((c: any, i: number) => (
                      <tr
                        key={i}
                        className={
                          c.status === 'above_threshold' ? 'row-alert' :
                          c.status === 'numerically_equal' ? 'row-ok' :
                          c.status === 'within_threshold' ? 'row-ok' :
                          c.status === 'unmatched' ? 'row-warn' : 'row-neutral'
                        }
                      >
                        <td>
                          <div className="tank-name-cell">
                            <span className="tank-name">{c.excel_tank_name || ''}</span>
                            {c.excel_internal_id && <span className="tank-code">{c.excel_internal_id}</span>}
                          </div>
                        </td>
                        <td>
                          <div className="tank-name-cell">
                            <span className="tank-name">{c.pdf_tank_name || ''}</span>
                            {c.pdf_internal_id && <span className="tank-code">{c.pdf_internal_id}</span>}
                          </div>
                        </td>
                        <td className="num">{formatNum(c.cp_volume ?? c.excel_volume ?? null)}</td>
                        <td className="num">{formatNum(c.am_volume ?? c.pdf_volume ?? null)}</td>
                        <td className="num">
                          {c.signed_diff !== null && c.signed_diff !== undefined && c.signed_diff !== ''
                            ? (parseFloat(c.signed_diff) >= 0 ? '+' : '') + formatNum(c.signed_diff)
                            : '-'}
                        </td>
                        <td className="num">
                          {c.abs_diff !== null && c.abs_diff !== undefined && c.abs_diff !== ''
                            ? formatNum(c.abs_diff)
                            : '-'}
                        </td>
                        <td className="num">
                          {c.rel_dev_pct !== null && c.rel_dev_pct !== undefined && c.rel_dev_pct !== ''
                            ? (parseFloat(c.rel_dev_pct) >= 0 ? '+' : '') + formatNum(c.rel_dev_pct)
                            : '-'}
                        </td>
                        <td><StatusChip status={c.status} /></td>
                        <td className="nowrap-cell">
                          {c.is_comparable === true ? '예' :
                           c.is_comparable === false ? '아니오' : '확인 필요'}
                        </td>
                        <td><button className="btn-detail" onClick={() => {
                          const pdfId = c.pdf_internal_id
                          const excelId = c.excel_internal_id
                          selectedIdRef.current = { pdf: pdfId, excel: excelId }
                          const latest = comparisons.find((item: any) =>
                            item.pdf_internal_id === pdfId && item.excel_internal_id === excelId
                          )
                          setSelectedComparison(latest ?? c)
                        }}>상세</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {comparisons.length === 0 && (
                <p className="empty-msg">비교 결과가 없습니다.</p>
              )}
            </div>

            {reviewState && (
              <div className="ai-review-mini">
                <span className="ai-review-mini-label">AI 검토: </span>
                {reviewState.result ? (
                  <>
                    <span className="ai-review-mini-status ok">완료</span>
                    <span className="dashboard-ai-link"
                      onClick={() => onTabChange?.('ai')}>
                      대상 {reviewState.result.targets?.total_targets ?? 0}건 — 전체 의견 보기
                    </span>
                  </>
                ) : reviewState.loading ? (
                  <span className="ai-review-mini-status">생성 중...</span>
                ) : reviewState.error ? (
                  <>
                    <span className="ai-review-mini-status warn">실패</span>
                    <span>{reviewState.error}</span>
                  </>
                ) : reviewState.generated ? (
                  <span className="ai-review-mini-status neutral">대상 없음</span>
                ) : (
                  <span className="ai-review-mini-status neutral">미실행</span>
                )}
              </div>
            )}

            <div className="data-table-section">
              <h3>매칭 결과</h3>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>기준 탱크 (Excel)</th>
                      <th>비교 탱크 (PDF)</th>
                      <th>매칭 방법</th>
                      <th>신뢰도</th>
                      <th>근거</th>
                      <th>충돌</th>
                      <th>양방향</th>
                    </tr>
                  </thead>
                  <tbody>
                    {matches.map((m: any, i: number) => (
                      <tr key={i}>
                        <td>
                          <div className="tank-name-cell">
                            <span className="tank-name">{m.excel_tank?.name || ''}</span>
                            <span className="tank-code">{m.excel_internal_id}</span>
                          </div>
                        </td>
                        <td>
                          <div className="tank-name-cell">
                            <span className="tank-name">{m.pdf_tank?.name || ''}</span>
                            <span className="tank-code">{m.pdf_internal_id}</span>
                          </div>
                        </td>
                        <td>{translateMatchMethod(m.match_method)}</td>
                        <td>{m.confidence || '-'}</td>
                        <td className="evidence-cell">
                          {(m.evidence || []).map((e: any, j: number) => (
                            <span key={j} className="evidence-tag">{e.description}</span>
                          ))}
                        </td>
                        <td className={`${m.has_conflict ? 'text-danger' : ''} nowrap-cell`}>
                          {m.has_conflict ? '예' : '아니오'}
                        </td>
                        <td className={`${m.bidirectional_verified ? 'text-success' : ''} nowrap-cell`}>
                          {m.bidirectional_verified ? '예' : '아니오'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="data-table-section">
              <h3>매칭 보류 및 중복 검토</h3>
              {unmatchedPdf.length > 0 && (
                <div className="subsection">
                  <h4>매칭 보류 PDF ({unmatchedPdf.length}개)</h4>
                  <div className="table-scroll">
                    <table className="data-table">
                      <thead>
                        <tr><th>내부 ID</th><th>명칭</th><th>코드</th><th>원본 용적 (m³)</th><th>출처</th><th>사유</th></tr>
                      </thead>
                      <tbody>
                        {unmatchedPdf.map((u: any, i: number) => (
                          <tr key={i}>
                            <td>{u.internal_id}</td>
                            <td>{u.name || '—'}</td>
                            <td>{u.code || '—'}</td>
                            <td className="num">{u.volume != null ? formatNum(u.volume) : '—'}</td>
                            <td className="source-cell">{u.source || '—'}</td>
                            <td>{u.reason ? u.reason : '대응 탱크를 자동으로 확정하지 못함'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
              {unmatchedExcel.length > 0 && (
                <div className="subsection">
                  <h4>매칭 보류 Excel ({unmatchedExcel.length}개)</h4>
                  <div className="table-scroll">
                    <table className="data-table">
                      <thead>
                        <tr><th>내부 ID</th><th>명칭</th><th>원본 용적 (m³)</th><th>출처</th><th>사유</th></tr>
                      </thead>
                      <tbody>
                        {unmatchedExcel.map((u: any, i: number) => (
                          <tr key={i}>
                            <td>{u.internal_id}</td>
                            <td>{u.name || '—'}</td>
                            <td className="num">{u.volume != null ? formatNum(u.volume) : '—'}</td>
                            <td className="source-cell">{u.source || '—'}</td>
                            <td>{u.reason ? u.reason : '대응 탱크를 자동으로 확정하지 못함'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
              {duplicateCands.filter((dc: any) => !dc.is_same_name_separate_compartment).length > 0 && (
                <div className="subsection">
                  <h4>중복 검토 - 물리적 ({duplicateCands.filter((dc: any) => !dc.is_same_name_separate_compartment).length}개)</h4>
                  <div className="table-scroll">
                    <table className="data-table">
                      <thead>
                        <tr><th>ID 목록</th><th>출처</th><th>사유</th></tr>
                      </thead>
                      <tbody>
                        {duplicateCands.filter((dc: any) => !dc.is_same_name_separate_compartment).map((dc: any, i: number) => (
                          <tr key={i}><td>{dc.internal_ids?.join(', ')}</td><td>{dc.source}</td><td>{dc.note}</td></tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
              {duplicateCands.filter((dc: any) => dc.is_same_name_separate_compartment).length > 0 && (
                <div className="subsection">
                  <h4 className="note-title">동명 별도 구획 (참고)</h4>
                  <p className="note-text">아래 항목은 명칭이 같지만 코드/좌우현이 다른 별도 구획입니다. 중복이 아닙니다.</p>
                  <div className="table-scroll">
                    <table className="data-table">
                      <thead>
                        <tr><th>ID 목록</th><th>출처</th><th>명칭</th></tr>
                      </thead>
                      <tbody>
                        {duplicateCands.filter((dc: any) => dc.is_same_name_separate_compartment).map((dc: any, i: number) => (
                          <tr key={i} className="row-note"><td>{dc.internal_ids?.join(', ')}</td><td>{dc.source}</td><td>{dc.note}</td></tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
              {(unmatchedPdf.length === 0 && unmatchedExcel.length === 0 &&
                duplicateCands.filter((dc: any) => !dc.is_same_name_separate_compartment).length === 0 &&
                duplicateCands.filter((dc: any) => dc.is_same_name_separate_compartment).length === 0) && (
                <p className="empty-msg">매칭 보류/중복 검토 항목이 없습니다.</p>
              )}
            </div>
          </>
        )}

        {activeTab === 'review' && (
          <div className="review-tab">
            <div className="review-section review-alert">
              <h4>기준 초과 항목</h4>
              {absThreshold == null ? (
                <p className="ai-note">기준 미설정 — 수치 차이가 있는 항목: {comparisons.filter((c: any) => c.abs_diff != null && c.abs_diff !== '' && parseFloat(c.abs_diff) !== 0).length}쌍</p>
              ) : aboveCount === 0 ? (
                <p className="empty-msg">기준 초과 항목이 없습니다.</p>
              ) : (
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Excel 탱크 (기준)</th><th>PDF 탱크 (비교)</th>
                        <th>Excel 용적</th><th>PDF 용적</th><th>차이 (PDF−Excel)</th><th>상대편차</th>
                      </tr>
                    </thead>
                    <tbody>
                      {comparisons
                        .filter((c: any) => c.status === 'above_threshold')
                        .map((c: any, i: number) => (
                          <tr key={i} className="row-alert">
                            <td>{c.excel_tank_name}</td><td>{c.pdf_tank_name}</td>
                            <td className="num">{formatNum(c.cp_volume)}</td><td className="num">{formatNum(c.am_volume)}</td>
                            <td className="num">{(parseFloat(c.signed_diff ?? '0') >= 0 ? '+' : '') + formatNum(c.signed_diff)}</td><td className="num">{(parseFloat(c.rel_dev_pct ?? '0') >= 0 ? '+' : '') + parseFloat(c.rel_dev_pct).toFixed(3)}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
            <div className="review-section review-warn">
              <h4>매칭 보류 ({unmatchedPdf.length + unmatchedExcel.length}개)</h4>
              {unmatchedPdf.length > 0 && (
                <div className="list-group">
                  <h5>PDF 매칭 보류</h5>
                  {unmatchedPdf.map((u: any, i: number) => (
                    <div key={i} className="list-item">
                      <span className="list-id">{u.internal_id}</span>
                      <span className="list-name">{u.name || '—'}</span>
                      <span className="list-source">{u.source ? `(${u.source.split('/').pop() || u.source})` : '—'}</span>
                      <span className="list-reason">{u.reason ? u.reason : '대응 탱크를 자동으로 확정하지 못함'}</span>
                    </div>
                  ))}
                </div>
              )}
              {unmatchedExcel.length > 0 && (
                <div className="list-group">
                  <h5>Excel 매칭 보류</h5>
                  {unmatchedExcel.map((u: any, i: number) => (
                    <div key={i} className="list-item">
                      <span className="list-id">{u.internal_id}</span>
                      <span className="list-name">{u.name || '—'}</span>
                      <span className="list-source">{u.source ? `(${u.source.split('/').pop() || u.source})` : '—'}</span>
                      <span className="list-reason">{u.reason ? u.reason : '대응 탱크를 자동으로 확정하지 못함'}</span>
                    </div>
                  ))}
                </div>
              )}
              {unmatchedPdf.length === 0 && unmatchedExcel.length === 0 && (
                <p className="empty-msg">매칭 보류 항목이 없습니다.</p>
              )}
            </div>
            {reviewState && reviewState.result && (
              <div className="review-ai-link">
                <span className="dashboard-ai-link"
                  onClick={() => onTabChange?.('ai')}>
                  AI 검토 의견 ({reviewState.result.targets?.total_targets ?? 0}건 대상) — 전체 보기
                </span>
              </div>
            )}
          </div>
        )}

        {activeTab === 'matching' && (
          <>
            <MatchingManagement
              data={data}
              onMatchAction={onMatchAction}
              onUndo={onUndo}
              lastAction={lastAction}
              onLastActionChange={setLastAction}
            />
            {reviewState && reviewState.result && (
              <div className="matching-ai-link">
                <span className="dashboard-ai-link"
                  onClick={() => onTabChange?.('ai')}>
                  AI 검토 의견 — 매칭 관련 전체 보기
                </span>
              </div>
            )}
          </>
        )}

        {activeTab === 'ai' && (
          <div className="ai-tab">
            <div className="ai-semantic-section">
              <div className="ai-section-title">
                <h4>Solar Pro 4 의미 매칭</h4>
                <p className="ai-section-sub">미매칭/보류 항목에 대한 의미 기반 매칭 후보 검토</p>
              </div>
              <div className="ai-status-block">
                <h4>Solar Pro 4 AI 분석 상태</h4>
                <div className="ai-indicator">
                  {data?.solar_status === 'called_with_results' && (
                    <>
                      <span className="ai-badge success">완료</span>
                      <p className="ai-status-text">
                        Solar Pro 4 의미 분석이 완료되었으며 {data?.semantic_match_count || 0}건의 매칭 제안이 있습니다.
                      </p>
                    </>
                  )}
                  {data?.solar_status === 'called_no_results' && (
                    <>
                      <span className="ai-badge neutral">추천 없음</span>
                      <p className="ai-status-text">
                        Solar Pro 4 의미 분석이 실행되었으나 추가 매칭 제안이 없습니다.
                        규칙 기반 매칭으로 충분하거나 후보가 기준에 미달했을 수 있습니다.
                      </p>
                    </>
                  )}
                  {data?.solar_status === 'api_not_available' && (
                    <>
                      <span className="ai-badge warn">사용 불가</span>
                      <p className="ai-status-text">
                        백엔드에 Solar Pro 4 API 키가 설정되어 있지 않습니다.
                        관리자(Vercel 환경 변수 설정)가 필요합니다.
                      </p>
                    </>
                  )}
                  {data?.solar_status === 'call_failed' && (
                    <>
                      <span className="ai-badge warn">호출 실패</span>
                      <p className="ai-status-text">
                        Solar Pro 4 API 호출 중 오류가 발생했습니다.
                        네트워크 상태나 API 상태를 확인해 주세요.
                      </p>
                    </>
                  )}
                  {data?.solar_status === 'not_called' && (
                    <>
                      <span className="ai-badge neutral">미실행</span>
                      <p className="ai-status-text">
                        Solar Pro 4 의미 분석이 실행되지 않았습니다.
                        {data?.solar_candidate_count !== undefined && data.solar_candidate_count === 0 ? (
                          <> 규칙 기반 매칭으로 모든 항목이 확정되어 Solar 분석 대상이 없습니다.</>
                        ) : (
                          <> 미매칭/보류 항목이 없거나 다른 이유로 실행되지 않았습니다.</>
                        )}
                      </p>
                    </>
                  )}
                  {data?.solar_status === 'no_candidates' && (
                    <>
                      <span className="ai-badge neutral">후보 없음</span>
                      <p className="ai-status-text">
                        Solar 분석 후보는 있으나 미매칭/보류 항목이 없어 실행되지 않았습니다.
                      </p>
                    </>
                  )}
                  {!data?.solar_status && (
                    <>
                      <span className="ai-badge neutral">대기 중</span>
                      <p className="ai-status-text">
                        분석 결과를 기다리는 중이거나 데이터가 없습니다.
                      </p>
                    </>
                  )}
                </div>
              </div>
              <div className="ai-info-grid">
                <div className="ai-info-card">
                  <label>미매칭/보류 항목</label>
                  <strong>{unmatchedPdf.length + unmatchedExcel.length}개</strong>
                  <p className="ai-note">이 항목들이 Solar 분석 대상입니다.</p>
                </div>
                <div className="ai-info-card">
                  <label>규칙 기반 자동 매칭</label>
                  <strong>{matchedCount}쌍</strong>
                  <p className="ai-note">명확한 매칭은 AI 호출을 생략합니다.</p>
                </div>
                <div className="ai-info-card">
                  <label>AI 분석 범위</label>
                  <strong>선택적</strong>
                  <p className="ai-note">의미가 불충분한 약한 후보, 경쟁 후보만 분석</p>
                </div>
                {data?.solar_status && (
                  <div className="ai-info-card">
                    <label>Solar 후보 쌍</label>
                    <strong>{data?.solar_candidate_count ?? 0}개</strong>
                    <p className="ai-note">규칙 기반 약한 후보 및 경쟁 후보</p>
                  </div>
                )}
                {data?.solar_call_details && (
                  <>
                    <div className="ai-info-card">
                      <label>호출 모델</label>
                      <strong>{data.solar_call_details.model || 'Solar Pro 4'}</strong>
                      <p className="ai-note">Solar Pro 4 API 호출</p>
                    </div>
                    <div className="ai-info-card">
                      <label>HTTP 호출 시도/성공</label>
                      <strong>{data.solar_call_details.http_calls_attempted ?? 0} / {data.solar_call_details.http_calls_successful ?? 0}</strong>
                      <p className="ai-note">API 호출 시도 및 성공 횟수</p>
                    </div>
                    <div className="ai-info-card">
                      <label>소요 시간</label>
                      <strong>{data.solar_call_details.total_elapsed_ms != null ? `${(data.solar_call_details.total_elapsed_ms ?? 0).toLocaleString()}ms` : '—'}</strong>
                      <p className="ai-note">전체 Solar 분석 소요 시간</p>
                    </div>
                  </>
                )}
              </div>

              <div className="ai-action-row">
                <button
                  className="btn-ai-analysis"
                  onClick={() => onNewAnalysis()}
                  disabled={!canTriggerAiAnalysis}
                >
                  {canTriggerAiAnalysis
                    ? (data?.solar_status === 'no_candidates' ? 'Solar Pro 4 AI 분석 재시도' : 'Solar Pro 4 AI 분석 실행')
                    : (data?.solar_status === 'called_with_results' ? '다시 분석 불가 (이미 완료)'
                      : data?.solar_status === 'api_not_available' ? 'API 사용 불가 (관리자 설정 필요)'
                      : data?.solar_status === 'called_no_results' ? '실행 완료 (추천 없음)'
                      : data?.solar_status === 'no_candidates' ? '분석 대상 없음'
                      : '실행')}
                </button>
                {!canTriggerAiAnalysis && data?.solar_status === 'called_with_results' && (
                  <span className="ai-note">Solar Pro 4 분석은 이미 완료되었으며, 규칙 기반으로 모든 항목이 확정되었습니다.</span>
                )}
              </div>
            </div>

            <div className="ai-engineering-section">
              <EngineeringReviewPanel
                data={data}
                loading={loading}
                reviewState={reviewState}
                snapshotId={snapshotId}
                onGenerateReview={onGenerateReview}
              />
            </div>
          </div>
        )}
      </section>

      {selectedComparison && (
        <div className="detail-panel-wrapper">
          <DetailPanel
            data={data}
            selectedComparison={selectedComparison}
            onClose={() => { setSelectedComparison(null); selectedIdRef.current = { pdf: null, excel: null } }}
            onMatchAction={onMatchAction}
          />
        </div>
      )}

      <section className="result-footer">
        <div className="footer-actions">
          <button className="btn-secondary" onClick={onDownloadExcel}>
            Excel 보고서 다운로드
          </button>
          <button className="btn-secondary" onClick={onDownloadPdf}>
            PDF 보고서 다운로드
          </button>
        </div>
        <p className="footer-note">
          ShipCheck AI는 설계자료의 정합성을 보조적으로 검토하는 도구입니다.
          자동 매칭, 수치상 일치, 편차 기준 이내를 설계 안전성 또는 규정 충족 판정으로 표현하지 않습니다.
          불확실한 대응은 보류하고 사용자가 확인할 수 있게 합니다.
        </p>
      </section>
    </div>
  )
}
