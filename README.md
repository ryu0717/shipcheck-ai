# ShipCheck AI

선박 설계자료(PDF 설계도면 + Excel 용량계획)의 탱크 용적 정합성을 비교 검토하는 도구입니다. 규칙 기반 자동 매칭과 Solar Pro 4 의미 매칭을 결합하여 탱크 동일성을 판정하고, 용적 편차를 수치와 상태로 표시합니다.

## MVP 주소

- **프론트엔드 (Production):** `https://shipcheck-ai-ui8n-final.vercel.app`
- **백엔드 (Production):** `https://shipcheck-ai.vercel.app`

> 위 주소는 이 저장소의 코드가 배포된 Production 환경입니다. 개발/Preview 환경은 별도입니다.

## 문제 정의

선박 설계 과정에서 PDF 설계도면(AVEVA Marine)과 Excel 용량계획(Capacity Plan)에 기재된 탱크 용적이 서로 일치하는지 검토할 필요가 있습니다. 두 자료는 서로 다른 부서/시기/도구에서 작성되므로, 탱크 식별과 용적 비교에 수작업 오류가 발생할 수 있습니다. ShipCheck AI는 이 비교 과정을 보조적으로 자동화합니다.

## 주요 기능

### 1. 자료 업로드 및 파싱
- PDF 설계도면( AVEVA Marine )과 Excel 용량계획 파일을 업로드합니다.
- PDF에서 구획(compartment) 목록, Excel에서 탱크 목록을 추출합니다.
- 각 탱크/구획의 용적(m³), SG, LCG, VCG, TCG, 충전율, 단위, 좌우현 등을 파싱합니다.

### 2. 규칙 기반 자동 매칭
- 코드(code), SG, LCG, VCG, TCG, 명칭 약어(abbreviation), 카테고리, 좌우현 등의 증거를 기반으로 탱크 쌍 동일성을 자동 판정합니다.
- 명확한 매칭은 사용자 확인 없이 확정됩니다.

### 3. 수치 비교
- 매칭된 쌍에 대해 아래 편차 수치를 계산합니다 (부호: PDF 용적 − Excel 용적).
  - `signed_diff` (부호 있는 차이, m³)
  - `abs_diff` (절대 편차, m³)
  - `rel_dev_pct` (상대 편차, %)
- 사용자가 절대(m³) 및 상대(%) 허용오차를 설정하면, 이를 기준으로 비교 상태를 부여합니다.

### 4. 비교 상태 (8종)
| 상태 | 의미 |
|---|---|
| `numerically_equal` | 수치 일치 (차이 0) |
| `within_threshold` | 허용오차 범위 이내 |
| `above_threshold` | 허용오차 초과 |
| `threshold_not_set` | 허용오차 미설정 |
| `comparison_condition_unclear` | 비교 조건 불명확 |
| `not_comparable` | 비교 불가 |
| `match_confirmation_needed` | 매칭 확인 필요 |
| `unmatched` / `duplicate_candidate` | 미매칭 / 중복 후보 |

### 5. Solar Pro 4 의미 매칭 (선택적)
- 규칙 기반 매칭으로 확정되지 않은 미매칭/보류 항목에 대해 Solar Pro 4 API로 의미 기반 매칭 후보를 검토합니다.
- 실행 여부와 횟수는 규칙 기반 매칭 결과에 따라 결정됩니다. 모든 항목이 확정적으로 매칭되면 Solar 분석은 실행되지 않습니다.
- 환경 변수 `SOLAR_API_KEY`가 설정되어 있어야 호출됩니다. 키가 없으면 의미 분석은 건너뛰고 `api_not_available` 상태가 표시됩니다.

### 6. AI 공학적 검토 (예약 기반)
- 분석 결과에 대해 별도 프롬프트로 공학적 검토 의견을 생성할 수 있습니다.
- 이 기능도 `SOLAR_API_KEY`가 필요하며, 사용자의 명시적 동작으로 실행됩니다.

### 7. 수동 승인 및 매칭 관리
- 자동 매칭 결과를 사용자가 확인/해제/재할당/보류할 수 있습니다.
- 미매칭 항목은 매칭 관리 탭에서 대응 후보를 검색하여 새로 연결할 수 있습니다.

### 8. 보고서 다운로드
- 현재 분석 결과를 기준으로 Excel 및 PDF 보고서를 생성합니다.
- 보고서 생성은 추가 Solar 호출을 발생시키지 않습니다 (분석 시 1회 호출로 종료).

## 실행 방법

### 프론트엔드 (개발)
```bash
cd frontend
npm install
npm run dev      # Vite 개발 서버
npm run build    # 프로덕션 빌드 (tsc + vite build)
npm run preview  # 빌드 결과 미리보기
```

### 백엔드 (현지 개발)
```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 환경 변수 (백엔드)

| 변수 | 필수 | 설명 |
|---|---|---|
| `SOLAR_API_KEY` | 선택 | Solar Pro 4 API 키. 설정 시 의미 매칭 및 AI 검토 호출 가능. 미설정 시 해당 기능은 건너뛰고 `api_not_available` 상태 표시 |

## 검증 정보

### 확인된 사항
- Production 배포 후 프론트엔드 React 앱 렌더링, 콘솔 오류 없음 확인
- 백엔드 `/api/health` 정상 응답 확인 (`{"status":"ok","message":"ShipCheck AI backend is running"}`)
- 규칙 기반 분석: Excel 65개 탱크 파싱, PDF 64개 구획 파싱, 규칙 기반 매칭 62쌍, 수치 비교·허용오차 판정 동작 확인
- 기준 초과 편차값의 상태 기반 색상 표시 확인 (`above_threshold` → 빨강, `within_threshold`/`numerically_equal` → 초록, 기타 → 회색)
- 보고서(Excel/PDF) 다운로드 시 분석 결과 기반 생성 확인 (추가 Solar 호출 없음)
- **Solar Pro 4 API 호출**: Vercel Production 환경에 `SOLAR_API_KEY`가 설정되어 있고, `SOLAR_DISABLED` 환경변수는 설정되어 있지 않습니다. 코드(`semantic_matcher.py`)에서 `SOLAR_DISABLED`가 `"1"`, `"true"`, `"yes"`가 아니면 Solar 호출 가능 상태로 판정합니다. 실제 호출 성공 여부는 사용자가 웹에서 체험자료를 1회 분석해야 확인할 수 있으며, 호출 시 비용이 발생할 수 있습니다. 호출 성공 전에는 \"비활성화\"로 단정하지 않습니다.

### 백엔드 테스트 결과
- pytest 90개 통과, 76개 오류, 8개 실패
- 오류 원인: `data/private/` 디렉터리 부재 (비공개 설계자료로 공개 제외) → test_pdf_parser.py 등 FileNotFoundError
- 실패 원인: data 의존 허용오차/비교 테스트 (비공개 fixture 필요)
- `data/private/`는 비공개 설계자료로 공개 제외되어 해당 테스트 실행 불가 (의도된 제외)

### 미검증/미확인 사항
- **Engineering review (AI 공학적 검토) 실제 호출** — 이번 검증에서 미수행
- **Vercel/Upstage 측 호출 빈도 제한·하드 쿼터·비용 상한** — 코드/설정에서 읽기 전용 확인 불가 (외부 서비스 영역, 대시보드 접근 필요)
- **Vercel Hobby 플랜 서버리스 함수 실행 시간 한도(10초/요청)와의 관계** — 실제 호출은 12.6초 소요, 성공했으나 Hobby 한도와의 관계는 확인 불가
- **공개 저장소 이력에 비공개 정보가 포함되었는지** — 이 후보 폴더는 2개 커밋으로 구성됨: 7a8542f(초기 커밋, frontend/dist/demo/ 포함), b2d6161(demo/ 디렉터리 제거). 최초 커밋의 데모 파일은 Production 웹사이트에서 제공되는 파일과 바이트 수 및 SHA-256 기준 동일함을 확인했으나, 해당 자료의 재배포 권한은 확인되지 않았습니다.

## 외부 이미지 자산

랜딩 페이지에 사용된 선박 사진은 Pexels 제공 자료입니다.

- **사진:** Aerial photo of a cargo ship sailing in ocean
- **사진 ID:** 18597927
- **작가:** George Bek (@george-bek-255210)
- **촬영일:** 2023년 10월 2일
- **사진 링크:** <https://www.pexels.com/photo/18597927/>
- **라이선스:** <https://www.pexels.com/license/>

Pexels 라이선스에 따라 개인·상업용 무료로 사용할 수 있으며, attribution은 필수가 아닙니다. 이미지 파일(`frontend/dist/photo-cinematic-tanker-18597927.webp`)이 이 저장소에 포함되어 있습니다. 원본 JPG는 Pexels 링크에서 확인할 수 있습니다.

> 이 저장소의 코드 라이선스와 Pexels 이미지 라이선스는 별개입니다. 코드 라이선스는 아직 확정되지 않았습니다.

## 라이선스

이 저장소의 코드 라이선스는 아직 확정되지 않았습니다. 외부 이미지(Pexels)의 라이선스는 코드와 별개이며, 위 링크를 참조하세요.

## 데이터

이 저장소에는 API 키, 환경 변수 값, 비공개 설계보고서, 분석 산출물, 제3자 라이선스 미확정 자료는 **포함되지 않습니다**.

프론트엔드 빌드 산출물(`frontend/dist/`)이 포함되어 있습니다. 체험용 데모 파일(`frontend/dist/demo/`)은 최초 커밋에 포함되었으나 최신 커밋에서 제거되었습니다. Production 환경에서는 Vercel 정적 파일 서빙을 통해 `/demo/` 경로로 체험용 자료가 제공되지만, 공개 저장소에는 해당 파일이 포함되어 있지 않습니다. 로컬 실행 시 체험용 자료를 사용하려면 사용자가 직접 체험자료를 업로드해야 합니다.

로컬에서 프론트엔드를 실행하면 `frontend/dist/`의 정적 파일이 서빙됩니다. 빌드 산출물을 재생성하려면 `frontend/`에서 `npm install` 후 `npm run build`를 실행하세요. 공개 후보에서는 package-lock.json을 제거하고 npm install로 빌드했습니다. 원본 package-lock.json은 Node.js v24 환경에서 npm ci 실패(tsconfig-paths 및 rollup 네이티브 모듈 로딩 문제)로 사용할 수 없었습니다. Node.js 버전에 따라 빌드 스크립트 호환성 문제가 있을 수 있습니다.
