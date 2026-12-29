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

## Cloudflare Tunnel 조회 및 모의 환경

소유자 실계좌 조회 및 별도 MOCK 화면 제공. .env.toss 파일에 TOSS_CLIENT_ID와 TOSS_CLIENT_SECRET을 한 줄씩 KEY=값 형식으로 저장하고 권한 600 적용. 개발 환경과 Compose 프로젝트, DB 볼륨, 계정 분리. 실전 및 운영 배포 금지 유지.

1. 프로젝트 루트에 .logininfo 준비. loginid=사용자명 및 passwd=비밀번호를 각각 한 줄에 따옴표 없이 입력. Git 추적 제외. API 기동 시 단일 계정 생성 또는 비밀번호 동기화. 다른 계정이 있으면 시작 중단.
2. 최초 확인 시 공개 설정용 환경 파일에 고유한 QF_RELEASE 태그 지정 후 `sh infra/tunnel.sh config -q` 실행. 최초 생성된 .env.tunnel의 PUBLIC_HOST를 실제 소문자 도메인으로 교체. 프로토콜, 포트, 경로 제외. DB 키와 Django 키 유지.
3. 아래 이미지 배포·이전 절차를 수행한 뒤 API 준비 시 `python3 infra/check-tunnel.py` 실행. 로컬 원본의 호스트 제한, 로그인, 쿠키, MOCK 및 WebSocket 확인.
4. Cloudflare에서 해당 호스트에 본인만 허용하는 Access 정책, HTTPS 강제 및 캐시 우회 설정. 원래 Host와 Origin 유지. 다음 중 한 가지 경로만 등록.

|연결 방식|Cloudflare 서비스 URL|실행|
|---|---|---|
|같은 서버의 기존 정상 터널|http://127.0.0.1:18486|기존 터널에 호스트 추가. 앱에 키 입력 불필요|
|QuantFlow 전용 터널|http://web:80|새 터널의 커넥터 토큰을 .env.tunnel의 TUNNEL_TOKEN에 입력 후 `sh infra/tunnel.sh --profile connector up -d`|

기존 터널 토큰을 별도 컨테이너에 복제하지 않음. Cloudflare 관리 API 키와 터널 토큰은 별개. 토큰은 Docker 관리자에게 조회 가능. 설정 확인 시 config -q 사용. 외부 브라우저에서 Access 인증, 앱 로그인 및 실시간 갱신 별도 확인.

- 소스 변경 시 기존 태그 재사용 금지. 승인한 소스의 이미지 ID를 기록하고 이전 이미지 보존.
- 종료 및 복구 시 Cloudflare 경로 제거 후 `sh infra/tunnel.sh --profile connector down` 실행. 볼륨과 .env.tunnel 보존
- 로그인 제한은 프록시 연결 IP 기준으로 공유. 로컬 HTTP는 터널 전용이며 브라우저 접속은 HTTPS 필수

## 격리된 이미지 배포와 복구

현재 호스트의 공유 터널은 compose.shared.yaml을 함께 사용한다. 전체 down 금지. 코드는 이미지에 포함하며 개발 바인드 마운트와 분리한다. 개발 소스에서 운영 DB에 직접 마이그레이션하지 않는다.

1. 별도 승인된 배포 시에만 실행. 신규 전송 중지, 브로커 미체결과 보호 잔량 대사, DB 백업·복원 확인 후 이전 워커와 웹 쓰기 중지. 기존 ASGI 워커 사용 환경은 API도 중지.
2. .env.tunnel에 고유 QF_RELEASE와 기존 접속 설정 지정. TOSS_MANUAL_ORDERS 및 TOSS_AUTO_ORDERS 기본값 0 유지. 공유 터널에서 아래 순서 사용.
3. 배포 후 상태·심박·로그·화면을 검사. 이전 버전으로 복귀할 때는 이전 이미지 ID와 스키마 호환성 확인. 보호 원장 삭제를 유발하는 운영 DB 역마이그레이션 금지. 미확인 주문 재전송 금지.

```sh
sh infra/tunnel.sh -f compose.shared.yaml config -q
sh infra/tunnel.sh -f compose.shared.yaml build api web
sh infra/tunnel.sh -f compose.shared.yaml up -d db redis
sh infra/tunnel.sh -f compose.shared.yaml run --rm --no-deps api python src/manage.py migrate --noinput
sh infra/tunnel.sh -f compose.shared.yaml up -d --no-build api web planner paper live watchdog backup
```

planner는 샘플 분할 주문 전용. paper와 live는 별도 프로세스이며 웹 재시작으로 실행을 생성하지 않는다. 두 토스 플래그가 함께 활성화되어야 실계좌 자동 전송 가능. 워커의 기존 활성 실행은 재시작 시 재평가되므로 전환 전 상태 대사 필수. 환경 변경은 API와 두 워커에 같이 반영한다.

watchdog는 심박 120초 초과 시 오류 로그와 신규 진입 중지 처리. 화면은 30초 간격으로 확인. 호스트 전체 중단 시 별도 외부 감시 필요. 휴대폰 등 외부 전송은 연결되지 않음.

backup은 기동 시와 24시간마다 PostgreSQL 사용자 정의 형식으로 전용 backups 볼륨에 기록. 목차 검증 후 확장자 변경. 운영 볼륨 외부의 보호된 사본과 저장 용량·보존 주기 관리 필요. 복원 연습은 격리된 빈 DB에 pg_restore --exit-on-error 실행 후 데이터 개수와 마이그레이션 상태 대조. 개발·회귀 검사에는 모의 데이터만 사용.

공유 터널 구성은 모의 전용으로 API 자동 주문 비활성화, live 프로필 제외, 감시 대상 paper 한정. 공유 환경에서는 항상 -f compose.shared.yaml 사용.

### 일봉 갱신과 외부 알림
history 서비스는 update_history 명령으로 매시간 069500과 SPY의 종료된 거래일을 확인한다. history-KR, history-US 모니터 메시지가 있으면 거래일과 수정·원시 가격 쌍을 대조한다. watchdog의 ALERT_WEBHOOK에 HTTPS 수신 주소를 설정하고 컨테이너를 다시 생성한다. 주소는 저장소에 기록하지 않는다. 수신처에서 장애 알림 도착을 별도로 검증한다.
