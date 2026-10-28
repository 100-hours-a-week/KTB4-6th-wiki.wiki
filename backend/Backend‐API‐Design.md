API 설계 Google sheet: https://docs.google.com/spreadsheets/d/10Pvk021YDVoWXnJ_BhSpwd9fZXJZqtxh0LjeibBANAU/edit?gid=1878554884#gid=1878554884

API 노션 링크: https://app.notion.com/p/Meety-API-3ce1063b42f3807abdadf16d661569ca?source=copy_link

# API 설계

Meety API는 **도메인과 사용자 기능 단위**로 설계하며, DB 테이블 구조를 그대로 외부 API에 노출하지 않습니다.

REST 원칙에 따라 URI는 가능한 한 **명사형 리소스**로 표현하고, 조회·생성·수정·삭제는 HTTP Method로 구분합니다.

## 설계 원칙

- API는 테이블 CRUD가 아니라 **사용자 기능과 도메인 책임**을 기준으로 설계합니다.
- URI는 가능한 한 **명사형 리소스**를 사용합니다.
- 리소스 간 소속 관계가 명확한 경우 **계층형 URI**를 사용합니다.
- 인증된 사용자 본인의 리소스는 `/me`를 사용해 클라이언트가 사용자 ID를 직접 전달하지 않도록 합니다.
- 상세 Request/Response, Query Parameter, 상태 코드, 에러 코드는 Google Sheet API 명세서를 기준으로 관리합니다.

## API 예시

| 기능 | Method | Endpoint |
|---|---|---|
| 팀 생성 | POST | `/api/v1/teams` |
| 팀 참여 | POST | `/api/v1/team-memberships` |
| 팀장 지정 | PUT | `/api/v1/teams/{teamId}/leader` |
| 팀원 목록 조회 | GET | `/api/v1/teams/{teamId}/members` |
| 회의 목록 조회 | GET | `/api/v1/teams/{teamId}/meetings` |
| 회의 상세 조회 | GET | `/api/v1/meetings/{meetingId}` |
| 녹음 세션 생성 | POST | `/api/v1/meetings/{meetingId}/recordings` |
| 녹음 상태 변경 | PATCH | `/api/v1/recordings/{recordingSessionId}` |

## 리소스 계층

리소스 간 종속 관계가 명확한 경우 계층 구조로 표현합니다.

예:

`/api/v1/teams/{teamId}/members/{teamMemberId}`

위 URI는 **특정 팀에 속한 특정 팀원**을 의미합니다.

백엔드에서는 다음 관계를 검증합니다.

- `teamId`가 존재하는지
- `teamMemberId`가 존재하는지
- 해당 팀원이 실제로 해당 팀에 속하는지
- 요청자가 해당 팀 리소스에 접근할 권한이 있는지

## 공통 응답 형식

### 성공

```json
{
  "success": true,
  "data": {},
  "error": null
}
```

### 실패

```json
{
  "success": false,
  "data": null,
  "error": {
    "code": "ERROR_CODE",
    "message": "에러 메시지"
  }
}
```

200, 201, 400, 409 등의 HTTP 상태 코드는 Response Body에 중복해서 포함하지 않고 HTTP Status Code로 전달합니다.

### 문서 관리

API 상세 계약은 문서 중복을 피하기 위해 Google Sheet에서 관리합니다.

- API 상세 명세: Google Sheet
- 기능·화면 정책: FigJam / Notion
- ERD: ERDCloud
- 설계 원칙 및 주요 결정사항: GitHub Wiki

Wiki에서는 API 전체 Request/Response를 중복 작성하지 않고, 설계 기준과 주요 의사결정만 관리합니다.