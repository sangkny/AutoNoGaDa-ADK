# Architecture — PRD-DELIVERY-ROUTE

봉사 반찬 배달 최적 경로 앱 MVP. 합성 데이터 Pilot.  
목적: 에이전트 툴킷으로 PRD → PR까지 한 바퀴 도는 것. 상용 배차·실사용 제품이 아니다.

계약 파일: [`api/openapi.yaml`](../api/openapi.yaml)  
이 문서는 T-001 산출물이며, 이후 구현 작업(T-002~T-011)이 따를 경계를 고정한다.

## 0. PRD 검토 요약

| 항목 | 판정 |
|------|------|
| 목표 | 사진·엑셀 목록 → 표 → 이동시간 최소 방문 순서 → 지도·목록 → 완료마다 재계산 |
| 사용자 | 운전 중 한 손 조작이 필요한 배달 봉사자, 툴 운영자 |
| 이번 작업 (T-001) | R-006 API 계약과 전체 아키텍처. AC-001의 OpenAPI 유효성 |
| Pilot 데이터 | 합성 배달지·합성 이동시간 행렬·OCR 사례만 (`SYNTHETIC_ONLY`) |
| 보류 | 실제 경로 API, 비전 LLM 실호출, 실제 수혜자 주소·사진 (`paid_spend` / `data_access` 승인 후) |
| 실측 결과 | 실제 API·실제 사진·실사용 테스트 = **`NOT_RUN`** |

PRD 요구 8개와 Acceptance 12개는 구현 가능하고, T-001은 그중 API 경계와 어댑터 교체 지점을 계약으로 고정한다.

## 1. R-006 / AC-001 계약 체크리스트

| 항목 | 정의 위치 |
|------|-----------|
| **Authentication Scheme** | `components.securitySchemes.Authentication` (HTTP Bearer) in [`api/openapi.yaml`](../api/openapi.yaml) |
| **인증 거부 (401)** | 모든 `/v1/*` 연산. 토큰 없음·불일치 → 401 |
| **업로드** | `POST /v1/lists/upload` (엑셀), `POST /v1/lists` (JSON 행) |
| **추출** | `POST /v1/lists/extract` (사진 또는 이미 읽은 텍스트) |
| **좌표** | `POST /v1/lists/{list_id}/geocode` |
| **최적화** | `POST /v1/lists/{list_id}/optimize` |
| **완료 처리** | `POST /v1/lists/{list_id}/stops/{stop_id}/complete` |
| **내보내기** | `GET /v1/lists/{list_id}/export` (엑셀) |

AC-001 후반(API 계약 테스트, 토큰 없는 요청 401 테스트)은 T-007에서 구현·실행한다. T-001은 그 테스트가 참조할 계약을 남긴다.

## 2. 범위

| 포함 | 제외 (PRD out of scope) |
|------|-------------------------|
| 엑셀 가져오기·내보내기, 사진 텍스트 행 추출, 좌표, 최적화, 완료 후 재계산 | 자체 턴바이턴 길 안내 (카카오내비·티맵에 위임) |
| 교체 가능한 경로·비전·지오코딩 어댑터 | 다중 차량 배차 |
| 모바일 PWA (목록·번호 핀·완료·내비 딥링크) | 시간창 조건 (2차) |
| Bearer 인증 HTTP API, Docker Compose | 앱스토어 네이티브 앱 |
| 보존 기간 후 목록 자동 삭제 | 실제 수혜자 주소·사진 정확도 측정 |

## 3. 구성 요소

```
┌──────────────────┐     Bearer JSON/multipart     ┌─────────────────────┐
│  PWA (모바일)     │◄────────────────────────────►│  HTTP API           │
│  목록·대체 지도   │                               │  인증·업로드·추출    │
│  완료·내비 링크   │                               │  좌표·최적화·완료    │
└────────┬─────────┘                               └──────────┬──────────┘
         │ MapAdapter                                         │
         ▼                                                    ▼
┌──────────────────┐                               ┌─────────────────────┐
│ CoordPlotAdapter │                               │ List Store          │
│ (키 없는 좌표     │                               │ 보존 1일, 자동 삭제  │
│  플롯, Pilot)    │                               └──────────┬──────────┘
└──────────────────┘                                          │
         ▲                                                    ▼
         │                                         ┌─────────────────────┐
┌────────┴─────────┐                               │ Optimizer (OR-Tools)│
│ 카카오내비·티맵   │ 딥링크만, 경로 안내 위임         │ 복귀형·편도형        │
└──────────────────┘                               └──────────┬──────────┘
                                                              │
                    ┌─────────────────────────────────────────┼──────────────────────────┐
                    ▼                                         ▼                          ▼
           ┌─────────────────┐                     ┌─────────────────┐        ┌─────────────────┐
           │ VisionClient    │                     │ GeocodeAdapter  │        │ RouteProvider   │
           │ Pilot=Fake      │                     │ Pilot=Fixture   │        │ Pilot=Fixed     │
           │ 실호출 NOT_RUN  │                     │ 실지오코딩      │        │ 카카오·네이버   │
           └─────────────────┘                     │ NOT_RUN         │        │ 실호출 NOT_RUN  │
                                                   └─────────────────┘        └─────────────────┘
```

| 구성 요소 | 책임 |
|-----------|------|
| **HTTP API** | R-006 연산, Bearer 게이트, OpenAPI 계약 준수 |
| **List Store** | 배달 목록·방문 순서·완료 상태. 기본 보존 1일 후 삭제 (R-007) |
| **Excel I/O** | `.xlsx` 가져오기(빈 칸·열 순서·머리글 공백 허용), 순서·완료 포함 내보내기 |
| **Extractor** | 비전 텍스트에서 이름·주소·전화·메모 행 추출. 전화 `010-XXXX-XXXX` 정규화 |
| **VisionClient** | 교체 가능 인터페이스. Pilot·테스트는 Fake만. 네트워크 0건 |
| **GeocodeAdapter** | 주소를 좌표로. Pilot은 합성 Fixture 조회 |
| **RouteProvider** | 이동시간 행렬. `fixed_matrix` / `kakao` / `naver` |
| **Optimizer** | 총 이동시간 최소 방문 순서. 40곳 2초 이내 |
| **MapAdapter** | 번호 핀. Pilot은 키 없는 좌표 플롯 |
| **PWA** | 모바일 우선, 본문 16px 이상, 주요 버튼 높이 56px 이상 |

## 4. 배달 흐름

1. 운영자 또는 봉사자가 엑셀을 올리거나, 종이 목록 사진(또는 Fixture의 `raw_text`)을 보낸다.
2. 추출 행을 사용자가 확인·수정한다 (`PATCH` 행).
3. 좌표를 붙인다. Pilot은 합성 주소 → Fixture 좌표.
4. 경로 제공자가 이동시간 행렬을 만든다. Pilot은 `fixtures/matrix.json` 고정 행렬.
5. 최적화기가 출발지·도착지·배달지로 방문 순서를 계산한다.
6. PWA가 번호 핀·목록·예상 도착 시각을 보여 준다. 다음 배달지는 카카오내비 또는 티맵 앱으로 넘긴다.
7. 완료를 누르면 그 배달지가 빠지고, **현재 위치 = 방금 완료한 배달지**에서 남은 순서를 다시 계산한다.
8. 모두 완료되면 도착지 안내만 남는다.

복귀형(`round_trip`): 출발지로 돌아온다. 편도형(`one_way`): 마지막 도착지를 지정한다.

## 5. API 표면 (R-006)

| Method | Path | Auth | 역할 |
|--------|------|------|------|
| `GET` | `/health` | 없음 | Compose liveness |
| `POST` | `/v1/lists` | Bearer | JSON 행으로 목록 생성 |
| `GET` | `/v1/lists` | Bearer | 목록 요약 |
| `GET` | `/v1/lists/{list_id}` | Bearer | 목록 상세(행·순서·ETA·완료) |
| `DELETE` | `/v1/lists/{list_id}` | Bearer | 목록 즉시 삭제 |
| `POST` | `/v1/lists/upload` | Bearer | 엑셀 업로드로 목록 생성 |
| `GET` | `/v1/lists/{list_id}/export` | Bearer | 엑셀 내보내기 |
| `POST` | `/v1/lists/extract` | Bearer | 사진 또는 `raw_text`에서 행 추출 후 목록 생성 |
| `PATCH` | `/v1/lists/{list_id}/stops/{stop_id}` | Bearer | 추출 행 확인·수정 |
| `POST` | `/v1/lists/{list_id}/geocode` | Bearer | 좌표 부여 |
| `POST` | `/v1/lists/{list_id}/optimize` | Bearer | 방문 순서·ETA 계산 |
| `POST` | `/v1/lists/{list_id}/stops/{stop_id}/complete` | Bearer | 완료 + 남은 순서 재계산 |

### Authentication Scheme (AC-001)

- OpenAPI: `components.securitySchemes.Authentication` — `type: http`, `scheme: bearer`.
- 헤더: `Authorization: Bearer <token>`.
- 토큰은 환경변수 `API_TOKEN`으로만 받는다. 저장소에 커밋하지 않는다.
- 토큰 없음·불일치 → 모든 `/v1/*`에서 **HTTP 401**.
- `/health`만 공개 (`security: []`). Docker healthcheck용.

## 6. 데이터 모델

배달지 한 행 (Fixture `stops.json`과 맞춤):

| 필드 | 설명 |
|------|------|
| `id` | `DEPOT`, `S001` … 서버 부여 가능 |
| `name`, `address`, `phone`, `memo` | 목록 열. 전화는 저장 시 `010-XXXX-XXXX` |
| `lat`, `lon` | 좌표. 지오코딩 전이면 null |
| `source` | Pilot은 `synthetic` |
| `sequence` | 최적화 후 방문 순번. 미계산이면 null |
| `completed` | 완료 여부 |
| `eta` | 예상 도착 시각 (ISO-8601). 미계산이면 null |

목록:

| 필드 | 설명 |
|------|------|
| `list_id` | 서버 부여 |
| `depot` | 출발지. 기본 `DEPOT` 형태 |
| `end` | 편도형 도착지. 복귀형이면 null |
| `mode` | `round_trip` 또는 `one_way` |
| `stops` | 배달지 (출발지 제외) |
| `route` | 마지막 최적화 결과. 없으면 null |
| `created_at`, `expires_at` | 보존 기한. 기본 생성 후 1일 |
| `current_stop_id` | 재계산 기준 위치. 처음에는 출발지 |

이동시간 행렬: `ids[]`와 `seconds[n][n]`, 단위 초, 대각 0, 비대칭 허용. Fixture `matrix.json`과 동일 형태.

OCR 사례: `raw_text` + 기대 행(`name`, `address`, `phone`, `memo`). Fixture `ocr_cases.json`.

전화번호: Fixture 예약 대역 `010-0000-XXXX`. 실제 번호는 `data_access` 전 사용 금지.

좌표: 대한민국 대략 범위 lat 33.0–38.7, lon 124.5–131.0 (Fixture 검사와 동일).

## 7. 어댑터

### 7.1 RouteProvider (R-004)

```text
RouteProvider
  ├─ matrix(points[]) → TravelTimeMatrix   # 초 단위, 호출마다 계산
  ├─ FixedMatrixProvider     ← Pilot 기본. fixtures/matrix.json 또는 요청에 실린 행렬
  ├─ KakaoMobilityProvider   ← 비상업·무료 쿼터. 키는 KAKAO_MOBILITY_REST_KEY
  └─ NaverDirectionsProvider ← paid_spend 전 실호출 금지
```

| 제공자 | Pilot | 캐시·디스크 저장 | 실호출 |
|--------|-------|------------------|--------|
| fixed_matrix | 기본 | 합성 행렬은 Fixture로만 존재 | 해당 없음 |
| kakao | 계약·녹화 응답 테스트만 | **금지** (약관). 메모리에서만 사용 후 폐기 | **`NOT_RUN`** |
| naver | 계약·녹화 응답 테스트만 | 해당 제공자 정책 | **`NOT_RUN`** (`paid_spend` 전) |

경로 API 키는 환경변수로만 읽는다. 테스트는 공식 문서 형식의 녹화 Fixture만 쓰고 네트워크 호출 0건.

카카오 실사용은 사람이 REST 키를 발급한 뒤에만 연다. 결과는 목록 Store에 행렬로 남기지 않는다. 최적화에 쓴 뒤 프로세스 메모리에서 버린다.

### 7.2 VisionClient (R-002)

```text
VisionClient
  ├─ read(image) → raw_text
  ├─ FakeVisionClient        ← Pilot·테스트 기본. ocr_cases.json / 요청 raw_text
  └─ LiveVisionClient        ← paid_spend 전 비활성
```

- `POST /v1/lists/extract`는 `raw_text`만으로도 동작해야 한다. 사진 없이 Pilot 추출 테스트가 가능해야 한다.
- 이미지가 있고 Live 클라이언트가 꺼져 있으면 `raw_text`가 함께 있을 때만 진행하고, 없으면 503.
- 비전 LLM 실호출·실제 사진 = **`NOT_RUN`**.

### 7.3 GeocodeAdapter (R-006 좌표)

```text
GeocodeAdapter
  ├─ geocode(address) → {lat, lon} | miss
  ├─ FixtureGeocoder         ← Pilot. 합성 주소를 stops.json 좌표에 매핑
  └─ LiveGeocoder            ← 별도 승인 전 비활성
```

이미 `lat`/`lon`이 있는 행은 다시 조회하지 않는다. Pilot 지오코딩 실서비스 호출 = **`NOT_RUN`**.

### 7.4 MapAdapter (R-005)

```text
MapAdapter
  └─ CoordPlotAdapter        ← Pilot 기본. 키 없이 위경도를 평면에 찍고 방문 순번을 붙임
```

상용 지도 SDK 키는 Pilot에 넣지 않는다. 턴바이턴 안내는 앱 밖(카카오내비·티맵 URL)으로만 연다.

## 8. 최적화와 완료 후 재계산 (R-003, R-005)

- 입력: 현재 위치, 남은 미완료 배달지, (선택) 도착지, 이동시간 행렬.
- 목적: 총 이동시간 최소.
- 엔진: OR-Tools. 배달지 8곳 이하 부분집합은 전수 탐색과 같은 비용이어야 한다 (AC-004).
- 배달지 40곳은 2초 이내, 최근접 이웃보다 비용이 크지 않아야 한다 (AC-005).
- 첫 최적화 위치 = 출발지.
- 완료 처리 후 위치 = 방금 완료한 배달지 좌표. 완료된 배달지는 후보에서 제외.
- 남은 배달지가 없으면 `route.remaining`은 비고, 도착지(복귀형이면 출발지) 안내만 남긴다.

ETA: 최적화 시각(또는 요청 `depart_at`)부터 구간 이동시간을 누적한다. 정차 서비스 시간은 Pilot에서 0으로 둔다.

## 9. 엑셀 (R-001)

- 가져오기 열: 이름, 주소, 전화, 메모. 순서·완료는 있으면 읽고 없으면 무시.
- 머리글 공백, 열 순서 차이, 빈 칸을 허용한다.
- 내보내기: 위 열 + 방문 순서 + 완료 여부.
- 내보낸 파일을 다시 가져오면 내용이 같아야 한다 (AC-003, `roundtrip_match_ratio` 1.0).
- 저장소에 `.xlsx`를 Fixture로 두지 않는다 (`.gitignore`). 테스트는 `stops.json`에서 생성한다.

## 10. 화면 제약 (R-005)

- 모바일 우선 한 손 조작.
- 본문 글자 16px 이상.
- 주요 버튼(완료, 내비 열기) 높이 56px 이상.
- 번호 붙은 핀, 목록, 예상 도착 시각, 완료 버튼, 카카오내비·티맵 링크.
- E2E smoke와 독립 리뷰는 T-008. 키 없는 대체 지도 허용.

## 11. 개인정보·보존 (R-007)

| 데이터 | 사용 | 상태 |
|--------|------|------|
| 합성 배달지·행렬·OCR 사례 | read, analyze, store | `SYNTHETIC_ONLY` |
| 실제 수혜자 주소·전화·종이 사진 | read | `PENDING` (`data_access` 전 사용 금지) |
| API 키·Bearer 토큰 | 환경변수 | 커밋 금지 |

- 배달 목록 기본 보존: **1일**. 지나면 자동 삭제. 확인 테스트는 T-009.
- 로그에 주소·전화·토큰을 남기지 않는다.
- 목록은 서버 Store에만 두고, 카카오 경로 원본 응답은 Store에 쓰지 않는다.

## 12. 배포

- 단일 Compose: API + PWA 정적 파일. 컨테이너 프로세스 포트 **8000**.
- 호스트 게시: **8005** (`port_allocation.md`, bind `127.0.0.1`). `.env.example`의 `HOST_PORT=8005`.
- `GET /health`를 Compose healthcheck에 사용.
- 환경변수 (값은 커밋하지 않음): `API_TOKEN`, `HOST_PORT`, `RETENTION_HOURS`(기본 24), `ROUTE_PROVIDER`(기본 `fixed_matrix`), `KAKAO_MOBILITY_REST_KEY`, `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`, `VISION_PROVIDER`(기본 `fake`).
- Pilot 기본값에서 외부 네트워크 호출이 일어나면 안 된다.

## 13. 기술 스케치 (이후 작업)

- Backend: Python HTTP 서비스가 `api/openapi.yaml`을 구현 (T-007).
- 최적화: OR-Tools (T-004).
- 엑셀: openpyxl (T-003).
- 테스트: pytest. 경로·비전은 Fake/녹화 Fixture, 네트워크 0건 (T-005, T-006, T-010).
- Frontend: 같은 프로세스의 모바일 페이지 (T-008).
- Docker: T-009.

## 14. 추적

| PRD | 아키텍처 접점 |
|-----|----------------|
| R-001 / AC-002–003 | Fixture, Excel I/O, upload/export |
| R-002 / AC-007 | VisionClient + extract |
| R-003 / AC-004–005 | Optimizer, optimize, complete 재계산 |
| R-004 / AC-006 | RouteProvider, 카카오 캐시 금지 |
| R-005 / AC-008–009 | PWA, complete, 내비 딥링크 |
| R-006 / AC-001 | OpenAPI, Bearer, 401 |
| R-007 / AC-010 | Compose, `/health`, 보존 1일 |
| R-008 / AC-011–012 | 툴킷 Evidence. 앱 코드 범위 밖 |

## 15. NOT_RUN (명시)

아래는 Pilot에서 실행하지 않으며, 결과를 검증했다고 적지 않는다.

| 항목 | 상태 | 여는 조건 |
|------|------|-----------|
| 카카오모빌리티 실호출 | `NOT_RUN` | 사람이 REST 키 발급 |
| 네이버 Directions 실호출 | `NOT_RUN` | `paid_spend` |
| 비전 LLM 실호출 | `NOT_RUN` | `paid_spend` |
| 실제 종이 목록 사진 | `NOT_RUN` | `data_access` |
| 실제 수혜자 주소·전화 | `NOT_RUN` | `data_access` |
| 실지오코딩 서비스 호출 | `NOT_RUN` | 별도 승인 |
| 봉사자 실사용·실도로 주행 | `NOT_RUN` | 사람이 직접 |
| T-001 시점의 API 계약 테스트·401 테스트 실행 | `NOT_RUN` | T-007 구현 후 |

T-001의 툴킷 검사는 `api/openapi.yaml` YAML 로드뿐이다. 그 검사가 통과해도 AC-001 전체(계약 테스트·401 테스트)를 완료로 보지 않는다.

## 16. 비목표

다중 차량, 시간창, 자체 내비게이션, 네이티브 앱, 실주소 정확도 측정은 이 MVP에 넣지 않는다.
