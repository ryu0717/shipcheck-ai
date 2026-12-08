import React, { useState } from 'react'
import type { AnalysisData, EngineeringReviewResponse } from '../api/api'

interface EngineeringReviewPanelProps {
  data: AnalysisData
  loading: boolean
  reviewState: {
    loading: boolean
    result: EngineeringReviewResponse | null
    error: string | null
    generated: boolean
    snapshotId: string
    status?: string
  } | null
  snapshotId: string
  onGenerateReview: () => void
}

function toggleGroup(key: string, setState: React.Dispatch<React.SetStateAction<Record<string, boolean>>>) {
  setState(prev => ({ ...prev, [key]: !prev[key] }))
}

export default function EngineeringReviewPanel({
  data,
  loading,
  reviewState,
  snapshotId,
  onGenerateReview,
}: EngineeringReviewPanelProps) {
  const isStale = reviewState && reviewState.snapshotId !== snapshotId
  const isApiNotAvailable = reviewState?.result?.status === 'api_not_available'
  const isCallFailed = reviewState?.result?.status === 'call_failed'
  const canGenerate = !reviewState?.loading && !reviewState?.result && !reviewState?.generated && !isStale && !isApiNotAvailable
  const canRetry = reviewState?.error && !reviewState?.loading
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})

  // 검토 대상 유형 분류
  const targetTypes = [
    { key: 'exceed', label: '기준 초과', count: reviewState?.result?.targets?.exceed_count ?? 0 },
    { key: 'unmatched', label: '매칭 보류', count: reviewState?.result?.targets?.unmatched_count ?? 0 },
    { key: 'duplicate', label: '중복 검토', count: reviewState?.result?.targets?.duplicate_count ?? 0 },
  ]

  // findings를 category 기준으로 분류 (category가 없으면 기타)
  const groupFindings = () => {
    if (!reviewState?.result?.findings) return new Map()
    const map = new Map<string, typeof reviewState.result.findings>()
    for (const f of reviewState.result.findings) {
      const cat = f.category || '기타'
      if (!map.has(cat)) map.set(cat, [])
      map.get(cat)!.push(f)
    }
    return map
  }

  const grouped = groupFindings()
  const hasFindings = reviewState?.result?.findings && reviewState.result.findings.length > 0

  return (
    <div className="ai-review-section">
      <div className="ai-review-header">
        <h4>공학적 검토 의견</h4>
      </div>

      {/* 생성 중 */}
      {reviewState?.loading && (
        <p className="ai-status-text">AI 검토 의견을 생성 중입니다...</p>
      )}

      {/* 만료 */}
      {isStale && reviewState?.result && (
        <div className="ai-review-stale">
          <p className="ai-note">기준(또는 매칭)이 변경되어 이전 검토 의견이 만료되었습니다. 재생성하려면 아래 버튼을 클릭하세요.</p>
          <button className="btn-secondary" onClick={onGenerateReview} disabled={!data || loading || !data.upload_id}>
            AI 검토 의견 재생성
          </button>
        </div>
      )}

      {/* 실패 */}
      {!isStale && reviewState?.result && reviewState.result.status === 'response_validation_failed' && (
        <div className="ai-review-failed">
          <p className="ai-status-text">{reviewState.result.summary}</p>
          {reviewState.result.limitations && reviewState.result.limitations.length > 0 && (
            <ul className="ai-note-list">
              {reviewState.result.limitations.map((l: string, i: number) => <li key={i}>{l}</li>)}
            </ul>
          )}
        </div>
      )}

      {/* 완료: 유형별 카드 */}
      {!isStale && reviewState?.result && reviewState.result.status !== 'response_validation_failed' && (
        <div className="ai-review-content ai-reading-width">
          {/* 종합 요약 */}
          {reviewState.result.summary && (
            <div className="ai-review-summary-card">
              <h5>종합 요약</h5>
              <p className="ai-review-summary-text">{reviewState.result.summary}</p>
            </div>
          )}

          {/* 검토 대상 수 */}
          {reviewState.result.targets && (
            <div className="ai-review-targets-line">
              기준 초과: {reviewState.result.targets.exceed_count ?? 0}건 · 매칭 보류: {reviewState.result.targets.unmatched_count ?? 0}건 · 중복 검토: {reviewState.result.targets.duplicate_count ?? 0}건
              {reviewState.result.targets.total_targets != null && ` (전체 대상: ${reviewState.result.targets.total_targets}건)`}
            </div>
          )}

          {/* 유형별 카드 */}
          {hasFindings && (
            <div className="ai-review-type-cards">
              {targetTypes.filter(t => t.count > 0).map(type => {
                const typeKey = type.key
                const findingsInGroup = Array.from(grouped.values()).flat().filter(f => {
                  const cat = f.category || ''
                  return cat === type.label || cat === typeKey || cat === `exceed_threshold` && typeKey === 'exceed' || cat === `unmatched` && typeKey === 'unmatched' || cat === `duplicate_suspect` && typeKey === 'duplicate'
                })
                const groupKey = `type-${typeKey}`
                return (
                  <div key={groupKey} className="ai-review-type-card">
                    <div className="ai-review-type-card-header" onClick={() => toggleGroup(groupKey, setExpanded)} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') toggleGroup(groupKey, setExpanded) }}>
                      <h4 className="ai-review-type-title">
                        {type.label}
                        <span className="ai-review-type-count">({findingsInGroup.length || type.count}건)</span>
                      </h4>
                      <span className="ai-review-expand-icon">{expanded[groupKey] ? '▼' : '▶'}</span>
                    </div>
                    {expanded[groupKey] && (
                      <div className="ai-review-type-card-body">
                        {findingsInGroup.length > 0 ? (
                          findingsInGroup.map((f: any, i: number) => (
                            <div key={i} className="ai-review-finding">
                              {f.category && f.category !== type.label && (
                                <span className="ai-review-finding-category">{f.category}</span>
                              )}
                              {f.explanation && <p className="ai-review-finding-explain">{f.explanation}</p>}
                              {f.possible_causes && f.possible_causes.length > 0 && (
                                <div className="ai-review-cause-block">
                                  <h5>가능한 원인 (가설)</h5>
                                  <ul>{f.possible_causes.map((c: string, j: number) => <li key={j}>{c}</li>)}</ul>
                                </div>
                              )}
                              {f.verification_steps && f.verification_steps.length > 0 && (
                                <div className="ai-review-verify-block">
                                  <h5>설계자가 확인할 사항</h5>
                                  <ul>{f.verification_steps.map((s: string, j: number) => <li key={j}>{s}</li>)}</ul>
                                </div>
                              )}
                              {f.severity_assessment && (
                                <div className="ai-review-severity">
                                  <h5>심각도 평가</h5>
                                  <p>{f.severity_assessment}</p>
                                </div>
                              )}
                            </div>
                          ))
                        ) : (
                          <p className="ai-note">이 유형의 검토 의견은 제공되지 않았습니다.</p>
                        )}
                      </div>
                    )}
                  </div>
                )
              })}

              {/* 유형에 매핑되지 않은 기타 findings */}
              {grouped.has('기타') && grouped.get('기타')!.length > 0 && (
                <div className="ai-review-type-card">
                  <div className="ai-review-type-card-header" onClick={() => toggleGroup('type-other', setExpanded)} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') toggleGroup('type-other', setExpanded) }}>
                    <h4 className="ai-review-type-title">기타 검토 의견 ({grouped.get('기타')!.length}건)</h4>
                    <span className="ai-review-expand-icon">{expanded['type-other'] ? '▼' : '▶'}</span>
                  </div>
                  {expanded['type-other'] && (
                    <div className="ai-review-type-card-body">
                      {grouped.get('기타')!.map((f: any, i: number) => (
                        <div key={i} className="ai-review-finding">
                          {f.category && <span className="ai-review-finding-category">{f.category}</span>}
                          {f.explanation && <p className="ai-review-finding-explain">{f.explanation}</p>}
                          {f.possible_causes && f.possible_causes.length > 0 && (
                            <div className="ai-review-cause-block">
                              <h5>가능한 원인 (가설)</h5>
                              <ul>{f.possible_causes.map((c: string, j: number) => <li key={j}>{c}</li>)}</ul>
                            </div>
                          )}
                          {f.verification_steps && f.verification_steps.length > 0 && (
                            <div className="ai-review-verify-block">
                              <h5>설계자가 확인할 사항</h5>
                              <ul>{f.verification_steps.map((s: string, j: number) => <li key={j}>{s}</li>)}</ul>
                            </div>
                          )}
                          {f.severity_assessment && (
                            <div className="ai-review-severity">
                              <h5>심각도 평가</h5>
                              <p>{f.severity_assessment}</p>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* 모든 유형에 매핑되지 않은 경우 전체 보기 안내 */}
              {!hasFindings && (
                <p className="ai-note">검토 대상이 없습니다. 기준 초과, 매칭 보류, 중복 검토 항목이 없습니다.</p>
              )}
            </div>
          )}

          {/* 분석 한계 */}
          {reviewState.result.limitations && reviewState.result.limitations.length > 0 && (
            <div className="ai-review-limitations">
              <h5>분석 한계</h5>
              <ul>{reviewState.result.limitations.map((l: string, i: number) => <li key={i}>{l}</li>)}</ul>
            </div>
          )}

          {/* 면책 문구 */}
          <p className="ai-disclaimer">
            이 검토 의견은 안전성, 선급 적합성, 또는 규정 충족에 대한 판정이 아닙니다.
            설계자가 원본 자료를 검토하고 판단해야 합니다.
          </p>
        </div>
      )}

      {/* 검토 대상 없음 (생성 완료했으나 대상 없음) */}
      {!reviewState?.loading && !reviewState?.result && reviewState?.generated && !isStale && (
        <p className="ai-note">검토 대상이 없습니다. 기준 초과, 매칭 보류, 중복 검토 항목이 없습니다.</p>
      )}

      {/* API 사용 불가 안내 */}
      {isApiNotAvailable && reviewState.result && (
        <div className="ai-review-unavailable">
          <p className="ai-status-text">{reviewState.result.limitations?.[0] || 'Solar Pro 4 API 키가 설정되어 있지 않습니다. AI 공학적 검토를 사용할 수 없습니다.'}</p>
          <p className="ai-note">관리자가 Vercel 프로젝트 환경 변수에 SOLAR_API_KEY를 설정하면 AI 검토 기능을 사용할 수 있습니다. 기존 규칙 기반 분석 결과와 보고서 생성은 정상적으로 이용할 수 있습니다.</p>
        </div>
      )}

      {/* 호출 실패 안내 */}
      {isCallFailed && !reviewState?.loading && (
        <div className="ai-review-error">
          <p className="ai-error-text">AI 검토 의견 생성 중 오류가 발생했습니다: {reviewState.error}</p>
          <button className="btn-secondary" onClick={onGenerateReview} disabled={loading}>다시 시도</button>
        </div>
      )}

      {/* 생성 버튼 */}
      {canGenerate && (
        <button
          className="btn-primary"
          onClick={onGenerateReview}
          disabled={!data || loading || !data.upload_id}
        >
          AI 검토 의견 생성
        </button>
      )}

      {/* 재시도 */}
      {canRetry && (
        <div className="ai-review-error">
          <p className="ai-error-text">AI 검토 의견 생성 중 오류가 발생했습니다: {reviewState.error}</p>
          <button className="btn-secondary" onClick={onGenerateReview}>다시 시도</button>
        </div>
      )}
    </div>
  )
}
