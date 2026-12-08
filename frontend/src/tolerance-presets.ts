/*
 * 국제 규정 참고 허용오차 프리셋
 * 구획 용적(compartment volume) 관련 허용오차만 참고.
 * 공식 규정 적합성 판정, 복원성 승인, 선급 인증으로 오인될 표현을 금지.
 */

export interface TolerancePreset {
  id: string
  label: string
  abs: string // 절대 허용오차 문자열 (빈 문자열 = 미설정)
  rel: string // 상대 허용오차 문자열 (빈 문자열 = 미설정)
  source: string // 표시용 출처 설명
  scope: string // 적용 대상 설명
}

export const TOLERANCE_PRESETS: TolerancePreset[] = [
  {
    id: 'custom',
    label: '사용자 직접 설정',
    abs: '',
    rel: '',
    source: '사용자가 직접 입력한 값',
    scope: '별도 규정 참조 없음',
  },
  {
    id: 'exact',
    label: '수치 완전 일치',
    abs: '0',
    rel: '0',
    source: '사용자 설정 예시',
    scope: '모든 차이를 허용치 않음 (참고용)',
  },
  {
    id: 'precise',
    label: '정밀 비교 (설정 예시)',
    abs: '0.001',
    rel: '0.1',
    source: '사용자 설정 예시',
    scope: '정밀 검토 참고용 (공식 규정 아님)',
  },
  {
    id: 'imo-1229',
    label: 'IMO MSC.1/Circ.1229 §4.6 참고',
    abs: '',
    rel: '2',
    source: 'IMO MSC.1/Circ.1229 Annex §4.6, Table — Compartment dependent: Volume or deadweight 2%',
    scope: 'hull form / compartment 모델 기반 안정성 계산프로그램의 구획 용적 허용오차 참고',
  },
  {
    id: 'imo-1461',
    label: 'IMO MSC.1/Circ.1461 Part 1 §5, Table 1 참고',
    abs: '',
    rel: '2',
    source: 'IMO MSC.1/Circ.1461 Part 1 §5, Table 1 — Compartment dependent: Volume or deadweight 2%',
    scope: 'MSC.1/Circ.1229의 구획 용적 허용오차 기준을 재확인한 참고값',
  },
  {
    id: 'iacs-l5',
    label: 'IACS UR L5 Rev.4 §5.2, Table 1 참고',
    abs: '',
    rel: '2',
    source: 'IACS UR L5 Rev.4 §5.2, Table 1 — Compartment dependent: Volume or deadweight 2%',
    scope: '선내 안정성 계산소프트웨어(Onboard Stability Calculation Software)의 구획 용적 허용오차 참고',
  },
]

export function applyPreset(presetId: string): { abs: string; rel: string } {
  const preset = TOLERANCE_PRESETS.find(p => p.id === presetId)
  if (!preset) return { abs: '', rel: '' }
  return { abs: preset.abs, rel: preset.rel }
}

/** 문자열이 유효한 비음수 유한 숫자인지 검사 (빈 문자열 = 미설정) */
export function isValidThresholdInput(value: string): { ok: boolean; error?: string } {
  if (value === '') return { ok: true } // 미설정 허용
  if (value.trim() === '') return { ok: true }

  // 숫자 변환
  const num = Number(value)
  if (value.trim() === '.' || value.trim() === '-') return { ok: false, error: '숫자 형식을 확인하세요.' }

  if (isNaN(num)) return { ok: false, error: '유효한 숫자를 입력하세요.' }
  if (!isFinite(num)) return { ok: false, error: '무한대 값은 입력할 수 없습니다.' }
  if (num < 0) return { ok: false, error: '음수는 입력할 수 없습니다.' }

  return { ok: true }
}
