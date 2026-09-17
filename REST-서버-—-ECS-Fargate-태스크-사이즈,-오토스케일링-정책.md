## 0. 전제

- Meety REST 서버는 [[BE 애플리케이션 인프라 설계 변경|BE 애플리케이션 인프라 설계 변경]] 문서에서 ECS Fargate On-Demand/Spot base/weight 혼합 전략으로 이미 결정했다. EC2는 스케일아웃 속도와 운영 부담을 이유로 제외했다.
- 인프라 담당자는 1명뿐이라, 오토스케일링 정책도 복잡한 커스텀 구성보다 AWS가 대부분 관리해주는 방식을 우선한다.
- 목표 MAU는 20만 명 규모이다
- 태스크 사이즈(스케일 업)와 오토스케일링 조건(스케일 아웃)은 별개의 결정이며, 이 문서는 둘을 함께 다룬다. 사이즈는 평균 부하를 버티는 수준으로, 오토스케일링은 그 이상의 부하를 흡수하는 용도로 정한다.
- 목표 피크 RPS는 약 44.2, 최악 피크 RPS는 약 88.8이다. ([[RPS 산정|서비스 확장 MAU 및 RPS 가정]] 문서 기준)
- 아래 값들은 현재 확보한 근거로 우선 결정한 값이다. 항목별로 어떤 실측·테스트가 끝나면 값을 바꾸는지를 남긴다.

## 1. 태스크 사이즈

Meety REST 서버 태스크를 1 vCPU / 2GB로 설정한다.

**근거**
- JVM은 멀티스레드 실행 환경이라 0.25~0.5 vCPU 같은 fractional vCPU에서 I/O 블로킹이 발생해 성능이 크게 떨어진다는 지적이 있다. 최소 1 vCPU 이상을 기준으로 잡는다.
  > 출처
  > - [Modyo Connect Docs - JVM fractional vCPU 비권장](https://docs.modyo.com/en/connect/infrastructure/containers.html)
- SharkBench 실측 메모리 사용량(Spring Boot MVC 기준 Temurin 596.8MB, Semeru 157.5MB)과 컨테이너 메모리별 JVM 힙 설정 자료를 보면, 컨테이너 메모리가 512MB 미만이면 JVM 앱이 안정적으로 뜨기 어렵다. 여유를 두어 2GB로 설정한다.
  > 출처
  > - [Sharkbench - Spring Boot 메모리 사용량 실측](https://sharkbench.dev/web/java)
  > - [dsyer, GitHub - 컨테이너 메모리별 JVM 힙 설정](https://github.com/dsyer/spring-boot-memory-blog/blob/master/cf.md)

대안은 다음과 같다.

| 사이즈 후보 | 특징 | 채택 여부 |
|---|---|---|
| 0.25~0.5 vCPU / 512MB~1GB | 비용은 가장 저렴하지만 JVM 특성상 fractional vCPU에서 I/O 블로킹 위험이 있다 | 제외 |
| 1 vCPU / 2GB | JVM 최소 권장 vCPU를 충족하고 메모리도 안정 구동 가능한 수준이다 | 채택 |
| 2 vCPU / 4GB 이상 | 여유는 크지만 상시 비용이 두 배 이상 늘어 QA 목적 서비스에는 과하다 | 제외 |

**감수한 단점 — 처리 용량 근거 부족**
- 이 사이즈가 실제로 초당 몇 개의 HTTP 요청을 처리하는지는 아직 실측 전이다. 목표/최악 피크 RPS 대비 이 사이즈가 충분한지는 Max 태스크 항목에서 근거를 확인한다.
- Fargate는 자원 할당과 성능이 항상 비례하지 않는다는 사례도 확인됐다. 사이즈를 올린다고 처리 용량이 선형으로 느는 것은 아니다.
  > 출처
  > - [CloudBolt - 자원 할당과 성능 비선형 사례](https://www.cloudbolt.io/blog/aws-fargate-network-performance/)

**부하 실측 후 변경 필요** — 1 vCPU/2GB로 실제 부하 테스트를 진행해 평균 부하를 버티는지 확인한다. 부족하면 2 vCPU/4GB로 올리고, 과하면 하향 조정한다.

## 2. 스케일링 메트릭

CPUUtilization을 1차 스케일링 메트릭으로 채택한다.

**근거**
- ECS 공식 패턴 문서는 메모리 기반 스케일링을 권장하지 않는다. 대부분의 런타임은 부하가 줄어도 메모리를 OS에 반환하지 않기 때문이다.
  > 출처
  > - [Containers on AWS - 메모리 메트릭 비권장 근거](https://containersonaws.com/pattern/target-tracking-scale-ecs-service-cloudformation/)
- Meety REST 서버는 JVM(Spring Boot) 기반이라 이 문제가 특히 두드러질 수 있어, 메모리를 1차 지표로 쓰지 않는다.

대안은 다음과 같다.

| 메트릭 | 특징 | 채택 여부 |
|---|---|---|
| CPUUtilization | 관리가 단순하고 AWS가 알람을 자동 구성한다 | 채택 |
| MemoryUtilization | JVM 등 대부분의 런타임에서 부하 감소 후에도 값이 줄지 않아 신뢰도가 낮다 | 제외 |
| ALB RequestCountPerTarget | 요청량을 직접 반영해 CPU보다 반응이 빠를 수 있다 | 보류 |

> CPUUtilization을 택했다. RequestCountPerTarget 대비 부하 반영 속도는 느릴 수 있지만, 엔드포인트별 처리 비용 편차가 큰 현재 상태에서는 관리 단순성을 우선했다. 감수한 단점 — 반응 지연: CPU가 오르기 시작할 때는 이미 사용자가 지연을 체감했을 가능성이 있다. ([AWS re:Post - CPU vs RequestCountPerTarget 비교 논의](https://repost.aws/questions/QUUhKobJ9_TBunO8cCCoI99g/ecs-fargate-auto-scaling-for-a-burst-traffic-case))

**부하 실측 후 변경 필요** — CPU와 실제 응답 지연의 상관관계가 약하다고 확인되면 RequestCountPerTarget으로 전환한다.

## 3. Target Tracking 값

목표 CPU 사용률을 50%로 설정한다.

**근거**
- 업계에서 공통적으로 제시되는 target tracking CPU 기본값이 50% 전후다.
  > 출처
  > - [fortem.dev - 타겟값 50% 권장](https://fortem.dev/blog/ecs-fargate-autoscaling/)
  > - [Viprasol - 타겟값 50% 권장](https://viprasol.com/blog/aws-ecs-autoscaling/)
- 80% 이상으로 설정하면 새 태스크가 준비되기 전에 기존 태스크가 이미 과부하 상태에 들어갈 위험이 크다는 지적이 다수 있다.
  > 출처
  > - [fortem.dev - 80% 이상 위험 경고](https://fortem.dev/blog/ecs-fargate-autoscaling/)
  > - [Viprasol - 80% 이상 위험 경고](https://viprasol.com/blog/aws-ecs-autoscaling/)

**부하 실측 후 변경 필요** — Meety REST 서버의 CPU-지연 상관 곡선을 확보하면 40~60% 범위 내에서 재조정한다.

## 4. 쿨다운

스케일아웃 쿨다운 60초, 스케일인 쿨다운 300초로 비대칭 설정한다.

**근거**
- 빠르게 늘리고 천천히 줄이는 비대칭 패턴이 여러 실무 사례에서 공통으로 확인된다.
  > 출처
  > - [fortem.dev - 쿨다운 비대칭 설정 사례](https://fortem.dev/blog/ecs-fargate-autoscaling/)
  > - [Viprasol - 쿨다운 비대칭 설정 사례](https://viprasol.com/blog/aws-ecs-autoscaling/)
  > - [AWS re:Post - 스케일 인/아웃 반복 사례](https://repost.aws/questions/QU2eUV6yL0TkKNYJAACYE7yw/ecs-fargate-autoscaling-behavior)
- 스케일인 쿨다운을 짧게 두면 태스크 수가 늘었다 줄었다 반복되는 현상(thrashing)이 발생한다.
  > 출처
  > - [AWS re:Post - 스케일인 쿨다운 동작 방식](https://repost.aws/questions/QUcoUxj3AMTlyxclVgPttxTg/can-i-set-an-additional-target-value-that-only-applies-to-scale-in-of-aws-ecs-fargate)

**감수한 단점 — 태스크 기동 지연과의 불일치**
- 쿨다운은 "추가 알람을 무시하는 시간"이지 "태스크가 실제로 트래픽을 받을 수 있는 시간"이 아니다. Fargate 태스크는 매 실행마다 컨테이너 이미지를 새로 내려받고 압축을 해제해야 해서, 기동에 수십 초 단위의 시간이 걸리는 것으로 알려져 있다. 스케일아웃 쿨다운(60초)이 이 기동 시간보다 짧으면 새 태스크가 준비되지 않은 상태에서 추가 스케일아웃 알람이 다시 쌓일 수 있다.
  > 출처
  > - [AWS 공식 블로그 - Fargate 기동 시간 병목](https://aws.amazon.com/blogs/containers/reducing-aws-fargate-startup-times-with-zstd-compressed-container-images/)
  > - [FAUN.dev - Fargate 기동 시간 병목](https://faun.pub/improving-aws-fargate-task-startup-times-1d348601c46d)
- 이 문제는 쿨다운을 늘리는 방식보다 이미지 최적화(멀티스테이지 빌드, zstd 압축 등)로 기동 시간 자체를 줄이는 방향으로 우선 대응한다.
  > 출처
  > - [AWS 공식 블로그 - zstd 압축으로 기동 시간 단축](https://aws.amazon.com/blogs/containers/reducing-aws-fargate-startup-times-with-zstd-compressed-container-images/)

**부하 실측 후 변경 필요** — Meety BE 이미지의 실제 기동 시간을 측정한 뒤 쿨다운 값을 재산정한다.

## 5. Min / Max 태스크 수

### Min: 2

> Min 2를 택했다. Min 1 대비 상시 비용이 두 배가량 늘지만, 단일 태스크 장애 시 서비스 전체가 죽는 상황을 피하는 가용성을 우선했다. 감수한 단점 — 상시 비용 증가: 한정된 지원금으로 운영되는 현재 단계(4단계, QA 목적) 특성상 부담이 될 수 있다.

배포 안정성이 충분히 검증되고 예산 압박이 커지면 min 1로 낮추는 것을 재검토한다. V2부터는 QA 목적이 아니므로, 확장 시점에는 비용보다 가용성을 우선하는 방향으로 다시 검토한다.

### Max: 5 (부하 실측 후 변경 필요)

Max 태스크 수를 5로 설정한다.

**근거**
- Max는 원칙적으로 (피크 요청량 ÷ 태스크 1개 처리 용량)으로 산정한다. 목표 피크 RPS는 약 44.2, 최악 피크 RPS는 약 88.8이다.
- 태스크 1개의 정확한 처리 용량은 아직 실측 전이지만, 공개된 프레임워크 벤치마크 중 가장 보수적인 수치(Spring Boot MVC 기준 초당 1,105건)조차 최악 피크(88.8) 대비 12배 이상 여유가 있다. 실제 비즈니스 로직이 섞이면 이 수치보다 낮아지겠지만, 이 정도 배율이면 태스크 1개만으로도 최악 피크를 감당할 가능성이 높다.
  > 출처
  > - [Sharkbench - Spring Boot MVC 최소 처리량](https://sharkbench.dev/web/java)
- 따라서 Max 5는 처리 용량 부족을 막기 위한 값이라기보다, 배포 중 순단 방지와 장애 대비 여유분 확보에 가깝다.

**주의할 점**
- 위 12배는 hello-world 수준 워크로드 기준이라, Meety의 실제 인증·CRUD 로직이 섞인 처리량은 이보다 낮을 수 있다. 정확한 태스크 1개 처리 용량은 부하 테스트로 확정한다.

**부하 실측 후 변경 필요** — 태스크 1개 처리량을 실측해 실제 여유 배율을 계산한다. 여유가 사전 계산보다 낮게 나오면 Max를 올리고, 예상대로 충분하다면 5보다 낮춰 비용을 아낄 수 있다.

## 6. On-Demand / Spot base·weight

base는 On-Demand 1~2개, 이후 구간은 On-Demand:Spot 비중을 1:3~1:4로 설정한다.

**근거**
- base 구간은 Spot이 전량 회수되는 최악의 상황에서도 서비스가 완전히 죽지 않도록 하는 최소 안전망이다.
- weight 이후 구간은 비용 절감을 극대화하는 영역이다. 완전 무중단이 최우선이 아닌 현재 단계(4단계, QA 목적) 특성에 맞춰 Spot 비중을 높게 잡았다.

**감수한 단점 — Spot 회수 시 일시적 처리 능력 저하**
- Spot 회수 경고(2분) 이후 On-Demand로 대체되는 속도, base/weight 비율이 실제 가용성에 미치는 영향은 이번 조사 범위 내 어떤 자료에도 실측 데이터가 없다.

**Spot 인터럽션 테스트 후 변경 필요** — 별도로 Spot 회수 시나리오를 테스트한 뒤 비율을 재검토한다. V2부터는 QA 목적이 아니므로, 확장 시점에는 On-Demand 비중을 높이는 방향으로도 함께 재검토한다.

## 7. 스케일링 흐름

```mermaid
flowchart TD
    A[CloudWatch: ECS Service CPUUtilization] -->|target 50% 초과 3회 연속| B[스케일아웃 알람]
    A -->|target 50% 미만 지속| C[스케일인 알람]
    B --> D[태스크 추가 - 쿨다운 60초]
    C --> E[태스크 제거 - 쿨다운 300초]
    D --> F{max 태스크 도달?}
    F -->|아니오| A
    F -->|예| G[step scaling 알람으로 대응 - 급격한 스파이크 시]
    E --> H{min 태스크 도달?}
    H -->|아니오| A
    H -->|예| A
```

target tracking을 기본으로 두고, 회의 시작 시간대처럼 예측 가능한 급격한 스파이크 구간에는 별도의 step scaling 알람을 얹는 구조다. 스케일아웃 알람의 3회 연속 조건은 target tracking이 자동으로 만드는 CloudWatch 알람의 기본 동작이다.
  > 출처
  > - [Kiran Gekkula, Medium - Target Tracking 설정 예시·알람 조건](https://medium.com/@kgekkula.at/aws-fargate-scaling-with-target-tracking-policy-4c79149cb3dc)

정책 유형별 비교는 다음과 같다.

| 정책 유형 | 특징 | 채택 여부 |
|---|---|---|
| Target Tracking | 설정이 단순하고 AWS가 알람을 자동 관리한다 | 채택(기본) |
| Step Scaling | 임계치 구간별 세분화된 대응이 가능하지만 튜닝이 복잡하다 | 채택(보완용) |
| Scheduled Scaling | 예측 가능한 시간대 트래픽에 대응하지만 Meety의 회의 시간대는 아직 패턴화되지 않았다 | 보류 |

## 8. 결론과 변경 조건

**결론**
- 태스크 사이즈, 스케일링 메트릭, 타겟값, 쿨다운, min/max, base/weight 비율은 위 근거로 우선 확정했다.
- QA 목적에 근거한 결정(Min 태스크, Base/Weight 비율)은 V2 확장 시 QA 목적이 종료되므로 별도로 재검토한다.
- 아래 표는 항목별 결정값과, 어떤 테스트가 끝나면 값을 바꾸는지를 정리한 것이다.

| 항목 | 결정값 | 변경 조건 |
|---|---|---|
| 태스크 사이즈 | 1 vCPU / 2GB | 부하 실측 후 평균 부하 기준으로 상향·하향 조정 |
| 스케일링 메트릭 | CPU | 부하 실측 후 CPU-지연 상관관계 약하면 RequestCountPerTarget 전환 |
| Target CPU 값 | 50% | 부하 실측 후 40~60% 범위 내 재조정 |
| 쿨다운 | 60s / 300s | 부하 실측(기동 시간 측정) 후 재산정 |
| Min 태스크 | 2 | 배포 안정성 검증·예산 압박 시 1로 재검토, V2 확장 시(QA 목적 종료) 가용성 우선순위 재검토 |
| Max 태스크 | 5 | 부하 실측 후 (피크 요청량÷처리용량) 재산정 |
| Base/Weight 비율 | 1:3~1:4 | Spot 인터럽션 테스트 후 재검토, V2 확장 시(QA 목적 종료) On-Demand 비중 상향 검토 |