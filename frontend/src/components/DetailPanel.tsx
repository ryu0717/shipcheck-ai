/**
 * 상세 검토 패널 — 결과 행 선택 시 우측에 표시.
 * 기준→비교 순서로 원본 정보, 비교 결과, 근거, 출처 표시.
 */

import { useState } from 'react'
import type { AnalysisData } from '../api/api'

interface ComparisonResult {
  pdf_internal_id: string | null
  excel_internal_id: string | null
  pdf_tank_name?: string | null
  excel_tank_name?: string | null
  am_volume?: string | null
  cp_volume?: string | null
  signed_diff?: string | null
  abs_diff?: string | null
  rel_dev_pct?: string | null
  rel_dev_uncalculable?: boolean
  is_comparable?: boolean | null
  comparable_reason?: string
  status?: string
  above_abs_threshold?: boolean | null
  above_rel_threshold?: boolean | null
  sg_difference?: boolean | null
  match_method?: string | null
  user_confirmed?: boolean
  comparison_detail?: string | null
}

interface Props {
  data: AnalysisData
  selectedComparison: ComparisonResult | null
  onClose: () => void
  onMatchAction: (
    action: 'unmatch' | 'confirm' | 'reassign' | 'hold' | 'none',
    pdfId: string,
    excelId: string | null,
    newExcelId: string | null,
  ) => Promise<{ success: boolean; message: string; warning?: string }>
}

function formatDecimal(v: string | null | undefined): string {
  if (v === null || v === undefined) return '—'
  const n = parseFloat(v)
  if (isNaN(n)) return v
  if (Math.abs(n) < 0.001 && n !== 0) return '<0.001'
  if (Math.abs(n) < 1) return n.toFixed(4)
  if (Math.abs(n) < 100) return n.toFixed(3)
  return n.toFixed(2)
}

function statusLabel(status: string): string {
  switch (status) {
    case 'numerically_equal': return '수치 일치'
    case 'within_threshold': return '기준 이내'
    case 'threshold_not_set': return '기준 미설정'
    case 'above_threshold': return '기준 초과'
    case 'comparison_condition_unclear': return '비교 조건 불명확'
    case 'not_comparable': return '비교 불가'
    case 'match_confirmation_needed': return '매칭 확인 필요'
    case 'unmatched': return '미매칭'
    case 'manually_removed': return '수동 해제'
    case 'duplicate_candidate': return '중복 후보'
    default: return status
  }
}

function statusClass(status: string): string {
  switch (status) {
    case 'numerically_equal': return 'chip-ok'
    case 'within_threshold': return 'chip-ok'
    case 'threshold_not_set': return 'chip-neutral'
    case 'above_threshold': return 'chip-alert'
    case 'comparison_condition_unclear':
    case 'match_confirmation_needed':
    case 'unmatched':
      return 'chip-warn'
    case 'not_comparable': return 'chip-neutral'
    default: return 'chip-neutral'
  }
}

export default function DetailPanel({ data, selectedComparison, onClose, onMatchAction }: Props) {
  const [sourceExpanded, setSourceExpanded] = useState(false)

  if (!selectedComparison) return null

  const pdfId = selectedComparison.pdf_internal_id
  const excelId = selectedComparison.excel_internal_id

  // 원본 탱크 찾기
  function findPdfTank(id: string | null) {
    if (!id) return null
    if (!data.aveva_tankplan?.categories) return null
    for (const cat of data.aveva_tankplan.categories) {
      if (!cat.compartments) continue
      for (const t of cat.compartments) {
        if (t.internal_id === id) return t
      }
    }
    return null
  }

  function findExcelTank(id: string | null) {
    if (!id) return null
    if (!data.capacity_plan?.sheets) return null
    for (const sheet of data.capacity_plan.sheets) {
      if (!sheet.tanks) continue
      for (const t of sheet.tanks) {
        if (t.internal_id === id) return t
      }
    }
    return null
  }

  const pdfTank = findPdfTank(pdfId)
  const excelTank = findExcelTank(excelId)

  // 매칭 쌍 찾기
  function findMatchPair(pdfId: string | null, excelId: string | null) {
    if (!excelId || !pdfId) return null
    return data.matching?.matched_pairs?.find(
      m => m.pdf_internal_id === pdfId && m.excel_internal_id === excelId
    ) || null
  }

  const matchPair = findMatchPair(pdfId, excelId)

  const status = selectedComparison.status ?? 'unmatched'

  return (
    <div className="detail-panel">
      <div className="detail-header">
        <div className="detail-header-top">
          <h3 className="detail-title">상세 검토</h3>
          <button className="btn-close-detail" onClick={onClose} aria-label="상세 패널 닫기">
            ✕
          </button>
        </div>
        <p className="detail-subtitle">
          {pdfTank ? pdfTank.name : '—'} ↔ {excelTank ? excelTank.name : '—'}
          {selectedComparison.status === 'unmatched' && pdfTank && !excelId && ' (대응 없음)'}
          {selectedComparison.status === 'unmatched' && !pdfTank && excelTank && ' (대응 없음)'}
        </p>
      </div>

      <div className="detail-body">
        {/* ===== 비교 탱크 (PDF) ===== */}
        <section className="detail-section">
          <h4 className="detail-section-title">
            <span className="section-badge section-badge-reference">비교</span>
            설계자료 (PDF)
          </h4>
          {pdfTank ? (
            <div className="detail-tank">
              <div className="detail-tank-main">
                <div className="detail-tank-name-cell">
                  <span className="detail-tank-name">{pdfTank.name}</span>
                  {pdfTank.code && (
                    <span className="detail-tank-code">코드: {pdfTank.code}</span>
                  )}
                </div>
                <div className="detail-tank-meta">
                  {pdfTank.category && (
                    <span className="detail-tag">{pdfTank.category}</span>
                  )}
                  {pdfTank.side && (
                    <span className="detail-tag">{pdfTank.side}</span>
                  )}
                </div>
              </div>
              <dl className="detail-dl">
                <div className="detail-dl-row">
                  <dt>용적</dt>
                  <dd>{pdfTank.volume ? `${parseFloat(pdfTank.volume).toFixed(3)} m³` : '—'}</dd>
                </div>
                {pdfTank.unit && (
                  <div className="detail-dl-row">
                    <dt>단위</dt>
                    <dd>{pdfTank.unit}</dd>
                  </div>
                )}
                {pdfTank.fill_percent !== null && pdfTank.fill_percent !== undefined && (
                  <div className="detail-dl-row">
                    <dt>충전율</dt>
                    <dd>{pdfTank.fill_percent}%</dd>
                  </div>
                )}
                {pdfTank.sg && (
                  <div className="detail-dl-row">
                    <dt>SG</dt>
                    <dd>{parseFloat(pdfTank.sg).toFixed(3)}</dd>
                  </div>
                )}
                {pdfTank.lcg !== null && pdfTank.lcg !== undefined && (
                  <div className="detail-dl-row">
                    <dt>LCG</dt>
                    <dd>{parseFloat(pdfTank.lcg).toFixed(3)} m</dd>
                  </div>
                )}
                {pdfTank.vcg !== null && pdfTank.vcg !== undefined && (
                  <div className="detail-dl-row">
                    <dt>VCG</dt>
                    <dd>{parseFloat(pdfTank.vcg).toFixed(3)} m</dd>
                  </div>
                )}
                {pdfTank.tcg !== null && pdfTank.tcg !== undefined && (
                  <div className="detail-dl-row">
                    <dt>TCG</dt>
                    <dd>{parseFloat(pdfTank.tcg).toFixed(3)} m</dd>
                  </div>
                )}
              </dl>
              {pdfTank.source && (
                <div className="detail-source">
                  <button
                    className="source-toggle-btn"
                    onClick={() => setSourceExpanded(!sourceExpanded)}
                  >
                    {sourceExpanded ? '접기' : '원본 출처 펼치기'}
                  </button>
                  {sourceExpanded && (
                    <div className="source-detail">
                      <span className="source-label">파일:</span>
                      <span className="source-value">{pdfTank.source.file_name}</span>
                      <br />
                      <span className="source-label">위치:</span>
                      <span className="source-value">{pdfTank.source.location}</span>
                      {(pdfTank.source as any)?.row_index != null && (
                        <>
                          <br />
                          <span className="source-label">행:</span>
                          <span className="source-value">{(pdfTank.source as any)?.row_index}</span>
                        </>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <p className="detail-missing">원본 데이터를 찾을 수 없습니다.</p>
          )}
        </section>

        {/* ===== 기준 탱크 (Excel) ===== */}
        <section className="detail-section">
          <h4 className="detail-section-title">
            <span className="section-badge section-badge-reference">기준</span>
            설계자료 (Excel)
          </h4>
          {excelTank ? (
            <div className="detail-tank">
              <div className="detail-tank-main">
                <div className="detail-tank-name-cell">
                  <span className="detail-tank-name">{excelTank.name}</span>
                  {excelTank.code && (
                    <span className="detail-tank-code">코드: {excelTank.code}</span>
                  )}
                </div>
                <div className="detail-tank-meta">
                  {excelTank.category && (
                    <span className="detail-tag">{excelTank.category}</span>
                  )}
                  {excelTank.side && (
                    <span className="detail-tag">{excelTank.side}</span>
                  )}
                </div>
              </div>
              <dl className="detail-dl">
                <div className="detail-dl-row">
                  <dt>용적 (100% FULL)</dt>
                  <dd>{excelTank.volume ? `${parseFloat(excelTank.volume).toFixed(3)} m³` : '—'}</dd>
                </div>
                {excelTank.unit && (
                  <div className="detail-dl-row">
                    <dt>단위</dt>
                    <dd>{excelTank.unit}</dd>
                  </div>
                )}
                {excelTank.fill_percent !== null && excelTank.fill_percent !== undefined && (
                  <div className="detail-dl-row">
                    <dt>충전율</dt>
                    <dd>{excelTank.fill_percent}%</dd>
                  </div>
                )}
                {excelTank.sg && (
                  <div className="detail-dl-row">
                    <dt>SG</dt>
                    <dd>{parseFloat(excelTank.sg).toFixed(3)}</dd>
                  </div>
                )}
                {excelTank.lcg !== null && excelTank.lcg !== undefined && (
                  <div className="detail-dl-row">
                    <dt>LCG</dt>
                    <dd>{parseFloat(excelTank.lcg).toFixed(3)} m</dd>
                  </div>
                )}
                {excelTank.vcg !== null && excelTank.vcg !== undefined && (
                  <div className="detail-dl-row">
                    <dt>VCG</dt>
                    <dd>{parseFloat(excelTank.vcg).toFixed(3)} m</dd>
                  </div>
                )}
                {excelTank.tcg !== null && excelTank.tcg !== undefined && (
                  <div className="detail-dl-row">
                    <dt>TCG</dt>
                    <dd>{parseFloat(excelTank.tcg).toFixed(3)} m</dd>
                  </div>
                )}
              </dl>
              {excelTank.source && (
                <div className="detail-source">
                  <button
                    className="source-toggle-btn"
                    onClick={() => setSourceExpanded(!sourceExpanded)}
                  >
                    {sourceExpanded ? '접기' : '원본 출처 펼치기'}
                  </button>
                  {sourceExpanded && (
                    <div className="source-detail">
                      <span className="source-label">파일:</span>
                      <span className="source-value">{excelTank.source.file_name}</span>
                      <br />
                      <span className="source-label">위치:</span>
                      <span className="source-value">{excelTank.source.location}</span>
                      {excelTank.source.row_index != null && (
                        <>
                          <br />
                          <span className="source-label">행:</span>
                          <span className="source-value">{excelTank.source.row_index}</span>
                        </>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <p className="detail-missing">원본 데이터를 찾을 수 없습니다.</p>
          )}
        </section>

        {/* ===== 비교 결과 ===== */}
        {pdfTank && excelTank && selectedComparison.am_volume != null && (
          <section className="detail-section detail-section-comparison">
            <h4 className="detail-section-title">용적 비교</h4>
            <dl className="detail-dl detail-dl-comparison">
              <div className="detail-dl-row">
                <dt>기준 용적 (Excel CP)</dt>
                <dd className="num">{formatDecimal(selectedComparison.cp_volume)} m³</dd>
              </div>
              <div className="detail-dl-row">
                <dt>비교 용적 (PDF AM)</dt>
                <dd className="num">{formatDecimal(selectedComparison.am_volume)} m³</dd>
              </div>
              <div className="detail-dl-row">
                <dt>차이 (비교 − 기준)</dt>
                <dd className="num" style={{ color: status === 'above_threshold' ? '#DC2626' : (status === 'within_threshold' || status === 'numerically_equal') ? '#16865C' : '' }}>
                  {formatDecimal(selectedComparison.signed_diff)} m³
                </dd>
              </div>
              <div className="detail-dl-row">
                <dt>절대 차이</dt>
                <dd className="num">{formatDecimal(selectedComparison.abs_diff)} m³</dd>
              </div>
              <div className="detail-dl-row">
                <dt>상대 편차</dt>
                <dd className="num" style={{ color: status === 'above_threshold' ? '#DC2626' : (status === 'within_threshold' || status === 'numerically_equal') ? '#16865C' : '' }}>
                  {selectedComparison.rel_dev_pct != null
                    ? `${parseFloat(selectedComparison.rel_dev_pct).toFixed(2)}%`
                    : '계산 불가'}
                </dd>
              </div>
            </dl>
            <div className="detail-status-row">
              <span className={`status-chip ${statusClass(status)}`}>
                {statusLabel(status)}
              </span>
              {selectedComparison.above_abs_threshold === true && (
                <span className="detail-warning">절대 편차 기준 초과</span>
              )}
              {selectedComparison.above_rel_threshold === true && (
                <span className="detail-warning">상대 편차 기준 초과</span>
              )}
            </div>
            {selectedComparison.comparable_reason && (
              <p className="detail-note">
                <strong>비교 조건:</strong> {selectedComparison.comparable_reason}
              </p>
            )}
          </section>
        )}

        {/* ===== 매칭 근거 ===== */}
        {matchPair && (
          <section className="detail-section">
            <h4 className="detail-section-title">동일성 근거</h4>
            {matchPair.evidence && matchPair.evidence.length > 0 ? (
              <div className="evidence-list">
                {matchPair.evidence.map((ev, i) => (
                  <div key={i} className="evidence-item">
                    <span className="evidence-type">[{ev.evidence_type}]</span>
                    <span className="evidence-desc">{ev.description}</span>
                    {ev.is_bidirectional && (
                      <span className="evidence-bidir">양방향 확인</span>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="detail-note">근거 정보가 없습니다.</p>
            )}
            <div className="detail-match-meta">
              <span>매칭 방식: <strong>{matchPair.match_method}</strong></span>
              {matchPair.confidence && (
                <span>신뢰도: <strong>{matchPair.confidence}</strong></span>
              )}
              {matchPair.has_conflict && (
                <span className="text-danger">충돌 있음</span>
              )}
              {matchPair.user_confirmed && (
                <span className="chip-ok">사용자 확정</span>
              )}
            </div>
            {matchPair.ai_suggested && (
              <div className="detail-ai-info">
                <span className="detail-ai-label">AI 분석:</span>
                <span className="detail-ai-status">
                  {matchPair.ai_confidence || '검토됨'}
                </span>
                {matchPair.ai_reasoning && (
                  <details className="ai-reasoning">
                    <summary>근거 보기</summary>
                    <pre className="ai-reasoning-text">{matchPair.ai_reasoning}</pre>
                  </details>
                )}
              </div>
            )}
          </section>
        )}

        {/* ===== 미매칭 정보 ===== */}
        {selectedComparison.status === 'unmatched' && (
          <section className="detail-section detail-section-warning">
            <h4 className="detail-section-title">미매칭 정보</h4>
            <p className="detail-note">
              이 항목은 현재 매칭된 대응 항목이 없습니다.
              매칭 관리 탭에서 대응 후보를 검색하여 새로 연결할 수 있습니다.
            </p>
            {selectedComparison.pdf_tank_name && (
              <p className="detail-note">
                기준: <strong>{selectedComparison.pdf_tank_name}</strong>
              </p>
            )}
            {selectedComparison.excel_tank_name && (
              <p className="detail-note">
                비교: <strong>{selectedComparison.excel_tank_name}</strong>
              </p>
            )}
          </section>
        )}
      </div>

      {/* ===== 매칭 관리 액션 ===== */}
      {matchPair && (
        <div className="detail-actions">
          <div className="detail-actions-note">
            수동 검토 상태입니다. 원본 파일 값은 수정되지 않습니다.
          </div>
          <div className="detail-actions-buttons">
            <button
              className="btn-action-unmatch"
              onClick={async () => {
                if (!pdfId) return
                const result = await onMatchAction('unmatch', pdfId, excelId ?? null, null)
                if (result.success) {
                  alert(result.message + (result.warning ? `\n${result.warning}` : ''))
                }
              }}
            >
              매칭 해제
            </button>
            <button
              className="btn-action-confirm"
              onClick={async () => {
                if (!pdfId) return
                const result = await onMatchAction('confirm', pdfId, excelId ?? null, null)
                if (result.success) {
                  alert(result.message + (result.warning ? `\n${result.warning}` : ''))
                }
              }}
            >
              확정
            </button>
          </div>
          <div className="detail-actions-buttons secondary">
            <button
              className="btn-action-hold"
              onClick={async () => {
                if (!pdfId) return
                const result = await onMatchAction('hold', pdfId, excelId ?? null, null)
                if (result.success) {
                  alert(result.message + (result.warning ? `\n${result.warning}` : ''))
                }
              }}
            >
              보류
            </button>
            <button
              className="btn-action-none"
              onClick={async () => {
                if (!pdfId) return
                const result = await onMatchAction('none', pdfId, excelId ?? null, null)
                if (result.success) {
                  alert(result.message + (result.warning ? `\n${result.warning}` : ''))
                }
              }}
            >
              대응 없음
            </button>
          </div>
          <div className="detail-actions-hint">
            재매핑이나 상세 관리는 <strong>매칭 관리</strong> 탭에서 수행하세요.
          </div>
        </div>
      )}

      {!matchPair && pdfTank && (
        <div className="detail-actions detail-actions-primary">
          <div className="detail-actions-note">
            이 항목은 현재 미매칭 상태입니다. 매칭 관리 탭에서 대응 후보를 찾아 연결하세요.
          </div>
          <button
            className="btn-action-primary"
            onClick={() => {
              window.dispatchEvent(new CustomEvent('navigate-tab', { detail: 'matching' }))
            }}
          >
            매칭 관리 탭 열기 →
          </button>
        </div>
      )}
    </div>
  )
}
