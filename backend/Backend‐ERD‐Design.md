ERD Cloud: https://www.erdcloud.com/d/m5YeMop5oJ4FXHgvm

<h1>0. 공통 설계 원칙</h1>
<h2>PK</h2>
<p>모든 테이블은 <code>BIGINT id</code>를 PK로 사용한다.</p>
<pre><code>id BIGINT PK
</code></pre>
<h3>선택 이유</h3>
<ul>
<li>비즈니스 의미가 없는 surrogate key 사용</li>
<li>이름, 초대코드 등 변경 가능한 값을 식별자로 사용하지 않음</li>
<li>FK 참조가 단순함</li>
<li>데이터 증가 시 충분한 범위 확보 가능</li>
</ul>
<h2>공통 C/U/D 컬럼</h2>
<p>레코드의 생명주기를 일관되게 관리하기 위해 다음 컬럼을 기본 사용한다.</p>
<pre><code>created_at
updated_at
deleted_at
</code></pre>

컬럼 | 의미
-- | --
created_at | 레코드 최초 생성 시각
updated_at | 레코드 마지막 수정 시각
deleted_at | 논리 삭제 시각, 활성 데이터는 NULL


<h3>제약조건</h3>
<pre><code class="language-sql">PRIMARY KEY (id),

FOREIGN KEY (user_id)
    REFERENCES users(id),

UNIQUE (provider, provider_user_id)
</code></pre>
<h3>UNIQUE 이유</h3>
<pre><code class="language-sql">(KAKAO, 123456)
</code></pre>
<p>이라는 동일 외부 계정이 서로 다른 두 Meety 사용자에게 연결되는 것을 방지한다.</p>
<!-- notionvc: 893bfe84-c777-4078-a364-f73a438cf1bc -->

## 상태값

DB 전용 `ENUM`보다는 다음 방식을 기본으로 사용한다.

```
DB: VARCHAR (30) -> 30자로 모든 Enum 값들은 통일
Java: Enum
```

### 선택 이유

- 상태 추가 시 DB 컬럼 타입 변경 최소화
- Java Enum을 통한 타입 안정성 확보
- 비즈니스 상태 전이를 애플리케이션에서 관리 가능
- 특정 DB ENUM 구현에 대한 의존도 감소

<h2>멱등키</h2>
<p>시스템이 생성하는 멱등키는 다음 형식으로 통일한다.</p>
<pre><code>{행위}:{원본타입}:{원본ID}
</code></pre>
<p>같은 사건이면 항상 같은 값이 나와야 하므로 UUID나 타임스탬프를 사용하지 않고, 이미 확정된 원본 레코드의 식별자에서 유도한다. 사용자 액션에서 시작되는 요청은 클라이언트가 생성한 UUID를 그대로 사용한다.</p>

대상 | 키
-- | --
정기 적립 | EARN:SCHEDULE:{team_id}:{연도-주차}
크레딧 차감 | USE:AI_REQUEST:{request_id}
크레딧 복원 | RESTORE:AI_REQUEST:{request_id}
최초 요약 | SUMMARY:MEETING:{meeting_id}
지표 산출 | METRIC:MEETING:{meeting_id}
알림 | {알림종류}:{원본타입}:{원본ID}


<!-- notionvc: 3fd057a4-ec0a-48e0-a6c2-be743cb7b2be -->

<h1>1. 인증·사용자 도메인</h1>
<h2><code>users</code></h2>
<h3>역할</h3>
<p>Meety 서비스 자체의 사용자를 식별한다.</p>
<p>카카오 등의 외부 인증 정보는 사용자 자체의 정보와 생명주기가 다르므로 <code>user_auth_accounts</code>로 분리한다.</p>
<h3>컬럼</h3>

컬럼 | 타입 | NULL | Key / 제약 | 설명
-- | -- | -- | -- | --
id | BIGINT | X | PK | 사용자 식별자
created_at | DATETIME(6) | X |   | 사용자 생성 시각
updated_at | DATETIME(6) | X |   | 사용자 정보 마지막 수정 시각
deleted_at | DATETIME(6) | O |   | 회원 탈퇴에 따른 논리 삭제 시각

<h1>2. 팀 도메인</h1>
<h2><code>teams</code></h2>
<h3>역할</h3>
<p>Meety의 팀 스페이스 자체를 저장한다.</p>
<h3>컬럼</h3>

컬럼 | 타입 | NULL | Key / 제약 | 설명
-- | -- | -- | -- | --
id | BIGINT | X | PK | 팀 식별자
name | VARCHAR(20) | X |   | 팀 이름
created_at | DATETIME(6) | X |   | 생성 시각
updated_at | DATETIME(6) | X |   | 팀 정보 수정 시각
deleted_at | DATETIME(6) | O |   | 팀 논리 삭제 시각


<h3>제약조건</h3>
<pre><code class="language-sql">PRIMARY KEY (id),

FOREIGN KEY (team_id)
    REFERENCES teams(id),

FOREIGN KEY (user_id)
    REFERENCES users(id)
</code></pre>
<h3>INDEX</h3>
<pre><code class="language-sql">INDEX idx_team_blocks_team_user_deleted
(team_id, user_id, deleted_at)
</code></pre>
<p>가입 시에 현재 차단 여부 확인이 빈번하므로 세가지 컬럼 묶어서 복합 인덱스 처리 필요</p>
<!-- notionvc: 39f87539-5aec-45fd-9e8a-0302926fac47 -->

<h1>3. 회의 도메인</h1>
<h2><code>meetings</code></h2>
<h3>역할</h3>
<p>회의의 기본 정보, 예정 정보와 실제 진행 상태를 관리한다.</p>
<h3>컬럼</h3>

컬럼 | 타입 | NULL | Key / 제약 | 설명
-- | -- | -- | -- | --
id | BIGINT | X | PK | 회의 식별자
team_id | BIGINT | X | FK | teams.id
created_by_team_member_id | BIGINT | X | FK | 회의 생성 팀원
title | VARCHAR(20) | X |   | 회의 제목
purpose | VARCHAR(100) | X |   | 회의 목적
note | VARCHAR(200) | O |   | 비고
scheduled_at | DATETIME(6) | X |   | 회의 예정 시각
target_duration_minutes | SMALLINT | X | CHECK | 목표 회의 시간
status | VARCHAR(30) | X | Java Enum | WAITING / IN_PROGRESS / COMPLETED
started_at | DATETIME(6) | O |   | 실제 시작 시각
ended_at | DATETIME(6) | O | CHECK | 실제 종료 시각
created_at | DATETIME(6) | X |   | 생성 시각
updated_at | DATETIME(6) | X |   | 수정 시각
deleted_at | DATETIME(6) | O |   | 논리 삭제 시각


<h3>제약조건</h3>
<pre><code class="language-sql">PRIMARY KEY (id),

FOREIGN KEY (meeting_id)
    REFERENCES meetings(id),

FOREIGN KEY (team_member_id)
    REFERENCES team_members(id),

UNIQUE (meeting_id, team_member_id)
</code></pre>
<h3>UNIQUE 이유</h3>
<p>현재 구조는 입장할 때마다 row를 쌓는 이벤트 테이블이 아니라 <strong>한 회의의 한 참가자 row에서 참여 상태를 변경하는 구조</strong>다.</p>
<p>따라서 동일 회의·동일 팀원 중복 row를 방지한다.</p>
<!-- notionvc: 41d03ec5-7ce4-48f7-a30b-2d7964560d7e -->
<h1>4. 녹음·파일 도메인</h1>
<h2><code>recording_sessions</code></h2>
<h3>역할</h3>
<p>회의 한 건의 녹음 상태와 녹음 시작자, 일시정지 및 종료 정보를 관리한다.</p>
<h3>컬럼</h3>

컬럼 | 타입 | NULL | Key / 제약 | 설명
-- | -- | -- | -- | --
id | BIGINT | X | PK | 녹음 세션 식별자
meeting_id | BIGINT | X | FK, UK | 대상 회의
started_by_team_member_id | BIGINT | X | FK | 녹음 시작자
status | VARCHAR(30) | X | Java Enum | PREPARING / RECORDING / PAUSED / COMPLETED / FAILED
started_at | DATETIME(6) | O |   | 실제 녹음 시작 시각
paused_at | DATETIME(6) | O |   | 마지막 일시정지 시각
ended_at | DATETIME(6) | O | CHECK | 녹음 종료 시각
auto_end_at | DATETIME(6) | O | CHECK | 90분 자동 종료 예정 시각
created_at | DATETIME(6) | X |   | 세션 생성 시각
updated_at | DATETIME(6) | X |   | 상태 수정 시각
deleted_at | DATETIME(6) | O |   | 논리 삭제 시각


<h3>제약조건</h3>
<pre><code class="language-sql">PRIMARY KEY (id),

FOREIGN KEY (recording_session_id)
    REFERENCES recording_sessions(id)
</code></pre>
<h3>CHECK</h3>
<pre><code class="language-sql">CHECK (
    file_size_bytes IS NULL
    OR file_size_bytes &gt;= 0
),

CHECK (
    duration_ms IS NULL
    OR duration_ms &gt;= 0
),

CHECK (
    expires_at IS NULL
    OR stored_at IS NULL
    OR expires_at &gt;= stored_at
)
</code></pre>
<h3>CHECK 이유</h3>
<p>파일 크기와 재생 시간이 음수가 되는 것은 어떤 비즈니스 상태에서도 정상적이지 않으므로 DB에서 방지한다.</p>
<h3>INDEX</h3>
<p>녹음 세션별 조회가 필요할 것 같아</p>
<pre><code class="language-sql">INDEX idx_audio_files_recording_session
(recording_session_id)
</code></pre>
<p>해당 인덱스 추가</p>
<p>만약 세션당 회의 녹음 파일이 하나로 확정이 된다면 UK 값까지 고려 현재 V1에서는 고려사항은 아님</p>
<hr>
<!-- notionvc: dad10d80-3082-476b-9460-fad314178e59 -->
<h1>5. 전사·화자 도메인</h1>
<h2><code>transcript_speakers</code></h2>
<h3>역할</h3>
<p>STT가 인식한 화자를 특정 회의에 귀속시키고 실제 팀 멤버 또는 사용자 별칭과 연결한다.</p>
<h3>컬럼</h3>

컬럼 | 타입 | NULL | Key / 제약 | 설명
-- | -- | -- | -- | --
id | BIGINT | X | PK | 화자 식별자
meeting_id | BIGINT | X | FK, UK 일부 | 화자가 인식된 회의
mapped_team_member_id | BIGINT | O | FK | 연결된 실제 팀원
speaker_label | VARCHAR(30) | X | UK 일부 | STT 화자 식별값
custom_alias | VARCHAR(10) | O |   | 팀원이 아닌 화자 별칭
created_at | DATETIME(6) | X |   | 생성 시각
updated_at | DATETIME(6) | X |   | 매핑 수정 시각
deleted_at | DATETIME(6) | O |   | 논리 삭제 시각


<h3>제약조건</h3>
<pre><code class="language-sql">PRIMARY KEY (id),

FOREIGN KEY (meeting_id)
    REFERENCES meetings(id),

FOREIGN KEY (transcript_speaker_id)
    REFERENCES transcript_speakers(id),

UNIQUE (meeting_id, sequence_number)
</code></pre>
<h3>CHECK</h3>
<pre><code class="language-sql">CHECK (
    sequence_number &gt; 0
),

CHECK (
    started_at_ms &gt;= 0
),

CHECK (
    ended_at_ms IS NULL
    OR ended_at_ms &gt;= started_at_ms
)
</code></pre>
<h3><code>UNIQUE(meeting_id, sequence_number)</code> 이유</h3>
<p><code>sequence_number</code>는 화자별 순번이 아니라 <strong>회의 전체의 발화 순번</strong>으로 사용한다.</p>
<p>예:</p>
<pre><code>회의 10

1 → Jay
2 → Hoon
3 → Jay
4 → Chloe
</code></pre>
<p>따라서 같은 회의에 동일 sequence가 두 번 존재하는 것을 DB에서 차단한다.</p>
<h3>ID BIGINT</h3>
<p>현재 모든 도메인을 설계 구현 관점에서 BIGINT로 통일하기는 했지만 현재 테이블에서는 필수일 가능성이 있다.</p>
<p>만약 평균 5초 단위로 segment가 생성된다고 가정이 되고</p>
<p>서비스가 일 10000회 수준이라면 42.9억 기준으로 13개월 수준에서 소진가능</p>
<p>따라서 장기 누적 특성을 고려하면 BIGINT 선택 근거가 된다.</p>
<!-- notionvc: 98bd3d5a-37e4-4842-aedd-6c299e668f35 -->
<h1>6. 크레딧 도메인</h1>
<h2><code>team_credits</code></h2>
<h3>역할</h3>
<p>팀이 공유하는 크레딧의 현재 잔액을 관리한다. 팀당 정확히 한 행이며, 차감 시 이 행에 락을 걸어 동시성을 제어한다.</p>
<h3>컬럼</h3>

컬럼 | 타입 | NULL | Key / 제약 | 설명
-- | -- | -- | -- | --
id | BIGINT | X | PK | 팀 크레딧 식별자
team_id | BIGINT | X | FK, UK | teams.id
balance | BIGINT | X | CHECK | 현재 잔액
created_at | DATETIME(6) | X |   | 생성 시각
updated_at | DATETIME(6) | X |   | 잔액 변경 시각
deleted_at | DATETIME(6) | O |   | 논리 삭제 시각


<h3>제약조건</h3>
<pre><code class="language-sql">PRIMARY KEY (id),
UNIQUE (analysis_report_id, meeting_id)
</code></pre>
<h3>별도 테이블이 필요한 이유</h3>
<p>리포트 하나가 회의를 최대 10개 포함하므로 컬럼으로 표현할 수 없다. 또한 한 회의가 여러 리포트에 포함될 수 있어 다대다 관계다.</p>
<p>JSON 배열로 대체하면 회의 삭제 시 해당 회의를 참조하는 리포트를 찾는 역방향 조회에서 인덱스를 사용할 수 없다.</p>
<!-- notionvc: 73fd10d7-c750-437f-840b-d7ed892cf677 -->
<h1>8. 알림 도메인</h1>
<h2><code>notifications</code></h2>
<h3>역할</h3>
<p>회의, 크레딧, 팀, 리포트 이벤트에 대한 알림을 저장하고 읽음 상태를 관리한다.</p>
<h3>컬럼</h3>

컬럼 | 타입 | NULL | Key / 제약 | 설명
-- | -- | -- | -- | --
id | BIGINT | X | PK | 알림 식별자
team_id | BIGINT | X | FK | teams.id
user_id | BIGINT | X | FK, UK 일부 | users.id, 수신자
type | VARCHAR(30) | X | Java Enum | 알림 종류
idempotency_key | VARCHAR(100) | X | UK 일부 | 중복 생성 방지 키
reference_type | VARCHAR(30) | O | Java Enum | 이동 대상 종류
reference_id | BIGINT | O |   | 이동 대상 식별자
body | VARCHAR(255) | X |   | 알림 본문
is_read | BOOLEAN | X | DEFAULT FALSE | 읽음 여부
created_at | DATETIME(6) | X |   | 생성 시각
updated_at | DATETIME(6) | X |   | 읽음 처리 시각
deleted_at | DATETIME(6) | O |   | 논리 삭제 시각


<h3>제약조건</h3>
<pre><code class="language-sql">PRIMARY KEY (id),
UNIQUE (idempotency_key, user_id),
</code></pre>
<h3>CHECK</h3>
<pre><code class="language-sql">CHECK (
    (reference_type IS NULL AND reference_id IS NULL)
    OR (reference_type IS NOT NULL AND reference_id IS NOT NULL)
)
</code></pre>
<h3>CHECK 이유</h3>
<p>이동 대상은 종류와 식별자가 항상 함께 존재하거나 함께 없어야 한다. 한쪽만 있으면 클라이언트가 경로를 조립할 수 없다.</p>
<h3><code>UNIQUE(idempotency_key, user_id)</code> 이유</h3>
<p>알림 생성은 이벤트 처리 워커의 재시도나 다중 인스턴스 소비로 중복 실행될 수 있다. 중복 생성되면 사용자 화면에 동일 알림이 두 개 표시된다.</p>
<h3>수신자가 소속이 아닌 사용자를 참조하는 이유</h3>
<p>알림 수신자는 계정 단위다</p>
<h3><code>reference_type</code> / <code>reference_id</code> 설계</h3>
<p>알림 클릭 시 이동할 대상을 식별한다. 알림 종류마다 대상 테이블이 달라 다형성 참조이므로 물리 FK를 걸 수 없다.</p>
<p>이동 경로(URL) 자체는 저장하지 않는다.</p>
<pre><code>서버가 URL 저장
→ 프론트 라우팅 변경 시 저장된 알림 링크가 모두 깨짐
→ 웹과 앱 경로가 다르면 한 컬럼으로 대응 불가

종류 + 식별자만 저장
→ 라우팅은 화면의 관심사이므로 클라이언트가 조립
</code></pre>
<p>특정 탭으로 이동해야 하는 경우에도 별도 컬럼을 두지 않는다. 탭 정보는 서버 데이터가 아니라 알림 종류에서 유도되는 프론트 규칙이기 때문이다.</p>
<!-- notionvc: 643e5bf5-026e-486c-94e3-1e94d55a4ea9 -->
<h1>9. 주요 관계</h1>
<pre><code>users
 ├─ 1:N user_auth_accounts
 └─ 1:N team_members

teams
 ├─ 1:N team_members
 ├─ 1:N team_invitation_codes
 ├─ 1:N team_blocks
 └─ 1:N meetings

meetings
 ├─ 1:N meeting_participants
 ├─ 1:0..1 recording_sessions
 ├─ 1:N transcript_speakers
 └─ 1:N transcript_segments

recording_sessions
 └─ 1:N audio_files

transcript_speakers
 └─ 1:N transcript_segments
 
 teams
 ├─ 1:1 team_credits
 ├─ 1:N credit_ledgers
 ├─ 1:N ai_requests
 └─ 1:N notifications

users
 └─ 1:N notifications

team_members
 ├─ 1:N ai_requests
 └─ 1:N ai_chatbot_messages

ai_requests
 ├─ 1:0..1 ai_chatbot_messages
 ├─ 1:0..1 meeting_summaries
 ├─ 1:0..1 meeting_metrics
 └─ 1:0..1 analysis_reports

meetings
 ├─ 1:N ai_chatbot_messages
 ├─ 1:N meeting_summaries
 ├─ 1:1 meeting_metrics
 └─ 1:N analysis_report_meetings

analysis_reports
 └─ 1:N analysis_report_meetings
</code></pre>
<h1>10. 관계 설계 근거</h1>
<h2><code>users</code> - <code>user_auth_accounts</code></h2>
<pre><code>1 : N
</code></pre>
<p>서비스 사용자와 외부 인증 계정의 생명주기를 분리하고, 특정 OAuth 제공자에 대한 스키마 종속을 제거한다.</p>
<hr>
<h2><code>users</code> - <code>team_members</code></h2>
<pre><code>1 : N
</code></pre>
<p>서비스 사용자와 팀 소속 이력을 분리한다.</p>
<hr>
<h2><code>teams</code> - <code>team_invitation_codes</code></h2>
<pre><code>1 : N
</code></pre>
<p>한 시점의 활성 초대코드는 하나지만 재생성 전 코드 이력을 보존하기 위해 여러 row를 허용한다.</p>
<hr>
<h2><code>meetings</code> - <code>recording_sessions</code></h2>
<pre><code>1 : 0..1
</code></pre>
<p>회의는 녹음 시작 전에는 세션이 없을 수 있다.</p>
<p>녹음 이후 일시정지·재개·네트워크 복구는 같은 녹음 세션 안에서 처리한다.</p>
<hr>
<h2><code>meetings</code> - <code>transcript_speakers</code></h2>
<pre><code>1 : N
</code></pre>
<p>STT 화자는 회의별로 식별된다.</p>
<p>같은 <code>SPEAKER_01</code>이라도 다른 회의에서는 다른 사람일 수 있으므로 회의에 종속한다.</p>
<hr>
<h2><code>transcript_speakers</code> - <code>transcript_segments</code></h2>
<pre><code>1 : N
</code></pre>
<p>하나의 인식 화자는 여러 발화를 가진다.</p>
<p>화자와 실제 팀원 연결을 별도 테이블에서 관리하여 발화 row를 반복 수정하지 않도록 한다.</p>
<hr>
<h2><code>teams</code> - <code>team_credits</code></h2>
<pre><code>1 : 1
</code></pre>
<p>크레딧은 팀 단위로 공유되므로 팀당 잔액은 하나다. 1:1이지만 락 범위 분리와 데이터 소유 분리를 위해 별도 테이블로 유지한다.</p>
<hr>
<h2><code>teams</code> - <code>credit_ledgers</code></h2>
<pre><code>1 : N
</code></pre>
<p>잔액을 경유하지 않고 팀을 직접 참조한다. 잔액은 현재 상태이고 원장은 거래 기록이라 생명주기가 다르며, 팀 삭제 시 잔액만 정리하고 원장은 보존하는 선택을 열어둔다.</p>
<hr>
<h2><code>ai_requests</code> - 유형별 결과 테이블</h2>
<pre><code>1 : 0..1
</code></pre>
<p>요청 하나가 결과물 하나를 생성한다. 접수 후 처리 중이거나 실패한 요청은 결과가 완성되지 않으므로 0 또는 1이다.</p>
<p>방향은 결과 테이블이 요청을 참조한다. 요청이 먼저 생성되고 결과가 나중에 채워지는 순서와 일치하며, <code>ai_requests</code>에 유형별 참조를 두면 필드 네 개 중 셋이 항상 NULL이 된다.</p>
<hr>
<h2><code>meetings</code> - <code>meeting_summaries</code></h2>
<pre><code>1 : N
</code></pre>
<p>유효한 요약은 하나지만 재생성 이력을 회차로 누적하기 위해 여러 행을 허용한다.</p>
<hr>
<h2><code>meetings</code> - <code>meeting_metrics</code></h2>
<pre><code>1 : 1
</code></pre>
<p>회의당 지표는 하나이며 재산출 시 갱신한다.</p>
<hr>
<h2><code>analysis_reports</code> - <code>analysis_report_meetings</code> - <code>meetings</code></h2>
<pre><code>1 : N : 1
</code></pre>
<p>리포트 하나가 회의를 최대 10개 포함하고, 한 회의가 여러 리포트에 포함될 수 있어 다대다다. 연결 테이블을 명시적으로 두어 역방향 조회와 향후 속성 추가에 대응한다.</p>
<hr>
<h2><code>users</code> - <code>notifications</code></h2>
<pre><code>1 : N
</code></pre>
<p>알림은 계정 단위로 전달된다. 팀 소속이 아닌 사용자를 참조해 팀 이동 후에도 참조가 유효하도록 한다.</p>
<h1>11. 주요 제약조건</h1>

테이블 | 권장 제약 | 목적
-- | -- | --
user_auth_accounts | UNIQUE(provider, provider_user_id) | 외부 인증 계정 중복 연결 방지
meeting_participants | UNIQUE(meeting_id, team_member_id) | 동일 회의 참여 중복 방지
recording_sessions | UNIQUE(meeting_id) | 회의당 녹음 세션 최대 1개
transcript_speakers | UNIQUE(meeting_id, speaker_label) | 동일 회의 내 화자 식별자 중복 방지
transcript_segments | UNIQUE(meeting_id, sequence_number) | 회의 내 발화 중복 방지
team_invitation_codes | UNIQUE(code) | 초대코드 충돌 방지
team_credits | UNIQUE(team_id) | 팀당 잔액 행 1개 보장
credit_ledgers | UNIQUE(idempotency_key) | 정기 적립 중복, 차감 중복, 복원 중복 차단
ai_requests | UNIQUE(idempotency_key) | 요청 재전송 시 작업과 차감 1회만 생성
ai_chatbot_messages | UNIQUE(ai_request_id) | 요청당 결과 1건
meeting_summaries | UNIQUE(ai_request_id) | 요청당 결과 1건
meeting_summaries | UNIQUE(meeting_id, version) | 동일 회의의 동일 회차 중복 차단
meeting_metrics | UNIQUE(ai_request_id) | 요청당 결과 1건
meeting_metrics | UNIQUE(meeting_id) | 회의당 지표 1건
analysis_reports | UNIQUE(ai_request_id) | 요청당 결과 1건
analysis_report_meetings | UNIQUE(analysis_report_id, meeting_id) | 동일 회의 중복 포함 차단
notifications | UNIQUE(idempotency_key, user_id) | 동일 이벤트 알림 중복 생성 차단


<!-- notionvc: 49afddc3-c21e-46c3-92d8-89f7a42411b1 -->


<h1>12. 정규화 설계</h1>
<h2>사용자와 인증 계정 분리</h2>
<pre><code>users
user_auth_accounts
</code></pre>
<p>특정 OAuth 제공자에 종속되지 않도록 분리하였다.</p>
<hr>
<h2>사용자와 팀 소속 분리</h2>
<pre><code>users
team_members
</code></pre>
<p>서비스 계정과 팀 소속 생명주기를 분리하였다.</p>
<hr>
<h2>전사 화자와 발화 분리</h2>
<pre><code>transcript_speakers
transcript_segments
</code></pre>
<p>화자 정보를 발화마다 반복 저장하지 않는다.</p>
<h2>잔액과 원장 분리</h2>
<pre><code>team_credits
credit_ledgers
</code></pre>
<p>현재 상태와 거래 이력을 분리한다. 잔액은 원장 합계로 유도할 수 있는 중복 데이터지만, 동시 차감 시 락을 걸 대상이 필요하고 매 조회마다 전체 합산을 할 수 없으므로 유지한다.</p>
<hr>
<h2>처리 상태와 결과물 분리</h2>
<pre><code>ai_requests
ai_chatbot_messages / meeting_summaries / meeting_metrics / analysis_reports
</code></pre>
<p>네 유형이 공유하는 처리 상태를 한 곳에 모으고 결과물만 분리한다. 상태와 멱등키가 네 벌로 중복되는 것을 방지한다.</p>
<hr>
<h2>리포트와 대상 회의 분리</h2>
<pre><code>analysis_reports
analysis_report_meetings
</code></pre>
<p>다대다 관계이므로 연결 테이블로 분리한다. 대상 회의를 컬럼이나 JSON 배열로 저장하면 역방향 조회에 인덱스를 사용할 수 없다.</p>
<h1>13. 향후 확장성</h1>
<h2>외부 인증 제공자 확장</h2>
<p>현재 카카오 로그인을 사용하지만 <code>user_auth_accounts.provider</code>를 통해 Google, Naver 등 다른 인증 제공자를 추가할 수 있다.</p>
<p><code>users</code> 스키마 변경은 필요하지 않다.</p>
<hr>
<h2>팀 재가입 이력</h2>
<p><code>team_members</code>를 물리 삭제하지 않고 소속 종료 정보를 유지하므로 탈퇴·강퇴 이력 관리가 가능하다.</p>
<hr>
<h2>초대코드 재생성 이력</h2>
<p>초대코드를 UPDATE하지 않고 신규 row로 생성하므로 과거 발급 및 무효화 이력을 추적할 수 있다.</p>
<hr>
<h2>화자 매핑 확장</h2>
<p>현재 사용자가 직접 팀원 또는 별칭을 매핑하지만, 향후 AI가 화자를 자동 매핑하는 기능이 추가되더라도 <code>transcript_speakers</code>를 중심으로 확장 가능하다.</p>
<hr>
<h2>파일 비동기 처리 확장</h2>
<p><code>audio_files.status</code>를 별도로 관리하므로:</p>
<pre><code>UPLOADING
AVAILABLE
UPLOAD_FAILED
DELETE_PENDING
DELETE_FAILED
</code></pre>
<p>등 파일 저장 및 삭제 과정의 비동기 상태를 표현할 수 있다.</p>
<h2>AI 작업 유형 추가</h2>
<p>새로운 AI 기능이 추가되어도 <code>ai_requests.request_type</code>에 값을 추가하고 결과 테이블 하나만 만들면 된다. 상태 관리, 멱등성, 크레딧 연계, 재시도는 기존 구조를 그대로 사용한다.</p>
<hr>
<h2>크레딧 정책 변경</h2>
<p>차감 단가와 적립 정책이 바뀌어도 원장 구조는 변경되지 않는다. <code>source_type</code>에 값을 추가하면 새로운 크레딧 사용처를 수용할 수 있다.</p>
<p>잔액이 소수 단위로 변경될 경우 <code>BIGINT</code>에서 <code>DECIMAL</code>로 전환하면 되며, 이 방향의 마이그레이션은 기존 값이 그대로 옮겨가는 무손실 변경이다.</p>
<hr>
<h2>알림 종류 추가</h2>
<p><code>type</code>과 <code>reference_type</code>에 값을 추가하고 프론트에 이동 규칙을 추가하면 된다. 서버는 대상 종류와 식별자만 제공하므로 화면 구조가 바뀌어도 저장된 데이터에 영향이 없다.</p>
<p>식별자가 둘 이상 필요한 알림이 등장하면 그 시점에 컬럼을 추가하며, 기존 알림은 <code>reference_id</code>를 그대로 사용해 공존시킬 수 있다.</p>
<hr>
<!-- notionvc: abef658d-3d2f-44df-84d8-376b9ed42c83 -->