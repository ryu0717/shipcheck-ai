import { useCallback, useState } from 'react'
import './Landing.css'
import { TOLERANCE_PRESETS } from './tolerance-presets'

interface Props {
  analysisData: any | null
  onAnalyze: (refFile: File, cmpFile: File) => void
  loading: boolean
  loadingMessage: string
  error: string | null
  absThreshold: string
  relThreshold: string
  thresholdPreset: string
  onThresholdChange: (abs: string, rel: string) => void
  onApplyPreset: (presetId: string) => void
  onReturnToResults: () => void
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}

export default function Landing({ analysisData, onAnalyze, loading, loadingMessage, error, absThreshold, relThreshold, thresholdPreset, onThresholdChange, onApplyPreset, onReturnToResults }: Props) {
  const [refFile, setRefFile] = useState<File | null>(null)
  const [refFileName, setRefFileName] = useState('')
  const [refSize, setRefSize] = useState(0)
  const [refDragOver, setRefDragOver] = useState(false)
  const [cmpFile, setCmpFile] = useState<File | null>(null)
  const [cmpFileName, setCmpFileName] = useState('')
  const [cmpSize, setCmpSize] = useState(0)
  const [cmpDragOver, setCmpDragOver] = useState(false)
  const [notesOpen, setNotesOpen] = useState(false)
  const canAnalyze = refFile !== null && cmpFile !== null
  const [demoLoading, setDemoLoading] = useState(false)
  const [demoLoadingMessage, setDemoLoadingMessage] = useState('')
  const [demoError, setDemoError] = useState<string | null>(null)

  const handleRefFile = useCallback((file: File) => {
    if (file.type === 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' || file.name.endsWith('.xlsx')) {
      setRefFile(file)
      setRefFileName(file.name)
      setRefSize(file.size)
    } else {
      alert(`기준 설계자료로 지원되지 않는 파일 형식입니다: ${file.name} (Excel .xlsx만 지원)`)
    }
  }, [])

  const handleCmpFile = useCallback((file: File) => {
    if (file.type === 'application/pdf' || file.name.endsWith('.pdf')) {
      setCmpFile(file)
      setCmpFileName(file.name)
      setCmpSize(file.size)
    } else {
      alert(`비교 대상 자료로 지원되지 않는 파일 형식입니다: ${file.name} (PDF만 지원)`)
    }
  }, [])

  const handleRefDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setRefDragOver(false)
    if (e.dataTransfer.files.length > 0) handleRefFile(e.dataTransfer.files[0])
  }, [handleRefFile])

  const handleCmpDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setCmpDragOver(false)
    if (e.dataTransfer.files.length > 0) handleCmpFile(e.dataTransfer.files[0])
  }, [handleCmpFile])

  const handleRefChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files?.[0]) handleRefFile(e.target.files[0])
  }, [handleRefFile])

  const handleCmpChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files?.[0]) handleCmpFile(e.target.files[0])
  }, [handleCmpFile])

  const handleRefRemove = useCallback(() => {
    setRefFile(null)
    setRefFileName('')
    setRefSize(0)
  }, [])

  const handleCmpRemove = useCallback(() => {
    setCmpFile(null)
    setCmpFileName('')
    setCmpSize(0)
  }, [])

  const handleLoadDemo = useCallback(async () => {
    if (loading || canAnalyze) return
    setDemoLoading(true)
    setDemoLoadingMessage('체험용 자료를 불러오는 중...')
    setDemoError(null)
    try {
      const [xlsxResp, pdfResp] = await Promise.all([
        fetch('/demo/70K_Tanker_Capacity_Plan.xlsx'),
        fetch('/demo/70K_Tanker_Tank_Plan.pdf'),
      ])
      if (!xlsxResp.ok || !pdfResp.ok) {
        throw new Error(`체험용 자료 다운로드 실패 (HTTP ${xlsxResp.ok ? pdfResp.status : xlsxResp.status})`)
      }
      const xlsxBlob = await xlsxResp.blob()
      const pdfBlob = await pdfResp.blob()
      const xlsxFile = new File([xlsxBlob], '70K_Tanker_Capacity_Plan.xlsx', { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
      const pdfFile = new File([pdfBlob], '70K_Tanker_Tank_Plan.pdf', { type: 'application/pdf' })
      if (refFile || cmpFile) {
        if (!window.confirm('이미 첨부된 파일이 있습니다. 체험용 자료로 교체하시겠습니까?')) {
          setDemoLoading(false)
          setDemoLoadingMessage('')
          return
        }
        handleRefRemove()
        handleCmpRemove()
      }
      handleRefFile(xlsxFile)
      handleCmpFile(pdfFile)
      setDemoLoadingMessage('체험용 자료가 로드되었습니다.')
    } catch (e: any) {
      setDemoError(e.message || '체험용 자료 불러오기에 실패했습니다.')
    } finally {
      setDemoLoading(false)
      setDemoLoadingMessage('')
    }
  }, [loading, canAnalyze, refFile, cmpFile, handleRefRemove, handleCmpRemove, handleRefFile, handleCmpFile])

  const handleAnalyzeClick = useCallback(() => {
    if (refFile && cmpFile) {
      onAnalyze(refFile, cmpFile)
    }
  }, [refFile, cmpFile, onAnalyze])

  return (
    <div className="landing">
      {/* ===== Hero ===== */}
      <section className="landing-hero">
        <div className="landing-hero-left">
            <div className="landing-hero-label">INTELLIGENT MARINE ENGINEERING</div>
            <h1 className="landing-hero-title">더 정밀한 검토,<br />더 신뢰할 수 있는 선박 설계.</h1>
            <p className="landing-hero-desc">
              설계자료 간 불일치를 발견하고 AI로 공학적 검토를 지원합니다.
            </p>
            <div className="landing-hero-meta">
              <span className="landing-hero-meta-item">기준: Excel 용량계획 (.xlsx)</span>
              <span className="landing-hero-meta-sep">/</span>
              <span className="landing-hero-meta-item">비교: PDF 설계도면</span>
            </div>
          </div>
          <div className="landing-hero-visual" aria-hidden="true" />
      </section>

      {/* Steps */}
      <section className="landing-steps">
        <div className="landing-step">
          <div className="landing-step-num">01</div>
          <div className="landing-step-content">
            <h3>자료 업로드</h3>
            <p>기준 설계자료(Excel 용량계획)와 비교 대상 자료(PDF 설계도면)를 각각 업로드합니다.</p>
          </div>
        </div>
        <div className="landing-step">
          <div className="landing-step-num">02</div>
          <div className="landing-step-content">
            <h3>정합성 분석</h3>
            <p>탱크·구획 식별 후 용적 일치 여부를 비교하고, 설정 허용오차 이내인지 판정합니다.</p>
          </div>
        </div>
        <div className="landing-step">
          <div className="landing-step-num">03</div>
          <div className="landing-step-content">
            <h3>결과 검토</h3>
            <p>대시보드에서 비교 결과를 확인하고, 필요 시 우선 검토·매칭 관리·AI 검토를 진행합니다.</p>
          </div>
        </div>
      </section>

      {/* 체험용 설계 자료 */}
      <section className="landing-demo-section">
        <div className="landing-demo-header">
          <h3 className="landing-demo-title">체험용 설계 자료</h3>
          <p className="landing-demo-desc">
            실제 70K Tanker 설계 자료를 활용하여 정합성 검토 기능을 체험해 보세요.
          </p>
        </div>
        <div className="landing-demo-actions">
          <button
            className="landing-demo-load-btn"
            onClick={handleLoadDemo}
            disabled={loading || canAnalyze || demoLoading}
          >
            {demoLoading ? (demoLoadingMessage || '불러오는 중...') : '체험용 자료 불러오기'}
          </button>
          <div className="landing-demo-links">
            <a href="/demo/70K_Tanker_Capacity_Plan.xlsx" download className="landing-demo-download">
              Excel 다운로드
            </a>
            <span className="landing-demo-sep">/</span>
            <a href="/demo/70K_Tanker_Tank_Plan.pdf" download className="landing-demo-download">
              PDF 다운로드
            </a>
          </div>
        </div>
        {demoError && <div className="landing-demo-error">{demoError}</div>}
      </section>

      {/* Return to results */}
      {analysisData && (
        <div className="landing-return-wrap">
          <button className="landing-return-btn" onClick={onReturnToResults}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 14, height: 14 }}>
              <path d="M18 20V10M12 20V4M6 20v-6"/>
            </svg>
            현재 분석 결과로 돌아가기
          </button>
        </div>
      )}

      {/* 안내 제목 */}
      <section className="landing-section-title">
        설계자료 정합성 검토 시작
      </section>

      {/* Upload cards */}
      <section className="landing-cards">
        {/* Reference (Excel) */}
        <div className="landing-card">
          <div className="landing-card-header">
            <div className="landing-card-icon ref">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 20, height: 20 }}>
                <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/>
                <polyline points="14 2 14 8 20 8"/>
                <line x1="16" y1="13" x2="8" y2="13"/>
                <line x1="16" y1="17" x2="8" y2="17"/>
              </svg>
            </div>
            <div>
              <div className="landing-card-title">기준 설계자료</div>
              <div className="landing-card-sub">Excel 용량계획 (기준)</div>
            </div>
          </div>
          {!refFile ? (
            <div className={`landing-file-zone ${refDragOver ? 'dragover' : ''}`} onClick={() => document.getElementById('ref-file-input')?.click()} onDragEnter={() => setRefDragOver(true)} onDragLeave={() => setRefDragOver(false)} onDragOver={(e) => e.preventDefault()} onDrop={handleRefDrop}>
              <input id="ref-file-input" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" style={{ display: 'none' }} onChange={handleRefChange}/>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" style={{ width: 28, height: 28, color: '#9CA3AF', margin: '0 auto 8px' }}>
                <path d="M12 16V4M12 4L5 9h14L12 4z"/>
                <path d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2"/>
              </svg>
              <div style={{ fontSize: 17, fontWeight: 600, color: '#16365C', margin: '0 auto 4px' }}>파일 선택</div>
              <div style={{ fontSize: 14, color: '#6b7885', margin: '0 auto 4px' }}>또는 파일을 끌어다 놓으세요</div>
              <div style={{ fontSize: 11, color: '#9CA3AF', marginTop: 4 }}>.xlsx 형식만 지원</div>
            </div>
          ) : (
            <div className="landing-file-info">
              <div className="landing-file-icon">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 16, height: 16 }}>
                  <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/>
                  <polyline points="14 2 14 8 20 8"/>
                </svg>
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="landing-file-name">{refFileName}</div>
                <div className="landing-file-size">{formatSize(refSize)}</div>
              </div>
              <div className="landing-file-actions">
                <button className="landing-file-change" onClick={() => document.getElementById('ref-file-input')?.click()} title="다른 파일로 변경">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 13, height: 13 }}>
                    <path d="M18 20V10M12 20V4M6 20v-6"/>
                  </svg>
                </button>
                <button className="landing-file-remove" onClick={handleRefRemove} title="제거">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 13, height: 13 }}>
                    <line x1="18" y1="6" x2="6" y2="18"/>
                    <line x1="6" y1="6" x2="18" y2="18"/>
                  </svg>
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Comparison (PDF) */}
        <div className="landing-card">
          <div className="landing-card-header">
            <div className="landing-card-icon cmp">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 20, height: 20 }}>
                <path d="M15 2H9a2 2 0 00-2 2v16a2 2 0 002 2h6a2 2 0 002-2V4z"/>
                <path d="M9 2v7h6V2"/>
                <rect x="5" y="10" width="14" height="10" rx="1"/>
                <line x1="10" y1="15" x2="10" y2="15.01"/>
              </svg>
            </div>
            <div>
              <div className="landing-card-title">비교 대상 자료</div>
              <div className="landing-card-sub">PDF 설계도면 (비교)</div>
            </div>
          </div>
          {!cmpFile ? (
            <div className={`landing-file-zone ${cmpDragOver ? 'dragover' : ''}`} onClick={() => document.getElementById('cmp-file-input')?.click()} onDragEnter={() => setCmpDragOver(true)} onDragLeave={() => setCmpDragOver(false)} onDragOver={(e) => e.preventDefault()} onDrop={handleCmpDrop}>
              <input id="cmp-file-input" type="file" accept=".pdf,application/pdf" style={{ display: 'none' }} onChange={handleCmpChange}/>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" style={{ width: 28, height: 28, color: '#9CA3AF', margin: '0 auto 8px' }}>
                <path d="M15 2H9a2 2 0 00-2 2v16a2 2 0 002 2h6a2 2 0 002-2V4z"/>
                <path d="M9 2v7h6V2"/>
                <rect x="5" y="10" width="14" height="10" rx="1"/>
                <line x1="10" y1="15" x2="10" y2="15.01"/>
              </svg>
              <div style={{ fontSize: 17, fontWeight: 600, color: '#16365C', margin: '0 auto 4px' }}>파일 선택</div>
              <div style={{ fontSize: 14, color: '#6b7885', margin: '0 auto 4px' }}>또는 파일을 끌어다 놓으세요</div>
              <div style={{ fontSize: 11, color: '#9CA3AF', marginTop: 4 }}>PDF 형식만 지원</div>
            </div>
          ) : (
            <div className="landing-file-info">
              <div className="landing-file-icon">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 16, height: 16 }}>
                  <path d="M15 2H9a2 2 0 00-2 2v16a2 2 0 002 2h6a2 2 0 002-2V4z"/>
                  <path d="M9 2v7h6V2"/>
                  <rect x="5" y="10" width="14" height="10" rx="1"/>
                </svg>
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="landing-file-name">{cmpFileName}</div>
                <div className="landing-file-size">{formatSize(cmpSize)}</div>
              </div>
              <div className="landing-file-actions">
                <button className="landing-file-change" onClick={() => document.getElementById('cmp-file-input')?.click()} title="다른 파일로 변경">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 13, height: 13 }}>
                    <path d="M18 20V10M12 20V4M6 20v-6"/>
                  </svg>
                </button>
                <button className="landing-file-remove" onClick={handleCmpRemove} title="제거">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 13, height: 13 }}>
                    <line x1="18" y1="6" x2="6" y2="18"/>
                    <line x1="6" y1="6" x2="18" y2="18"/>
                  </svg>
                </button>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* 규정 참고 허용오차 프리셋 */}
      <div className="landing-presets">
        <div className="landing-presets-label">기준 선택:</div>
        <div className="landing-presets-list">
          {TOLERANCE_PRESETS.map(preset => (
            <button
              key={preset.id}
              className={`landing-preset-btn ${thresholdPreset === preset.id ? 'landing-preset-active' : ''}`}
              onClick={() => onApplyPreset(preset.id)}
              title={preset.source}
            >
              <span className="landing-preset-name">{preset.label}</span>
              {thresholdPreset === preset.id && <span className="landing-preset-check">✓</span>}
            </button>
          ))}
        </div>
        <div className="landing-presets-note">
          국제 규정의 구획 용적(compartment volume) 허용오차 참고값입니다. 공식 규정 적합성 판정·복원성 승인·선급 인증으로 해석하지 마세요.
        </div>
      </div>

      {/* Tolerance + Analyze */}
      <div className="landing-tolerance">
        <h3>허용오차 설정</h3>
        <div className="landing-tolerance-grid">
          <div className="landing-tol-field">
            <label htmlFor="abs-tol">절대 허용오차 (m³)</label>
            <input id="abs-tol" type="text" inputMode="decimal" step="0.001" min="0" placeholder="미설정"
            value={absThreshold}
            className="landing-tol-input"
            aria-describedby="abs-tol-help"
            onChange={(e) => onThresholdChange(e.target.value, relThreshold)}/>
            <div id="abs-tol-help" className="tol-help-text">두 자료의 용적 차이의 절대값을 비교하는 기준입니다. 예: 0.01 입력 시 0.01m³(10L)까지 허용.</div>
          </div>
          <div className="landing-tol-field">
            <label htmlFor="rel-tol">상대 허용오차 (%)</label>
            <input id="rel-tol" type="text" inputMode="decimal" step="0.1" min="0" placeholder="미설정"
            value={relThreshold}
            className="landing-tol-input"
            aria-describedby="rel-tol-help"
            onChange={(e) => onThresholdChange(absThreshold, e.target.value)}/>
            <div id="rel-tol-help" className="tol-help-text">기준 설계자료(Excel)의 용적 대비 차이의 비율을 비교하는 기준입니다. 예: 1 입력 시 기준 용적 대비 1%까지 허용.</div>
          </div>
        </div>
        <div className="tolerance-common-help">
          두 기준을 설정하면 하나라도 초과할 때 기준 초과로 분류합니다. 한 기준만 설정할 수도 있으며, 두 기준을 비워두면 수치 불일치 항목의 초과 여부는 판정하지 않습니다. 0은 해당 기준에서 수치 차이를 허용하지 않는 설정입니다. 상대 편차 산정이 불가능한 경우에는 기존 판정 규칙을 따릅니다.
          <br/>
          <span className="tolerance-disclaimer">입력값은 예시이며 공식 허용 기준이 아닙니다. 자료 정밀도와 검토 목적에 따라 설정하세요.</span>
        </div>
      </div>

      {error && <div className="landing-error">{error}</div>}
      {loading && <div className="landing-progress">{loadingMessage || '처리 중...'}</div>}

      <button className="landing-analyze-btn" disabled={!canAnalyze || loading} onClick={handleAnalyzeClick}>
        {loading ? (loadingMessage || '분석 중...') : (analysisData ? '새 분석 시작' : '정합성 분석 시작')}
      </button>

      {/* Notes collapsible */}
      <div className="landing-note">
        <button className="landing-note-toggle" onClick={() => setNotesOpen(!notesOpen)}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 14, height: 14, transition: 'transform 0.15s', transform: notesOpen ? 'rotate(180deg)' : 'rotate(0deg)' }}>
            <polyline points="6 9 12 15 18 9"/>
          </svg>
          분석 방식 및 한계
        </button>
        {notesOpen && (
          <div className="landing-note-content">
            <p><strong>지원 조합:</strong> 기준 설계자료는 Excel(.xlsx) 용량계획, 비교 대상 자료는 PDF 설계도면만 지원합니다. 두 자료의 탱크·구획 식별자를 기준 삼아 매칭한 뒤, 용적 차이를 절대·m³ 및 상대·%로 비교합니다.</p>
            <p style={{ marginTop: 8 }}><strong>허용오차:</strong> 절대 허용오차(m³)와 상대 허용오차(%)를 각각 설정할 수 있습니다. 설정할 경우 기준 이내/초과를 판정하며, 미설정 시 모든 비교 대상은 '기준 미설정' 상태로 표시됩니다. 기준 미설정 시 수치 차이가 있더라도 초과로 단정하지 않습니다.</p>
            <p style={{ marginTop: 8 }}><strong>매칭 및 검토:</strong> 자동 매칭 결과와 수동 확인·변경 내역은 매칭 관리에서 확인할 수 있으며, 초과·미매칭·중복 후보는 우선 검토 대상에 포함됩니다. AI 검토는 Solar Pro 4 기반 의미 분석을 통해 추가 의견을 제공하며, 실제 API 호출 시점에만 실행됩니다.</p>
            <p style={{ marginTop: 8 }}><strong>한계:</strong> 이 분석은 설계자료 간 수치 비교를 보조하는 도구이며, 최종 설계 판단은 엔지니어의 전문적 검토가 필요합니다. 업로드된 자료의 식별 정확도에 따라 매칭 결과가 달라질 수 있습니다.</p>
          </div>
        )}
      </div>
    </div>
  )
}
