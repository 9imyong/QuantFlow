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

## Cloudflare Tunnel 모의 환경

개인용 MOCK 검증 전용. 개발 환경과 Compose 프로젝트, DB 볼륨, 계정 분리. 실전 및 운영 배포 금지 유지.

1. 프로젝트 루트에 .logininfo 준비. loginid=사용자명 및 passwd=비밀번호를 각각 한 줄에 따옴표 없이 입력. Git 추적 제외. API 기동 시 단일 계정 생성 또는 비밀번호 동기화. 다른 계정이 있으면 시작 중단.
2. `sh infra/tunnel.sh config -q` 실행. 최초 생성된 .env.tunnel의 PUBLIC_HOST를 실제 소문자 도메인으로 교체. 프로토콜, 포트, 경로 제외. DB 키와 Django 키 유지.
3. `sh infra/tunnel.sh up -d --build` 실행 후 API 준비 시 `python3 infra/check-tunnel.py` 실행. 로컬 원본의 호스트 제한, 로그인, 쿠키, MOCK 및 WebSocket 확인.
4. Cloudflare에서 해당 호스트에 본인만 허용하는 Access 정책, HTTPS 강제 및 캐시 우회 설정. 원래 Host와 Origin 유지. 다음 중 한 가지 경로만 등록.

|연결 방식|Cloudflare 서비스 URL|실행|
|---|---|---|
|같은 서버의 기존 정상 터널|http://127.0.0.1:18486|기존 터널에 호스트 추가. 앱에 키 입력 불필요|
|QuantFlow 전용 터널|http://web:80|새 터널의 커넥터 토큰을 .env.tunnel의 TUNNEL_TOKEN에 입력 후 `sh infra/tunnel.sh --profile connector up -d`|

기존 터널 토큰을 별도 컨테이너에 복제하지 않음. Cloudflare 관리 API 키와 터널 토큰은 별개. 토큰은 Docker 관리자에게 조회 가능. 설정 확인 시 config -q 사용. 외부 브라우저에서 Access 인증, 앱 로그인 및 실시간 갱신 별도 확인.

- 비밀번호 또는 소스 변경 후 `sh infra/tunnel.sh up -d --build --force-recreate api web`
- 종료 및 복구 시 Cloudflare 경로 제거 후 `sh infra/tunnel.sh --profile connector down` 실행. 볼륨과 .env.tunnel 보존
- 로그인 제한은 프록시 연결 IP 기준으로 공유. 로컬 HTTP는 터널 전용이며 브라우저 접속은 HTTPS 필수
