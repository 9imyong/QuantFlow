# 검증 절차

개발 Compose 환경에서만 실행한다. Pytest는 별도 test_quantflow DB를 사용하며 Redis는 개발 서비스를 사용한다. Playwright는 실행 중인 로컬 Compose에 임의 사용자와 모의 주문을 만들고 종료 시 그 사용자를 비활성화한다. 샘플 주문 이력은 남는다.

```sh
docker compose config -q
docker compose exec api python src/manage.py check
docker compose exec api python src/manage.py makemigrations --check --dry-run
docker compose exec api pytest -q
docker compose exec api ruff check src tests
docker compose exec api pip-audit --local
cd frontend
npm ci
npm audit
npm test
npm run build
npx playwright install chromium --only-shell
npm run e2e
```

|범위|기대 결과|
|---|---|
|tests/test_orders.py|세션과 위조 방지, 계좌 격리, 입력 경계, 중복 및 동시 주문, 한도, 중지, 체결, 잔량, 취소, 타임아웃 차단, 잘못된 체결 롤백, 오래된 주문 접근|
|tests/test_socket.py|익명 거부, 인증 후 실제 Redis 이벤트와 재접속 확인|
|frontend/src/domain.test.ts|현금·한도·보유량에 따른 최대 수량|
|frontend/e2e/trade.spec.ts|로그인, 차트, 한글 글꼴, 시장가 매수, 탭 간 반영, 중지와 해제, 지정가 매도, 취소, 모바일 폭, 테마, 로그아웃|
|수동 재시작|모의 체결 및 잔량 취소 후 중지한 계좌의 주문 ID, 현금, 수량, 체결 수, 중지 여부를 API 재시작 전후 비교|

후속 검증은 모의 증권사 응답 계약과 장애 대사, 실제 시세 중단, 자동 전략의 동시성 및 독립 자금, 백테스트 편향과 지표 재현, 부하와 백업 복구 순서다. 실전 자금과 인증 정보 사용 금지.
