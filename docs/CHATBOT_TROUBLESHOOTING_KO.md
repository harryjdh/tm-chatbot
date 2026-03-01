# TAMA Chatbot 트러블슈팅 기록 (KO)

## 1) 문서 목적
- 챗봇 개발/통합 과정에서 발생한 이슈를 한 곳에 기록한다.
- 같은 장애 재발 시 빠르게 원인 파악 및 복구하기 위한 운영 레퍼런스로 사용한다.
- 범위: `tm-backend` 기준 챗봇/RAG/도구(tool)/인프라 연동 이슈.

## 2) 핵심 요약
- 가장 많이 발생한 축은 `환경 불일치(로컬 vs 서버 vs 다른 레포)`였다.
- 다음으로 `인증/권한(AWS, Cognito, DB)`과 `출력 포맷(Markdown)` 이슈가 빈번했다.
- 품질 이슈는 대부분 `후처리 정규화` + `도구 입력/결과 필터` 강화로 해결됐다.

---

## 3) 카테고리별 트러블슈팅

## A. 레포/브랜치/작업 경로 불일치

### A-1. 수정했는데 화면에 반영되지 않음
- 증상:
  - 코드 수정 후에도 챗봇 응답이 이전 문구로 계속 표시됨.
- 원인:
  - `tama-chatbot`와 `tm-backend`를 혼용해 수정.
  - 실제 실행/배포 기준 레포는 `tm-backend`.
- 조치:
  - 작업 표준 레포를 `tm-backend`로 고정.
  - 같은 파일을 두 레포에서 중복 수정하지 않도록 정리.
- 재발방지:
  - 작업 시작 시 `git rev-parse --show-toplevel`로 루트 확인.
  - 문서에 “코드 기준=tm-backend” 명시.

### A-2. push/rebase 충돌
- 증상:
  - `hotfix/chatbot` push 시 `fetch first` 거절.
- 원인:
  - 원격 브랜치가 로컬보다 앞선 상태.
- 조치:
  - `git pull --rebase origin hotfix/chatbot` 후 재푸시.
- 재발방지:
  - push 전 `git status`, `git log --oneline -n 5`, `git remote show origin` 확인.

---

## B. 개발 환경/의존성 문제

### B-1. `git` 명령 자체가 안 잡힘
- 증상:
  - PowerShell에서 `git` 인식 실패.
- 원인:
  - PATH 미설정/세션 문제.
- 조치:
  - Git 설치 확인 후 절대 경로(`C:\\Program Files\\Git\\cmd\\git.exe`)로 실행.
- 재발방지:
  - 새 터미널에서 `git --version` 선확인.

### B-2. Django 실행 시 모듈 누락
- 증상:
  - `ModuleNotFoundError: corsheaders`
  - `ModuleNotFoundError: jose`
  - `ModuleNotFoundError: requests`
  - `ModuleNotFoundError: celery`
  - `ModuleNotFoundError: pgvector`
- 원인:
  - 환경별 패키지 설치 누락/requirements 불일치.
- 조치:
  - requirements 반영 및 CI 환경에도 동일 설치.
- 재발방지:
  - 로컬/CI 공통 설치 스텝 강제.
  - `python -m py_compile`, `python manage.py check`, 테스트 파이프라인 선검증.

### B-3. Python 3.13 + psycopg2 wheel 빌드 실패
- 증상:
  - `Failed to build psycopg2-binary`.
- 원인:
  - 플랫폼/버전 조합에서 바이너리 휠 부재 또는 빌드 도구 미비.
- 조치:
  - 가능한 버전 조합 사용, 필요 시 빌드 툴체인 설치.
- 재발방지:
  - 팀 표준 Python 버전 고정 및 이미지화.

---

## C. PostgreSQL/pgvector/마이그레이션

### C-1. DB 인증 실패
- 증상:
  - `password authentication failed` (localhost 5432).
- 원인:
  - `.env` DB 계정/비밀번호 불일치.
- 조치:
  - 정확한 계정/비밀번호로 수정, 연결 재확인.
- 재발방지:
  - 접속 전 `psql`로 독립 검증 후 Django 기동.

### C-2. Windows PostgreSQL 서비스 기동/재시작 실패
- 증상:
  - `Restart-Service ... StartServiceFailed` 등.
- 원인:
  - 권한/서비스 상태/설정 문제.
- 조치:
  - 관리자 권한으로 서비스 상태 점검 후 재기동.
- 재발방지:
  - 운영 절차서에 서비스 점검 순서 명시.

### C-3. `vector.dll` 로드 실패
- 증상:
  - `OperationalError: ... vector.dll ... module could not be found`.
- 원인:
  - PostgreSQL 버전과 pgvector 바이너리 호환 불일치.
- 조치:
  - 호환 바이너리 재설치 또는 소스 재빌드 후 확장 재생성.
- 재발방지:
  - DB 엔진 버전 업그레이드 시 pgvector 호환성 체크리스트 적용.

### C-4. 마이그레이션 이력 불일치
- 증상:
  - `InconsistentMigrationHistory` (예: quests가 accounts보다 먼저 적용).
- 원인:
  - 기존 DB 상태와 현재 마이그레이션 그래프 불일치.
- 조치:
  - migration 히스토리 정렬/재적용, 환경별 DB 상태 정리.
- 재발방지:
  - 공유 DB에서 임의 migration 조작 금지, 브랜치 병합 전 migration 검증.

### C-5. 테이블명 혼동 (`docs_*` vs `documents/doc_chunks/ingest_jobs`)
- 증상:
  - `relation ... does not exist`.
- 원인:
  - 실제 모델 `db_table`명과 조회 SQL 불일치.
- 조치:
  - 실 테이블명 기준으로 조회 쿼리 수정.
- 재발방지:
  - 운영 쿼리는 ERD/스키마 문서 기준으로 작성.

---

## D. 인증(Cognito)/API 호출 문제

### D-1. `자격 인증 데이터가 제공되지 않았습니다`
- 증상:
  - 챗봇 API 401.
- 원인:
  - 프론트에서 Bearer 토큰 미전달/로그인 미완료.
- 조치:
  - 로그인 후 access token을 헤더에 주입하도록 프론트 인터셉터 확인.
- 재발방지:
  - 로컬 테스트용 인증 절차 문서화.

### D-2. Cognito 우회 임시 설정 혼선
- 증상:
  - 임시 우회 상태가 브랜치에 남거나 반대로 기대와 다르게 동작.
- 원인:
  - 임시 설정 on/off 관리 미흡.
- 조치:
  - 우회 옵션 명확히 분리하고 필요 시 롤백 커밋.
- 재발방지:
  - “임시 우회 금지/허용” 브랜치 정책 명시.

---

## E. AWS 권한/접속/S3 ingest

### E-1. S3 ingest 시 `Unable to locate credentials`
- 증상:
  - S3 문서 ingest 실패.
- 원인:
  - 실행 컨텍스트(AWS 자격증명/역할) 미주입.
- 조치:
  - EC2/EKS 역할 또는 세션 자격증명 확인 후 재실행.
- 재발방지:
  - 배포 런타임 IAM role 정책 점검:
  - `s3:GetObject` 대상 버킷/프리픽스
  - Bedrock invoke 권한

### E-2. CloudShell/RDS 접속 혼선
- 증상:
  - CloudShell에서 명령 실행은 되지만 DB 접근/경로 추적 혼선.
- 원인:
  - 접속 위치(노드/컨테이너/호스트)와 네트워크 경로 이해 부족.
- 조치:
  - 실행 주체(EC2/EKS Pod/CloudShell) 구분 후 각 경로별 접속.
- 재발방지:
  - 운영 접속 플로우를 문서로 표준화.

### E-3. Bedrock 연결 실패/Mock 혼선
- 증상:
  - 실제 Bedrock 대신 mock 응답.
  - LangChain Bedrock 초기화 오류(ARN/provider 문제).
- 원인:
  - `MOCK_BEDROCK`/모델 ID/프로바이더 설정 부정합.
- 조치:
  - Bedrock 환경변수 정합성 확보 및 runtime 체크.
- 재발방지:
  - 시작 시 설정 출력 로그(모크 여부/모델/리전) 표준화.

---

## F. RAG/데이터/시드 운영

### F-1. 로컬 seed 경로 혼동 (`s3://local-seed/...`)
- 증상:
  - 해당 URI가 실제 어디인지 혼란.
- 원인:
  - 논리 URI와 실제 파일 저장 위치가 분리됨.
- 조치:
  - 로컬 파일 생성 or 실제 S3 업로드로 일원화.
- 재발방지:
  - seed 소스 정책 확정:
  - 개발: 로컬 파일
  - 운영: S3 canonical path

### F-2. 운영 배포 후 답변 품질 차이
- 증상:
  - 로컬 대비 운영 답변 근거/품질 저하.
- 원인:
  - 운영 RDS에 RAG 문서/chunk 미적재.
- 조치:
  - 배포 직후 ingest bootstrap 수행.
- 재발방지:
  - CD 파이프라인에 “RAG bootstrap step(멱등)” 포함.

---

## G. 출력 품질/포맷/브랜딩

### G-1. Markdown 리스트 깨짐/들여쓰기 문제
- 증상:
  - 모바일 UI에서 번호/불릿 혼합으로 가독성 저하.
- 원인:
  - 중첩 리스트(`1.` 아래 `-`) 사용.
- 조치:
  - 단일 레벨 리스트로 통일.
  - 후처리 평탄화 로직 추가.
- 재발방지:
  - 텍스트 템플릿 작성 규칙: 중첩 리스트 금지.

### G-2. 모델 출력에 raw JSON/코드펜스 노출
- 증상:
  - ` ```json {"reply": ...}` 형태가 사용자 메시지에 그대로 노출.
- 원인:
  - LLM 출력 정규화 미흡.
- 조치:
  - 응답 정규화 단계에서 코드펜스/JSON wrapper 제거.
- 재발방지:
  - LLM 출력 스키마 강제 + 후처리 정규식 유지.

### G-3. 브랜드 표기 불일치 (`damacoach`/`tamacoach`)
- 증상:
  - 챗봇 자기소개/출력 텍스트에 오표기.
- 원인:
  - 과거 시드/프롬프트/후처리 잔존.
- 조치:
  - 텍스트 정규화 규칙 및 프롬프트 업데이트.
- 재발방지:
  - 브랜드 표기 snapshot 테스트 추가 권장.

### G-4. 과도한 부정 문구
- 증상:
  - “전문 서비스가 아니다”류 문구가 과다 노출.
- 원인:
  - 안전 문구/거절 문구 우선순위가 높음.
- 조치:
  - 부정 문구 필터링 및 대안 제시 중심으로 수정.
- 재발방지:
  - 응답 가이드라인에 금지 표현 리스트 유지.

---

## H. 쇼핑 추천 품질 문제 (핵심)

### H-1. 브랜드/상품명 오분류
- 증상:
  - `브랜드=여자`, `상품명=무신사` 등 비정상 분리.
- 원인:
  - 타이틀 단순 split 파싱 + 에디토리얼 결과 혼입.
- 조치:
  - known brand 우선 파싱.
  - generic 토큰(여자/남자/코디/스타일 등) 브랜드 후보 제외.
  - 상품 URL 패턴 필터링.
  - 파싱 실패 시 `브랜드=무신사`로 안전 보정.
- 재발방지:
  - 파서 단위 테스트 강화(현재 추가됨).

### H-2. “상품 후보”가 실제 상품이 아닌 코디/기획 페이지
- 증상:
  - 클릭 시 상세 상품 대신 검색/콘텐츠 페이지 이동.
- 원인:
  - 웹검색 품질 제약 + URL 필터 약함.
- 조치:
  - `site:musinsa.com/products` 우선 검색.
  - `/products/`, `/app/goods/`, `/goods/` 경로 필터 적용.
- 재발방지:
  - 도메인별 URL 규칙 화이트리스트 유지.

---

## I. 음악 추천 UX 문제

### I-1. Apple Music 노출
- 증상:
  - 요구사항은 YouTube Music 우선인데 Apple Music 링크 노출.
- 원인:
  - 액션 링크/카탈로그 fallback에 Apple Music 항목 잔존.
- 조치:
  - Apple Music 링크 제거.
  - iTunes 메타데이터 사용 시에도 링크는 YouTube Music 검색으로 변환.
- 재발방지:
  - 플랫폼 우선순위 정책(`YT Music > Spotify > Melon`) 문서화.

---

## J. CI/CD 및 운영 배포

### J-1. 파이프라인 실패 (`pgvector`, `celery` 모듈 누락)
- 증상:
  - GitLab build/test 단계 import 오류.
- 원인:
  - CI 의존성 설치 누락.
- 조치:
  - requirements/설치 스텝 정비.
- 재발방지:
  - 필수 모듈 smoke import 테스트 추가 권장.

### J-2. 환경변수 미주입으로 DB localhost 연결 시도
- 증상:
  - 컨테이너에서 `localhost:5432 connection refused`.
- 원인:
  - 런타임 환경변수(Secrets) 미주입.
- 조치:
  - 배포 환경에서 DB host/credential 주입 확인.
- 재발방지:
  - 배포 전 환경변수 점검 체크리스트 사용.

---

## 4) 공통 재발방지 체크리스트
- 실행 레포 확인: `tm-backend` 고정.
- 배포 전:
  - 마이그레이션 상태
  - Bedrock/웹검색 키/DB 접속 변수
  - RAG ingest 여부
- 응답 품질:
  - 중첩 리스트 금지
  - 브랜드/상품명 파서 검증
  - 부정 문구 과다 노출 여부
- 테스트:
  - 챗봇 관련 테스트 스위트 상시 통과 유지

## 5) 빠른 진단 명령 모음
- 테스트:
  - `python manage.py test apps.chat.tests --verbosity 1`
- 특정 영역:
  - `python manage.py test apps.chat.tests.test_shopping_agent --verbosity 1`
  - `python manage.py test apps.chat.tests.test_action_tools apps.chat.tests.test_catalog_search --verbosity 1`
- 문법 검증:
  - `python -m py_compile apps/chat/services.py apps/chat/agents/shopping_agent.py`

## 6) 후속 개선(권장)
- 상품 상세 품질 향상을 위해 벤더 API(무신사 제휴 API 등) 도입 검토
- “상품 후보 점수(신뢰도)”를 내부적으로 계산해 저품질 후보 자동 제외
- 챗봇 응답 스냅샷 테스트(모바일 markdown 렌더 결과) 추가

