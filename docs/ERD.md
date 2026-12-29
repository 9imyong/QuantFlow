# 데이터 관계

```mermaid
erDiagram
 User ||--o| Account : owns
 Account ||--o{ Position : holds
 Account ||--o{ Order : submits
 Order ||--o{ Fill : receives
 Order ||--o{ Event : records
```

- Account 사용자 고유, 현금 원 단위 정수, 긴급 중지 여부. 샘플 전용
- Position 계좌와 코드 복합 고유, 수량 및 총 취득원가 정수
- Order UUID 기본키, 계좌와 요청 키 복합 고유, 코드, 방향, 수량, 지정가(빈 값은 시장가), 상태, 사유, 생성 시각
- Fill 외부 체결 키 고유, 수량, 가격, 시각. 잔량은 주문량에서 체결량 합산 차감
- Event 주문 참조, 상태 및 시각, 순번으로 정렬. 종목 및 봉은 고정 입력

## 후속 단계 설계

2단계에서 사용자별 계좌를 (사용자, 환경, 증권사, 계좌 식별자) 고유로 이관. Instrument(시장, 코드) → Bar(종목, 주기, 시각)와 Quote(종목, 수신 시각), 계좌 → Ledger(거래 유형, 금액, 체결 참조), 주문 → BrokerReceipt(외부 주문번호, 대사 시각).
3단계 Strategy → Version(설정, 번호) → Allocation(계좌, 한도) → Order. 4단계 Run(버전, 기간, 비용, 데이터 버전) → EquityPoint(시각, 자산). 5단계 사용자 → Filter, Alert 및 종목 → Article → Analysis(모델, 출력, 검증 상태).

Account 1:N Plan 1:N Order. 수동 주문은 plan_id가 NULL. Plan에 종목, 방향, 수량, 간격, 회차, 완료 수, 상태와 다음 시각 저장.

User 1:N StrategyTrial. 입력값, 종목, 평가 기간, 전략별 수익률 경로와 최대 낙폭, 종료일 기준 신호 저장. 사용자·종목별 채택 레코드는 최대 한 개.

User 1:N ManualOrder. 모의 주문과 분리된 UUID, 계좌 식별자와 끝 네 자리, 종목, 방향, 수량, 지정가, 통화, 상태, 증권사 접수 식별자 저장.

## 조합 전략과 자동 실행
RuleSet은 사용자별 버전·규칙·대상·테스트 저장. AutoRun은 승인 당시 전략 버전, 규칙, 대상, 계좌, 한도, 만료 및 누적 사용액 저장. ManualOrder.run 및 signal_date는 수동 주문에서 NULL. 자동 주문은 계좌·종목·거래일 고유.

RuleSet.paper JSON은 최근 모의 시작·종료 시각, 실행 상태, 종목, 현금·가상 수량, 손익과 마지막 시세 시각 저장. 기존 tests는 백테스트 결과 유지.

AutoRun.peaks에 매수 주문별 관측 고점 저장. ManualOrder.purpose 기본 SIGNAL. 계좌·종목·거래일·목적 고유 제약. TAKE는 익절, EXIT는 손절 또는 추적 매도.

## 연구와 실계좌 보호
- RuleSet 1:N StrategyVersion 1:N Experiment. revision은 화면 동시성 검사, version은 저장한 규칙 버전. 실험별 정책·대상·자료 해시·평가·심사 증거 보존.
- DailyBar는 시장·종목·거래일·출처·수정 여부별 고유. TradingDay는 휴장일 포함. AccountRisk는 계좌별 관측 최고 평가액.
- AutoRun.review는 과거 실행에서 비어 있음. paused 및 protection_until로 일반 신호와 보호 권한 분리. ProtectiveOrder는 실행·종목별 미종료 1건. 수정 전후 ID 이력 보존.
- ManualOrder 1:N BrokerEvent. 보고된 누적 체결량을 중복 가산하지 않음. 발동된 NATIVE와 수동 주문은 signal_date 없음. Monitor는 워커별 심박과 실행별 경고 기록.
