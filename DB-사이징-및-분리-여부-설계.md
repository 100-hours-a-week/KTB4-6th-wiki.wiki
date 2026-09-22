## 0. 전제

- Meety V1 DB는 EC2 t3.micro에서 Redis와 동거하는 구조다.
- [서비스 확장 MAU 및 RPS 가정](https://github.com/100-hours-a-week/KTB4-6th-wiki/wiki/%EC%84%9C%EB%B9%84%EC%8A%A4-%ED%99%95%EC%9E%A5-MAU-%EB%B0%8F-RPS-%EA%B0%80%EC%A0%95)에서 V2 목표 시점(도입 후 3년) 목표 MAU는 250,000명이며, 목표 피크 RPS는 약 44.2, 최악 피크 RPS는 약 88.8로 설정했다.
- [RPS 산정 과정](https://github.com/100-hours-a-week/KTB4-6th-wiki/wiki/RPS-%EC%82%B0%EC%A0%95-%EA%B3%BC%EC%A0%95)에서 Read:Write 비율은 21:1(약 95% Read)로, read-heavy 서비스다.
  - V2에서 추가되는 "발화 저장" 이벤트는 회의 진행 중 계속 이어지는 상시 쓰기 스트림으로, 목표 30.0 / 최악 45.0 RPS를 차지해 전체 RPS 중 쓰기 부하의 대부분을 차지한다.
  - 나머지(회의 조회, 챗봇, 대시보드)는 read 중심이다.
- 인프라 담당자는 1명뿐이라, 운영 복잡도가 낮은 구성을 우선한다.
- 아래 값들은 현재 확보한 벤치마크와 문헌 근거로 설계 단계에서 우선 결정한 값이다. 프로덕션 배포 후 실측 모니터링 결과로 값을 바꿔야 하는 조건을 항목별로 남긴다.

## 1. 결정 사항

``````mermaid
flowchart TB
    ALB["ALB"]

    subgraph VPC["VPC · us-east-2(오하이오)"]
        subgraph AZA["AZ-a"]
            APPA["ECS Task"]
            PRIMARY[("EC2 t4g.small
MySQL Primary
쓰기 전담")]
        end
        subgraph AZB["AZ-b"]
            APPB["ECS Task"]
            REPLICA[("EC2 t4g.small
MySQL Read Replica
읽기 분산")]
        end
    end

    ALB --> APPA
    ALB --> APPB
    APPA -->|쓰기| PRIMARY
    APPB -->|쓰기| PRIMARY
    APPA -->|읽기| REPLICA
    APPB -->|읽기| REPLICA
    PRIMARY -.->|비동기 복제 binlog| REPLICA
    REPLICA -.->|Primary 장애 시 수동 승격| PRIMARY
``````

- 인스턴스: t4g.small(부족하면 medium) 2대 — Primary 1대, Read Replica 1대
- 배포 방식: RDS가 아니라 EC2에 직접 MySQL을 설치해서 자체 구축
- AZ 배치: 두 인스턴스를 서로 다른 AZ에 배치(같은 AZ에 두면 SPOF 제거라는 애초 목적이 무의미해지므로)
- 복제 방향: Primary가 쓰기 전담, Replica가 읽기 분산 담당(회의 조회, 대시보드 burst 등)
- 페일오버: 자동화 없음 — Primary 장애 시 인프라 담당자가 Replica를 수동으로 Primary로 승격

> 결정하게 된 이유는 아래 판단 흐름대로 설명한다.

```mermaid
flowchart TD
    A[처리량: 단일 인스턴스로 최악 피크 RPS 처리 가능한가? - 1절 벤치마크] -->|가능| B[t4g.small~medium으로 스케일업]
    B --> C[가용성: SPOF가 남아있는가?]
    C -->|남음 - 사이즈와 무관하게 해결 안 됨| D[분리 방식 선택]
    D -->|Partitioning: 서버 1대 유지, SPOF 미해결| E1[제외]
    D -->|Sharding: 대용량/쓰기병목 조건 미해당| E2[제외]
    D -->|Replication: SPOF 제거 + 읽기 확장| F[Replication 채택]
    F --> G[Read:Write 비율 확인]
    G -->|21:1, Read-heavy| H[Master + Read Replica 채택]
    G -->|Write-heavy였다면| I[Multi-Master 검토 - 해당 없음]
    H --> J[배포 방식: EC2 자체 구축 vs RDS]
    J -->|비용 3.4~5배, 인프라 1인 + 기존 EC2 운영 경험| K[EC2 자체 구축 채택]
    J -->|예산 여유 확보 또는 SLA상 자동 페일오버 필수| L[RDS Multi-AZ 재검토]
```

## 2. DB 인스턴스 사이즈

t3.micro(현재 V1 스펙)에서 t4g.small ~ medium급(2 vCPU / 2 ~ 4GB)으로 스케일업한다.

**근거**

이 스펙보다 낮거나 비슷한 조건의 여러 벤치마크 자료가 모두 Meety V2 최악 피크(88.8 RPS)를 여유 있게 상회한다.

| 스펙 | 처리량 | 최악 피크(88.8) 대비 배율 |
|---|---|---|
| 버퍼풀 2GB / 데이터 24GB (메모리 압박 최악조건) | 530~813 TPS | 약 6~9배 |
| 4 vCPU / 32GB × 3노드 HA | 2,300~18,000 QPS | 약 26배~ |
| 16 vCPU / 128GB (r5.4xlarge) | 5,686~6,956 TPS | 약 64~78배 |
| 64 vCPU / 512GB (db.r5.16xlarge) | 6,984~13,397 TPS | 약 78~151배 |
| 96 vCPU / 384GB (db.m7i.24xlarge) | 순수 쓰기 144,000 TPS | 약 1,600배 |

  > 출처
  > - [MySQL Ecosystem Performance Benchmark Report - Percona, 10개 InnoDB 호환 엔진 대상 sysbench 벤치마크](https://www.percona.com/blog/2026-mysql-ecosystem-performance-benchmark-report/) 
  > - [관리형 Postgres 제품별 QPS 비교 - PlanetScale benchmarks](https://planetscale.com/benchmarks)
  > - [pgbench 50:50 read-write - AWS 공식 문서](https://docs.aws.amazon.com/whitepapers/latest/optimizing-postgresql-on-ec2-using-ebs/postgresql-benchmark-observations-and-considerations.html)
  > - [Benchmark Amazon RDS for PostgreSQL with Dedicated Log Volumes - AWS 공식 블로그](https://aws.amazon.com/blogs/database/benchmark-amazon-rds-for-postgresql-with-dedicated-log-volumes/)
  > - [DBOS, 오픈소스 재현 가능, WAL 병목까지 실측 분석 - dbos 블로그](https://www.dbos.dev/blog/benchmarking-workflow-execution-scalability-on-postgres)

가장 낮은 사양(메모리 압박 최악조건, t4g.small/medium보다도 열악한 조건)조차 최악 피크의 6배 이상을 처리한다. 따라서 t3.micro보다 한두 단계 위인 t4g.small~medium급이면 처리량 자체는 문제가 되지 않을 것으로 판단한다.

대안은 다음과 같다.

| 사이즈 후보 | 특징 | 채택 여부 |
|---|---|---|
| t3.micro (현재) | V1 기준 스펙. RAM 1GB로 실제 부하 감당 여부가 불확실해 이번 재설계의 출발점이 됨 | 제외 |
| t4g.small / medium (2 vCPU / 2~4GB) | 위 벤치마크 자료들이 이 스펙 안팎에서도 충분한 처리량을 보여줌. burstable이라 상시 비용도 낮음 | **채택** |
| m/r 계열 이상 (4 vCPU 이상, non-burstable) | 처리량 여유는 더 크지만, 현재 필요 RPS 대비 과한 스펙이라 QA 목적 서비스 예산에 맞지 않음 | 제외 |

**감수한 단점 — burstable 인스턴스의 CPU 크레딧 소진 리스크와 간접 추정의 한계**

- 위 벤치마크 자료들은 t4g.small/medium을 정확히 겨냥한 자료가 아니라, 그보다 낮은 조건과 높은 조건 양쪽에서 확인된 수치로 간접 추정한 것이다. t4g 계열 자체의 신뢰도 있는 벤치마크는 조사 범위 내에서 찾지 못했다.
- t 시리즈는 burstable 인스턴스라 CPU 크레딧이 소진되면 베이스라인 성능으로 급격히 떨어진다. 지속적인 고부하(특히 발화 저장처럼 상시 쓰기가 이어지는 경우) 상황에서 이 특성이 실제로 문제가 되는지는 확인되지 않았다.

**부하 실측 후 변경 필요** — 배포 후 CloudWatch로 CPUUtilization, CPUCreditBalance, 실제 RPS를 모니터링한다. CPU 크레딧이 반복적으로 소진되거나 응답 지연이 발생하면 non-burstable(m/r 계열) 인스턴스로 전환한다.

## 3. DB 분리 여부 및 방식

스케일업을 하면 처리량 문제는 해결되지만, SPOF 문제는 남아있어 가용성에 직접적인 영향을 주고 안정성이 낮아진다.

이 문제는 인스턴스를 아무리 키워도 해결되지 않고, 별도 인스턴스로 분리해야만 해결된다.

분리 방식으로 **Replication**을 채택한다.

DB를 분리하는 방법은 크게 셋으로 나뉘는데, 목적 자체가 다르다.

- **Partitioning은 배제한다.** 같은 서버 안에서만 데이터를 나누는 방식이라 서버가 1대인 건 그대로다. 지금 풀어야 할 문제(SPOF, 가용성)를 애초에 풀지 못한다.
- **Sharding은 배제한다.** Sharding이 필요한 조건(단일 서버가 못 담을 데이터 크기, 쓰기 자체가 병목)에 Meety는 해당하지 않는다. 1절 벤치마크에서 이미 확인했듯 단일 노드 쓰기 처리량은 최악 피크 대비 수 배~수천 배 여유가 있고, MAU 25만 규모에서 데이터 크기도 단일 서버가 못 담을 수준이 아니다.
- **Replication을 채택한다.** 필요한 건 SPOF 제거와 읽기 확장이고, Replication이 정확히 이 문제를 푼다.

분리 방식 대안 비교는 다음과 같다.

|  | Partitioning | Sharding | Replication |
| --- | --- | --- | --- |
| 데이터 위치 | 한 테이블을 여러 파티션으로 나누되, **같은 서버 인스턴스** 안에 둔다 | 데이터를 나눠서 **서로 다른 서버**에 분산 저장한다 | **동일한 데이터**를 여러 서버에 복제한다 |
| 서버 대수 | 1대(단일 인스턴스 유지) | 여러 대 | 여러 대 |
| 주로 푸는 문제 | 큰 테이블의 쿼리 성능(파티션 프루닝), 오래된 데이터 관리 | 단일 서버가 저장/처리 못 할 만큼 큰 데이터셋, 쓰기 처리량 자체가 병목 | 읽기 확장, 가용성(SPOF 제거) |
| SPOF 해결 여부 | 해결 안 됨(여전히 서버 1대) | 해결됨 | 해결됨 |
| 대가 | 파티션 키 설계, 파티션 간 쿼리 오버헤드 | 크로스 샤드 조인 불가/복잡, 리밸런싱 비용, 애플리케이션 복잡도 급증 | 복제 지연, 저장 공간 중복 |
| 채택 여부 | 제외 | 제외 | **채택** |

> 위 표에서 보듯, Partitioning은 서버 대수가 그대로라 SPOF를 해결하지 못하고, Sharding은 Meety 규모에서는 필요하지 않은 복잡도(크로스 샤드 조인 불가, 리밸런싱)를 추가한다.
>
> Replication만 복제 지연과 저장 공간 중복이라는 비교적 가벼운 대가로 SPOF 제거와 읽기 확장을 동시에 얻는다. 구체적인 복제 구성은 3절에서 다룬다.

## 4. 복제 구성 — Master + Read Replica

**Master(Primary) 1대 + Read Replica 1대 구성**으로 채택한다.

**근거**

- Read:Write = 21:1로 읽기가 압도적이다. 필요한 건 쓰기 확장이 아니라 읽기 확장이므로, 쓰기를 여러 노드로 분산하는 멀티 마스터보다 쓰기는 Primary 하나로 감당하고 읽기를 Replica로 분산하는 구조가 워크로드 특성에 맞는다.
- 대시보드 이벤트는 평상시 0.51 RPS에서 최악 시 23.15 RPS로 46배 튀는 burst 패턴을 보인다. 이런 순간 read 부하를 Primary가 그대로 받으면 다른 요청(회의 상세보기 등)에도 영향을 줄 수 있는데, Replica로 분리하면 이 영향을 줄일 수 있다.
- 발화 저장(상시 쓰기 스트림, 목표 30.0 / 최악 45.0 RPS)은 Primary가 전담한다. 1절에서 확인한 단일 인스턴스 처리량(최소 500 TPS대)에 비해 충분히 낮은 수준이라 Primary 하나로 감당 가능하다고 판단한다.
- Primary-Replica는 MySQL이 기본으로 지원해 인프라 1인 체제에서 추가 구성 부담이 없다.

복제 구성 대안은 다음과 같다.

|  | Primary-Replica(Master-Slave) | Multi-Master | Leaderless(리더리스) |
| --- | --- | --- | --- |
| 쓰기 노드 | 1개(Primary)만 쓰기 허용 | 여러 노드가 모두 쓰기 허용 | 모든 노드가 대등하게 쓰기 허용, 리더 없음 |
| 읽기 노드 | Replica로 분산 가능 | 모든 노드 | 모든 노드 |
| 충돌 해결 | 불필요(쓰기가 한 곳에서만 발생) | 필요(동시 쓰기 시 last-write-wins, 벡터 클럭 등) | 필요(벡터 클럭, CRDT 등) + 읽기 시 쿼럼(W+R>N)으로 최신값 보정 |
| SPOF | Primary 장애 시 페일오버 필요(짧은 다운타임) | 없음 | 없음 |
| 트랜잭션/조인 | RDBMS 표준 지원 | RDBMS 지원하나 충돌 검증 오버헤드 있음 | 대부분 미지원 — 강한 일관성과 조인을 포기하는 대신 가용성을 얻는 모델 |
| 대표 구현체 | MySQL 기본 복제(binlog), PostgreSQL Streaming Replication | MySQL Group Replication(멀티 프라이머리 모드), Galera Cluster | Cassandra, DynamoDB, Riak — MySQL 등 전통 RDBMS는 기본 지원 없음 |
| 적합한 워크로드 | Read-heavy, 강한 일관성 필요 | 멀티 리전 동시 쓰기, 매우 높은 쓰기 가용성 필요 | 매우 높은 쓰기 처리량/가용성 우선, 결과적 일관성 허용 |
| 채택 여부 | **채택** | 제외 | 제외 |

위 표에서 보듯, Multi-Master와 Leaderless는 모두 SPOF를 없애지만 Meety에는 없는 요구(쓰기 확장, 충돌 해결)에 대응하기 위한 구조라 불필요한 복잡도를 추가한다. Meety에 대입하면 다음과 같다.

- **Multi-Master 배제.** 쓰기가 병목이 아니므로(1절 벤치마크 참고) 여러 노드에 쓰기를 분산할 실익이 없고, 충돌 해결 비용만 추가된다.
- **Leaderless 배제.** MySQL 자체가 이 모델을 지원하지 않아 Cassandra 같은 별도 시스템 도입이 필요하고, Meety는 회의, 크레딧처럼 트랜잭션과 조인이 필요한 관계형 데이터가 많아 이 모델의 전제(강한 일관성, 조인 포기)와 맞지 않는다.

**감수한 단점 — 운영 복잡도 증가**

- 애플리케이션 레벨에서 read/write 커넥션을 분기하는 로직이 필요하다.
- 복제 지연(replication lag)이 발생할 수 있어, "쓰기 직후 바로 읽는" 시나리오(예: 회의 생성 직후 조회)에서 일관성 문제가 생길 수 있다.
- 인프라 담당 1인 체제에서 복제 상태 모니터링, 장애 시 페일오버까지 추가로 관리해야 한다.

**부하 실측 후 변경 필요** — 배포 후 복제 지연 수치와 Replica의 실제 read 처리 비중을 모니터링한다. 지연이 서비스에 체감될 정도로 크면 즉시 일관성이 필요한 경로(회의 생성 직후 조회 등)만 Primary로 강제 라우팅하는 예외 처리를 추가한다. Replica 하나로 대시보드 burst를 감당하지 못하면 Replica를 추가한다.

## 5. 배포 방식 — 자체 구축(EC2) vs 관리형(RDS)
 
**EC2 자체 구축**을 채택한다.
 
**근거**
 
동일한 Primary + Read Replica 2노드 구성을 기준으로, EC2 자체 구축과 RDS(Single-AZ / Multi-AZ)의 인스턴스 요금을 비교하면 다음과 같다.
 
| 구성 | 인스턴스 단가(오하이오, db/t4g.small 기준) | 1노드 월 비용(인스턴스+스토리지 30GB) | Primary+Replica 2노드 합계 |
|---|---|---|---|
| EC2 자체 구축 | $0.0168/h | 약 $14.66 | 약 **$29.32** |
| RDS Single-AZ | $0.065/h | 약 $49.85 | 약 **$99.70** |
| RDS Multi-AZ(대기 1개) + Replica는 Single-AZ | Primary $0.13/h(2인스턴스 분), Replica $0.065/h | Primary 약 $97.30 | 약 **$147.15** |
 
  > 출처
  > - [Amazon EC2 On-Demand Pricing - AWS 공식 문서](https://aws.amazon.com/ec2/pricing/on-demand/)
  > - [Amazon RDS for MySQL pricing - AWS 공식 문서](https://aws.amazon.com/rds/mysql/pricing/)
  > - [t4g.small pricing - Economize Cloud](https://www.economize.cloud/resources/aws/pricing/ec2/t4g.small/)
  > - [db.t4g.small pricing and specs - Vantage](https://instances.vantage.sh/aws/rds/db.t4g.small)
  > - [RDS Multi-AZ vs Single-AZ: You Pay for Two Databases - Usage.ai](https://www.usage.ai/blogs/aws/rds-multi-az-vs-single-az-you-pay-for-two-databases/)
 
- **RDS Single-AZ는 배제한다.**
  - 같은 2노드(Primary+Replica) 구성 기준으로 EC2 대비 약 3.4배(월 70달러 이상) 비싸다.
  - 그런데도 자동 페일오버를 제공하지 않아 2절에서 정의한 가용성 목표(SPOF 제거)를 얻지 못한다.
  - 관리형 비용은 지불하면서 정작 필요했던 이점은 받지 못하는, 비용 대비 가장 비효율적인 조합이다.
- **RDS Multi-AZ는 배제한다.**
  - 자동 페일오버를 온전히 얻을 수 있지만, EC2 대비 약 5배(월 118달러) 비용 차이가 난다.
  - 아직 실제 트래픽이 MAU 25만이라는 설계 목표치에 도달하지 않은 단계라, 지금 이 비용을 들여 확보할 이점은 아니라고 판단한다.
- **EC2 자체 구축을 채택한다.**
  - 비용 차이를 감수하고 자동화를 사는 것보다, 기존 운영 방식을 확장하는 쪽이 지금 단계에서는 근거가 더 명확하다.
 
**감수한 단점 — 페일오버와 백업 자동화를 직접 구현해야 함**
 
- Multi-AZ가 제공하는 자동 페일오버(수십 초~수 분 내 전환)가 없다. Primary 장애 시 Replica를 Primary로 승격하는 과정을 인프라 담당자가 직접 판단하고 수행해야 하며, 그동안 쓰기 요청은 처리되지 않는다.
- 백업(스냅샷, PITR)을 cron + mysqldump(또는 EBS 스냅샷) 스크립트로 직접 구현하고, 백업 파일의 S3 업로드·보존 주기까지 관리해야 한다.
- 마이너 버전 패치, 보안 업데이트를 직접 확인하고 다운타임을 스케줄링해야 한다. RDS처럼 유지보수 윈도우 지정만으로 자동 적용되지 않는다.

**부하 실측 후 변경 필요** — 다음 중 하나에 해당하면 RDS(Multi-AZ)로 전환을 재검토
- 실제 MAU·RPS가 0절에서 가정한 목표치(MAU 25만, 최악 피크 88.8 RPS)에 근접했을 때
- Primary 장애 대응까지의 수동 복구 시간이 서비스 SLA에 영향을 줄 정도로 반복될 때
- 예산 여유가 확보되어 월 100달러 이상의 관리형 비용이 운영 부담 감소 대비 합리적이라고 판단될 때.

## 6. 결론과 변경 조건
 
| 항목 | 결정값 | 근거 요약 | 변경 조건 |
|---|---|---|---|
| 인스턴스 사이즈 | t4g.small~medium(2 vCPU / 2~4GB) | 최악 조건 벤치마크(530+ TPS)조차 최악 피크(88.8) 대비 6배 이상 | 부하 실측 후 CPU 크레딧 소진, 응답 지연 확인되면 non-burstable로 전환 |
| 분리 여부 | 분리(가용성 목적) | 처리량은 단일 인스턴스로 충분하나 SPOF는 사이즈와 무관하게 남음 | 가용성 목표가 낮아지면(예: 예산 압박 심화) 단일 인스턴스로 재검토 |
| 복제 구성 | Master + Read Replica 1대 | Read:Write 21:1, 대시보드 burst 대응 | 복제 지연 문제 발생 시 라우팅 예외 처리 추가, Replica 부하 초과 시 증설 |
| 배포 방식 | EC2 자체 구축 | RDS 대비 2노드 기준 3.4~5배 비용, 인프라 1인 + 기존 EC2 운영 경험 | 실제 트래픽이 목표치에 근접하거나 수동 페일오버 부담이 커지면 RDS Multi-AZ로 전환 |
 
**공통 전제**
 
- 위 결정은 모두 설계 단계의 추정이며, 실제로는 배포 후 CloudWatch와 Performance Insights 등으로 지속 모니터링하며 조정하는 것을 전제로 한다.
- t4g.small/medium을 직접 겨냥한 신뢰도 높은 벤치마크는 확보하지 못했다는 한계를 인지하고, 배포 초기 단계에서 우선적으로 실측 벤치마크(pgbench)를 진행해 이 문서의 값을 검증한다.