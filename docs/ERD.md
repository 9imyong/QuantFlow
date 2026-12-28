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
