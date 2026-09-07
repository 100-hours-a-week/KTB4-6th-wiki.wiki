## 1. CSP 선택

Meety 운영상황에 따른 최우선 원칙(빠른 배포, 운영 복잡성, 비용)에 의해 AWS를 사용한다.

**선정 이유**

- **비용**
    - 기본적으로 사용하는 컴퓨팅과 스토리지 비용의 차이가 미미하다.
    - 크레딧으로도 충당 가능하다.
- **빠른 배포**
    - 유일한 인프라 담당자가 이미 AWS 실습 경험이 있다.
    - V1의 핵심 목표인 "빠른 배포"를 쉽게 달성할 수 있다.

**근거**

---

| 항목 | AWS | GCP | Azure |
| --- | --- | --- | --- |
| **EC2 컴퓨팅 (small, 2vCPU/2GiB)** | t3.small (us-east-2) — $0.0208/hr (약 $15.18/월) | e2-small (us-east1) — $0.017/hr (약 $12.75/월) | 해당 사양 없음 |
| **스토리지 (Hot/Standard, GB당, 월)** | S3 Standard — $0.023 | Cloud Storage Standard(Regional) — $0.020 | Blob Hot(LRS) — $0.0184 |
| **신규 가입 크레딧** | $200 / 유효기간 12개월 | $300 / 유효기간 90일 | $200 / 유효기간 30일 |

> ADR
> 
> - [ADR001: CSP 선정](https://github.com/100-hours-a-week/KTB4-6th-Cloud-/wiki/ADR001:-CSP-%EC%84%A0%EC%A0%95)

---

## 2. 서버 구성 요소

```mermaid
flowchart LR
    User(["User"])
    IAM["IAM"]
    CloudWatch["CloudWatch"]
    S3[("S3")]

    subgraph AWSCloud["AWS Cloud"]
        subgraph Region["Region"]
            subgraph VPC["VPC"]
                subgraph PublicSubnet["Public subnet"]
                    subgraph SGsmall["Security group (EC2-small)
                    - 인바운드 22/80/443만 허용"]
                        EC2small["EC2-small (t3.small)
                        BE·AI·FE·Nginx"]
                    end
                    subgraph SGmicro["Security group (EC2-micro)
                    - 인바운드 3306/6379(EC2-small SG만)·22"]
                        EC2micro["EC2-micro (t3.micro)
                        DB·Redis"]
                    end
                end
            end
        end
    end

    IAM -- "조회 권한" --> CloudWatch
    User -- "HTTPS/443" --> EC2small
    EC2small -- "로그 전송" --> CloudWatch
    EC2small -- "파일 업로드" --> S3
    EC2small -- "DB(3306)/Redis(6379)" --> EC2micro
    EC2micro -- "지표 전송" --> CloudWatch
```

### Region — us-east-2 (오하이오)

**근거**

- **비용**
    - 서울 대비 t3.small 기준 약 $3.80/월($18.98 → $15.18) 절감된다.
    - 금액은 작지만 "적은 비용" 원칙을 우선했다.
- **감수한 단점 — 운영 복잡도**
    - 한국에서 SSH, CloudWatch, 배포 시 왕복 지연(150~200ms)이 추가돼 장애 대응이 서울보다 느려진다.
    - 출처: WonderNetwork
- **감수한 단점 — 사용자 체감 품질**
    - WebSocket 오디오 스트리밍 특성상 리전-사용자 지연이 자막 지연, 녹음 끊김으로 직결된다.
    - 가장 무거운 장애 리스크이므로 QA 초기에 실측하고, 문제 확인 시 서울로 롤백한다.
- **리전 일치**
    - S3 버킷도 EC2와 동일 리전(us-east-2)으로 맞춘다 — 리전이 어긋나면 전송 비용, 지연이 추가된다.

---

### VPC — Custom VPC

기본 VPC 대신 Custom VPC를 생성한다.

**근거**

- **비용은 동일, 제약은 기본 VPC가 더 많다**
    - 생성, 기본 구성(라우트 테이블, 보안 그룹 등) 자체는 어느 쪽이든 무료다.
    - 기본 VPC는 CIDR 블록을 설정할 수 없고, 특정 가용 영역에 기본 서브넷이 자동 생성되는 등 제약이 있다.
    - 비용 차이가 없다면 제약이 적은 쪽을 택하는 것이 합리적이라 Custom VPC를 선택했다.
- **주의할 점**
    - VPC 내부에서 특정 리소스를 활성화하거나 퍼블릭 IP를 사용하면 추가 비용이 발생할 수 있다.

---

### Subnet — Public Subnet

EC2-small·EC2-micro(DB·Redis 포함) 모두 Public Subnet에 둔다.

**근거**

- **Public Subnet을 택한 이유**
    - Private Subnet은 NAT Gateway 연결 등 외부 통신을 위한 부가 설정이 필요해 배포 속도를 늦춘다.
    - "빠른 서비스 출시" 원칙에 따라 Public Subnet을 선택했다.
- **주의할 점**
    - EC2-micro(DB·Redis)까지 같은 Public Subnet에 위치하게 되므로, 외부 노출을 막는 책임은 전적으로 아래 Security Group으로 넘어간다.

---

### Security Group — 인스턴스별 분리

EC2-small과 EC2-micro는 노출 범위가 다르므로(EC2-small은 사용자 트래픽을 직접 받고, EC2-micro는 EC2-small에서만 접근되면 됨) 보안 그룹을 분리한다.

**EC2-small 보안 그룹 — 인터넷 노출**

| 포트 | 프로토콜 | 소스 | 용도 |
| --- | --- | --- | --- |
| 22 | TCP | 인프라 담당 고정 IP만 | SSH 접속 |
| 80 | TCP | 0.0.0.0/0 | HTTP → HTTPS 리다이렉트, certbot webroot 갱신 |
| 443 | TCP | 0.0.0.0/0 | HTTPS(Nginx) |

**EC2-micro 보안 그룹 — 내부 전용**

| 포트 | 프로토콜 | 소스 | 용도 |
| --- | --- | --- | --- |
| 3306 | TCP | EC2-small 보안 그룹 | MySQL 접속 |
| 6379 | TCP | EC2-small 보안 그룹 | Redis 접속 |
| 22 | TCP | 인프라 담당 고정 IP만 | SSH 접속(유지보수용) |
- **최소 인바운드 이유**
    - Security Group 생성, 사용 자체는 무료다.
    - 앞서 Public Subnet을 택했기 때문에 보안 공백을 여기서 메워야 한다.
- **DB·Redis는 EC2-small 보안 그룹으로만 제한한다**
    - MySQL(3306)·Redis(6379) 모두 소스를 0.0.0.0/0이 아니라 **EC2-small의 보안 그룹**으로 지정해, EC2-small에서만 접근 가능하게 한다.
    - EC2-small과 EC2-micro가 물리적으로 분리된 인스턴스이므로, 더 이상 "같은 EC2 안의 Docker Compose 내부 네트워크"로는 처리되지 않는다 — 실제 네트워크 구간을 거치는 만큼, 보안 그룹 규칙이 DB·Redis를 지키는 유일한 방어선이 된다.
    - Public Subnet에 있더라도 이 규칙 덕분에 DB·Redis가 인터넷에서 직접 접근되지는 않는다.
- **SSH는 고정 IP로 제한**
    - 인프라 담당 1인 체제라 접속 주체가 명확하므로, 전체 공개로 열어둘 이유가 없다.
    - EC2-micro도 유지보수용 SSH를 동일하게 제한한다. 다만 EC2-micro에도 SSM Agent를 설치해 관리한다면, 이 SSH 인바운드 자체를 없애는 것도 검토 가능하다(배포 트리거 인증 방식 문서 참고).

---

### EC2 — t3.small 1대(앱 티어) & t3.micro 1대(데이터 티어)

원래는 BE·AI·FE·Nginx·DB·Redis 6개 컨테이너를 t3.small 1대에 모두 올리는 계획이었다. hello world 수준 idle 상태를 실측한 결과, 6개를 한 대에 올리면 t3.small(2,048MiB) 전체의 약 60%를 사용해 여유가 부족한 것으로 확인되어(실측 과정은 별도 문서 참고), 상태 저장 컴포넌트인 **DB·Redis를 별도 인스턴스로 분리**한다.

- **EC2-small (t3.small)**: BE·AI·FE·Nginx
- **EC2-micro (t3.micro)**: DB·Redis

**인스턴스 패밀리(t3) 선택 근거 — 두 인스턴스 공통**

- 목표 피크 RPS가 1.25~1.67 수준으로 낮아, 상시 높은 CPU 사용률을 요구하지 않는다.
- 이런 트래픽 패턴에는 CPU를 상시 최대로 확보하는 범용 인스턴스보다, 평소엔 크레딧을 적립하고 필요할 때만 버스트하는 t3 계열이 비용 효율적이다.

**EC2-small 사이즈 선택 근거**

분리 후 EC2-small이 담당하는 컨테이너는 BE·AI·FE·Nginx 4개다. 6개 전체를 기준으로 쟀던 실측치 중 이 4개만 다시 합산하면:

- BE(410.1MiB) + AI(70.3MiB) + FE(205.1MiB) + Nginx(16.3MiB) = **701.8MiB**
- [로컬 메모리 실측](https://github.com/100-hours-a-week/KTB4-6th-Cloud-/wiki/%EC%84%9C%EB%B2%84-%EC%82%AC%EC%9D%B4%EC%A7%95-%EC%9E%AC%EA%B2%80%ED%86%A0-%E2%80%94-%EB%A1%9C%EC%BB%AC-%EB%A9%94%EB%AA%A8%EB%A6%AC-%EC%8B%A4%EC%B8%A1-%EA%B8%B0%EB%A1%9D)

| 옵션 | vCPU / 메모리 | 월 비용(us-east-2) | idle 사용률(4개 컨테이너 기준) | 판단 |
| --- | --- | --- | --- | --- |
| t3.micro | 2 / 1GiB | 약 $7.59 | 701.8MiB / 1,024MiB ≈ 68.5% | 제외 |
| t3.small | 2 / 2GiB | 약 $15.18 | 701.8MiB / 2,048MiB ≈ 34.3% | **채택** |
| t3.medium | 2 / 4GiB | 약 $30.37 | 701.8MiB / 4,096MiB ≈ 17.1% | 제외 |
- t3.micro는 idle 상태만으로 이미 68.5%를 사용해, 실제 WebSocket 세션·회의 처리 부하가 붙을 여유가 부족하다고 판단했다.
- t3.medium은 idle 사용률에 여유가 있지만(17.1%), 지금 목표 피크 RPS(1.25~1.67) 수준에서 이 여유가 필요하다는 근거가 아직 없어 비용만 두 배가 된다. 실제 부하 테스트에서 t3.small이 부족함이 확인되면 그때 재검토한다.

**EC2-micro 사이즈 선택 근거 — 잠정**

DB·Redis만 따로 놓고 봤을 때의 idle 메모리는 같은 실측 기준으로:

- DB(496.9MiB) + Redis(22.1MiB) = **519.0MiB** → t3.micro(1,024MiB) 대비 약 50.7%

다만 이 수치는 **DB가 이미 자체 배정 한도(512MiB)의 97%를 사용하며 계속 증가하는 추세**를 보인 상태에서 나온 것이다. 컨테이너 한도를 t3.micro 환경에 맞게 더 넉넉히 줬을 때 실제로 얼마나 늘어나는지는 별도로 재측정하지 않았다.

- **현재 상태: 잠정 채택.** t3.micro가 DB·Redis 전용 인스턴스로 충분한지는 t3.micro(또는 동등 조건) 환경에서 DB·Redis만 다시 측정해 확정한다.
- 확정 전까지는 t3.micro 기준으로 비용·구성을 진행하되, 재측정 결과 부족하면 t3.small로 교체한다. 데이터 티어 단독 교체이므로 애플리케이션 로직 변경 없이 인스턴스 사양만 바꾸면 된다.
- **지금 더 비싼 쪽(t3.small)을 먼저 택하지 않는 이유**:
    - DB·Redis는 BE·AI·FE와 달리 앱 로직과 무관한 별도 인스턴스이기 때문에, 나중에 재측정 결과 용량이 부족하다고 확인되어도 애플리케이션 코드 변경 없이 인스턴스 사양만 교체하면 된다.
    - 따라서 지금 시점에 불확실한 근거로 더 비싼 옵션을 미리 택할 이유가 없고, 저렴한 쪽(t3.micro, 월 $7.59)을 기본값으로 두고 재측정 결과에 따라 필요할 때만 t3.small(월 $15.18)로 올리는 것이 비용 원칙에 더 부합한다.

**공통 전제**

- JVM 힙을 `Xmx` 등으로 명시적으로 제한하고, 배포 직후 CloudWatch로 실제 메모리 사용률을 실측해 확인한다.
- 위 수치는 모두 hello world 기준의 메모리 하한선이며, 실제 서비스 로직(회의 녹음, 실시간 전사, 동시 사용자)이 붙으면 반드시 더 늘어난다.

---

### IAM — 권한 최소화

root 계정은 인프라 담당만 사용하고, 팀원에게는 CloudWatch 조회 전용 계정을 별도로 제공한다.

**근거**

- **읽기 전용 계정으로 분리한 이유**
    - 인프라 담당이 1명이므로 root 계정을 외부에 공유하지 않는다.
    - 대신 BE, FE, AI 팀원에게는 읽기 전용 정책만 부여해, 리소스를 변경할 수 있는 권한은 인프라 담당만 갖도록 한다.

---

### CloudWatch — 자동 수집 + 알림

EC2-small·EC2-micro 각각의 기본 지표, 커스텀 지표(메모리, CPU 크레딧), 애플리케이션, Nginx 로그를 CloudWatch로 수집하고, 임계치 초과 시 알림을 받는다.

**근거**

- **왜 자동 수집, 알림 구조가 필요한가**
    - 인프라 담당이 1명이라 상시 모니터링이 불가능하다.
    - 사람이 계속 지켜보는 대신, 지표, 로그를 자동 수집하고 임계치를 넘으면 알림이 오는 구조가 필요하다.
- **수집 대상**
    - 두 인스턴스 각각의 기본 EC2 지표(CPU, 네트워크, 디스크, 프리티어 범위).
    - CloudWatch Agent로 메모리 사용률(배포 순간 실측 필요)과 CPU 크레딧 잔액을 커스텀 지표로 수집한다. 특히 EC2-micro(DB)는 idle 상태에서도 배정 한도에 근접했던 이력이 있어 우선 모니터링 대상으로 둔다.
    - BE, AI 애플리케이션 로그와 Nginx 액세스, 에러 로그도 CloudWatch Logs로 전송한다.
- **알림**
    - 메모리 사용률, CPU 크레딧 잔액이 임계치 이하로 떨어지면 Alarm을 구성한다.
    - 예상 비용을 벗어나는지 확인할 수 있도록 Billing Alarm도 함께 둔다.
- **접근**
    - IAM에서 만든 읽기 전용 계정으로 BE, AI, FE 팀원도 로그를 직접 확인할 수 있게 한다.
    - 장애 원인 파악이 인프라 담당 1인에게만 몰리지 않도록 한다.
- **비용**
    - 해당 기능 수준은 무료로 확인되고, 로그 수집이 5GB까지는 무료이기 때문에 로그 레벨과 보존 기간(retention)을 미리 정해두어 예방한다.

---

### S3 — 음성, 리포트 저장

음성 녹음 파일과 리포트 등을 S3 Standard에 저장하고, 퍼블릭 액세스는 전면 차단한 뒤 presigned URL로만 접근을 허용한다.

**근거**

- **presigned URL을 택한 이유**
    - 회의 음성, 전사 내용은 사용자 개인정보에 해당한다.
    - 버킷을 직접 공개하는 대신, 필요한 순간에만 제한된 시간 동안 접근을 허용하는 presigned URL 방식이 적합하다.
- **SSE-S3 암호화**
    - 추가 비용 없이 켤 수 있다.
    - 음성 데이터를 다루는 서비스 특성상 기본적으로 켜두는 것이 맞다고 판단했다.
- **예상 용량**
    - 요약(txt), 전사(txt), 리포트(html)는 용량이 작고, 음성(mp4)만 용량이 있다.
    - V1 규모(일 최대 20회의)에서는 월 누적 수 GB 수준으로 가정한다.

---

> 출처
> 
> - [AWS](https://aws.amazon.com/ko/ec2/pricing/on-demand/)
> - [GCP](https://cloud.google.com/products/compute/pricing/general-purpose#e2-shared-core-machine-types)
> - [Azure](https://azure.microsoft.com/ko-kr/pricing/details/virtual-machines/linux/#pricing)
> - [VPC 비용](https://aws.amazon.com/ko/vpc/pricing/)
> - [EC2 비용](https://aws.amazon.com/ko/ec2/pricing/on-demand/)
> - [S3 비용](https://aws.amazon.com/ko/s3/pricing/?loc=ft&refid=011f28e3-1dfa-405d-894f-3e05b14038a6#AWS_Free_Tier)
> - [AWS CloudWatch 비용](https://aws.amazon.com/ko/cloudwatch/pricing/)