# QuantFlow 구성

브라우저 → Vite 동일 출처 프록시 → Django ASGI (HTTP 및 WebSocket) → PostgreSQL.
단일 배포 단위 안에서 도메인별 Python 모듈로 분리한다. Redis 채널은 커밋 이후 화면 갱신 신호만 전달한다. 재연결 시 HTTP로 원본을 읽는다.

|경계|1단계 책임|확장|
|---|---|---|
|frontend / core|디자인, 화면 / 인증, 설정, 전송|보안 세션 운영|
|accounts / portfolio|기본 계좌 / 잔고 평가|다중 계좌, 원장|
|instruments / market|고정 종목 / 샘플 봉|시세 수집 워커|
|execution / risk / broker|주문 기록과 상태 / 한도 / 가상 체결|한국투자 모의 연동|
|audit / notification|주문 이력 / 변경 신호|외부 알림|
|strategy / simulation|미구현|asyncio 독립 프로세스에서 신호 생성, 공통 주문 서비스 호출|
|backtest / analytics|미구현|별도 큐와 워커, 시점별 성과 계산|
|screener / intelligence|미구현|조건식과 검증된 분석 결과만 전략 입력으로 전달|

워커는 Django 관리 명령으로 분리 배포하고 주문 권한은 execution에 한정한다. 개발 환경에는 실전 어댑터와 활성화 설정을 두지 않는다.
