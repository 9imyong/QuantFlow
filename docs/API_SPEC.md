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

## 모의 주문 예시

```json
{"key":"9f842526-21bd-4d51-9b91-33a1ee1109c1","code":"005930","side":"BUY","quantity":12,"limit":null}
```

새 요청마다 key를 생성하고 응답 유실 시 기존 요청의 키를 보존한다. 클라이언트가 주문을 자동 재전송하지 않는다. 주문 ID는 서버가 별도로 생성한다.

|상태 조회 자료|필드 및 단위|
|---|---|
|mode, halted|MOCK 고정, 계좌 신규 주문 중지 여부|
|cash, available, equity|예수금, 예약액 제외 주문 가능 금액, 보유 평가액 포함 자산 (원)|
|positions[]|code, quantity(주), cost(총 취득원가), value(평가액)|
|market[]|code, name, price, change(등락률 %), bars(90개 고정 샘플)|
|bars[]|time(Unix 초), open, high, low, close, volume|
|orders[].fills[]|price, quantity, created|
|orders[].events[]|status, created|

created는 시간대 포함 ISO 8601이다. 변경 신호는 주문 세부 정보를 포함하지 않으며 수신 직후 및 재접속 시 GET /api/state를 호출한다.

터널 모의 환경에서 HTTPS 보안 쿠키 사용. WebSocket Origin은 설정한 HTTPS 출처만 허용. 로그인 요청 제한 초과 시 프록시에서 429 반환.
