# QuantFlow

터널 환경은 소유자 로그인 시 토스증권 실계좌 조회 화면으로 시작한다. 자동매매에서 선택 종목의 토스 일봉으로 전략을 비교하고, 기준을 통과한 전략을 직접 채택한다. 전략 관리에서 결과를 확인하거나 재검증·해제한다. 채택과 주문 실행은 분리되어 있다. 아래 로컬 개발 환경은 샘플 전용이며 모든 주문은 모의 체결이다.

## 실행

Ubuntu, Python 3, Docker Compose가 필요하다. 프로젝트 루트에서 실행한다.

```sh
sh infra/init.sh
docker compose up -d --build
docker compose exec api python src/manage.py shell -c 'from django.contrib.auth.models import User; from getpass import getpass; User.objects.create_user(input("사용자 이름 > "),password=getpass("개발용 비밀번호 > "))'
```

첫 명령은 .env가 없을 때 한 번만 사용한다. 마지막 명령은 첫 사용자 등록용이며 API 기동과 DB 초기화 후 실행한다. [개발 화면](http://127.0.0.1:5173)에서 직접 등록한 계정으로 로그인한다. 증권사 키는 필요 없다.

## 확인 순서

1. 대시보드의 총 평가자산 13,629,000원과 MOCK 표시 확인
2. 삼성전자 거래하기에서 시장가 12주 매수 후 확인창에서 확정
3. 10주 체결, 보유 35주, 예수금 9,262,000원, 주문 가능 9,114,400원 확인
4. 긴급 중지 후 잔량 2주 취소. 기존 보유량 유지 및 주문 가능 금액 복원 확인

토스와 모의 환경에서 공통 메뉴 사용. 포트폴리오 비중과 손익은 통화별 주식 기준. 로컬 샘플 환경의 전략 관리에서 모의 분할 주문 설정을 브라우저에 저장하고 자동매매에서 시작·중지한다. 예약된 모의 주문은 로그아웃 후에도 실행된다. 실계좌 수동 주문은 별도 설정 후 건별 확인 필요. 자동 실행은 별도 워커와 시장별 안전 심사·사용자 승인이 필요하다. [연구·승인 가이드](docs/QUANT_STRATEGY_DESIGN.md)와 [배포 절차](docs/DEPLOYMENT.md)를 먼저 확인한다. 서비스 종료는 `docker compose down` 사용. 개발용 DB 볼륨은 유지된다.

## 문서

- [요구사항](docs/REQUIREMENTS.md) · [단계별 계획](docs/DEVELOPMENT_PLAN.md) · [변경 이력](docs/CHANGELOG.md)
- [구조](docs/ARCHITECTURE.md) · [데이터 관계](docs/ERD.md) · [HTTP 및 실시간 계약](docs/API_SPEC.md)
- [증권사 연동 경계](docs/BROKER_INTEGRATION.md) · [주문 상태](docs/ORDER_LIFECYCLE.md) · [위험 통제](docs/RISK_MANAGEMENT.md)
- [테스트](docs/TEST_PLAN.md) · [환경 운영](docs/DEPLOYMENT.md) · [작업 규칙](AGENTS.md)

버튼은 [shadcn/ui](frontend/shadcn-LICENSE.md) 기반. 차트는 [TradingView Lightweight Charts™](https://www.tradingview.com/) 사용.

[Cloudflare Tunnel 설정](docs/DEPLOYMENT.md#cloudflare-tunnel-조회-및-모의-환경)
