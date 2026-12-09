export const API_BASE = 'https://shipcheck-ai.vercel.app/api'

export interface MatchEvidence {
  evidence_type?: string
  description?: string
  is_bidirectional?: boolean
}

export interface AnalysisData {
  upload_id?: string
  capacity_plan?: {
    file_name?: string
    sheets?: Array<{
      name?: string
      category?: string
      sg?: string | null
      vol_col_meaning?: string
      total_formula_range?: string
      tank_count?: number
      tanks?: Array<{
        internal_id?: string
        name?: string
        category?: string
        code?: string
        frame_from?: number | null
        frame_to?: number | null
        volume?: string | null
        weight?: string | null
        unit?: string
        is_volume?: boolean | null
        side?: string | null
        sg?: string | null
        lcg?: string | null
        vcg?: string | null
        tcg?: string | null
        fill_percent?: number | null
        source?: {
          file_name?: string
          location?: string
          row_index?: number | null
        }
      }>
    }>
  }
  aveva_tankplan?: {
    file_name?: string
    page_count?: number
    categories?: Array<{
      code?: string
      name?: string
      sg?: string | null
      fill_percent?: number | null
      compartment_count?: number
      compartments?: Array<{
        internal_id?: string
        name?: string
        category?: string
        code?: string
        volume?: string | null
        weight?: string | null
        unit?: string
        is_volume?: boolean | null
        side?: string | null
        sg?: string | null
        lcg?: string | null
        vcg?: string | null
        tcg?: string | null
        fill_percent?: number | null
        source?: {
          file_name?: string
          location?: string
        }
      }>
    }>
  }
  matching?: {
    pdf_count?: number
    excel_count?: number
    matched_pairs?: Array<{
      pdf_internal_id?: string
      excel_internal_id?: string
      match_method?: string
      confidence?: string
      evidence?: Array<{
        evidence_type?: string
        description?: string
        is_bidirectional?: boolean
      }>
      has_conflict?: boolean
      bidirectional_verified?: boolean
      multiple_candidates?: boolean
      user_confirmed?: boolean
      pdf_tank?: { internal_id?: string; name?: string }
      excel_tank?: { internal_id?: string; name?: string }
      ai_suggested?: boolean
      ai_confidence?: string | null
      ai_reasoning?: string | null
    }>
    unmatched_pdf?: Array<{
      internal_id?: string
      name?: string
      category?: string
      code?: string
      volume?: string | null
      reason?: string
      source?: string
    }>
    unmatched_excel?: Array<{
      internal_id?: string
      name?: string
      category?: string
      volume?: string | null
      reason?: string
      source?: string
    }>
    duplicate_candidates?: Array<{
      internal_ids?: string[]
      source?: string
      note?: string
      is_resolved?: boolean
      is_same_name_separate_compartment?: boolean
    }>
    before_unmatched_pdf?: Array<{ internal_id?: string; name?: string }>
    before_unmatched_excel?: Array<{ internal_id?: string; name?: string }>
    lastAction?: {
      action?: string
      pdfId?: string
      excelId?: string | null
      oldExcelId?: string | null
    }
  }
  user_modification_history?: Array<{
    action?: string
    pdf_internal_id?: string
    excel_internal_id?: string | null
    old_excel_internal_id?: string | null
    new_excel_internal_id?: string | null
    before_matches?: Array<any>
    before_unmatched_pdf?: Array<{ internal_id?: string; name?: string }>
    before_unmatched_excel?: Array<{ internal_id?: string; name?: string }>
    pdf_name?: string
    excel_name?: string
  }>
  comparison?: {
    user_abs_threshold?: string | null
    user_rel_threshold?: string | null
    results?: Array<{
      pdf_internal_id?: string | null
      excel_internal_id?: string | null
      pdf_tank_name?: string | null
      excel_tank_name?: string | null
      match_pair?: {
        pdf_internal_id?: string
        excel_internal_id?: string
        match_method?: string
        confidence?: string
      }
      am_volume?: string | null
      cp_volume?: string | null
      excel_volume?: string | null
      pdf_volume?: string | null
      is_comparable?: boolean | null
      comparable_reason?: string
      signed_diff?: string | null
      abs_diff?: string | null
      rel_dev_pct?: string | null
      rel_dev_uncalculable?: boolean
      status?: string
      above_abs_threshold?: boolean
      above_rel_threshold?: boolean
      sg_difference?: boolean | null
    }>
    summary?: {
      total_pdf_compartments?: number
      total_excel_tanks?: number
      matched_count?: number
      confirmed_match_count?: number
      unmatched_pdf_count?: number
      unmatched_excel_count?: number
      duplicate_candidate_count?: number
      numerically_equal_count?: number
      within_threshold_count?: number
      above_threshold_count?: number
      comparison_condition_unclear_count?: number
      not_comparable_count?: number
      match_confirmation_needed_count?: number
    }
  }
  solar_status?: string
  solar_candidate_count?: number
  semantic_match_count?: number
  solar_call_details?: {
    model?: string
    api_endpoint?: string
    candidate_count?: number
    semantic_match_count?: number
    api_available?: boolean
    status?: string
    http_calls_attempted?: number | null
    http_calls_successful?: number | null
    total_elapsed_ms?: number | null
    error_types?: string[]
  }
}

export async function analyze(
  cpFile: File,
  amFile: File,
  absThreshold: number | null,
  relThreshold: number | null,
): Promise<AnalysisData> {
  const formData = new FormData()
  formData.append('capacity_plan', cpFile)
  formData.append('avereva_tankplan', amFile)

  const params = new URLSearchParams()
  if (absThreshold !== null) params.set('user_abs_threshold', absThreshold.toString())
  if (relThreshold !== null) params.set('user_rel_threshold', relThreshold.toString())

  const url = `${API_BASE}/analyze${params.size > 0 ? `?${params}` : ''}`

  const response = await fetch(url, {
    method: 'POST',
    body: formData,
  })

  if (!response.ok) {
    const text = await response.text()
    throw new Error(`분석 실패 (${response.status}): ${text}`)
  }

  const json = await response.json()
  console.log('[api.ts analyze] response keys:', Object.keys(json), 'result keys:', json.result ? Object.keys(json.result) : 'N/A')
  console.log('[api.ts analyze] matched_pairs count:', json.result?.matching?.matched_pairs?.length ?? 'N/A')
  return json.result as AnalysisData
}

export async function recalculate(data: AnalysisData): Promise<AnalysisData> {
  const payload: Record<string, unknown> = {
    upload_id: data.upload_id || '',
    data: data,
    modified_matches: [],
  }
  if (data.comparison?.user_abs_threshold) {
    payload.user_abs_threshold = parseFloat(data.comparison.user_abs_threshold as string)
  }
  if (data.comparison?.user_rel_threshold) {
    payload.user_rel_threshold = parseFloat(data.comparison.user_rel_threshold as string)
  }

  const response = await fetch(`${API_BASE}/recalculate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    const text = await response.text()
    throw new Error(`재계산 실패 (${response.status}): ${text}`)
  }

  const json = await response.json()
  return json.result as AnalysisData
}

export async function downloadExcel(data: AnalysisData, review?: EngineeringReviewResponse): Promise<void> {
  const payload: Record<string, unknown> = {
    result: data,
    upload_id: data.upload_id || '',
    ...(review ? { engineering_review: review } : {}),
  }

  const response = await fetch(`${API_BASE}/report/excel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    const text = await response.text()
    throw new Error(`Excel 보고서 생성 실패 (${response.status}): ${text}`)
  }

  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `shipcheck_report_${data.upload_id || 'result'}.xlsx`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

export async function downloadPdf(data: AnalysisData, review?: EngineeringReviewResponse): Promise<void> {
  const payload: Record<string, unknown> = {
    result: data,
    upload_id: data.upload_id || '',
    ...(review ? { engineering_review: review } : {}),
  }

  const response = await fetch(`${API_BASE}/report/pdf`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    const text = await response.text()
    throw new Error(`PDF 보고서 생성 실패 (${response.status}): ${text}`)
  }

  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `shipcheck_report_${data.upload_id || 'result'}.pdf`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

export async function healthCheck(): Promise<boolean> {
  const response = await fetch(`${API_BASE}/health`)
  if (!response.ok) return false
  const json = await response.json()
  return json.status === 'ok'
}

// ---------------------------------------------------------------------------
// AI 공학적 검토 (F-3)
// ---------------------------------------------------------------------------

export interface EngineeringReviewFinding {
  finding_id?: string
  category?: string
  explanation?: string
  possible_causes?: string[]
  verification_steps?: string[]
  severity_assessment?: string
}

export interface EngineeringReviewResponse {
  upload_id?: string
  status?: string
  summary?: string
  findings?: EngineeringReviewFinding[]
  limitations?: string[]
  excluded_count?: number
  targets?: {
    exceed_count?: number
    unmatched_count?: number
    duplicate_count?: number
    omitted_count?: number
    total_targets?: number
  }
  solar_call_details?: {
    model?: string
    api_endpoint?: string
    api_available?: boolean
    status?: string
    http_calls_attempted?: number
    http_calls_successful?: number
    total_elapsed_ms?: number
    error_types?: string[]
    explanation?: string
  }
}

export async function engineeringReview(
  data: AnalysisData,
  absThreshold: number | null,
  relThreshold: number | null,
): Promise<EngineeringReviewResponse> {
  const uploadId = data.upload_id || '';
  const payload: Record<string, unknown> = {
    analysis_data: data,
  }
  if (uploadId) {
    payload.upload_id = uploadId
  }
  if (absThreshold !== null) {
    payload.user_abs_threshold = absThreshold.toString()
  }
  if (relThreshold !== null) {
    payload.user_rel_threshold = relThreshold.toString()
  }

  const response = await fetch(`${API_BASE}/engineering-review/${encodeURIComponent(uploadId)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    const text = await response.text()
    throw new Error(`AI 검토 실패 (${response.status}): ${text}`)
  }

  const json = await response.json()
  return json as EngineeringReviewResponse
}
