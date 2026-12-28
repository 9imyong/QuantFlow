# 개발 계약

같은 출처의 세션 쿠키 사용. POST는 JSON 및 GET /api/session 에서 받은 csrf 값을 X-CSRFToken 헤더로 전달. 로그인 후 토큰 교체. 경로 끝 슬래시 없음.

|경로|입력|성공|
|---|---|---|
|GET /api/session|없음|user 문자열 또는 null, csrf|
|POST /api/login|username, password|user, csrf|
|POST /api/logout|없음|user null, csrf|
|GET /api/state|없음|mode, cash, available, equity, halted, positions, market, orders|
|POST /api/orders|key UUID, code 문자열, side BUY 또는 SELL, quantity 양의 정수, limit 양의 정수 또는 null|201 주문, 같은 키와 내용 재호출 200|
|POST /api/cancel|id 주문 UUID|200 주문|
|POST /api/halt|halted 불리언|200 halted|
|WS /ws/state|세션, 허용 Origin|변경 시 refresh 문자열|

주문 응답은 id, code, side, quantity, limit, status, reason, created, fills, events 포함. 원화 정수. 형식 오류 400, 인증 및 CSRF 실패 403, 타 계좌 또는 없는 주문 404, 키 충돌 및 취소 불가 409. 리스크 거절은 REJECTED 기록으로 반환. 상태 조회는 최근 50건 및 그 이전의 OPEN, PARTIAL, UNKNOWN 주문 포함.

후속 계약 초안 (미제공) — /api/v1/accounts/{id}/orders 정정 및 대사, /quotes/{code}?interval=1m 시세, /strategies 버전별 설정, /runs 비동기 검증 요청과 작업 ID 조회, /alerts 사용자별 알림. 외부 API 계약은 공식 문서 확인 후 별도 확정.
