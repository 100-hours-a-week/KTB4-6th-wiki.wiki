# 모델 API 설계

## 1. 설계 배경

Meety는 회의 중 실시간 전사와 질의응답, 회의 종료 후 요약·지표 계산, 여러 회의를 대상으로 한 분석 리포트를 제공한다. 이 기능들은 처리 시점과 데이터 범위, 요구 응답 시간이 서로 다르며 향후 STT·화자 분리·LLM 모델이 독립적으로 교체될 가능성이 높다.

모델 호출 로직을 Backend에 직접 포함하면 모델이나 프롬프트 변경이 Backend 배포와 결합되고, 실시간 추론 부하가 회의·회원·권한 등 핵심 비즈니스 기능의 안정성에 영향을 줄 수 있다. 따라서 Backend는 회의 상태, 사용자 권한, 데이터 저장을 담당하고 AI Server는 모델 추론과 결과 생성을 담당하도록 책임을 분리한다. 두 서비스 사이의 입력·출력 계약은 본 API로 명시한다.

## 2. 서비스 요구사항

| 요구사항 | 설계 반영 |
| --- | --- |
| 회의 중 오디오의 연속 전달 및 전사 결과 수신 | 양방향 WebSocket 세션 사용 |
| 일시 정지 후 동일 회의의 녹음 재개 | 연결 유지 및 `pause`·`resume` 이벤트 정의 |
| 회의 중 전사 내용 기반 QnA | 실시간 전사 WebSocket 재사용 및 snapshot 전달 |
| 종료 회의의 요약·지표 계산 | 확정된 전사 snapshot 기반 HTTP API 사용 |
| 여러 회의의 교차 분석 | 복수의 `TranscriptSnapshot`을 받는 리포트 API 제공 |
| 모델·프롬프트 변경 시 영향 범위 제한 | Backend와 AI Server 사이의 안정적인 계약 유지 |
| 사용자 데이터 접근 통제 | Client의 AI Server 직접 접근 차단 및 Backend 단일 호출 구조 적용 |
| 장애 추적 및 안전한 재시도 | `requestId`, 멱등성 키, 표준 오류 코드, 재시도 정책 정의 |

## 3. API 설계 원칙

### 3.1 책임 분리

- Client는 AI Server를 직접 호출하지 않고 Backend를 통해서만 AI 기능을 사용함.
- Backend는 사용자 인증·인가, 회의 상태 관리, 전사 및 AI 결과의 영속화를 담당함.
- AI Server는 STT, 화자 분리, QnA, 요약, 지표 및 리포트 생성만 담당함.
- AI Server는 서비스 DB를 직접 조회하지 않고 Backend가 전달한 snapshot만 사용함.

### 3.2 통신 방식 분리

| 기능 | 통신 방식 | 선택 이유 |
| --- | --- | --- |
| 실시간 전사 | WebSocket | [[[ADR-001\|https://github.com/100-hours-a-week/KTB4-6th-AI-/wiki/ADR%E2%80%90001-Backend%E2%80%90AI-Live-Transcript-WebSocket]]] 회의 중 PCM을 지속적으로 전달하고 확정 전사를 비동기로 수신해야 함 |
| 회의 중 QnA | 기존 WebSocket 재사용 | [[[ADR-002\|https://github.com/100-hours-a-week/KTB4-6th-AI-/wiki/ADR-002-Backend-AI-Chatbot-WebSocket]]] 진행 중인 회의 세션과 생명주기를 공유하고 별도 연결 비용을 줄임 |
| 회의 요약 | HTTP | [[[ADR-003]\|https://github.com/100-hours-a-week/KTB4-6th-AI-/wiki/ADR-003-Backend-AI-Summary,-Analysis-HTTP-200]] 회의 종료 후 확정된 입력에 대한 단일 요청·응답 작업임 |
| 팀 분석 리포트 | HTTP | 선택된 여러 회의를 대상으로 수행하는 비실시간 작업임 |
| 회의 지표 | HTTP | 확정된 전사 snapshot과 지표 정의 버전을 기반으로 계산함 |

### 3.3 데이터 계약과 멱등성

- 전사 기반 AI 기능은 공통 `TranscriptSnapshot` 구조를 사용함.
- WebSocket 이벤트는 `eventId`, QnA 요청은 `payload.idempotencyKey`, HTTP 요청은 `Idempotency-Key` 헤더와 `aiRequestId`로 중복 처리를 방지함.
- 시간은 녹음 시작 시점을 기준으로 한 밀리초 단위로 통일함.
## 4. 전체 API 구성

| Interface | Endpoint / Event | 역할 |
| --- | --- | --- |
| WebSocket | `/v1/live-transcriptions` | 실시간 전사 세션 생성·유지·종료 |
| WebSocket | `chat.request` | 진행 중 회의 전사 기반 QnA 요청 |
| HTTP | `POST /v1/summary` | 종료 회의 요약 생성 |
| HTTP | `POST /v1/report` | 복수 회의 분석 리포트 생성 |
| HTTP | `POST /v1/metric` | 회의 지표 계산 |

## 5. 서비스 연동 구조

```mermaid
flowchart TD
    C["Client"] -->|"HTTP / WebSocket"| B["Backend"]
    B -->|"내부 AI API"| A["AI Server"]
    B --> D[("Service DB")]
    A --> M["STT · Diarization · LLM"]
```

1. Client가 회의 시작·일시 정지·종료 또는 AI 기능 사용을 Backend에 요청함.
2. Backend가 사용자 권한과 회의 상태를 검증하고 AI Server에 내부 API를 호출함.
3. 실시간 회의에서는 Backend가 PCM을 전달하고 수신한 확정 전사를 DB에 저장함.
4. QnA·요약·리포트·지표 요청 시 Backend가 필요한 확정 전사를 `TranscriptSnapshot`으로 구성하여 전달함.
5. AI Server가 생성한 결과를 Backend가 검증·저장한 뒤 Client에 제공함.

이 구조를 통해 AI Server가 서비스 DB 스키마에 종속되는 것을 방지하고, STT 공급자나 화자 분리 모델이 변경되더라도 Backend가 기존 API 계약을 유지할 수 있도록 한다. 또한 AI Server를 내부망에 배치하여 모델 엔드포인트와 서비스 토큰의 외부 노출을 차단한다.

## 6. 공통 계약

### 6.1 연결 정보

| 항목 | 내용 |
| --- | --- |
| HTTP Base URL | `http://ai-server:8000/v1` |
| WebSocket URL | `ws://ai-server:8000/v1/live-transcriptions` |
| HTTP Content-Type | `application/json` |
| HTTP Idempotency Header | `Idempotency-Key: <aiRequestId>` |
| WebSocket Frame | 제어 이벤트: JSON text frame, 오디오: binary frame |
| 성공 상태 | `200` |
| 실패 상태 | `400`, `401`, `403`, `409`, `422`, `429`, `502`, `504` |

호스트와 포트는 배포 환경에 따라 변경하며, API 버전 경로는 HTTP와 WebSocket 모두 `/v1`로 통일한다.

### 6.2 인증 및 인가

Backend → AI Server 호출은 내부 서비스 간 통신으로 한정한다.

```http
Authorization: Bearer <service-token>
```

- Backend가 사용자 인증과 팀·회의 접근 권한을 먼저 검증함.
- AI Server는 사용자 토큰을 해석하지 않고 허용된 Backend service principal과 scope만 검증함.
- 사용자 권한 정책을 Backend에 집중하여 두 서비스에서 권한 로직이 중복되거나 불일치하는 것을 방지함.

### 6.3 공통 데이터 모델: `TranscriptSnapshot`

`TranscriptSnapshot`은 특정 시점까지 확정된 전사 집합이다. QnA는 현재 시점까지의 snapshot을, 요약·리포트·지표는 종료 후 전체 확정 snapshot을 사용한다.

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| snapshotId | String | O | `meeting:{meetingId}:cursor:{asOfMs}` 또는 `meeting:{meetingId}:final` |
| meetingId | String | O | 회의 식별자 |
| asOfMs | Long | O | snapshot에 포함된 마지막 기준 시점(ms) |
| segments | Array | O | 확정 전사 목록 |
| segments[].id | String | O | `transcript_segments.id` |
| segments[].sequenceNumber | String | O | 회의 내 발화 순번 |
| segments[].content | String | O | 확정 전사 내용 |
| segments[].startMs | Long | O | 발화 시작 시점(ms) |
| segments[].endMs | Long | O | 발화 종료 시점(ms) |
| segments[].speakerId | String | X | 회의 내 화자 식별자 |

```json
{
  "snapshotId": "meeting:42:final",
  "meetingId": "42",
  "asOfMs": 3600000,
  "segments": [
    {
      "id": "901",
      "sequenceNumber": "31",
      "content": "다음 주까지 API 명세를 확정하겠습니다.",
      "startMs": 176200,
      "endMs": 179800,
      "speakerId": "301"
    }
  ]
}
```

검증 규칙은 다음과 같다.

- `meetingId`는 요청의 회의 식별자와 일치해야 함.
- `segments`는 `sequenceNumber` 오름차순이어야 하며 동일한 `id`를 중복 포함할 수 없음.
- 각 segment는 `0 ≤ startMs < endMs ≤ asOfMs`를 만족해야 함.
- 종료 회의의 전체 snapshot은 `snapshotId`에 `final`을 사용함.

### 6.4 공통 오류 응답

```json
{
  "error": {
    "code": "invalid_transcript_snapshot",
    "message": "segments must be ordered by sequenceNumber.",
    "requestId": "01J...",
    "retryable": false
  }
}
```

| HTTP 상태 | 코드 | 설명 |
| --- | --- | --- |
| `400` | `invalid_request` | JSON 형식 또는 필수 필드 오류 |
| `401` | `unauthorized` | 서비스 토큰 누락 또는 검증 실패 |
| `403` | `forbidden` | 허용되지 않은 service principal 또는 scope |
| `409` | `conflict` | 동일 세션·멱등성 키의 상태 충돌 |
| `422` | `invalid_transcript_snapshot` | 전사 snapshot의 회의·순서·시간 규칙 위반 |
| `429` | `rate_limited` | AI 서버 처리 동시성 또는 공급자 제한 초과 |
| `502` | `provider_unavailable` | 모델 공급자 호출 실패 |
| `504` | `provider_timeout` | 모델 공급자 응답 시간 초과 |

## 7. 상세 API 명세

### 7.1 실시간 음성 전사 WebSocket

이벤트 목록

| 방향 | 이벤트 | 설명 |
| --- | --- | --- |
| Backend → AI | `session.start` | 전사 세션 시작 및 오디오 규격 전달 |
| AI → Backend | `session.ready` | 오디오 수신 가능 상태 |
| Backend → AI | `audio.meta` | 다음 binary PCM frame의 시간 정보 |
| Backend → AI | PCM binary frame | 직전 `audio.meta`에 대응하는 오디오 bytes |
| AI → Backend | `transcript.segment.final` | 처리가 완료된 발화 전사 |
| Backend → AI | `session.pause` | 오디오 입력을 일시 정지하고 연결을 유지 |
| AI → Backend | `session.paused` | 일시 정지 처리 완료 |
| Backend → AI | `session.resume` | 같은 세션에서 오디오 입력 재개 |
| AI → Backend | `session.resumed` | 오디오 수신 재개 가능 상태 |
| Backend → AI | `chat.request` | 현재 회의 전사 snapshot을 근거로 QnA 생성 요청 |
| AI → Backend | `chat.accepted` | QnA 생성 요청 접수 |
| AI → Backend | `chat.completed` | QnA 답변 생성 완료 |
| AI → Backend | `chat.failed` | QnA 생성 실패 |
| Backend → AI | `session.stop` | 오디오 입력 종료 및 남은 전사 flush 요청 |
| AI → Backend | `session.ended` | 세션 종료 완료 |
| 양방향 | `error` | 프로토콜 또는 처리 오류 |

WebSocket 정상 흐름

| 순서  | 방향           | 이벤트·데이터                    | 확인 항목                  |
| --- | ------------ | -------------------------- | ---------------------- |
| 1   | Backend → AI | `session.start`            | 오디오 규격 및 회의 식별자 전달     |
| 2   | AI → Backend | `session.ready`            | PCM 수신 준비 완료           |
| 3   | Backend → AI | `audio.meta` + PCM         | sequence와 실제 frame의 일치 |
| 4   | AI → Backend | `transcript.segment.final` | 확정 전사 및 시간 범위 반환       |
| 5   | Backend → AI | `session.stop`             | 마지막 오디오 종료 시점 전달       |
| 6   | AI → Backend | `session.ended`            | 남은 segment 처리 후 정상 종료  |
#### 7.1.1 세션 시작

```
session.start
```

##### Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `session.start` |
| requestId | String | O | 요청 추적 식별자 |
| meetingId | String | O | 회의 식별자 |
| recordingSessionId | String | O | 녹음 세션 식별자 |
| payload.audioFormat | String | O | `pcm_s16le` |
| payload.sampleRateHz | Integer | O | `16000` |
| payload.channels | Integer | O | `1` |
| payload.chunkMs | Integer | O | `100` 권장 |

```json
{
  "type": "session.start",
  "requestId": "01J...",
  "meetingId": "42",
  "recordingSessionId": "88",
  "payload": {
    "audioFormat": "pcm_s16le",
    "sampleRateHz": 16000,
    "channels": 1,
    "chunkMs": 100
  }
}
```

##### Response Event

```json
{
  "type": "session.ready",
  "meetingId": "42",
  "recordingSessionId": "88",
  "payload": {
    "status": "READY"
  }
}
```

`session.ready` 전에는 `audio.meta`나 PCM binary frame 전송 불가

#### 7.1.2 오디오 전달

```
audio.meta → PCM binary frame
```

##### `audio.meta` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `audio.meta` |
| payload.sequence | String | O | 세션 내 단조 증가하는 오디오 frame 번호 |
| payload.startMs | Long | O | 녹음 시작 기준 PCM 시작 시점(ms) |
| payload.durationMs | Integer | O | PCM 길이(ms) |

```json
{
  "type": "audio.meta",
  "payload": {
    "sequence": "42",
    "startMs": 4200,
    "durationMs": 100
  }
}
```

- 다음 WebSocket 메시지는 raw PCM binary frame이 전송되어야 함.
- 100ms PCM frame의 크기는 3,200 bytes

#### 7.1.3 일시 정지 및 재개

```
session.pause → session.paused → (연결 유지) → session.resume → session.resumed
```

- 회의 녹음이 일시 정지되어도 v1에서는 WebSocket을 닫지 않음
- 백엔드는 녹음 세션을 `PAUSED`로 변경하고 30분 자동 종료 타이머를 관리
- 연결이 유휴 상태에서 끊기지 않도록 WebSocket Ping/Pong을 유지

##### `session.pause` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `session.pause` |
| requestId | String | O | 요청 추적 식별자 |

```json
{
  "type": "session.pause",
  "requestId": "01J..."
}
```

##### `session.paused` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `session.paused` |
| requestId | String | O | `session.pause.requestId` |
| payload.status | String | O | `PAUSED` |

```json
{
  "type": "session.paused",
  "requestId": "01J...",
  "payload": {
    "status": "PAUSED"
  }
}
```

- `session.pause` 이후 백엔드는 PCM을 보내면 안 됨.
- VAD 경계가 닫히지 않은 오디오 버퍼는 AI 서버에서 폐기될 수 있음.
- 이미 모델에 전송한 구간의 전사 결과는 이후에도 도착할 수 있다.

##### `session.resume` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `session.resume` |
| requestId | String | O | 요청 추적 식별자 |

```json
{
  "type": "session.resume",
  "requestId": "01J..."
}
```

##### `session.resumed` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `session.resumed` |
| requestId | String | O | `session.resume.requestId` |
| payload.status | String | O | `READY` |

```json
{
  "type": "session.resumed",
  "requestId": "01J...",
  "payload": {
    "status": "READY"
  }
}
```

- `session.resumed`를 받은 뒤부터 백엔드는 다시 `audio.meta`와 PCM을 전송할 수 있음.
- 재개 오디오의 `payload.sequence` 및 `payload.startMs`는 정지 전 값보다 계속 증가해야 함.
- 30분 안에 재개하지 않으면 백엔드는 회의를 자동 종료하고 `session.stop`을 보냄.
- AI 서버가 세션을 독자적으로 자동 종료하지는 않음.

#### 7.1.4 확정 전사 결과

```
transcript.segment.final
```

##### `transcript.segment.final` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `transcript.segment.final` |
| eventId | String | O | 이벤트 멱등성 식별자 |
| meetingId | String | O | 회의 식별자 |
| recordingSessionId | String | O | 녹음 세션 식별자 |
| payload.sourceSegmentKey | String | O | AI 서버 재전송 중복 방지 키 |
| payload.sequenceNumber | String | O | 회의 내 발화 순번 |
| payload.startMs | Long | O | 발화 시작 시점(ms) |
| payload.endMs | Long | O | 발화 종료 시점(ms) |
| payload.text | String | O | 확정 전사 내용 |
| payload.provider | String | O | `gemini-3.5-transcribe` |
| payload.speakerId | String | X | AI 서버가 반환한 회의 내 화자 식별자 |

```json
{
  "type": "transcript.segment.final",
  "eventId": "evt_01J...",
  "meetingId": "42",
  "recordingSessionId": "88",
  "payload": {
    "sourceSegmentKey": "88:31",
    "sequenceNumber": "31",
    "startMs": 176200,
    "endMs": 179800,
    "text": "다음 주까지 API 명세를 확정하겠습니다.",
    "provider": "gemini-3.5-transcribe",
    "speakerId": "01"
  }
}
```

#### 7.1.5 세션 종료

##### `session.stop` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `session.stop` |
| requestId | String | O | 요청 추적 식별자 |
| payload.finalAudioEndMs | Long | O | 백엔드가 전송한 마지막 PCM의 종료 시점(ms) |
- 회의 종료 또는 30분 일시정지 만료 시 백엔드는 `session.stop`을 보냄.
- 이 이벤트 뒤에는 새 PCM을 보내면 안 됨

```json
{
  "type": "session.stop",
  "requestId": "01J...",
  "payload": {
    "finalAudioEndMs": 3600000
  }
}
```

##### `session.ended` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `session.ended` |
| requestId | String | O | `session.stop.requestId` |
| payload.lastAudioEndMs | Long | O | AI 서버가 처리한 마지막 오디오의 종료 시점(ms) |

```json
{
  "type": "session.ended",
  "requestId": "01J...",
  "payload": {
    "lastAudioEndMs": 3600000
  }
}
```

- AI 서버는 남은 segment를 처리 후 `session.ended`를 보내고 WebSocket을 닫음.
- 백엔드는 `session.ended`를 세션의 정상 종료로 처리한다.

### 7.2 회의 진행 중 QnA 챗봇 WebSocket

- QnA 챗봇은 위 실시간 전사 WebSocket 연결을 재사용함.
- 회의당 동시에 하나의 QnA만 처리
- AI서버는 전사 DB를 직접 조회하지 않고, 백엔드에서 필요한 전사를 `transcriptSnapshot`으로 전달.

#### 7.2.1 QnA 요청

```
chat.request
```

##### `chat.request` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `chat.request` |
| eventId | String | O | 이벤트 멱등성 식별자 |
| meetingId | String | O | 회의 식별자 |
| payload.aiRequestId | String | O | 백엔드 `ai_requests.id` |
| payload.idempotencyKey | String | O | 동일 QnA 재전송 방지 키 |
| payload.question | String | O | 사용자 질문 |
| payload.transcriptSnapshot | Object | O | 현재까지 확정된 전사 context |

```json
{
  "type": "chat.request",
  "eventId": "evt_01J-request",
  "meetingId": "42",
  "payload": {
    "aiRequestId": "1001",
    "idempotencyKey": "chat:42:1001",
    "question": "아까 API 마감일을 언제로 정했어?",
    "transcriptSnapshot": {
      "snapshotId": "meeting:42:cursor:183000",
      "meetingId": "42",
      "asOfMs": 183000,
      "segments": [
        {
          "id": "901",
          "sequenceNumber": "31",
          "content": "다음 주까지 API 명세를 확정하겠습니다.",
          "startMs": 176200,
          "endMs": 179800,
          "speakerId": "301"
        }
      ]
    }
  }
}
```

`payload.transcriptSnapshot`은 [[6.3 공통 데이터 모델](https://github.com/100-hours-a-week/KTB4-6th-wiki/wiki/AI-API-Design/_edit#63-%EA%B3%B5%ED%86%B5-%EB%8D%B0%EC%9D%B4%ED%84%B0-%EB%AA%A8%EB%8D%B8-transcriptsnapshot)](#63-공통-데이터-모델-transcriptsnapshot)을 따른다.

#### 7.2.2 QnA 접수 응답

```
chat.accepted
```

##### `chat.accepted` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `chat.accepted` |
| eventId | String | O | 이벤트 멱등성 식별자 |
| meetingId | String | O | 회의 식별자 |
| payload.aiRequestId | String | O | 접수된 백엔드 `ai_requests.id` |
| payload.status | String | O | `PROCESSING` |

```json
{
  "type": "chat.accepted",
  "eventId": "evt_01J-accepted",
  "meetingId": "42",
  "payload": {
    "aiRequestId": "1001",
    "status": "PROCESSING"
  }
}
```

#### 7.2.3 QnA 완료 응답

```
chat.completed
```

##### `chat.completed` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `chat.completed` |
| eventId | String | O | 이벤트 멱등성 식별자 |
| meetingId | String | O | 회의 식별자 |
| payload.aiRequestId | String | O | 요청 식별자 |
| payload.status | String | O | `COMPLETED` |
| payload.answer.text | String | O | 챗봇 답변 |
| payload.answer.citations | Array | O | 답변 근거 발화의 링크 대상 목록 |

```json
{
  "type": "chat.completed",
  "eventId": "evt_01J-completed",
  "meetingId": "42",
  "payload": {
    "aiRequestId": "1001",
    "status": "COMPLETED",
    "answer": {
      "text": "이번 회의에서 API 명세는 다음 주 금요일까지 확정하기로 했습니다.",
      "citations": [
        {
          "meetingId": "42",
          "transcriptSegmentId": "901",
          "startMs": 176200,
          "endMs": 179800
        }
      ]
    }
  }
}
```

#### 7.2.4 QnA 실패 응답

```
chat.failed
```

##### `chat.failed` Event Data

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| type | String | O | `chat.failed` |
| eventId | String | O | 이벤트 멱등성 식별자 |
| meetingId | String | O | 회의 식별자 |
| payload.aiRequestId | String | O | 요청 식별자 |
| payload.status | String | O | `FAILED` |
| payload.error.code | String | O | 오류 코드 |
| payload.error.message | String | O | 오류 설명 |
| payload.error.retryable | Boolean | O | 재시도 가능 여부 |

```json
{
  "type": "chat.failed",
  "eventId": "evt_01J-failed",
  "meetingId": "42",
  "payload": {
    "aiRequestId": "1001",
    "status": "FAILED",
    "error": {
      "code": "provider_timeout",
      "message": "Chat model did not complete before the deadline.",
      "retryable": true
    }
  }
}
```

### 7.3 회의 요약 생성

```
POST /v1/summary
```

#### Request Body

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| aiRequestId | String | O | 백엔드 `ai_requests.id` |
| teamId | String | O | 팀 식별자 |
| meetingId | String | O | 종료된 회의 식별자 |
| transcriptSnapshot | Object | O | 요약에 필요한 전사기록 |

```json
{
  "aiRequestId": "1002",
  "teamId": "7",
  "meetingId": "42",
  "transcriptSnapshot": {
    "snapshotId": "meeting:42:final",
    "meetingId": "42",
    "asOfMs": 3600000,
    "segments": [
      {
        "id": "901",
        "sequenceNumber": "31",
        "content": "다음 주 금요일까지 API 명세를 확정하기로 했습니다.",
        "startMs": 176200,
        "endMs": 179800,
        "speakerId": "301"
      }
    ]
  }
}
```

#### Response Data

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| aiRequestId | String | AI 작업 식별자 |
| status | String | `COMPLETED` |
| result.sourceSnapshotId | String | 사용한 전사 snapshot |
| result.content.overview | Array | 회의 개요 |
| result.content.decisions | Array | 결정 사항 |
| result.content.actionItems | Array | 할 일, 담당자·기한 |
| result.content.unresolvedTopics | Array | 미해결 논의 |

```json
{
  "aiRequestId": "1002",
  "status": "COMPLETED",
  "result": {
    "sourceSnapshotId": "meeting:42:final",
    "content": {
      "overview": ["API 명세의 범위와 완료 일정을 논의했습니다."],
      "decisions": ["API 명세를 다음 주 금요일까지 확정합니다."],
      "actionItems": [
        {
          "content": "API 명세 초안 보완",
          "assignee": "301",
          "dueDate": "2026-09-11"
        }
      ],
      "unresolvedTopics": ["인증 토큰 갱신 주기"]
    }
  }
}
```

### 7.4 팀 분석 리포트 생성

```
POST /v1/report
```

#### Request Body

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| aiRequestId | String | O | 백엔드 `ai_requests.id` |
| teamId | String | O | 팀 식별자 |
| requestBody | String | O | 분석 요청 내용 |
| meetings | Array | O | 하나 이상의 분석 대상 회의와 전사 snapshot |

```json
{
  "aiRequestId": "1003",
  "teamId": "7",
  "requestBody": "의사결정 과정과 후속 행동의 명확성을 분석해줘.",
  "meetings": [
    {
      "meetingId": "42",
      "transcriptSnapshot": {
        "snapshotId": "meeting:42:final",
        "meetingId": "42",
        "asOfMs": 3600000,
        "segments": [
          {
            "id": "901",
            "sequenceNumber": "31",
            "content": "다음 주 금요일까지 API 명세를 확정하기로 했습니다.",
            "startMs": 176200,
            "endMs": 179800,
            "speakerId": "301"
          }
        ]
      }
    },
    {
      "meetingId": "38",
      "transcriptSnapshot": {
        "snapshotId": "meeting:38:final",
        "meetingId": "38",
        "asOfMs": 2700000,
        "segments": [
          {
            "id": "811",
            "sequenceNumber": "14",
            "content": "담당자는 정해졌지만 완료 기한은 다음 회의에서 확정하겠습니다.",
            "startMs": 70200,
            "endMs": 74600,
            "speakerId": "302"
          }
        ]
      }
    }
  ]
}
```

#### `meetings[]` 필드

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| meetingId | String | 분석 대상 종료 회의 식별자 |
| transcriptSnapshot | Object | 해당 회의의 전체 확정 전사 snapshot |

#### Response Data

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| aiRequestId | String | AI 작업 식별자 |
| status | String | `COMPLETED` |
| result.title | String | 리포트 제목 |
| result.sourceSnapshots | Array | 분석에 사용한 전사 snapshot 목록 |
| result.contentHtml | String | LLM이 생성하고 AI 서버가 sanitize한 HTML fragment |

```json
{
  "aiRequestId": "1003",
  "status": "COMPLETED",
  "result": {
    "title": "8월 스프린트 회의 커뮤니케이션 리포트",
    "sourceSnapshots": ["meeting:42:final", "meeting:38:final"],
    "contentHtml": "<h2>관찰</h2><p>담당자와 기한을 명시하면 후속 행동이 더 명확해집니다.</p>"
  }
}
```

- AI 서버는 `<script>`, 이벤트 핸들러, 외부 리소스 URL 등을 제거한 HTML fragment만 반환.
- 백엔드는 이를 `analysis_reports.content_html`에 저장.

### 7.5 회의 지표 계산

```
POST /v1/metric
```

#### Request Body

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| aiRequestId | String | O | 백엔드 `ai_requests.id` |
| teamId | String | O | 팀 식별자 |
| meetingId | String | O | 종료된 회의 식별자 |
| metricDefinitionVersion | String | O | 지표 정의 버전 |
| requestedMetrics | Array | O | 계산할 지표 key 목록 |
| transcriptSnapshot | Object | O | 지표 기준 확정 전사 |

```json
{
  "aiRequestId": "1004",
  "teamId": "7",
  "meetingId": "42",
  "metricDefinitionVersion": "v1",
  "requestedMetrics": [
    "decision_count",
    "action_item_count",
    "speaker_talk_ratio"
  ],
  "transcriptSnapshot": {
    "snapshotId": "meeting:42:final",
    "meetingId": "42",
    "asOfMs": 3600000,
    "segments": [
      {
        "id": "901",
        "sequenceNumber": "31",
        "content": "다음 주 금요일까지 API 명세를 확정하기로 했습니다.",
        "startMs": 176200,
        "endMs": 179800,
        "speakerId": "301"
      }
    ]
  }
}
```

#### Response Data

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| aiRequestId | String | AI 작업 식별자 |
| status | String | `COMPLETED` |
| result.metricDefinitionVersion | String | 적용한 지표 정의 버전 |
| result.metrics | Array | 지표 값, 상태, citation |

```json
{
  "aiRequestId": "1004",
  "status": "COMPLETED",
  "result": {
    "metricDefinitionVersion": "v1",
    "metrics": [
      {
        "key": "decision_count",
        "value": 1,
        "unit": "count",
        "status": "AVAILABLE"
      },
      {
        "key": "speaker_talk_ratio",
        "value": {
          "301": 0.62,
          "302": 0.38
        },
        "unit": "ratio",
        "status": "AVAILABLE"
      }
    ]
  }
}
```

## 8. 설계 결과 및 기대 효과

| 관점 | 기대 효과 |
| --- | --- |
| 책임 분리 | Backend는 서비스 정책과 데이터에, AI Server는 추론에 집중 가능 |
| 변경 용이성 | STT 공급자·화자 분리 모델·LLM 변경 시 Client와 Backend 계약의 변경 최소화 |
| 운영 안정성 | 실시간 추론 부하를 AI Server에서 독립적으로 확장하고 장애 범위를 격리 가능 |
| 데이터 일관성 | Backend가 생성한 확정 snapshot을 공통 입력으로 사용하여 결과의 기준 시점 추적 가능 |
| 보안 | AI Server의 외부 노출과 DB 직접 접근을 차단하고 서비스 간 인증으로 호출 주체 제한 |
| 장애 복구 | 멱등성 키와 오류별 재시도 정책으로 중복 결과 및 무한 재시도 방지 |