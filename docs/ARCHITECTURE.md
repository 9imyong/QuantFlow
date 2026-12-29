# QuantFlow 구성

브라우저 → Vite 동일 출처 프록시 → Django ASGI (HTTP 및 WebSocket) → PostgreSQL.
단일 배포 단위 안에서 도메인별 Python 모듈로 분리한다. Redis 채널은 커밋 이후 화면 갱신 신호만 전달한다. 재연결 시 HTTP로 원본을 읽는다.

|경계|1단계 책임|확장|
|---|---|---|
|frontend / core|디자인, 화면 / 인증, 설정, 전송|보안 세션 운영|
|accounts / portfolio|기본 계좌 / 잔고 평가|다중 계좌, 원장|
|instruments / market|고정 종목 / 샘플 봉|시세 수집 워커|
|execution / risk / broker|주문 기록과 상태 / 한도 / 가상 체결|토스증권 시세 조회 및 자체 모의 체결|
|audit / notification|주문 이력 / 변경 신호|외부 알림|
|strategy / simulation|미구현|asyncio 독립 프로세스에서 신호 생성, 공통 주문 서비스 호출|
|backtest / analytics|미구현|별도 큐와 워커, 시점별 성과 계산|
|screener / intelligence|미구현|조건식과 검증된 분석 결과만 전략 입력으로 전달|

워커는 Django 관리 명령으로 분리 배포하고 주문 권한은 execution에 한정한다. 개발 환경에는 실전 어댑터와 활성화 설정을 두지 않는다.

## 화면과 개발 환경

React의 App이 세션, 네트워크 상태와 스냅샷을 관리한다. Terminal에서 종목 선택과 계좌를 표시하고 Ticket에서 확인 후 요청한다. Tailwind CSS 색상 변수와 shadcn/ui Button을 공유한다. 국내 상승·매수는 빨강, 하락·매도는 파랑이다. 기본 다크 테마와 로컬 저장되는 라이트 테마를 제공한다. Noto Sans KR은 앱에서 제공한다. Lightweight Charts는 같은 샘플 종목 갱신 시 다시 만들지 않는다.

브라우저는 소켓 종료 후 2.5초 간격으로 재접속하고 30초마다 원본을 조회한다. 세션 검증은 각 API 요청에 적용한다. 소켓은 사용자별 갱신 신호만 받는다. infra의 Dockerfile과 compose.yaml은 로컬 개발 전용이다.

## 터널용 모의 환경

[별도 Compose](DEPLOYMENT.md)에서 Nginx가 정적 UI 제공 및 Django API와 WebSocket 프록시 수행. 전용 PostgreSQL 역할과 독립 볼륨 사용.
