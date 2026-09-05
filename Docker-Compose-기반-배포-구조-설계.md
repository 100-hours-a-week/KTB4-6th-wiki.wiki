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
        image: "${FRONTEND_IMAGE:?FRONTEND_IMAGE를 설정해야 합니다}"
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
        image: "${BACKEND_IMAGE:?BACKEND_IMAGE를 설정해야 합니다}"
        restart: unless-stopped
        expose:
          - "8080"
        environment:
          SPRING_PROFILES_ACTIVE: production
          SERVER_PORT: "8080"
          SPRING_DATASOURCE_URL: "jdbc:postgresql://db:5432/${DB_NAME}"
          SPRING_DATASOURCE_USERNAME: "${DB_USER}"
          SPRING_DATASOURCE_PASSWORD: "${DB_PASSWORD}"
          REDIS_HOST: redis
          REDIS_PORT: "6379"
          AI_SERVER_URL: "${AI_SERVER_URL}"
          KAKAO_CLIENT_SECRET: "${KAKAO_CLIENT_SECRET}"
          JWT_SECRET: "${JWT_SECRET}"
          JAVA_TOOL_OPTIONS: "${JAVA_TOOL_OPTIONS}"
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
        image: "${AI_IMAGE:?AI_IMAGE를 설정해야 합니다}"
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
        image: postgres:16-alpine
        restart: unless-stopped
        expose:
          - "5432"
        environment:
          POSTGRES_DB: "${DB_NAME}"
          POSTGRES_USER: "${DB_USER}"
          POSTGRES_PASSWORD: "${DB_PASSWORD}"
          TZ: Asia/Seoul
        volumes:
          - db_data:/var/lib/postgresql/data
        networks:
          - internal_net
        healthcheck:
          test: ["CMD-SHELL", "pg_isready -U ${DB_USER} -d ${DB_NAME}"]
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
        command: ["redis-server", "--maxmemory", "128mb", "--maxmemory-policy", "allkeys-lru"]
        networks:
          - internal_net
        healthcheck:
          test: ["CMD", "redis-cli", "ping"]
          interval: 10s
          timeout: 5s
          retries: 5
        logging: *default-logging
        # 세션(디바이스 다중 로그인 제한) 전용 용도로, 컨테이너 재시작 시
        # 전체 로그아웃을 감수하는 결정에 따라 AOF/RDB persistence는 켜지 않는다.
    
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
| DB | 5432 | `internal_net` 내부 |
| Redis | 6379 | `internal_net` 내부 |
| SSH | 22 | 인프라 담당 고정 IP에서만 접근 |

DB, Redis, AI는 호스트 포트를 공개하지 않는다.

---

## 6. 데이터 저장

| 구성요소 | Docker Volume | 컨테이너 경로 | 비고 |
| --- | --- | --- | --- |
| DB | `db_data` | `/var/lib/postgresql/data` | EC2 EBS에 저장, 컨테이너 삭제와 무관하게 유지 |
| Redis | 없음 | - | 세션은 유실돼도 재로그인으로 복구 가능하므로 volume·persistence 미사용 |

> 음성(mp4)·요약(txt)·리포트(html) 등 사용자 파일은 컨테이너 볼륨이 아니라 **S3**(presigned URL)에 저장해 제외
> 

---

## 7. 환경변수 및 Secret 관리

`.env`와 `.gitignore`로 환경변수를 관리하고, 이미지 빌드 과정에는 민감한 값을 포함시키지 않는다. `.env` 파일은 EC2에만 두고 Git 저장소·Docker 이미지에는 올리지 않는다.

| 구성요소 | 주요 환경변수 |
| --- | --- |
| BE | DB 접속 정보, Redis 접속 정보, AI 주소, 카카오 로그인 client secret, JWT 서명 키 |
| AI | 외부 STT API key, 외부 LLM API key |
| FE | API 기본 주소 |
| DB | DB 이름·계정·비밀번호 |

> 이미지가 Docker Hub Public에 공개되므로, 위 값들이 이미지 레이어에 절대 포함되지 않도록 빌드 스크립트·Dockerfile에서 `.env`를 COPY하지 않는지 배포 체크리스트로 확인한다.
> 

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

Nginx, DB(예: postgres), Redis는 `latest`가 아닌 고정 버전의 공식 이미지를 사용한다.

이전 배포 태그를 일정 개수 유지해, 문제가 생기면 직전 태그로 즉시 되돌릴 수 있게 한다. 태그 자동 정리·Digest 고정 정책은 초기 버전에서는 제외하고, 배포 빈도가 안정화된 이후 재검토한다.