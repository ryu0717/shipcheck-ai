import { useCallback, useState } from 'react'

interface Props {
  onAnalyze: (refFile: File, cmpFile: File) => void
  loading: boolean
  loadingMessage: string
  error: string | null
  absThreshold: number | null
  relThreshold: number | null
  onThresholdChange: (abs: string, rel: string) => void
}

export default function FileUpload({
  onAnalyze,
  loading,
  loadingMessage,
  error,
  absThreshold,
  relThreshold,
  onThresholdChange,
}: Props) {
  const [refFile, setRefFile] = useState<File | null>(null)
  const [cmpFile, setCmpFile] = useState<File | null>(null)
  const [refFileName, setRefFileName] = useState('')
  const [cmpFileName, setCmpFileName] = useState('')
  const [refDragOver, setRefDragOver] = useState(false)
  const [cmpDragOver, setCmpDragOver] = useState(false)

  const handleRefChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      if (file.type === 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' ||
          file.name.endsWith('.xlsx')) {
        setRefFile(file)
        setRefFileName(file.name)
      } else {
        alert(`기준 설계자료로 지원되지 않는 파일 형식입니다: ${file.name} (Excel .xlsx만 지원)`)
      }
    }
  }, [])

  const handleCmpChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      if (file.type === 'application/pdf' || file.name.endsWith('.pdf')) {
        setCmpFile(file)
        setCmpFileName(file.name)
      } else {
        alert(`비교 대상 자료로 지원되지 않는 파일 형식입니다: ${file.name} (PDF만 지원)`)
      }
    }
  }, [])

  const handleRefDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setRefDragOver(false)
    const files = e.dataTransfer.files
    if (files.length > 0) {
      const file = files[0]
      if (file.type === 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' ||
          file.name.endsWith('.xlsx')) {
        setRefFile(file)
        setRefFileName(file.name)
      } else {
        alert(`기준 설계자료로 지원되지 않는 파일 형식입니다: ${file.name} (Excel .xlsx만 지원)`)
      }
    }
  }, [])

  const handleCmpDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setCmpDragOver(false)
    const files = e.dataTransfer.files
    if (files.length > 0) {
      const file = files[0]
      if (file.type === 'application/pdf' || file.name.endsWith('.pdf')) {
        setCmpFile(file)
        setCmpFileName(file.name)
      } else {
        alert(`비교 대상 자료로 지원되지 않는 파일 형식입니다: ${file.name} (PDF만 지원)`)
      }
    }
  }, [])

  const handleSwapFiles = useCallback(() => {
    const swapped = swapFiles(refFile, cmpFile, refFileName, cmpFileName)
    setRefFile(swapped.refFile)
    setCmpFile(swapped.cmpFile)
    setRefFileName(swapped.refFileName)
    setCmpFileName(swapped.cmpFileName)
  }, [refFile, cmpFile, refFileName, cmpFileName])

  const handleClearFiles = useCallback(() => {
    setRefFile(null)
    setCmpFile(null)
    setRefFileName('')
    setCmpFileName('')
  }, [])

  const handleSubmit = useCallback(
    (e: React.FormEvent) => {
      e.preventDefault()
      if (!refFile || !cmpFile) {
        alert('두 파일을 모두 선택해주세요.')
        return
      }
      onAnalyze(refFile, cmpFile)
    },
    [refFile, cmpFile, onAnalyze],
  )

  return (
    <div className="upload-page">
      <div className="upload-intro">
        <h2>설계자료 업로드</h2>
        <p>
          기준 설계자료와 비교 대상 자료를 업로드하면
          동일 탱크를 자동으로 식별하고 용적 차이를 비교합니다.
        </p>
      </div>

      <form className="upload-form" onSubmit={handleSubmit}>
        <div className="file-role-group">
          <div className="file-role-header">
            <span className="role-badge role-reference">기준 설계자료</span>
            <button
              type="button"
              className="btn-swap"
              onClick={handleSwapFiles}
              disabled={!refFile && !cmpFile || loading}
              title="파일 역할 교환"
            >
              교환
            </button>
          </div>

          <div
            className={`file-drop-area ${refDragOver ? 'drag-over' : ''}`}
            onDragOver={(e) => { e.preventDefault(); setRefDragOver(true) }}
            onDragLeave={(e) => { e.preventDefault(); setRefDragOver(false) }}
            onDrop={handleRefDrop}
          >
            <label className="file-drop-label">
              <span className="file-drop-icon">📊</span>
              <span className="file-drop-text">
                기준 설계자료 (Excel .xlsx):
                <input
                  type="file"
                  accept=".xlsx"
                  onChange={handleRefChange}
                  disabled={loading}
                />
              </span>
            </label>
            {refFileName && (
              <div className="file-info">
                <span className="file-name">{refFileName}</span>
                <button
                  type="button"
                  className="btn-remove-file"
                  onClick={() => { setRefFile(null); setRefFileName('') }}
                >
                  제거
                </button>
              </div>
            )}
            {!refFileName && (
              <p className="file-placeholder">파일을 드래그하거나 클릭하여 선택하세요</p>
            )}
          </div>
        </div>

        <div className="file-role-group">
          <div className="file-role-header">
            <span className="role-badge role-comparison">비교 대상 자료</span>
          </div>

          <div
            className={`file-drop-area ${cmpDragOver ? 'drag-over' : ''}`}
            onDragOver={(e) => { e.preventDefault(); setCmpDragOver(true) }}
            onDragLeave={(e) => { e.preventDefault(); setCmpDragOver(false) }}
            onDrop={handleCmpDrop}
          >
            <label className="file-drop-label">
              <span className="file-drop-icon">📄</span>
              <span className="file-drop-text">
                비교 대상 자료 (PDF):
                <input
                  type="file"
                  accept=".pdf"
                  onChange={handleCmpChange}
                  disabled={loading}
                />
              </span>
            </label>
            {cmpFileName && (
              <div className="file-info">
                <span className="file-name">{cmpFileName}</span>
                <button
                  type="button"
                  className="btn-remove-file"
                  onClick={() => { setCmpFile(null); setCmpFileName('') }}
                >
                  제거
                </button>
              </div>
            )}
            {!cmpFileName && (
              <p className="file-placeholder">파일을 드래그하거나 클릭하여 선택하세요</p>
            )}
          </div>
        </div>

        <div className="threshold-section">
          <h3>편차 기준 (선택)</h3>
          <p className="threshold-desc">
            기준을 설정하지 않으면 모든 수치 차이가 표시됩니다.
            기준은 우선 검토 항목 분류용이며 선급 허용오차나 설계 안전성 판정 기준이 아닙니다.
          </p>
          <div className="threshold-inputs">
            <label>
              절대 편차 (m³):
              <input
                type="number"
                step="0.001"
                value={absThreshold ?? ''}
                onChange={(e) => onThresholdChange(e.target.value, String(relThreshold))}
                placeholder="예: 0.01"
              />
            </label>
            <label>
              상대 편차 (%):
              <input
                type="number"
                step="0.1"
                value={relThreshold ?? ''}
                onChange={(e) => onThresholdChange(String(absThreshold), e.target.value)}
                placeholder="예: 1.0"
              />
            </label>
          </div>
        </div>

        <div className="form-actions">
          <button
            type="submit"
            className="btn-primary"
            disabled={loading || !refFile || !cmpFile}
          >
            {loading ? (loadingMessage || '분석 중...') : '분석 시작'}
          </button>
          {(refFile || cmpFile) && (
            <button type="button" className="btn-secondary" onClick={handleClearFiles}>
              선택 취소
            </button>
          )}
        </div>
      </form>

      {error && (
        <div className="error-message">
          <span className="error-icon">⚠️</span>
          <span>{error}</span>
        </div>
      )}

      <section className="info-section">
        <h3>참고</h3>
        <ul>
          <li>
            용량 범위는 매칭 근거로 사용하지 않습니다. 용적 차이가 커도
            동일 탱크라면 매칭됩니다.
          </li>
          <li>
            탱크 번호, 좌우현, SG, 약어 의미, 프레임, 종류·용도 등
            식별 정보로 규칙 기반 1차 매칭 후 Solar Pro 4 의미 분석을
            보조적으로 사용합니다.
          </li>
          <li>
            분석 결과는 브라우저 메모리에 저장되며, 재계산·보고서 생성 시
            서버로 전달됩니다. 서버리스 함수 간 파일이나 세션 상태는
            공유되지 않습니다.
          </li>
          <li>
            미매칭·중복·충돌 항목은 조용히 누락하지 않고 목록으로
            표시되며, 사용자 확인이 필요한 항목은 별도로 표시됩니다.
          </li>
          <li>
            현재 검증된 조합: 기준=Excel(.xlsx), 비교=PDF(.pdf).
            다른 조합은 F단계에서 검증합니다.
          </li>
        </ul>
      </section>
    </div>
  )
}

function swapFiles(
  refFile: File | null,
  cmpFile: File | null,
  refFileName: string,
  cmpFileName: string
): { refFile: File | null; cmpFile: File | null; refFileName: string; cmpFileName: string } {
  return {
    refFile: cmpFile,
    cmpFile: refFile,
    refFileName: cmpFileName,
    cmpFileName: refFileName,
  }
}
