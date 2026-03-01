# front-org API 연동 수정 내역 (frontend + backend-api-integration 기준)

작성일: 2026-02-14

## 배경
`front-org`는 `frontend`의 포크 작업 폴더이며, 백엔드 연동 기준은 아래 문서를 따름.

- 기준 문서: `backend/docs/backend-api-integration.md`
- 기준 구현: `frontend/src/services/*`, `frontend/src/stores/authStore.ts`, `frontend/src/main.ts`, `frontend/vite.config.ts`

## 문제 요약
`front-org`에서 네트워크/API 연동 관련 설정이 기준과 달랐음.

1. `VITE_API_BASE` fallback이 `https://damacorch-api.page.place`로 하드코딩됨
2. `VITE_DUMMY_ACCESS_TOKEN` 기반 초기 부트스트랩 로직 누락
3. `authStore.ensureAuth` 내 더미 토큰 분기 로직 누락
4. Vite 개발 프록시(`/api -> http://localhost:8000`) 누락
5. HomeView의 캐릭터 이미지 URL 조합용 API base fallback도 기준과 불일치

## 적용한 수정 사항

### 1) API Base fallback 정렬 (`http://localhost:8000`)
다음 파일의 fallback 값을 기준 구현과 동일하게 수정함.

- `front-org/src/services/authService.ts`
- `front-org/src/services/questApi.ts`
- `front-org/src/services/analysisApi.ts`
- `front-org/src/services/psyTestApi.ts`
- `front-org/src/services/selfCheckApi.ts`
- `front-org/src/views/HomeView.vue` (캐릭터 이미지 URL 정규화용)

변경 전 예시:
- `const API_BASE = import.meta.env.VITE_API_BASE || 'https://damacorch-api.page.place';`

변경 후:
- `const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000';`

### 2) 더미 토큰 부트스트랩 추가 (`front-org/src/main.ts`)
기준 구현과 동일하게 `VITE_DUMMY_ACCESS_TOKEN`이 존재하고 `auth.accessToken`이 비어있을 때,
아래 localStorage 초기화를 수행하도록 추가함.

- `auth.accessToken`
- `auth.isLoggedIn`

### 3) `ensureAuth` 더미 토큰 분기 추가 (`front-org/src/stores/authStore.ts`)
기준 구현과 동일하게 다음 로직을 추가함.

- `VITE_DUMMY_ACCESS_TOKEN` 존재 + `this.accessToken` 존재 시 즉시 로그인 상태 처리
- 토큰이 `dummy-` 접두어면 이메일 추출 반영
- `auth.isLoggedIn` 저장
- `this.isReady = true` 후 `true` 반환

### 4) Vite dev proxy 추가 (`front-org/vite.config.ts`)
기준 문서/구현과 동일하게 개발 프록시를 추가함.

```ts
server: {
  proxy: {
    '/api': {
      target: 'http://localhost:8000',
      changeOrigin: true,
    },
  },
},
```

## 검토 메모
- `Authorization: Bearer <accessToken>` 헤더 처리 패턴은 기존에도 기준과 일치했음.
- localStorage 키(`auth.isLoggedIn`, `auth.user`, `auth.accessToken`, `auth.refreshToken`)도 기존 구조 유지.
- `src` 기준으로 `damacorch-api.page.place` 하드코딩은 제거됨.

## 영향 범위
- 개발 환경에서 `/api` 요청이 Vite 프록시를 통해 `localhost:8000`으로 전달됨.
- `VITE_API_BASE` 미설정 시에도 기준 동작(로컬 백엔드 연결)으로 일관됨.
- 더미 토큰 기반 테스트 흐름이 `frontend`와 동일해짐.
