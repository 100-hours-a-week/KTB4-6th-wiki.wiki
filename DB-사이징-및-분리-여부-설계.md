## 0. 전제

- Meety V1 DB는 EC2 t3.micro에서 Redis와 동거하는 구조다.
- V2 목표 시점(도입 후 3년) 목표 MAU는 250,000명이며, 목표 피크 RPS는 약 44.2, 최악 피크 RPS는 약 88.8이다.
  > 출처
  > - [서비스 확장 MAU 및 RPS 가정](https://github.com/100-hours-a-week/KTB4-6th-wiki/wiki/%EC%84%9C%EB%B9%84%EC%8A%A4-%ED%99%95%EC%9E%A5-MAU-%EB%B0%8F-RPS-%EA%B0%80%EC%A0%95)
- Read:Write 비율은 21:1(약 95% Read)로, read-heavy 서비스다.
  > 출처
  > - [RPS 산정 과정](https://github.com/100-hours-a-week/KTB4-6th-wiki/wiki/RPS-%EC%82%B0%EC%A0%95-%EA%B3%BC%EC%A0%95)
- V2에서 추가되는 "발화 저장" 이벤트는 회의 진행 중 계속 이어지는 상시 쓰기 스트림으로, 목표 30.0 / 최악 45.0 RPS를 차지해 전체 RPS 중 쓰기 부하의 대부분을 차지한다. 나머지(회의 조회, 챗봇, 대시보드)는 read 중심이다.
- 인프라 담당자는 1명뿐이라, 운영 복잡도가 낮은 구성을 우선한다.
- 이 문서는 (1) DB 인스턴스 사이즈, (2) DB 분리 여부와 그 목적, (3) 분리한다면 어떤 구성(멀티 마스터 vs Master+Replica)으로 할지 세 가지를 다룬다.
- 아래 값들은 현재 확보한 벤치마크·문헌 근거로 설계 단계에서 우선 결정한 값이다. 프로덕션 배포 후 실측 모니터링 결과로 값을 바꾸는 조건을 항목별로 남긴다.

## 1. DB 인스턴스 사이즈

t3.micro(현재 V1 스펙)에서 t4g.small~medium급(2 vCPU / 2~4GB)으로 스케일업한다.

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
  > - [2026 – MySQL Ecosystem Performance Benchmark Report](https://www.percona.com/blog/2026-mysql-ecosystem-performance-benchmark-report/) (Percona, 10개 InnoDB 호환 엔진 대상 sysbench 벤치마크)
  > - [PlanetScale benchmarks](https://planetscale.com/benchmarks) (관리형 Postgres 제품별 QPS 비교)
  > - [PostgreSQL benchmark observations and considerations](https://docs.aws.amazon.com/whitepapers/latest/optimizing-postgresql-on-ec2-using-ebs/postgresql-benchmark-observations-and-considerations.html) (AWS 공식 백서, pgbench 50:50 read-write)
  > - [Benchmark Amazon RDS for PostgreSQL with Dedicated Log Volumes](https://aws.amazon.com/blogs/database/benchmark-amazon-rds-for-postgresql-with-dedicated-log-volumes/) (AWS 공식 블로그)
  > - [Benchmarking How Workflow Execution Scales on Postgres](https://www.dbos.dev/blog/benchmarking-workflow-execution-scalability-on-postgres) (DBOS, 오픈소스 재현 가능, WAL 병목까지 실측 분석)

가장 낮은 사양(메모리 압박 최악조건, t4g.small/medium보다도 열악한 조건)조차 최악 피크의 6배 이상을 처리한다. 따라서 t3.micro보다 한두 단계 위인 t4g.small~medium급이면 처리량 자체는 문제가 되지 않을 것으로 판단한다.

대안은 다음과 같다.

| 사이즈 후보 | 특징 | 채택 여부 |
|---|---|---|
| t3.micro (현재) | V1 기준 스펙. RAM 1GB로 실제 부하 감당 여부가 불확실해 이번 재설계의 출발점이 됨 | 제외 |
| t4g.small / medium (2 vCPU / 2~4GB) | 위 벤치마크 자료들이 이 스펙 안팎에서도 충분한 처리량을 보여줌. burstable이라 상시 비용도 낮음 | 채택 |
| m/r 계열 이상 (4 vCPU 이상, non-burstable) | 처리량 여유는 더 크지만, 현재 필요 RPS 대비 과한 스펙이라 QA 목적 서비스 예산에 맞지 않음 | 제외 |

**감수한 단점 — burstable 인스턴스의 CPU 크레딧 소진 리스크와 간접 추정의 한계**

- 위 벤치마크 자료들은 t4g.small/medium을 정확히 겨냥한 자료가 아니라, 그보다 낮은 조건과 높은 조건 양쪽에서 확인된 수치로 간접 추정한 것이다. t4g 계열 자체의 신뢰도 있는 벤치마크는 조사 범위 내에서 찾지 못했다.
- t 시리즈는 burstable 인스턴스라 CPU 크레딧이 소진되면 베이스라인 성능으로 급격히 떨어진다. 지속적인 고부하(특히 발화 저장처럼 상시 쓰기가 이어지는 경우) 상황에서 이 특성이 실제로 문제가 되는지는 확인되지 않았다.

**부하 실측 후 변경 필요** — 배포 후 CloudWatch로 CPUUtilization, CPUCreditBalance, 실제 RPS를 모니터링한다. CPU 크레딧이 반복적으로 소진되거나 응답 지연이 발생하면 non-burstable(m/r 계열) 인스턴스로 전환한다.

## 2. DB 분리 여부

스케일업(단일 인스턴스 사이즈 상향)만으로 처리량 문제는 해결되므로, 분리의 목적은 확장이 아니라 **가용성(SPOF 제거)**으로 한정한다.

**근거**

- 위에서 확인했듯, 단일 인스턴스로도 최악 피크 RPS 대비 수 배~수천 배의 여유가 있다. 따라서 "처리량이 부족해서 분리해야 한다"는 근거는 성립하지 않는다.
- 반면 단일 인스턴스 구성은 장애 시 서비스 전체가 중단되는 SPOF 문제가 여전히 남는다. 이 문제는 인스턴스를 아무리 키워도 해결되지 않고, 별도 인스턴스로 분리해야만 해결된다.
- 따라서 분리 여부는 순수하게 "SPOF를 얼마나 신경 써야 하는가"라는 가용성 목표에 달려 있다.

대안은 다음과 같다.

| 구성 | 특징 | 채택 여부 |
|---|---|---|
| 단일 인스턴스(t4g.medium 1대) | 운영 부담이 가장 낮지만 SPOF가 그대로 남음 | 제외 |
| Primary + Read Replica(t4g.small 2대) | SPOF 제거와 읽기 분산을 동시에 달성. 처리량 관점에서도 총 vCPU가 늘어나 더 유리 | 채택 |
| 멀티 마스터(쓰기-쓰기) | 쓰기 병목이 있을 때 쓰는 구성인데, Meety는 쓰기가 병목이 아니라 read-heavy(21:1)라 실익이 없고 충돌 해결 비용만 추가됨 | 제외 |

## 3. 복제 구성 — Master + Read Replica

Master(Primary) 1대 + Read Replica 1대 구성으로 채택한다.

**근거**

- Read:Write = 21:1로 읽기가 압도적이다. 필요한 건 쓰기 확장이 아니라 읽기 확장이므로, 쓰기를 여러 노드로 분산하는 멀티 마스터보다 쓰기는 Primary 하나로 감당하고 읽기를 Replica로 분산하는 구조가 워크로드 특성에 맞는다.
- 대시보드 이벤트는 평상시 0.51 RPS에서 최악 시 23.15 RPS로 46배 튀는 burst 패턴을 보인다. 이런 순간 read 부하를 Primary가 그대로 받으면 다른 요청(회의 상세보기 등)에도 영향을 줄 수 있는데, Replica로 분리하면 이 영향을 줄일 수 있다.
  > 출처
  > - [서비스 확장 MAU 및 RPS 가정](https://github.com/100-hours-a-week/KTB4-6th-wiki/wiki/%EC%84%9C%EB%B9%84%EC%8A%A4-%ED%99%95%EC%9E%A5-MAU-%EB%B0%8F-RPS-%EA%B0%80%EC%A0%95)
- 발화 저장(상시 쓰기 스트림, 목표 30.0 / 최악 45.0 RPS)은 Primary가 전담한다. 1절에서 확인한 단일 인스턴스 처리량(최소 500 TPS대)에 비해 충분히 낮은 수준이라 Primary 하나로 감당 가능하다고 판단한다.

**감수한 단점 — 운영 복잡도 증가**

- 애플리케이션 레벨에서 read/write 커넥션을 분기하는 로직이 필요하다.
- 복제 지연(replication lag)이 발생할 수 있어, "쓰기 직후 바로 읽는" 시나리오(예: 회의 생성 직후 조회)에서 일관성 문제가 생길 수 있다.
- 인프라 담당 1인 체제에서 복제 상태 모니터링, 장애 시 페일오버까지 추가로 관리해야 한다.

**부하 실측 후 변경 필요** — 배포 후 복제 지연 수치와 Replica의 실제 read 처리 비중을 모니터링한다. 지연이 서비스에 체감될 정도로 크면 즉시 일관성이 필요한 경로(회의 생성 직후 조회 등)만 Primary로 강제 라우팅하는 예외 처리를 추가한다. Replica 하나로 대시보드 burst를 감당하지 못하면 Replica를 추가한다.

## 4. 판단 흐름

```mermaid
flowchart TD
    A[단일 인스턴스로 최악 피크 RPS 처리 가능한가?] -->|가능 - 벤치마크로 확인| B[분리 목적을 확장이 아닌 가용성으로 한정]
    B --> C[SPOF 제거가 필요한가?]
    C -->|필요| D[Read:Write 비율 확인]
    D -->|Read-heavy 21:1| E[Master + Read Replica 채택]
    D -->|Write-heavy였다면| F[멀티 마스터 검토 - 해당 없음]
    C -->|불필요| G[단일 인스턴스 유지]
```

## 5. 결론과 변경 조건

| 항목 | 결정값 | 근거 요약 | 변경 조건 |
|---|---|---|---|
| 인스턴스 사이즈 | t4g.small~medium(2 vCPU / 2~4GB) | 최악 조건 벤치마크(530+ TPS)조차 최악 피크(88.8) 대비 6배 이상 | 부하 실측 후 CPU 크레딧 소진·응답 지연 확인되면 non-burstable로 전환 |
| 분리 여부 | 분리(가용성 목적) | 처리량은 단일 인스턴스로 충분하나 SPOF는 사이즈와 무관하게 남음 | 가용성 목표가 낮아지면(예: 예산 압박 심화) 단일 인스턴스로 재검토 |
| 복제 구성 | Master + Read Replica 1대 | Read:Write 21:1, 대시보드 burst 대응 | 복제 지연 문제 발생 시 라우팅 예외 처리 추가, Replica 부하 초과 시 증설 |

**공통 전제**

- 위 결정은 모두 설계 단계의 추정이며, 실제로는 배포 후 CloudWatch·Performance Insights 등으로 지속 모니터링하며 조정하는 것을 전제로 한다.
- t4g.small/medium을 직접 겨냥한 신뢰도 높은 벤치마크는 확보하지 못했다는 한계를 인지하고, 배포 초기 단계에서 우선적으로 실측 벤치마크(pgbench)를 진행해 이 문서의 값을 검증한다.