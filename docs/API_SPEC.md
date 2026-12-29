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

## 토스 조회 전용

세션 응답의 toss는 소유자 조회 허용 여부. 아래 경로는 해당 세션에서만 사용. HTTP 응답 저장 금지. 외부 조회 실패 503.
- GET /api/toss/portfolio?index=0 — accounts 개수, items, value와 profit (krw, usd), cash (KRW, USD 현금 매수 가능액, 조회 실패 시 null). 계좌번호 미전송
- GET /api/toss/quote?symbol=005930 — lastPrice, currency, timestamp, symbol
- GET /api/toss/chart?symbol=005930 — 최근 1분봉 최대 120개
- WS /ws/toss/005930 — 구독 승인 ready 후 price와 timestamp 전달
- GET /api/toss/stock?symbol=AAPL — 종목명, 코드, 시장
- GET /api/toss/search?q=삼성전자 — 종목명 및 코드 일치도 순 최대 20건(items), 미조회 시장(missing)

GET /api/toss/book 및 /api/toss/trades — symbol 기준 호가와 최근 체결. GET /api/toss/history — index 계좌 선택, section은 TRADES, OPEN 또는 CLOSED. 매매와 종료 주문 최대 100건.
GET /api/mock/plans — 활성 전략, 최근 종료 10건, 최근 주문 로그 20건. POST 같은 경로에 code, side, quantity, rounds, interval(분 단위 1·5·15·60) 전달 시 시작. stop에 전략 ID 또는 all 전달 시 중지.

GET /api/toss/ranking?country=KR&sort=amount — KR 또는 US, amount·volume·up·down 지원. rankedAt 및 이름을 보강한 rankings 최대 10건. 미집계 시 빈 목록.

소유자 전용 /api/strategies — GET selected, recent(최근 10건). POST symbol, days(30/60/120), period(5/10/20/40), target, loss, fee(퍼센트)로 테스트. POST id, adopted(trend/breakout/reversion 또는 해제 시 빈 문자열)로 선택 변경. 기준 미달 409.

GET /api/manual-orders — 소유자의 최근 전송 기록 10건. POST index, suffix, symbol, side, quantity, price로 60초 미리보기 생성. 같은 세션의 confirm(UUID), password, live=true로만 확정. 202는 대기열 등록 의미. session.manual은 수동 주문 가능 여부, portfolio.suffix는 계좌번호 끝 네 자리.

## 조합 전략과 자동 실행
HTTPS 소유자 전용 /api/rulesets. GET은 strategies, liveAvailable, worker, unknown, outstanding 반환. CSRF 보호 POST는 create, edit, archive, test, stopTest, backtest, register, validate, enable, pause, stop, stopAll, reconcile 지원. create·stopAll·reconcile 외에는 id 및 revision 필수. 충돌 409.

GET /api/rulesets?performance=<실행 ID>는 소유자 실행의 체결 조회 전용. 통화별 gains 금액 문자열 또는 합산 불가 사유 message 반환.

test는 서버 시각부터 수익률 0%에서 모의 시작. stopTest는 평가 고정. backtest는 참고용 단기 결과이며 enable 자격 없음.


통합 모의 화면은 /api/rulesets 및 /api/mock/plans 기존 계약 유지. 전략별 가상 자금 및 상태 합산 없음.

기본 전략 비교는 전략 관리 화면에서 기존 /api/strategies 계약 사용.

GET /api/toss/exchange-rate?from=KRW 또는 USD. 소유자 전용. 수령 통화 1단위의 지불 통화 가격 rate, validFrom, validUntil 반환. 환전 요청 미지원.

HTTPS 소유자 CSRF 보호 POST /api/manual-orders/size. index, suffix, symbol, side, currency, price, percent 입력. capacity, quantity, total 반환. 주문 미리보기 및 확인과 독립.

rules.interval은 1d(기본) 또는 5m. 5m은 test 최대 5종목, backtest 및 enable 요청 409. paper.interval에 실행 주기 저장.

rules.risk 선택 객체 필드 stop·take·trail(양의 퍼센트 또는 0), fraction·cap(1~100%), cooldown(0~43200분). 위험 관리 실행 승인 시 BOTH와 riskConfirmed=true 필수. paper.weight는 종목당 초기 원금 비중. 수동·자동 주문 내역의 purpose는 SIGNAL·TAKE·EXIT.

## 실험과 보호 권한
- GET /api/rulesets?safety=1은 active, protectedCount, outstanding, unknown, worker, alerts 반환. stopAll 전송 시 같은 쿼리 지원. 이미 접수된 토스 주문은 유지.
- rules.model은 custom 또는 trend. register 요청은 symbols와 policy 필요. policy는 market(KR/US), model(custom/trend/volatility/atr/momentum), hypothesis, start, end, capital, minTrades, maxDrawdown, minExcess, slippage, tax, participation 포함. 날짜는 ISO, 비율은 % 단위.
- validate 요청은 experiment ID 필요. 데이터 대기 중인 실험만 재평가 가능. experiments 목록에 등록 기준·상태·결과, cumulative에 실현 손익 및 매도 원가 대비 수익률 제공.
- enable은 experiment, symbols, password, confirmed, riskConfirmed, replaceConfirmed, limits, accountRisk 필수. 세 동의는 true. limits는 index, suffix, side=BOTH, quantity, duration(1~30일), KRW, USD, protectionEnd(시장 현지 날짜). accountRisk는 exposure와 dailyLoss(원), drawdown(%), consecutive, positions.
- pause는 신규 신호 중지 후 가격 보호만 유지. stop은 해당 실행의 모든 신규 전송 중지. run.protectionUntil, paused, guards, rationale로 종목별 상태 제공.
- reconcile은 order(UUID), reference(토스 주문번호), confirmed, password로 미확인 일반 주문 연결. 일치하지 않으면 409. NATIVE는 이미 발동한 조건주문 연결 기록.

### 연구 결과 확장
연구 전용 모델 regime과 wilder를 지원한다. holdout.curve는 월별로 전략과 기준 자산의 경로를 제공한다. 과거 실험에는 curve가 없을 수 있다. 모의 성과 분석은 20개 관측값 확보 후 회귀 기울기와 고점 대비 하락을 함께 확인한다.
