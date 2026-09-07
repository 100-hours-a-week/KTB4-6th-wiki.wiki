## 1. 외부 진입 경로 및 컨테이너 간 통신

Meety V1은 **EC2 2대**(EC2-small, EC2-micro)에서 각각 별도의 Docker Compose로 컨테이너를 실행한다. EC2-small은 Nginx·FE·BE·AI를, EC2-micro는 DB·Redis를 담당한다.

Meety는 인프라 담당 1인·3주 배포 주기라는 제약 때문에 처음에는 인스턴스를 나누지 않고 단일 EC2 안에서 Docker 내부 네트워크로만 컨테이너 간 통신을 처리하기로 했다. 이후 사이징 실측 결과 6개 컨테이너를 한 인스턴스에 모두 올리기 어려운 것으로 확인되어, 상태 저장 컴포넌트(DB·Redis)를 EC2-micro로 분리했다(사이징 근거는 [CSP 및 서버 구성 요소](https://github.com/100-hours-a-week/KTB4-6th-wiki/wiki/CSP-%EB%B0%8F-%EC%84%9C%EB%B2%84-%EA%B5%AC%EC%84%B1-%EC%9A%94%EC%86%8C) 참고). Nginx↔FE, Nginx↔BE, BE↔AI는 여전히 같은 호스트(EC2-small) 안의 Docker 내부 네트워크로 처리하지만, BE↔DB·BE↔Redis는 이제 EC2 간 실제 네트워크 구간을 거치며 AWS 보안 그룹으로 접근을 제한한다.

```mermaid
flowchart LR
    User["사용자 브라우저"]
    ExtAPI["외부 STT / LLM API"]

    subgraph ECsmall["EC2-small"]
        Nginx["Nginx<br/>(80/443, TLS 종료)"]
        FE["FE (SSR)"]
        BE["BE (Spring)"]
        AI["AI (FastAPI)"]

        Nginx -- "/" --> FE
        Nginx -- "/api, /ws" --> BE
        BE -- "WebSocket (내부 전용, BE가 클라이언트로 접속)" --> AI
    end

    subgraph ECmicro["EC2-micro"]
        DB[("DB")]
        Redis[("Redis<br/>(세션 전용)")]
    end

    User -- "REST (회의 생성·조회·종료·요약 요청)" --> Nginx
    User -- "WebSocket (음성 청크 전송·실시간 자막 수신)" --> Nginx
    AI --> ExtAPI
    BE -- "3306 (보안 그룹으로 제한)" --> DB
    BE -- "6379 (보안 그룹으로 제한)" --> Redis
```

- 사용자는 Nginx를 통해서만 BE·FE에 접근한다.
- BE는 AI에 WebSocket 클라이언트로 접속해 음성 청크를 전달하고 전사 결과를 받는다. AI는 이 구간에서 외부에 직접 노출되지 않는다.
- 회의 종료 후 요약처럼 단발성 호출은 REST로, 실시간 오디오·자막 구간만 WebSocket으로 처리한다.

---

### 2) EC2 및 Docker Compose 구성

| 항목 | EC2-small | EC2-micro |
| --- | --- | --- |
| 인스턴스 | `t3.small` (2 vCPU / 2GiB) | `t3.micro` (2 vCPU / 1GiB) |
| 리전 | us-east-2 (오하이오) | us-east-2 (오하이오) |
| Compose 파일 | `docker-compose.yml` (앱 티어, 별도 파일) | `docker-compose.yml` (데이터 티어, 별도 파일) |
| 실행 컨테이너 | Nginx, FE, BE, AI (총 4개) | DB, Redis (총 2개) |

Compose는 한 호스트 안에서 실행되는 컨테이너만 관리할 수 있어, EC2가 2대로 나뉜 이상 파일도 인스턴스별로 분리해야 한다.

<details>
  <summary>EC2-small — docker-compose.yml (Nginx·FE·BE·AI)</summary>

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
      # DB·Redis가 EC2-micro로 분리되면서, 서비스 이름(db/redis) 기반
      # DNS 대신 EC2-micro의 사설 IP를 가리키는 DATA_TIER_HOST를 쓴다.
      # DB·Redis가 같은 EC2-micro에 있어 변수 하나로 두 접속 주소를 통일했다.
      SPRING_DATASOURCE_URL: "jdbc:mysql://${DATA_TIER_HOST}:3306/${DB_NAME}"
      SPRING_DATASOURCE_USERNAME: "${DB_USER}"
      SPRING_DATASOURCE_PASSWORD: "${DB_PASSWORD}"
      REDIS_HOST: "${DATA_TIER_HOST}"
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
      - ai-server
    # db·redis는 이제 이 파일에 없는 별도 호스트(EC2-micro)라, Compose의
    # depends_on + condition: service_healthy로 기동 순서를 보장할 수 없다.
    # BE 애플리케이션 쪽에 DB·Redis 연결 재시도(backoff) 로직이 필요하다.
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

networks:
  web_net:
    driver: bridge
  internal_net:
    driver: bridge
    # 기존에는 internal: true로 인터넷 아웃바운드까지 막았으나, 이 네트워크에
    # 남은 컨테이너(ai-server)가 외부 STT/LLM API를 호출해야 하므로 제거했다.
    # 이 플래그가 있으면 AI 서버가 애초에 외부 API에 도달할 수 없었다 —
    # DB·Redis 분리와 무관하게 기존 단일 인스턴스 버전에도 있던 문제였다.
```

</details>

<details>
  <summary>EC2-micro — docker-compose.yml (DB·Redis)</summary>

```yaml
x-logging: &default-logging
  driver: json-file
  options:
    max-size: "10m"
    max-file: "3"

services:
  db:
    # 엔진은 예시이며, 확정 엔진에 맞게 이미지 교체 필요
    image: mysql:8.4
    restart: unless-stopped
    ports:
      - "3306:3306"
    environment:
      MYSQL_DATABASE: "${DB_NAME}"
      MYSQL_USER: "${DB_USER}"
      MYSQL_PASSWORD: "${DB_PASSWORD}"
      MYSQL_ROOT_PASSWORD: "${DB_ROOT_PASSWORD}"
      TZ: Asia/Seoul
    volumes:
      - db_data:/var/lib/mysql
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
    ports:
      - "6379:6379"
    command: ["redis-server", "--maxmemory", "128mb", "--maxmemory-policy", "noeviction"]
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
```

</details>

**핵심 설계 포인트**

- **`x-logging` 앵커**:
    - EC2-small·EC2-micro 각 compose 파일에 동일하게 정의해, 로깅 설정(`json-file`, 10MB×3개 로테이션)을 반복 작성하지 않고 재사용한다. 로그가 무한정 쌓여 디스크를 채우는 것을 방지한다.
- **`ports` vs `expose`**:
    - EC2-small에서는 Nginx만 `ports`로 호스트에 80/443을 직접 열고, FE·BE·AI는 `expose`만 써서 같은 호스트 안의 다른 컨테이너에게만 포트를 알린다.
    - EC2-micro의 DB·Redis는 이제 `expose`가 아니라 **`ports`로 호스트에 게시**해야 한다 — 접근 주체(BE)가 더 이상 같은 Docker 네트워크 안에 있지 않고 다른 EC2에 있기 때문이다. 인터넷 전체가 아니라 EC2-small의 보안 그룹만 허용하도록 AWS 보안 그룹에서 접근을 제한한다.
- **필수 이미지 태그 검증**:
    - `"${BACKEND_IMAGE:?...}"` 형태의 `:?` 문법으로, `.env`에 이미지 태그가 빠져 있으면 컨테이너를 잘못된 상태로 띄우는 대신 즉시 에러를 내고 멈춘다.
- **서비스 이름 기반 DNS는 각 호스트 안에서만 유효**:
    - `nginx→frontend/backend`, `backend→ai-server`처럼 같은 compose 파일(같은 호스트) 안에서는 서비스 이름이 그대로 DNS로 동작한다.
    - 반면 DB·Redis는 다른 호스트로 옮겨가면서 이 DNS 자동 연결이 사라졌다. BE는 서비스 이름(`db`, `redis`) 대신 **`DATA_TIER_HOST`(EC2-micro의 사설 IP)**로 접속한다.
- **`depends_on` + `condition: service_healthy`는 같은 호스트 안에서만 가능**:
    - Nginx→backend/frontend처럼 같은 파일 안의 서비스끼리는 여전히 걸 수 있다.
    - 하지만 DB·Redis가 별도 호스트(별도 compose 파일)로 가면서, "DB·Redis가 healthy 판정을 받을 때까지 BE를 안 띄운다"는 기존의 보장은 Compose 기능만으로는 더 이상 불가능하다. 이 공백은 **BE 애플리케이션 자체의 연결 재시도(backoff) 로직**으로 메워야 한다. DB·Redis 쪽 healthcheck는 각자의 compose 파일에 남겨 EC2-micro 자체의 컨테이너 상태 확인 용도로는 계속 쓴다.
- **`internal_net`의 `internal: true`를 제거함**:
    - DB·Redis가 이 네트워크에서 빠지면서 남은 건 `backend`↔`ai-server`뿐인데, `ai-server`는 외부 STT/LLM API를 호출해야 해서 아웃바운드 인터넷 접근이 필요하다. `internal: true`가 걸려 있으면 이 호출 자체가 불가능하다.
    - 이건 이번 EC2 분리와 무관하게, **기존 단일 인스턴스 버전에도 있던 문제**였다 — `ai-server`가 원래도 `internal_net`(당시엔 DB·Redis와 함께)에만 연결돼 있어 외부 API를 호출할 수 없는 상태였다. 이번에 파일을 나누며 함께 고쳤다.
    - 컨테이너 포트를 호스트에 게시하지 않는(`expose`만 쓰는) 원래의 격리 목적은 `internal: true` 없이도 그대로 유지된다.
- **Redis에는 volume이 없음**:
    - 세션은 유실돼도 재로그인으로 복구 가능하다는 판단에 따라 영속성을 의도적으로 포기했다. DB는 `db_data` named volume(EC2-micro의 EBS)에 연결해 컨테이너를 지웠다 새로 만들어도 데이터가 유지되게 한다(단, 이는 EC2·EBS 자체 장애로부터의 자동 백업은 아니다).
- **`JAVA_TOOL_OPTIONS` 기본값**:
    - `.env`에 값을 빠뜨려도 `Xmx1024m -Xms512m`가 자동 적용되어, t3.small 선택의 전제(JVM 힙 제한)가 조용히 깨지지 않도록 안전장치를 뒀다.

---

## 3. FE 배포

FE는 SSR로 운영하므로 S3+CloudFront 정적 호스팅 대신 **Docker Container로 서빙**한다. Nginx가 `/` 요청을 FE 컨테이너로, `/api`·`/ws` 요청을 BE 컨테이너로 라우팅한다.

---

## 4. Docker Network

| 네트워크 / 구간 | 연결 대상 | 외부 노출 |
| --- | --- | --- |
| `web_net` (EC2-small) | Nginx ↔ FE, Nginx ↔ BE | Nginx만 호스트 포트로 노출 |
| `internal_net` (EC2-small) | BE ↔ AI | 호스트에 포트 게시 안 함. 다만 `internal: true`는 아니라 AI의 외부 STT/LLM 호출을 위한 아웃바운드는 허용된다 |
| EC2 간 통신 (AWS 네트워크) | BE(EC2-small) → DB·Redis(EC2-micro) | Docker 네트워크가 아니라 **AWS 보안 그룹**으로 제한 — EC2-micro는 EC2-small의 보안 그룹에서 오는 3306·6379만 허용 |

BE는 `web_net`·`internal_net`에 모두 연결되고, 추가로 EC2 간 네트워크를 거쳐 DB·Redis에 접속하는 유일한 통로 역할을 한다. AI는 `internal_net`에만 속해 BE를 거치지 않으면 도달할 수 없다.

---

## 5. Port 구성

| 구성요소 | 인스턴스 | 포트 | 접근 범위 |
| --- | --- | --- | --- |
| Nginx | EC2-small | 80, 443 | 전체 사용자 |
| FE | EC2-small | 3000 | `web_net` 내부 |
| BE | EC2-small | 8080 | `web_net`, `internal_net` 내부 |
| AI | EC2-small | 8000 | `internal_net` 내부(BE에서만 접근), 아웃바운드로 외부 STT/LLM API 호출 |
| DB | EC2-micro | 3306 | EC2-small 보안 그룹만 허용(호스트에 포트 게시) |
| Redis | EC2-micro | 6379 | EC2-small 보안 그룹만 허용(호스트에 포트 게시) |
| SSH | EC2-small, EC2-micro 각각 | 22 | 인프라 담당 고정 IP에서만 접근 |

DB·Redis는 이제 호스트 포트로 게시되지만, 보안 그룹이 EC2-small 외의 소스를 차단해 인터넷에는 노출되지 않는다.

---

## 6. 데이터 저장

| 구성요소 | 인스턴스 | Docker Volume | 컨테이너 경로 | 비고 |
| --- | --- | --- | --- | --- |
| DB | EC2-micro | `db_data` | `/var/lib/mysql` | EC2-micro의 EBS에 저장, 컨테이너 삭제와 무관하게 유지 |
| Redis | EC2-micro | 없음 | - | 세션은 유실돼도 재로그인으로 복구 가능하므로 volume·persistence 미사용 |

> 음성(mp4)·요약(txt)·리포트(html) 등 사용자 파일은 컨테이너 볼륨이 아니라 **S3**(presigned URL)에 저장해 제외
>

---

## 7. 환경변수 및 Secret 관리

`.env`와 `.gitignore`로 환경변수를 관리하고, 이미지 빌드 과정에는 민감한 값을 포함시키지 않는다. `.env` 파일은 **EC2-small·EC2-micro 각각에** 별도로 두며, 어느 쪽도 Git 저장소·Docker 이미지에는 올리지 않는다.

| 인스턴스 | 구성요소 | 주요 환경변수 |
| --- | --- | --- |
| EC2-small | BE | `DATA_TIER_HOST`(EC2-micro 사설 IP), DB 접속 계정(`DB_NAME`/`DB_USER`/`DB_PASSWORD`), AI 주소, 카카오 로그인 client secret, JWT 서명 키, **`JAVA_TOOL_OPTIONS`(JVM 힙 제한, 필수)** |
| EC2-small | AI | 외부 STT API key, 외부 LLM API key |
| EC2-small | FE | API 기본 주소 |
| EC2-micro | DB | DB 이름·계정·비밀번호, root 비밀번호 |

> 이미지가 Docker Hub Public에 공개되므로, 위 값들이 이미지 레이어에 절대 포함되지 않도록 빌드 스크립트·Dockerfile에서 `.env`를 COPY하지 않는지 배포 체크리스트로 확인한다.
>

---

8. Restart, Healthcheck 및 Image 정책

모든 컨테이너에 `restart: unless-stopped`를 적용해 EC2 재부팅 시 자동 기동되게 한다. DB·Redis에는 자체 healthcheck를 두되, EC2 분리로 인해 Compose의 depends_on 기반 기동 순서 보장은 EC2-small·EC2-micro 사이에서는 적용되지 않는다(연결 재시도는 BE 구현 범위). 

이미지 저장소·태그 전략은 ADR-002(이미지 빌드·저장·Tag 전략)에서 정한 대로 Docker Hub Public + git commit SHA를 따른다. 

> 세부 헬스체크 엔드포인트·모니터링 정책과 태그 자동 정리 등 세부 운영 정책은 2단계(CI)에서 정리한다.