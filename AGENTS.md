# QuantFlow 작업 규칙

- 한국어로 보고하고 변경 전 브랜치, HEAD, 작업 트리 및 docs/tasks/active 확인
- [작업 문서 규칙](docs/tasks/AGENTS.md)에 따라 진행 상황과 검증 결과 기록
- [요구사항](docs/REQUIREMENTS.md), [구조](docs/ARCHITECTURE.md), [계약](docs/API_SPEC.md) 및 해당 도메인 문서 동기화
- 테스트는 모의 데이터만 사용. 실전 경로, 인증 정보, .env 및 개인 계좌 자료를 커밋하지 않음
- 모든 주문은 execution과 risk 경유. 전략과 AI의 직접 전송 및 미확인 주문 재시도 금지
- 변경 범위 검증 후 [테스트 계획](docs/TEST_PLAN.md)에 따라 회귀 검사
- 사용자 요청 시에만 Git 변경 이력 기록 및 전송. Conventional Commits 형식에 한국어 설명 사용
