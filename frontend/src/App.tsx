import { useState, useCallback, useEffect, useMemo } from 'react'
import AnalysisResult from './components/AnalysisResult'
import { analyze, recalculate, downloadExcel, downloadPdf, engineeringReview } from './api/api'
import type { AnalysisData, EngineeringReviewResponse } from './api/api'
import { TOLERANCE_PRESETS, isValidThresholdInput } from './tolerance-presets'
import Landing from './Landing'

type TabType = 'dashboard' | 'upload' | 'all' | 'review' | 'matching' | 'ai' | 'report'

function formatNum(v: string | null | undefined): string {
  if (v === null || v === undefined || v === '') return '-'
  const n = parseFloat(v)
  if (isNaN(n)) return v ?? '-'
  if (n === 0) return '0.000'
  if (Math.abs(n) < 0.0005) return n.toExponential(2)
  const s = n.toLocaleString('ko-KR', { minimumFractionDigits: 2, maximumFractionDigits: 3 })
  if (s === '-0.000') return '0.000'
  return s
}

export default function App() {
  const [analysisData, setAnalysisData] = useState<AnalysisData | null>(null)
  const [loading, setLoading] = useState(false)
  const [loadingMessage, setLoadingMessage] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [absThreshold, setAbsThreshold] = useState<string>('')
  const [relThreshold, setRelThreshold] = useState<string>('')
  const [thresholdPreset, setThresholdPreset] = useState<string>('custom')
  const [activeTab, setActiveTab] = useState<TabType>('upload')
  const [reviewState, setReviewState] = useState<{
    loading: boolean
    result: EngineeringReviewResponse | null
    error: string | null
    generated: boolean
    snapshotId: string
  } | null>(null)

  const currentSnapshotId = useMemo(() => analysisData ? JSON.stringify(analysisData) : '', [analysisData])
  const currentReviewState = reviewState?.snapshotId === currentSnapshotId ? reviewState : null
  const reportReview = currentReviewState?.result &&
    ['success', 'partial_success'].includes(currentReviewState.result.status ?? '') &&
    currentReviewState.result.upload_id === analysisData?.upload_id
    ? currentReviewState.result : undefined
  const reportReviewNotice = reportReview
    ? '현재 분석의 AI 공학적 검토 의견을 보고서에 포함합니다.'
    : reviewState?.result && reviewState.snapshotId !== currentSnapshotId
      ? '분석 조건이 변경되어 이전 AI 검토 의견은 포함하지 않습니다.'
      : '현재 분석에 해당하는 유효한 AI 검토 의견 없이 기본 보고서를 생성합니다.'

  useEffect(() => {
    const tab = window.location.hash.slice(1) as TabType | ''
    if (tab && ['dashboard', 'upload', 'all', 'review', 'matching', 'ai', 'report'].includes(tab)) {
      setActiveTab(tab)
    } else if (!analysisData) {
      setActiveTab('upload')
    } else {
      setActiveTab('dashboard')
    }
  }, [])

  useEffect(() => {
    const handleHashChange = () => {
      const tab = window.location.hash.slice(1) as TabType | ''
      if (tab && ['dashboard', 'upload', 'all', 'review', 'matching', 'ai', 'report'].includes(tab)) {
        setActiveTab(tab)
      }
    }
    window.addEventListener('hashchange', handleHashChange)
    return () => window.removeEventListener('hashchange', handleHashChange)
  }, [])

  const navigateToTab = (tab: TabType) => {
    setActiveTab(tab)
    window.location.hash = tab
  }

  const handleAnalyze = useCallback(
    async (cpFile: File, amFile: File) => {
      // 프리셋은 이미 유효한 값으로 간주, 직접 입력은 검증
      const absRaw = absThreshold
      const relRaw = relThreshold

      // 유효성 검사: 빈칸, 0, 음수, Infinity, NaN, 잘못된 문자열 차단
      if (absRaw) {
        const absCheck = isValidThresholdInput(absRaw)
        if (!absCheck.ok) { setError(`절대 허용오차: ${absCheck.error}`); return }
      }
      if (relRaw) {
        const relCheck = isValidThresholdInput(relRaw)
        if (!relCheck.ok) { setError(`상대 허용오차: ${relCheck.error}`); return }
      }

      const absNum = absRaw ? (isNaN(parseFloat(absRaw)) ? null : parseFloat(absRaw)) : null
      const relNum = relRaw ? (isNaN(parseFloat(relRaw)) ? null : parseFloat(relRaw)) : null

      setLoading(true)
      setLoadingMessage('설계자료를 파싱하고 탱크를 식별하는 중...')
      setError(null)
      try {
        const data = await analyze(cpFile, amFile, absNum, relNum)
        setAnalysisData(data)
        navigateToTab('dashboard')
        setLoadingMessage('')
      } catch (e: any) {
        setError(e.message || String(e))
        setLoadingMessage('')
      } finally {
        setLoading(false)
      }
    },
    [absThreshold, relThreshold],
  )

  const handleRecalculate = useCallback(async () => {
    if (!analysisData) return
    const inputs = document.querySelectorAll<HTMLInputElement>('.threshold-inputs input[type="text"]')
    const absValue = inputs.length > 0 ? inputs[0].value : ''
    const relValue = inputs.length > 1 ? inputs[1].value : ''

    // 유효성 검사
    if (absValue) {
      const absCheck = isValidThresholdInput(absValue)
      if (!absCheck.ok) { setError(`절대 허용오차: ${absCheck.error}`); return }
    }
    if (relValue) {
      const relCheck = isValidThresholdInput(relValue)
      if (!relCheck.ok) { setError(`상대 허용오차: ${relCheck.error}`); return }
    }

    const apiData: AnalysisData = {
      ...analysisData,
      comparison: {
        ...analysisData.comparison,
        user_abs_threshold: absValue || null,
        user_rel_threshold: relValue || null,
      },
    }
    setLoading(true)
    setLoadingMessage('비교 결과를 재계산하는 중...')
    setError(null)
    try {
      const data = await recalculate(apiData)
      setAnalysisData(data)
      setLoadingMessage('')
    } catch (e: any) {
      setError(e.message || String(e))
      setLoadingMessage('')
    } finally {
      setLoading(false)
    }
  }, [analysisData])

  const handleDownloadExcel = useCallback(async () => {
    if (!analysisData) return
    setLoading(true)
    setLoadingMessage('Excel 보고서를 생성하는 중...')
    setError(null)
    try {
      await downloadExcel(analysisData, reportReview)
      setLoadingMessage('')
    } catch (e: any) {
      setError(e.message || String(e))
      setLoadingMessage('')
    } finally {
      setLoading(false)
    }
  }, [analysisData, reportReview])

  const handleDownloadPdf = useCallback(async () => {
    if (!analysisData) return
    setLoading(true)
    setLoadingMessage('PDF 보고서를 생성하는 중...')
    setError(null)
    try {
      await downloadPdf(analysisData, reportReview)
      setLoadingMessage('')
    } catch (e: any) {
      setError(e.message || String(e))
      setLoadingMessage('')
    } finally {
      setLoading(false)
    }
  }, [analysisData, reportReview])

  const handleThresholdChange = useCallback(
    (abs: string, rel: string) => {
      setAbsThreshold(abs)
      setRelThreshold(rel)
      setThresholdPreset('custom')
    },
    [],
  )

  const applyPreset = useCallback((presetId: string) => {
    const preset = TOLERANCE_PRESETS.find(p => p.id === presetId)
    if (!preset) return
    setAbsThreshold(preset.abs)
    setRelThreshold(preset.rel)
    setThresholdPreset(presetId)
  }, [])

  const handleNewAnalysis = useCallback(() => {
    if (analysisData && !window.confirm('기존 분석 결과가 삭제됩니다. 새 분석을 시작하시겠습니까?')) {
      return
    }
    setAnalysisData(null)
    navigateToTab('upload')
    setError(null)
    setAbsThreshold('')
    setRelThreshold('')
  }, [analysisData])

  const handleGenerateReview = useCallback(async () => {
    if (!analysisData || loading) return
    if (currentReviewState?.loading || currentReviewState?.generated) return
    setReviewState({ loading: true, result: null, error: null, generated: false, snapshotId: currentSnapshotId })
    try {
      const applied = analysisData.comparison
      const result = await engineeringReview(analysisData,
        applied?.user_abs_threshold == null ? null : Number(applied.user_abs_threshold),
        applied?.user_rel_threshold == null ? null : Number(applied.user_rel_threshold))
      const hasValidReview = ['success', 'partial_success'].includes(result.status ?? '')
      const completed = ['success', 'partial_success', 'no_targets', 'api_not_available', 'call_failed', 'response_validation_failed'].includes(result.status ?? '')
      setReviewState(prev => prev?.snapshotId === currentSnapshotId && prev.loading
        ? { loading: false, result: completed ? result : null,
            error: completed && result.status !== 'api_not_available' ? null : (result.limitations?.[0] || result.summary || 'AI 검토에 실패했습니다.'),
            generated: hasValidReview, snapshotId: currentSnapshotId, status: result.status } : prev)
    } catch (e: any) {
      setReviewState(prev => prev?.snapshotId === currentSnapshotId && prev.loading
        ? { loading: false, result: null, error: e?.message || String(e), generated: false, snapshotId: currentSnapshotId } : prev)
    }
  }, [analysisData, loading, currentReviewState, currentSnapshotId])

  const handleMatchAction = useCallback(
    async (
      action: 'unmatch' | 'confirm' | 'reassign' | 'hold' | 'none',
      pdfId: string,
      excelId: string | null,
      newExcelId: string | null,
    ) => {
      if (!analysisData) return { success: false, message: '분석 데이터가 없습니다.' }
      try {
        const oldMatchedPairs = Array.isArray(analysisData.matching?.matched_pairs)
          ? analysisData.matching.matched_pairs
          : []
        const oldMatchedPdfIds = new Set(oldMatchedPairs.map((p: any) => p.pdf_internal_id))
        const oldMatchedExcelIds = new Set(oldMatchedPairs.map((p: any) => p.excel_internal_id))
        let beforeUnmatchedPdf: any[] = []
        let beforeUnmatchedExcel: any[] = []
        if (action === 'reassign' && pdfId && excelId) {
          const currentUnmatchedPdf = Array.isArray(analysisData.matching?.unmatched_pdf)
            ? analysisData.matching.unmatched_pdf
            : []
          const currentUnmatchedExcel = Array.isArray(analysisData.matching?.unmatched_excel)
            ? analysisData.matching.unmatched_excel
            : []
          beforeUnmatchedPdf = currentUnmatchedPdf.filter(
            u => u?.internal_id && !oldMatchedPdfIds.has(u.internal_id)
          )
          if (pdfId) {
            const pdfEntry = oldMatchedPairs.find((p: any) => p.pdf_internal_id === pdfId)
            if (pdfEntry && !beforeUnmatchedPdf.some((u: any) => u.internal_id === pdfId)) {
              beforeUnmatchedPdf.push({ internal_id: pdfId, name: pdfEntry.pdf_tank?.name || pdfId })
            }
          }
          beforeUnmatchedExcel = currentUnmatchedExcel.filter(
            u => u?.internal_id && !oldMatchedExcelIds.has(u.internal_id)
          )
          if (excelId) {
            const oldPair = oldMatchedPairs.find((p: any) =>
              p.pdf_internal_id === pdfId && p.excel_internal_id === excelId
            )
            if (oldPair) {
              const oldExcel = oldPair.excel_tank
              if (oldExcel && !beforeUnmatchedExcel.some((u: any) => u.internal_id === excelId)) {
                beforeUnmatchedExcel.push({ internal_id: excelId, name: oldExcel.name })
              }
            } else {
              const newExcel = currentUnmatchedExcel.find((u: any) => u.internal_id === excelId)
              if (newExcel && !beforeUnmatchedExcel.some((u: any) => u.internal_id === excelId)) {
                beforeUnmatchedExcel.push({ internal_id: excelId, name: newExcel.name })
              }
            }
          }
        } else {
          beforeUnmatchedPdf = Array.isArray(analysisData.matching?.unmatched_pdf)
            ? analysisData.matching.unmatched_pdf.filter(
                u => u?.internal_id && !oldMatchedPdfIds.has(u.internal_id)
              )
            : []
          beforeUnmatchedExcel = Array.isArray(analysisData.matching?.unmatched_excel)
            ? analysisData.matching.unmatched_excel.filter(
                u => u?.internal_id && !oldMatchedExcelIds.has(u.internal_id)
              )
            : []
        }
        const dataWithBeforeUnmatched: any = {
          ...analysisData,
          matching: {
            ...analysisData.matching,
            before_unmatched_pdf: beforeUnmatchedPdf,
            before_unmatched_excel: beforeUnmatchedExcel,
          },
        }
        const res = await fetch('/api/matching/correct', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            upload_id: analysisData.upload_id,
            data: dataWithBeforeUnmatched,
            action,
            pdf_internal_id: pdfId,
            excel_internal_id: excelId,
            new_excel_internal_id: newExcelId,
          }),
        })
        const json = await res.json()
        if (json.success) {
          const updates: Partial<AnalysisData> = {}
          if (json.modified_matches && json.modified_matches.length > 0) {
            const newMatching: any = {}
            newMatching.matched_pairs = json.modified_matches
            const matchedPdfIds = new Set((json.modified_matches as Array<{ pdf_internal_id: string }>).map(mp => mp.pdf_internal_id))
            const matchedExcelIds = new Set((json.modified_matches as Array<{ excel_internal_id: string }>).map(mp => mp.excel_internal_id))
            const originalUnmatchedPdf = Array.isArray(analysisData.matching?.unmatched_pdf)
              ? analysisData.matching.unmatched_pdf
              : []
            const originalUnmatchedExcel = Array.isArray(analysisData.matching?.unmatched_excel)
              ? analysisData.matching.unmatched_excel
              : []
            newMatching.unmatched_pdf = originalUnmatchedPdf.filter(
              u => u?.internal_id && !matchedPdfIds.has(u.internal_id)
            )
            newMatching.unmatched_excel = originalUnmatchedExcel.filter(
              u => u?.internal_id && !matchedExcelIds.has(u.internal_id)
            )
            console.log('[App.tsx handleMatchAction] unmatch fix: action=' + action + ', pdfId=' + pdfId + ', excelId=' + excelId)
            console.log('[App.tsx handleMatchAction] BEFORE unmatch fix: unmatched_pdf.length=' + newMatching.unmatched_pdf.length + ', unmatched_excel.length=' + newMatching.unmatched_excel.length)
            console.log('[App.tsx handleMatchAction] originalUnmatchedPdf.length=' + originalUnmatchedPdf.length + ', originalUnmatchedExcel.length=' + originalUnmatchedExcel.length)
            console.log('[App.tsx handleMatchAction] matchedPdfIds count=' + matchedPdfIds.size)
            if (action === 'unmatch' && pdfId && excelId) {
              console.log('[App.tsx handleMatchAction] Adding unmatch items to unmatched lists')
              const pdfAlreadyInUnmatched = newMatching.unmatched_pdf.find((u: any) => u.internal_id === pdfId)
              console.log('[App.tsx handleMatchAction] pdfAlreadyInUnmatched=' + JSON.stringify(pdfAlreadyInUnmatched))
              const excelAlreadyInUnmatched = newMatching.unmatched_excel.find((u: any) => u.internal_id === excelId)
              console.log('[App.tsx handleMatchAction] excelAlreadyInUnmatched=' + JSON.stringify(excelAlreadyInUnmatched))
              if (!pdfAlreadyInUnmatched) {
                const pdfTank = originalUnmatchedPdf.find((u: any) => u.internal_id === pdfId)
                  || analysisData.matching?.matched_pairs?.find(
                    (mp: any) => mp.pdf_internal_id === pdfId
                  )?.pdf_tank
                console.log('[App.tsx handleMatchAction] pdfTank=' + JSON.stringify(pdfTank))
                if (pdfTank) {
                  newMatching.unmatched_pdf.push({ internal_id: pdfId, name: pdfTank.name })
                  console.log('[App.tsx handleMatchAction] pushed pdfId=' + pdfId + ' to unmatched_pdf, new length=' + newMatching.unmatched_pdf.length)
                }
              }
              if (!excelAlreadyInUnmatched) {
                const excelTank = originalUnmatchedExcel.find((u: any) => u.internal_id === excelId)
                  || analysisData.matching?.matched_pairs?.find(
                    (mp: any) => mp.excel_internal_id === excelId
                  )?.excel_tank
                console.log('[App.tsx handleMatchAction] excelTank=' + JSON.stringify(excelTank))
                if (excelTank) {
                  newMatching.unmatched_excel.push({ internal_id: excelId, name: excelTank.name })
                  console.log('[App.tsx handleMatchAction] pushed excelId=' + excelId + ' to unmatched_excel, new length=' + newMatching.unmatched_excel.length)
                }
              }
            }
            console.log('[App.tsx handleMatchAction] AFTER unmatch fix: unmatched_pdf.length=' + newMatching.unmatched_pdf.length + ', unmatched_excel.length=' + newMatching.unmatched_excel.length)
            if (analysisData.matching?.pdf_count) newMatching.pdf_count = analysisData.matching.pdf_count
            if (analysisData.matching?.excel_count) newMatching.excel_count = analysisData.matching.excel_count
            if (analysisData.matching?.duplicate_candidates) newMatching.duplicate_candidates = analysisData.matching.duplicate_candidates
            console.log('[App.tsx handleMatchAction] unmatched 재계산:', {
              originalUnmatchedPdfCount: originalUnmatchedPdf.length,
              matchedPdfIds: [...matchedPdfIds],
              originalUnmatchedExcelCount: originalUnmatchedExcel.length,
              matchedExcelIds: [...matchedExcelIds],
            })
            console.log('[App.tsx handleMatchAction] 재계산 후 unmatched_pdf:', newMatching.unmatched_pdf.length, 'unmatched_excel:', newMatching.unmatched_excel.length)
            updates.matching = newMatching
          }
          if (Array.isArray(json.user_modification_history)) {
            updates.user_modification_history = json.user_modification_history
          }
          if (Object.keys(updates).length > 0) {
            console.log('[App.tsx] BEFORE setAnalysisData: unmatchedPdf=' + updates.matching?.unmatched_pdf?.length + ', unmatchedExcel=' + updates.matching?.unmatched_excel?.length + ', matchedPairs=' + updates.matching?.matched_pairs?.length)
            const newState = { ...analysisData, ...updates }
            console.log('[App.tsx] newState.matching keys:', Object.keys(newState.matching || {}), 'unmatchedPdf:', newState.matching?.unmatched_pdf?.length, 'unmatchedExcel:', newState.matching?.unmatched_excel?.length, 'matchedPairs:', newState.matching?.matched_pairs?.length)
            setAnalysisData(newState)
          }
          console.log('[App.tsx RENDER] analysisData.matching.unmatched_pdf.length=' + (analysisData.matching?.unmatched_pdf?.length ?? 'N/A') + ', unmatchedExcel=' + (analysisData.matching?.unmatched_excel?.length ?? 'N/A'))
        }
        return json
      } catch (e: any) {
        return { success: false, message: e.message || String(e) }
      }
    },
    [analysisData],
  )

  const handleUndo = useCallback(async () => {
    if (!analysisData) return { success: false, message: '분석 데이터가 없습니다.' }
    try {
      const lastHistoryEntry = Array.isArray(analysisData.user_modification_history)
        ? analysisData.user_modification_history[analysisData.user_modification_history.length - 1]
        : null
      console.log('[App.tsx handleUndo] lastHistoryEntry:', JSON.stringify({
        hasBeforeUnmatchedPdf: !!(lastHistoryEntry?.before_unmatched_pdf),
        beforeUnmatchedPdfCount: lastHistoryEntry?.before_unmatched_pdf?.length ?? 0,
        hasBeforeUnmatchedExcel: !!(lastHistoryEntry?.before_unmatched_excel),
        beforeUnmatchedExcelCount: lastHistoryEntry?.before_unmatched_excel?.length ?? 0,
      }))
      const beforeUnmatchedPdf = (lastHistoryEntry?.before_unmatched_pdf)
        ? lastHistoryEntry.before_unmatched_pdf
        : []
      const beforeUnmatchedExcel = (lastHistoryEntry?.before_unmatched_excel)
        ? lastHistoryEntry.before_unmatched_excel
        : []
      const dataWithBeforeUnmatched: any = {
        ...analysisData,
        matching: {
          ...analysisData.matching,
          before_unmatched_pdf: beforeUnmatchedPdf.length > 0 ? beforeUnmatchedPdf : undefined,
          before_unmatched_excel: beforeUnmatchedExcel.length > 0 ? beforeUnmatchedExcel : undefined,
        },
      }
      const res = await fetch('/api/matching/undo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          upload_id: analysisData.upload_id,
          data: dataWithBeforeUnmatched,
        }),
      })
      const json = await res.json()
      console.log('[App.tsx handleUndo] raw response keys:', Object.keys(json))
      console.log('[App.tsx handleUndo] json.success:', json.success, 'type:', typeof json.success)
      console.log('[App.tsx handleUndo] json.restored_matches?.length:', json.restored_matches?.length)
      console.log('[App.tsx handleUndo] json.restored_unmatched_pdf?.length:', json.restored_unmatched_pdf?.length)
      console.log('[App.tsx handleUndo] json.restored_unmatched_excel?.length:', json.restored_unmatched_excel?.length)
      const condition = json.success && json.restored_matches?.length > 0
      if (condition) {
        console.log('[App.tsx handleUndo] setAnalysisData 호출됨. json.restored_matches.length=' + json.restored_matches.length)
        const newMatching = { ...analysisData.matching }
        newMatching.matched_pairs = json.restored_matches
        if (Array.isArray(json.restored_unmatched_pdf)) {
          newMatching.unmatched_pdf = json.restored_unmatched_pdf
        }
        if (Array.isArray(json.restored_unmatched_excel)) {
          newMatching.unmatched_excel = json.restored_unmatched_excel
        }
        delete newMatching.lastAction
        console.log('[App.tsx handleUndo] newMatching.matched_pairs=' + (newMatching.matched_pairs?.length ?? 0) + ', unmatched_pdf=' + (newMatching.unmatched_pdf?.length ?? 0) + ', unmatched_excel=' + (newMatching.unmatched_excel?.length ?? 0))
        console.log('[App.tsx handleUndo] analysisData.matching.matched_pairs=' + (analysisData?.matching?.matched_pairs?.length ?? 'N/A'))
        setAnalysisData({ ...analysisData, matching: newMatching })
        console.log('[App.tsx handleUndo] setAnalysisData 호출 완료')
      }
      return json
    } catch (e: any) {
      return { success: false, message: e.message || String(e) }
    }
  }, [analysisData])

  console.log('[App] RENDER BODY: unmatchedPdf=' + (analysisData?.matching?.unmatched_pdf?.length ?? 'N/A') + ', unmatchedExcel=' + (analysisData?.matching?.unmatched_excel?.length ?? 'N/A') + ', matchedPairs=' + (analysisData?.matching?.matched_pairs?.length ?? 0))

  function Header() {
    return (
      <header className="app-header">
        <a href="#upload" className="header-home" aria-label="홈으로 이동" tabIndex={0}>
        <div className="header-left">
          <svg className="header-logo" viewBox="0 0 64 64" fill="none" stroke="#FFFFFF" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" xmlns="http://www.w3.org/2000/svg">
            <path d="M14 44 L46 44 L42 52 L18 52 Z"/>
            <path d="M18 52 L14 44"/>
            <path d="M46 44 L42 52"/>
            <line x1="32" y1="22" x2="32" y2="44"/>
            <line x1="24" y1="32" x2="40" y2="32"/>
            <path d="M40 22 L48 26 L40 30 Z" fill="#FFFFFF" stroke="none"/>
            <path d="M10 52 Q18 56 26 52 T42 52 T56 52" strokeWidth="1.5"/>
          </svg>
          <h1 className="header-title">ShipCheck AI</h1>
        </div>
        </a>
        <div className="header-right">Powered by Solar Pro 4</div>
      </header>
    )
  }

  function Sidebar() {
    return (
      <aside className="app-sidebar">
        <div className="sidebar-workspace">WORKSPACE</div>
        <nav className="sidebar-nav">
          <div className={`sidebar-item ${activeTab === 'dashboard' ? 'active' : ''}`} onClick={() => navigateToTab('dashboard')}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>
            <span>대시보드</span>
          </div>
          <div className={`sidebar-item ${activeTab === 'upload' ? 'active' : ''}`} onClick={() => navigateToTab('upload')}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 16V4M12 4L5 9H19L12 4"/><path d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2"/></svg>
            <span>자료 업로드</span>
          </div>
          <div className={`sidebar-item ${activeTab === 'all' ? 'active' : ''} ${!analysisData ? 'disabled' : ''}`} onClick={() => analysisData && navigateToTab('all')}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M18 20V10M12 20V4M6 20v-6"/></svg>
            <span>비교 분석</span>
          </div>
          <div className={`sidebar-item ${activeTab === 'review' ? 'active' : ''} ${!analysisData ? 'disabled' : ''}`} onClick={() => analysisData && navigateToTab('review')}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>
            <span>우선 검토</span>
          </div>
          <div className={`sidebar-item ${activeTab === 'matching' ? 'active' : ''} ${!analysisData ? 'disabled' : ''}`} onClick={() => analysisData && navigateToTab('matching')}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M10 13a5 5 0 007.54.54l3-3a5 5 0 01-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 00-7.54-.54l-3 3a5 5 0 017.07 7.07l1.71-1.71"/></svg>
            <span>매칭 관리</span>
          </div>
          <div className={`sidebar-item ${activeTab === 'ai' ? 'active' : ''} ${!analysisData ? 'disabled' : ''}`} onClick={() => analysisData && navigateToTab('ai')}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 2a10 10 0 0110 10c0 2.5-1 4.5-2.5 6l-1-1C17.5 13.5 19 11.5 19 9.5a9 9 0 01-9-9 9 9 0 019 9c-1 2-2.5 4-2.5 6z"/><path d="M12 6a3 3 0 100 6 3 3 0 000-6z"/></svg>
            <span>AI 분석</span>
          </div>
          <div className={`sidebar-item ${activeTab === 'report' ? 'active' : ''} ${!analysisData ? 'disabled' : ''}`} onClick={() => analysisData && navigateToTab('report')}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>
            <span>보고서</span>
          </div>
        </nav>
      </aside>
    )
  }

  function ReportView() {
    return (
      <div className="result-page">
        <section className="result-header">
          <div className="header-top">
            <div className="result-title-group">
              <h2>보고서</h2>
              <span className="result-date">분석 시각: {new Date().toLocaleString('ko-KR')}</span>
            </div>
          </div>
          <div className="file-badges">
            <div className="file-badge file-badge-reference">
              <span className="badge-label">기준 설계자료 (Excel 용량계획)</span>
              <span className="badge-value">{analysisData?.capacity_plan?.file_name || 'N/A'}</span>
              <span className="badge-count">{analysisData?.matching?.excel_count || 0}개 탱크</span>
            </div>
            <div className="file-badge file-badge-comparison">
              <span className="badge-label">비교 대상 자료 (PDF 설계도면)</span>
              <span className="badge-value">{analysisData?.aveva_tankplan?.file_name || 'N/A'}</span>
              <span className="badge-count">{analysisData?.matching?.pdf_count || 0}개 구획</span>
            </div>
          </div>
        </section>
        <section className="result-actions">
          <div className="action-left">
            <button className="btn-secondary" onClick={() => navigateToTab('dashboard')}>
              대시보드로 돌아가기
            </button>
          </div>
        </section>
        <section className="result-content">
          <h3>보고서 다운로드</h3>
          <div style={{ display: 'flex', gap: 10, marginTop: 12 }}>
            <button className="btn-primary" onClick={handleDownloadExcel} disabled={loading}>
              {loading ? (loadingMessage || '생성 중...') : 'Excel 보고서 다운로드'}
            </button>
            <button className="btn-primary" onClick={handleDownloadPdf} disabled={loading} style={{ marginLeft: 10 }}>
              {loading ? (loadingMessage || '생성 중...') : 'PDF 보고서 다운로드'}
            </button>
          </div>
          <p style={{ color: 'var(--color-text-muted)', fontSize: 13, marginTop: 12 }}>보고서는 현재 분석 결과를 기준으로 생성됩니다. {reportReviewNotice}</p>
        </section>
      </div>
    )
  }

  return (
    <div className="app">
      <Header />
      <div className="app-body">
        <Sidebar />
        <main className="app-main">
          {!analysisData && (
            <div className="app-body upload">
              <Landing
                analysisData={null}
                onAnalyze={handleAnalyze}
                loading={loading}
                loadingMessage={loadingMessage}
                error={error}
                absThreshold={absThreshold}
                relThreshold={relThreshold}
                thresholdPreset={thresholdPreset}
                onThresholdChange={handleThresholdChange}
                onApplyPreset={applyPreset}
                onReturnToResults={() => {}}
              />
            </div>
          )}
          {analysisData && activeTab === 'upload' && (
            <div className="app-body upload">
              <Landing
                analysisData={analysisData}
                onAnalyze={handleAnalyze}
                loading={loading}
                loadingMessage={loadingMessage}
                error={error}
                absThreshold={absThreshold}
                relThreshold={relThreshold}
                thresholdPreset={thresholdPreset}
                onThresholdChange={handleThresholdChange}
                onApplyPreset={applyPreset}
                onReturnToResults={() => navigateToTab('dashboard')}
              />
            </div>
          )}
          {analysisData && activeTab === 'dashboard' && (() => {
            const comparisons = analysisData.comparison?.results || [];
            const matchedPairs = analysisData.matching?.matched_pairs?.length ?? 0;
            const pdfCount = analysisData.matching?.pdf_count ?? 0;
            const excelCount = analysisData.matching?.excel_count ?? 0;
            const pdfCoveragePct = pdfCount > 0 ? Math.min(100, Math.round(matchedPairs / pdfCount * 100)) : 0;
            const excelCoveragePct = excelCount > 0 ? Math.min(100, Math.round(matchedPairs / excelCount * 100)) : 0;
            const aboveThreshold = comparisons.filter((c: any) => c.status === 'above_threshold').length;
            const thresholdNotSet = comparisons.filter((c: any) => c.status === 'threshold_not_set').length;
            const toleranceApplied = (analysisData.comparison?.user_abs_threshold ?? null) !== null;
            const statusCounts = [
              { status: 'numerically_equal', label: '수치 일치', count: comparisons.filter((c: any) => c.status === 'numerically_equal').length, cls: 'ok' },
              { status: 'within_threshold', label: '기준 이내', count: comparisons.filter((c: any) => c.status === 'within_threshold').length, cls: 'ok' },
              { status: 'above_threshold', label: '기준 초과', count: aboveThreshold, cls: 'danger' },
              { status: 'threshold_not_set', label: '기준 미설정', count: thresholdNotSet, cls: 'neutral' },
              { status: 'unmatched', label: '미매칭', count: (analysisData.matching?.unmatched_pdf?.length ?? 0) + (analysisData.matching?.unmatched_excel?.length ?? 0), cls: 'warn' },
              { status: 'duplicate_candidate', label: '중복 후보', count: analysisData.matching?.duplicate_candidates?.length ?? 0, cls: 'warn' },
            ].filter(s => s.count > 0);
            const unmatchedPdf = analysisData.matching?.unmatched_pdf?.length ?? 0;
            const unmatchedExcel = analysisData.matching?.unmatched_excel?.length ?? 0;
            const duplicateCandidates = analysisData.matching?.duplicate_candidates?.length ?? 0;
            return (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                <div className="dashboard-kpis">
                  <div className="dashboard-kpi">
                    <div className="dashboard-kpi-label">기준 탱크 (Excel)</div>
                    <div className="dashboard-kpi-value">{excelCount}</div>
                    <div className="dashboard-kpi-sub">용량계획 등록</div>
                  </div>
                  <div className="dashboard-kpi">
                    <div className="dashboard-kpi-label">비교 구획 (PDF)</div>
                    <div className="dashboard-kpi-value">{pdfCount}</div>
                    <div className="dashboard-kpi-sub">설계도면 식별</div>
                  </div>
                  <div className="dashboard-kpi">
                    <div className="dashboard-kpi-label">매칭 쌍</div>
                    <div className="dashboard-kpi-value">{matchedPairs}</div>
                    <div className="dashboard-kpi-sub">자동 매칭</div>
                  </div>
                  <div className="dashboard-kpi">
                    <div className="dashboard-kpi-label">수치 일치</div>
                    <div className="dashboard-kpi-value success">{comparisons.filter((c: any) => c.status === 'numerically_equal').length}</div>
                    <div className="dashboard-kpi-sub">차이 0</div>
                  </div>
                  <div className="dashboard-kpi">
                    <div className="dashboard-kpi-label">기준 이내</div>
                    <div className="dashboard-kpi-value success">{comparisons.filter((c: any) => c.status === 'within_threshold').length}</div>
                    <div className="dashboard-kpi-sub">허용오차 범위</div>
                  </div>
                  <div className="dashboard-kpi">
                    <div className="dashboard-kpi-label">기준 초과</div>
                    <div className="dashboard-kpi-value" style={{ color: toleranceApplied ? '#DC2626' : '#9CA3AF' }}>{aboveThreshold}</div>
                    <div className="dashboard-kpi-sub">{toleranceApplied ? '허용오차 초과' : '기준 미설정'}</div>
                  </div>
                </div>
                <div className="dashboard-section">
                  <div className="dashboard-section-title">
                    자료 및 적용 허용오차
                    <span className="badge">{toleranceApplied ? '적용' : '미설정'}</span>
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
                    <div style={{ flex: '1 1 200px' }}>
                      <div style={{ fontSize: 11, color: '#9CA3AF', marginBottom: 3 }}>기준 설계자료 (Excel)</div>
                      <div style={{ fontSize: 13, fontWeight: 500, color: '#16365C' }}>{analysisData.capacity_plan?.file_name || 'N/A'}</div>
                      <div style={{ fontSize: 11, color: '#9CA3AF', marginTop: 2 }}>{excelCount}개 탱크</div>
                    </div>
                    <div style={{ flex: '1 1 200px' }}>
                      <div style={{ fontSize: 11, color: '#9CA3AF', marginBottom: 3 }}>비교 대상 자료 (PDF)</div>
                      <div style={{ fontSize: 13, fontWeight: 500, color: '#16365C' }}>{analysisData.aveva_tankplan?.file_name || 'N/A'}</div>
                      <div style={{ fontSize: 11, color: '#9CA3AF', marginTop: 2 }}>{pdfCount}개 구획</div>
                    </div>
                    <div style={{ flex: '1 1 160px' }}>
                      <div style={{ fontSize: 11, color: '#9CA3AF', marginBottom: 3 }}>적용 허용오차</div>
                      <div style={{ fontSize: 12.5, fontWeight: 500, color: '#16365C' }}>
                        절대 {toleranceApplied ? (analysisData.comparison?.user_abs_threshold ?? '0') + ' m³' : '미설정'}
                      </div>
                      <div style={{ fontSize: 11, color: '#9CA3AF', marginTop: 2 }}>
                        상대 {toleranceApplied ? (analysisData.comparison?.user_rel_threshold ?? '0') + '%' : '미설정'}
                      </div>
                    </div>
                  </div>
                </div>
                <div className="dashboard-section">
                  <div className="dashboard-section-title">
                    매칭 커버리지
                    <span className="badge">PDF · Excel 별도</span>
                  </div>
                  <div className="dashboard-coverage">
                    <div className="dashboard-coverage-item">
                      <div className="dashboard-coverage-label">PDF 구획 매칭률</div>
                      <div className="dashboard-coverage-bar">
                        <div className="dashboard-coverage-fill" style={{ width: pdfCoveragePct + '%' }}/>
                      </div>
                      <div className="dashboard-coverage-pct">
                        <span>{matchedPairs} / {pdfCount}</span>
                        <span>{pdfCoveragePct}%</span>
                      </div>
                    </div>
                    <div className="dashboard-coverage-item">
                      <div className="dashboard-coverage-label">Excel 탱크 매칭률</div>
                      <div className="dashboard-coverage-bar">
                        <div className="dashboard-coverage-fill" style={{ width: excelCoveragePct + '%' }}/>
                      </div>
                      <div className="dashboard-coverage-pct">
                        <span>{matchedPairs} / {excelCount}</span>
                        <span>{excelCoveragePct}%</span>
                      </div>
                    </div>
                  </div>
                </div>
                <div className="dashboard-section">
                  <div className="dashboard-section-title">
                    비교 상태 구성
                    <span className="badge">전체 {comparisons.length}건</span>
                  </div>
                  <div className="dashboard-status-list">
                    {statusCounts.map((sc) => (
                      <div className="dashboard-status-item" key={sc.status}>
                        <div className={`dashboard-status-dot ${sc.cls}`}/>
                        <span>{sc.label}</span>
                        <span style={{ fontWeight: 600, color: '#16365C', marginLeft: 4 }}>{sc.count}</span>
                      </div>
                    ))}
                  </div>
                </div>
                <div className="dashboard-section">
                  <div className="dashboard-section-title">
                    우선 검토 요약
                    <span className="badge">검토 필요</span>
                  </div>
                  <div className="dashboard-summary-text">
                    <strong>초과 {aboveThreshold}건</strong> · 미매칭 PDF {unmatchedPdf}건 / Excel {unmatchedExcel}건 · 중복 후보 {duplicateCandidates}그룹
                    {aboveThreshold > 0 && toleranceApplied && ' — 허용오차 범위 밖 항목으로 별도 검토가 필요합니다.'}
                    {aboveThreshold === 0 && toleranceApplied && ' — 허용오차 범위 내로 확인되었습니다.'}
                    {toleranceApplied && aboveThreshold === 0 && thresholdNotSet > 0 && ` · 기준 미설정 ${thresholdNotSet}건은 초과로 단정하지 않습니다.`}
                    {!toleranceApplied && ' — 허용오차가 설정되지 않아 초과 여부를 판정하지 않습니다.'}
                  </div>
                  <div style={{ marginTop: 10, paddingTop: 10, borderTop: '1px solid #E2E8F0' }}>
                    <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                      <span className="dashboard-nav-link" onClick={() => navigateToTab('all')}>
                        전체 결과 보기 ({comparisons.length}건)
                      </span>
                      {(unmatchedPdf + unmatchedExcel) > 0 && (
                        <span className="dashboard-nav-link" onClick={() => navigateToTab('review')}>
                          우선 검토 ({aboveThreshold + unmatchedPdf + unmatchedExcel}건)
                        </span>
                      )}
                      {duplicateCandidates > 0 && (
                        <span className="dashboard-nav-link" onClick={() => navigateToTab('review')}>
                          중복 검토 ({duplicateCandidates}그룹)
                        </span>
                      )}
                      <span className="dashboard-nav-link" onClick={() => navigateToTab('matching')}>
                        매칭 관리
                      </span>
                      <span className="dashboard-nav-link" onClick={() => navigateToTab('ai')}>
                        AI 분석
                      </span>
                    </div>
                  </div>
                  <div style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid #E2E8F0' }}>
                    <div className="dashboard-section-title">
                      기준 초과 요약
                      {aboveThreshold > 0 && <span className="badge" style={{ background: '#DC2626' }}>{aboveThreshold}건</span>}
                      {aboveThreshold === 0 && toleranceApplied && <span className="badge" style={{ background: '#16865C' }}>없음</span>}
                      {!toleranceApplied && <span className="badge" style={{ background: '#9CA3AF' }}>기준 미설정</span>}
                    </div>
                    {aboveThreshold > 0 && toleranceApplied && comparisons
                      .filter((c: any) => c.status === 'above_threshold')
                      .slice(0, 5)
                      .map((c: any, i: number) => (
                        <div key={i} style={{ display: 'flex', gap: 16, alignItems: 'center', padding: '6px 0', borderBottom: i < 4 ? '1px solid #F1F5F9' : 'none', fontSize: 13 }}>
                          <span style={{ fontWeight: 500, color: '#16365C', minWidth: 180 }}>{c.excel_tank_name || '—'}</span>
                          <span style={{ color: '#6B7280', minWidth: 100 }}>{c.pdf_tank_name || '—'}</span>
                          <span className="tabular-num" style={{ minWidth: 80, color: '#6B7280' }}>{formatNum(c.cp_volume)} m³</span>
                          <span className="tabular-num" style={{ minWidth: 80, color: '#6B7280' }}>{formatNum(c.am_volume)} m³</span>
                          <span className="tabular-num" style={{ minWidth: 90, color: c.status === 'above_threshold' ? '#DC2626' : (c.status === 'within_threshold' || c.status === 'numerically_equal') ? '#16865C' : '#6B7280' }}>
                            {(parseFloat(c.signed_diff ?? '0') >= 0 ? '+' : '') + formatNum(c.signed_diff)} m³
                          </span>
                          <span className="tabular-num" style={{ minWidth: 80, color: c.status === 'above_threshold' ? '#DC2626' : (c.status === 'within_threshold' || c.status === 'numerically_equal') ? '#16865C' : '#6B7280' }}>
                            {(parseFloat(c.rel_dev_pct ?? '0') >= 0 ? '+' : '') + parseFloat(c.rel_dev_pct).toFixed(2)}%
                          </span>
                          <button className="btn-sm" onClick={() => navigateToTab('review')} style={{ marginLeft: 'auto', fontSize: 11 }}>검토</button>
                        </div>
                      ))}
                    {aboveThreshold > 5 && toleranceApplied && (
                      <div style={{ fontSize: 12, color: '#6B7280', padding: '4px 0' }}>
                                외 {aboveThreshold - 5}건은 우선 검토 탭에서 확인
                              </div>
                            )}
                            {aboveThreshold === 0 && toleranceApplied && (
                              <div style={{ fontSize: 13, color: '#16865C', padding: '4px 0' }}>
                                허용오차 범위 내로 확인되었습니다.
                              </div>
                            )}
                            {!toleranceApplied && (
                              <div style={{ fontSize: 13, color: '#9CA3AF', padding: '4px 0' }}>
                                허용오차가 설정되지 않아 초과 여부를 판정하지 않습니다. 기준 설정 후 재계산하면 초과 항목이 표시됩니다.
                              </div>
                            )}
                          </div>
                        </div>

              </div>
            )
          })()
        }
        {analysisData && activeTab !== 'upload' && activeTab !== 'dashboard' && activeTab !== 'report' && (
            <AnalysisResult
              data={analysisData}
              onRecalculate={handleRecalculate}
              onDownloadExcel={handleDownloadExcel}
              onDownloadPdf={handleDownloadPdf}
              onNewAnalysis={handleNewAnalysis}
              loading={loading}
              loadingMessage={loadingMessage}
              absThreshold={absThreshold}
              relThreshold={relThreshold}
              thresholdPreset={thresholdPreset}
              onThresholdChange={handleThresholdChange}
              onApplyPreset={applyPreset}
              onMatchAction={handleMatchAction}
              onUndo={handleUndo}
              onSelectedChange={() => {}}
              activeTab={activeTab}
              onTabChange={navigateToTab}
              reviewState={currentReviewState}
              snapshotId={currentSnapshotId}
              onGenerateReview={handleGenerateReview}
            />
          )}
          {analysisData && activeTab === 'report' && <ReportView />}
        </main>
      </div>
      {loading && (
        <div className="loading-overlay">
          <div className="loading-content">
            <div className="loading-spinner"></div>
            <p className="loading-text">{loadingMessage}</p>
          </div>
        </div>
      )}
    </div>
  )
}
