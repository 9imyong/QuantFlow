# 개발 환경 운영

[첫 실행](../README.md) 후 다음 명령으로 확인한다.

```sh
docker compose config -q
docker compose ps
docker compose logs --tail=30 api ui
docker compose exec api python src/manage.py check
docker compose exec api python src/manage.py showmigrations execution
```

- 호스트 공개 범위는 127.0.0.1의 5173 포트. PostgreSQL, Redis, Django는 Compose 내부망에서만 접근
- UI는 Vite 동일 출처 프록시를 통해 세션 쿠키와 원래 Host를 유지. 허용 호스트는 localhost와 127.0.0.1
- DJANGO_SECRET과 POSTGRES_PASSWORD는 최초 생성한 .env로 주입. 기존 DB 볼륨 사용 중 비밀번호만 재생성하지 않음
- UI 소스 수정은 즉시 반영. Python 수정 후 `docker compose restart api`, 의존성 또는 이미지 변경 시 `docker compose up -d --build`
- API 시작 시 migrate 실행. 중단 후 같은 볼륨으로 시작해 보유량과 주문 이력 확인. Redis 신호 누락 시 30초 주기 조회 또는 새로고침으로 복구
- DB 장애 시 신규 거래 중단 후 로그와 볼륨 확인. 볼륨 삭제 금지. 자동 백업, 복원 훈련, 운영 모니터링은 미구현

## 운영 배포 금지

현재 로컬 HTTP와 개발 서버, 개발 DB 관리자 계정을 사용한다. 외부 공개 전 HTTPS, 보안 쿠키, 출처 제한, 로그인 시도 제한, 최소 권한 DB 역할, 비밀 관리, 백업과 복원 검증 및 부하 시험 필요. [Django 배포 점검](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/) 및 [Channels 보안](https://channels.readthedocs.io/en/stable/topics/security.html) 기준 재검토. 실전 활성화는 별도 사용자 승인과 검증 후에만 설계한다.
