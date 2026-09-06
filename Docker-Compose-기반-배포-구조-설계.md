## 1. 외부 진입 경로 및 컨테이너 간 통신

Meety V1은 **EC2 1대**에서 하나의 Docker Compose로 Nginx, FE, BE, AI, DB, Redis를 모두 실행한다.

Meety는 인프라 담당 1인·3주 배포 주기라는 제약 때문에 인스턴스를 나누지 않고 단일 EC2 안에서 Docker 내부 네트워크로만 컨테이너 간 통신을 처리하기로 했다.

```mermaid
flowchart LR
    User["사용자 브라우저"]
    Nginx["Nginx<br/>(80/443, TLS 종료)"]
    FE["FE (SSR)"]
    BE["BE (Spring)"]
    AI["AI (FastAPI)"]
    ExtAPI["외부 STT / LLM API"]
    DB[("DB")]
    Redis[("Redis<br/>(세션 전용)")]

    User -- "REST (회의 생성·조회·종료·요약 요청)" --> Nginx
    User -- "WebSocket (음성 청크 전송·실시간 자막 수신)" --> Nginx
    Nginx -- "/" --> FE
    Nginx -- "/api, /ws" --> BE
    BE -- "WebSocket (내부 전용, BE가 클라이언트로 접속)" --> AI
    AI --> ExtAPI
    BE -- "내부 네트워크" --> DB
    BE -- "내부 네트워크" --> Redis
```

- 사용자는 Nginx를 통해서만 BE·FE에 접근한다.
- BE는 AI에 WebSocket 클라이언트로 접속해 음성 청크를 전달하고 전사 결과를 받는다. AI는 이 구간에서 외부에 직접 노출되지 않는다.
- 회의 종료 후 요약처럼 단발성 호출은 REST로, 실시간 오디오·자막 구간만 WebSocket으로 처리한다.

---

### 2) EC2 및 Docker Compose 구성

| 항목 | 내용 |
| --- | --- |
| 인스턴스 | `t3.small` (2 vCPU / 2GiB) 1대 |
| 리전 | us-east-2 (오하이오) |
| Compose 파일 | `docker-compose.yml` 1개 (EC2 1대 기준) |
| 실행 컨테이너 | Nginx, FE, BE, AI, DB, Redis (총 6개) |

<details>
  <summary>docker-compose.yml</summary>

```yaml
x-logging: &default-logging
  driver: json-file
  options:
    max-size: "10m"
    max-file: "3"

services:
  nginx:
    image: nginx:1.31.5-alpine
    restart: unless-stopped
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx/conf.d:/etc/nginx/conf.d:ro
      - /etc/letsencrypt:/etc/letsencrypt:ro
      - /var/www/certbot:/var/www/certbot:ro
    networks:
      - web_net
    depends_on:
      - backend
      - frontend
    logging: *default-logging

  frontend:
    image: "${FRONTEND_IMAGE:?FRONTEND_IMAGE 추후 설정}"
    restart: unless-stopped
    expose:
      - "3000"
    environment:
      NODE_ENV: production
      API_BASE_URL: "${API_BASE_URL}"
      TZ: Asia/Seoul
    networks:
      - web_net
    logging: *default-logging

  backend:
    image: "${BACKEND_IMAGE:?BACKEND_IMAGE 추후 설정}"
    restart: unless-stopped
    expose:
      - "8080"
    environment:
      SPRING_PROFILES_ACTIVE: production
      SERVER_PORT: "8080"
      SPRING_DATASOURCE_URL: "jdbc:mysql://db:3306/${DB_NAME}"
      SPRING_DATASOURCE_USERNAME: "${DB_USER}"
      SPRING_DATASOURCE_PASSWORD: "${DB_PASSWORD}"
      REDIS_HOST: redis
      REDIS_PORT: "6379"
      AI_SERVER_URL: "${AI_SERVER_URL}"
      KAKAO_CLIENT_SECRET: "${KAKAO_CLIENT_SECRET}"
      JWT_SECRET: "${JWT_SECRET}"
      JAVA_TOOL_OPTIONS: "${JAVA_TOOL_OPTIONS:--Xmx1024m -Xms512m}"
      TZ: Asia/Seoul
    networks:
      - web_net
      - internal_net
    depends_on:
      db:
        condition: service_healthy
      redis:
        condition: service_healthy
    logging: *default-logging

  ai-server:
    image: "${AI_IMAGE:?AI_IMAGE 추후 설정}"
    restart: unless-stopped
    expose:
      - "8000"
    environment:
      HOST: "0.0.0.0"
      PORT: "8000"
      EXTERNAL_STT_API_KEY: "${EXTERNAL_STT_API_KEY}"
      EXTERNAL_LLM_API_KEY: "${EXTERNAL_LLM_API_KEY}"
      TZ: Asia/Seoul
    networks:
      - internal_net
    logging: *default-logging

  db:
    # 엔진은 예시이며, 확정 엔진(RDS 대체 컨테이너)에 맞게 이미지 교체 필요
    image: mysql:8.4
    restart: unless-stopped
    expose:
      - "3306"
    environment:
      MYSQL_DATABASE: "${DB_NAME}"
      MYSQL_USER: "${DB_USER}"
      MYSQL_PASSWORD: "${DB_PASSWORD}"
      MYSQL_ROOT_PASSWORD: "${DB_ROOT_PASSWORD}"
      TZ: Asia/Seoul
    volumes:
      - db_data:/var/lib/mysql
    networks:
      - internal_net
    healthcheck:
      test: ["CMD", "mysqladmin", "ping", "-h", "localhost", "-u", "${DB_USER}", "-p${DB_PASSWORD}"]
      interval: 10s
      timeout: 5s
      retries: 10
      start_period: 30s
    logging: *default-logging

  redis:
    image: redis:7-alpine
    restart: unless-stopped
    expose:
      - "6379"
    command: ["redis-server", "--maxmemory", "128mb", "--maxmemory-policy", "noeviction"]
    networks:
      - internal_net
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5
    logging: *default-logging
    # 세션(디바이스 다중 로그인 제한) 전용 용도. 컨테이너 재시작 시 전체
    # 로그아웃을 감수하는 결정에 따라 AOF/RDB persistence는 켜지 않는다.
    # maxmemory-policy는 noeviction으로 설정한다 — allkeys-lru는 메모리
    # 초과 시 활성 세션 키를 조용히 지워 로그인 제한 로직이 무력화될 수
    # 있어, 대신 메모리 초과 시 쓰기가 명시적으로 실패하도록 한다.

volumes:
  db_data:

networks:
  web_net:
    driver: bridge
  internal_net:
    driver: bridge
    internal: true
```

</details>

**핵심 설계 포인트**

- **`x-logging` 앵커**:
    - 6개 서비스가 로깅 설정(`json-file`, 10MB×3개 로테이션)을 반복 작성하지 않고 `logging: *default-logging`으로 재사용한다. 로그가 무한정 쌓여 t3.small의 제한된 디스크를 채우는 것을 방지한다.
- **`ports` vs `expose`**:
    - Nginx만 `ports`로 EC2 호스트에 80/443을 직접 열어 인터넷과 연결된다. FE·BE·AI·DB·Redis는 `expose`만 사용해 같은 Docker 네트워크 안의 다른 컨테이너에게만 포트를 알리고, EC2 호스트 자체에는 포트를 열지 않는다.
- **필수 이미지 태그 검증**:
    - `"${BACKEND_IMAGE:?...}"` 형태의 `:?` 문법으로, `.env`에 이미지 태그가 빠져 있으면 컨테이너를 잘못된 상태로 띄우는 대신 즉시 에러를 내고 멈춘다.
- **서비스 이름 기반 DNS**:
    - `jdbc:mysql://db:3306/...`, `REDIS_HOST: redis`처럼 IP 대신 서비스 이름을 그대로 호스트명으로 쓴다. Docker Compose가 같은 네트워크 안의 컨테이너에게 자동으로 DNS를 붙여주기 때문에 가능하다.
- **`depends_on` + `condition: service_healthy`**:
    - 단순 시작 순서가 아니라, DB·Redis의 healthcheck가 실제로 "healthy" 판정을 내린 뒤에야 BE가 기동하도록 강제한다. DB가 아직 초기화 중일 때 BE가 먼저 떠서 연결 실패로 죽는 상황을 막는다.
- **`internal_net`의 `internal: true`**:
    - AI·DB·Redis가 속한 이 네트워크는 인터넷으로 나가는 게이트웨이 자체가 없다. BE만 `web_net`과 `internal_net`에 모두 연결되어 외부-내부를 잇는 유일한 통로 역할을 한다 — Security Group에서 DB 포트를 아예 열지 않은 것과 같은 맥락의 방어다.
- **Redis에는 volume이 없음**:
    - 세션은 유실돼도 재로그인으로 복구 가능하다는 판단에 따라 영속성을 의도적으로 포기했다. 반면 DB는 `db_data` named volume에 연결해 컨테이너를 지웠다 새로 만들어도 데이터가 유지되게 한다(단, 이는 EC2·EBS 자체 장애로부터의 자동 백업은 아니다).
- **`JAVA_TOOL_OPTIONS` 기본값**:
    - `.env`에 값을 빠뜨려도 `Xmx1024m -Xms512m`가 자동 적용되어, t3.small 선택의 전제(JVM 힙 제한)가 조용히 깨지지 않도록 안전장치를 뒀다.

---

## 3. FE 배포

FE는 SSR로 운영하므로 S3+CloudFront 정적 호스팅 대신 **Docker Container로 서빙**한다. Nginx가 `/` 요청을 FE 컨테이너로, `/api`·`/ws` 요청을 BE 컨테이너로 라우팅한다.

---

## 4. Docker Network

| 네트워크 | 연결 대상 | 외부 노출 |
| --- | --- | --- |
| `web_net` | Nginx ↔ FE, Nginx ↔ BE | Nginx만 호스트 포트로 노출 |
| `internal_net` | BE ↔ DB, BE ↔ Redis, BE ↔ AI | 없음 (`internal: true`) |

BE만 `web_net`과 `internal_net`에 모두 연결되어 두 구간을 중계한다. AI, DB, Redis는 `internal_net`에만 속해 BE를 거치지 않으면 서로 도달할 수 없다.

---

## 5. Port 구성

| 구성요소 | 포트 | 접근 범위 |
| --- | --- | --- |
| Nginx | 80, 443 | 전체 사용자 |
| FE | 3000 | `web_net` 내부 |
| BE | 8080 | `web_net`, `internal_net` 내부 |
| AI | 8000 | `internal_net` 내부 (BE에서만 접근) |
| DB | 3306 | `internal_net` 내부 |
| Redis | 6379 | `internal_net` 내부 |
| SSH | 22 | 인프라 담당 고정 IP에서만 접근 |

DB, Redis, AI는 호스트 포트를 공개하지 않는다.

---

## 6. 데이터 저장

| 구성요소 | Docker Volume | 컨테이너 경로 | 비고 |
| --- | --- | --- | --- |
| DB | `db_data` | `/var/lib/mysql` | EC2 EBS에 저장, 컨테이너 삭제와 무관하게 유지 |
| Redis | 없음 | - | 세션은 유실돼도 재로그인으로 복구 가능하므로 volume·persistence 미사용 |

> 음성(mp4)·요약(txt)·리포트(html) 등 사용자 파일은 컨테이너 볼륨이 아니라 **S3**(presigned URL)에 저장해 제외
> 

---

## 7. 환경변수 및 Secret 관리

`.env`와 `.gitignore`로 환경변수를 관리하고, 이미지 빌드 과정에는 민감한 값을 포함시키지 않는다. `.env` 파일은 EC2에만 두고 Git 저장소·Docker 이미지에는 올리지 않는다.

| 구성요소 | 주요 환경변수 |
| --- | --- |
| BE | DB 접속 정보, Redis 접속 정보, AI 주소, 카카오 로그인 client secret, JWT 서명 키, **`JAVA_TOOL_OPTIONS`(JVM 힙 제한, 필수)** |
| AI | 외부 STT API key, 외부 LLM API key |
| FE | API 기본 주소 |
| DB | DB 이름·계정·비밀번호, root 비밀번호 |

> 이미지가 Docker Hub Public에 공개되므로, 위 값들이 이미지 레이어에 절대 포함되지 않도록 빌드 스크립트·Dockerfile에서 `.env`를 COPY하지 않는지 배포 체크리스트로 확인한다.
> 

**`JAVA_TOOL_OPTIONS` 관련 주의사항**

- CSP 및 서버 구성 요소 문서는 t3.small(2GiB) 선택의 전제로 "JVM 힙을 `Xmx` 등으로 명시적으로 제한한다"를 명시했다. 이 전제가 실제로 지켜지지 않으면 t3.small 선택 자체의 근거가 무너진다.
- `docker-compose.yml`은 `JAVA_TOOL_OPTIONS: "${JAVA_TOOL_OPTIONS:--Xmx1024m -Xms512m}"`처럼 **기본값을 내장**해, `.env`에 값을 깜빡 빠뜨려도 힙이 무제한으로 뜨는 상황을 막는다. `.env`에서 별도로 값을 지정하면 그 값이 기본값을 덮어쓴다.
- 다만 이 기본값(`Xmx1024m`)은 예시이며, 6개 컨테이너가 t3.small(2GiB)을 나눠 쓰는 상황에 맞는 정확한 값은 배포 직후 CloudWatch로 실제 메모리 사용률을 실측한 뒤 조정해야 한다.
- 배포 체크리스트에 "`JAVA_TOOL_OPTIONS` 기본값이 현재 트래픽·컨테이너 수에 비춰 적절한지"를 정기 확인 항목으로 추가한다.

---

## 8. Restart 및 Healthcheck

- 모든 컨테이너에 `restart: unless-stopped` 적용, EC2 재부팅 시 Docker가 자동 기동하도록 설정
- DB, Redis에는 healthcheck 적용 — BE가 이 두 컴포넌트에 의존(`depends_on: condition: service_healthy`)하므로 기동 순서 보장에 필요
- BE, AI, FE, Nginx의 자체 healthcheck·자동 복구는 초기 버전에서는 제외한다. 각 서버가 노출할 헬스체크 엔드포인트(예: `/actuator/health`, `/health`)가 확정되면 추가 검토한다.
- EC2 자체 장애는 자동 복구 대상이 아니며, CloudWatch 알림을 받은 인프라 담당자가 직접 대응한다.

---

## 9. Image Registry 및 Tag 정책

BE, AI, FE 이미지는 **Docker Hub Public**에 저장하고, **git commit SHA**로 태그한다.

```
meety-be:a1b2c3d
meety-ai:a1b2c3d
meety-fe:a1b2c3d
```

Nginx, DB(예: MySQL), Redis는 `latest`가 아닌 고정 버전의 공식 이미지를 사용한다.

이전 배포 태그를 일정 개수 유지해, 문제가 생기면 직전 태그로 즉시 되돌릴 수 있게 한다. 태그 자동 정리·Digest 고정 정책은 초기 버전에서는 제외하고, 배포 빈도가 안정화된 이후 재검토한다.