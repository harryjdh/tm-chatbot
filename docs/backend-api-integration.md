# Frontend 2 Backend API c4
guided by code in `src/services/*`, `src/stores/authStore.ts`, `vite.config.ts`.

## 1) Base URL / c4d9dcc0 (Vite env)

- **Primary base URL env**
  - `VITE_API_BASE`
    - Used by:
      - `src/services/authService.ts`
      - `src/services/questApi.ts`
      - `src/services/analysisApi.ts`
      - `src/services/psyTestApi.ts`
      - `src/services/selfCheckApi.ts`
    - Fallback: `http://localhost:8000`

- **Secondary base URL env (YouTube sync only)**
  - `VITE_API_BASE_URL`
    - Used by: `src/services/youtubeSyncService.ts`
    - Behavior: trailing slash is removed via `.replace(/\/$/, '')`
    - If missing, the request URL becomes a relative path (e.g. `/api/youtube/profile`) and will rely on dev proxy / same-origin.

- **Dummy auth token env (dev/test helper)**
  - `VITE_DUMMY_ACCESS_TOKEN`
    - Used by:
      - `src/main.ts`
      - `src/stores/authStore.ts`
    - When set, the app auto-populates localStorage auth state for easier testing.

## 2) Dev proxy (API c4d9dcc0 bc4dc)

- Config: `vite.config.ts`
- Proxy rule:
  - Path prefix: `/api`
  - Target: `http://localhost:8000`
  - `changeOrigin: true`

### Practical meaning

- In development (`npm run dev`), calls like `fetch('/api/...')` or `fetch('http://localhost:5173/api/...')` are proxied to backend.
- If services use an explicit base URL (e.g. `VITE_API_BASE=http://localhost:8000`), the proxy is not needed for those calls.

## 3) Auth / Token handling

### 3.1 Token storage

- Storage mechanism: `localStorage` via `src/utils/storage.ts` (`saveToStorage`, `loadFromStorage`)
- Keys used (`src/stores/authStore.ts`):
  - `auth.isLoggedIn` (boolean)
  - `auth.user` (user profile JSON)
  - `auth.accessToken` (string)
  - `auth.refreshToken` (string)

### 3.2 Login / logout / session restore

- Login flow (`src/stores/authStore.ts` + `src/services/authService.ts`)
  - `POST /api/auth/login`
  - Response shape includes:
    - `accessToken`
    - `refreshToken`
    - `user` (id/email/name)
  - Tokens are persisted to localStorage.

- Logout flow
  - `POST /api/auth/logout`
  - Header:
    - `Authorization: Bearer <accessToken>` (only if token exists)
  - Regardless of API success/failure, auth state is cleared locally.

- App startup / refresh restore (`ensureAuth`)
  - Loads tokens/user/isLoggedIn from localStorage.
  - If `accessToken` exists, calls:
    - `GET /api/auth/me` with `Authorization: Bearer <accessToken>`
  - If `me` fails, tokens are cleared.

### 3.3 Using the access token in API calls

- Pattern used in most backend API modules (`src/services/*Api.ts`):
  - Each module defines `type RequestOptions = { accessToken?: string }`
  - If `options.accessToken` exists, it sets:
    - `Authorization: Bearer <accessToken>`

- Call sites typically pass `useAuthStore().accessToken` (e.g. `src/stores/questStore.ts`).

### 3.4 Refresh token

- `refreshToken` is stored in localStorage but (as of current code) **no automatic refresh endpoint call** is implemented on the frontend.
  - If you need refresh rotation, youc6 likely add:
    - a refresh API in `authService`
    - a centralized request wrapper / interceptor layer

## 4) Request headers & payload conventions

### 4.1 Common headers

- JSON requests set:
  - `Content-Type: application/json`
- Authenticated requests add:
  - `Authorization: Bearer <accessToken>`

### 4.2 Transport

- Most backend calls use `fetch` (not axios):
  - `authService.ts`, `questApi.ts`, `analysisApi.ts`, `psyTestApi.ts`, `selfCheckApi.ts`
- Exception:
  - `youtubeSyncService.ts` uses `axios.post`.

### 4.3 Error handling

- `fetch` wrappers follow this convention:
  - If `!res.ok`:
    - read `await res.text()` and throw `new Error(message || \`Request failed: ${res.status}\`)`
  - `questApi.ts` special-case:
    - if status `204`, returns `{}` as the response.

## 5) CORS considerations (Frontend-side expectations)

- During development:
  - If you call backend through Vite proxy (`/api`), the browser sees same-origin (`localhost:5173`) and **CORS is effectively avoided**.
  - If you call backend directly via `VITE_API_BASE=http://localhost:8000`, the browser will perform CORS checks.

- Production / deployed frontend:
  - Backend must allow the deployed frontend origin in CORS policy.
  - Because requests include `Authorization` header, preflight (OPTIONS) will occur unless same-origin.
  - Backend should allow at least:
    - `Access-Control-Allow-Origin: <frontend-origin>`
    - `Access-Control-Allow-Headers: Content-Type, Authorization`
    - `Access-Control-Allow-Methods: GET, POST, PATCH, ...`

## 6) Backend endpoints used from frontend

- Auth (`src/services/authService.ts`)
  - `POST /api/auth/signup`
  - `POST /api/auth/login`
  - `POST /api/auth/logout`
  - `GET /api/auth/me`

- Home/Quest (`src/services/questApi.ts`)
  - `GET /api/home`
  - `GET /api/quests?date=YYYY-MM-DD` (optional)
  - `PATCH /api/quests/:userQuestId` (body: `{ status }`)
  - `PATCH /api/quests/bulk-status` (body: `{ userQuestIds, status }`)
  - `GET /api/quest-history?date=...`
  - `GET /api/quest-history/summary?year=...&month=...`

- Analysis (`src/services/analysisApi.ts`)
  - `GET /api/analysis-results/:id`
  - `GET /api/users/:userId/analysis-results?page=...&pageSize=...`
  - `POST /api/analysis-results`

- Psy test (`src/services/psyTestApi.ts`)
  - `GET /api/psy-test/questions`
  - `POST /api/psy-test/submit`

- Self check (`src/services/selfCheckApi.ts`)
  - `GET /api/self-check`
  - `POST /api/self-check/submit`

- YouTube profile sync (`src/services/youtubeSyncService.ts`)
  - `POST /api/youtube/profile` (JSON body)

## 7) Notes / current limitations

- There is no single, centralized API client; each `*Api.ts` has its own small request helper.
- There is no retry / refresh token rotation / global 401 handler implemented.
- `VITE_API_BASE` and `VITE_API_BASE_URL` are both present; ideally you standardize to one env name for backend base URL to reduce misconfiguration risk.
