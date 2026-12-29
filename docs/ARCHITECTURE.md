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
|strategy / simulation|조합 규칙·지수 추세 및 전진 모의|시점별 대상 구성 검증|
|backtest / analytics|일봉 포트폴리오 재생과 실험 이력|기업행사·환율 자료 검증|
|screener / intelligence|미구현|조건식과 검증된 분석 결과만 전략 입력으로 전달|

워커는 Django 관리 명령으로 분리 배포하고 주문 권한은 execution에 한정한다. 개발 환경에는 실전 어댑터와 활성화 설정을 두지 않는다.

## 화면과 개발 환경

React의 App이 세션, 네트워크 상태와 스냅샷을 관리한다. Terminal에서 종목 선택과 계좌를 표시하고 Ticket에서 확인 후 요청한다. Tailwind CSS 색상 변수와 shadcn/ui Button을 공유한다. 국내 상승·매수는 빨강, 하락·매도는 파랑이다. 기본 다크 테마와 로컬 저장되는 라이트 테마를 제공한다. Noto Sans KR은 앱에서 제공한다. Lightweight Charts는 같은 샘플 종목 갱신 시 다시 만들지 않는다.

브라우저는 소켓 종료 후 2.5초 간격으로 재접속하고 30초마다 원본을 조회한다. 세션 검증은 각 API 요청에 적용한다. 소켓은 사용자별 갱신 신호만 받는다. infra의 Dockerfile과 compose.yaml은 로컬 개발 전용이다.

## 터널용 조회 및 모의 환경

[별도 Compose](DEPLOYMENT.md)에서 Nginx가 정적 UI 제공 및 Django API와 WebSocket 프록시 수행. 전용 PostgreSQL 역할과 독립 볼륨 사용.

소유자 세션은 Toss 화면에서 시작. core.toss가 서버 전용 키와 단일 프로세스 토큰 캐시로 조회하고 core.ticks가 최대 두 개의 시세 연결 중계. 현재가 15초, 계좌와 봉 30초 갱신. 터널에서는 별도 모의 화면 전환 없이 core.strategies가 토스 수정주가 일봉으로 모의 성과 계산. 로컬 개발 환경만 Terminal 마운트.

토스 메뉴는 데스크톱 좌측, 모바일 상단에 배치. 종목 검색은 7개 시장 목록을 서버에서 24시간 캐시하며 최초 호출은 시장별 1초 이상 간격으로 수행.

Navigation 공유. 브라우저에 관심 종목, 분할 전략 설정, 화면 설정 저장. Plan은 PostgreSQL에 저장하며 planner는 토스 키 없이 3초마다 도래한 회차 검사. API와 같은 계좌 잠금 및 execution 경로 사용.

종목 검색은 차트의 현재 선택을 유지하며 결과 표시. 시장별 순위는 15초 간격 조회 및 서버 10초 캐시. 거래대금·거래량은 실시간 집계, 상승률·하락률은 1일 집계.

core.manual에서 세션·소유자·HTTPS 확인. execution.manual에서 계좌와 가격·잔고·기존 주문 확인 후 DB에 확정 큐 저장. 커밋 직후 전용 스레드가 한 번만 소비. 재시작 시 미완료 요청은 자동 재생하지 않음.

## 조합 전략과 자동 실행
core.signals는 완결 일봉 신호, core.reviews는 버전·실험·심사, core.history는 일봉과 시장 달력, core.research는 포트폴리오 연구 담당. 웹과 분리된 run_signals live 및 paper는 각자 PostgreSQL 권고 잠금 사용. Redis 잠금과 토큰 캐시로 발급 직렬화. watch_signals에서 심박 감시.

core.performance는 주문 원장의 브로커 주문 ID와 토스 주문 조회 결과를 연결. 동일 실행 내 종목별 평균 매입원가에 매수 비용 포함, 매도 체결액에서 비용과 매도 수량 원가 차감. 보유 평가액 제외.

core.paper는 별도 paper 서비스에서 60초 간격으로 시작 이후 시세만 평가. 실행 버전 일치 시 저장. 실주문 전송 금지.

StrategyDesk는 실제 거래 탭에서 현재 버전의 심사 완료 대상과 실행 상태만 표시. SafetyBar는 실계좌 상단에 상시 표시.

StrategyDesk 모의 탭은 rulesets 모의 상태와 기존 usePlans 상태를 함께 사용. Automation은 고정 샘플 가격 분할 실행 전용으로 유지.

기본 전략 추가 폼은 StrategyLab 내부 상태로 표시. 자동매매 탭 전환과 독립.

Exchange 모달이 열렸을 때 방향별 토스 참고 환율 조회. 입력 금액은 브라우저에서만 처리하고 유효기간 종료 시 환율 갱신.

실계좌 주문 수량 계산은 execution.manual.available을 미리보기와 공유. 계산 시 주문 생성 및 전송 없음.

core.intraday는 정규장 개장 기준으로 당일 1분 종가를 5분 단위로 그룹화. 필요한 연속 봉의 마지막 관측값으로 신호 평가. 약 1분 주기 시세 기반 가격 청산은 별도 처리. 거래 공백 및 갭으로 기준가 체결 보장 없음.

core.protection에서 가격 조건 공유. execution.ledger는 계좌·종목·실행별 체결 대사, execution.managed는 보유분 판정, execution.guards는 조건주문 상태와 승인된 취소, execution.account_limits는 진입 전 계좌 한도 담당. 위험 판단은 risk를 경유. 5분봉은 모의 전용.
