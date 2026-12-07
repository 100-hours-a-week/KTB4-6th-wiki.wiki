## 위키 메뉴

- [[홈|Home]]
- [[프론트엔드 위키|Frontend-Wiki]]
- [[백엔드 위키|Backend-Wiki]]
- [[클라우드 위키|Cloud Wiki]]

<details>
<summary>애자일</summary>

- [[비전|Vision]]
- [[로드맵|Roadmap]]
- [[프로덕트 백로그|Product‐Backlog]]
- [[릴리즈 플래닝|Release‐Planning]]
- [[플래닝 포커 | Planning‐Poker]]
- [[스프린트 플래닝|Sprint‐Planning]]
- [[스프린트 백로그|Sprint‐Backlog]]

</details>

## 프로젝트 설계

### BACKEND
- [[0.요구사항 분석|Backend‐Requirements‐Analysis]]
- [[1.ERD 설계|Backend‐ERD‐Design]]
- [[2.API 설계|Backend‐API‐Design]]
- [[3.기술 검토 및 스택 선정|Backend‐Technical‐Review‐Stack‐Selection]]
- [[4.프로젝트 도메인 테크스펙 작성|Backend‐Project‐Domain‐Technical‐Specifications]]

### FRONTEND

- [[1.기술 검토 및 스택 선정|Frontend-Tech-Stack]]
- [[2.유저 플로우 차트|User-Flow-Chart]]
- [[3.프로젝트 도메인 테크스펙 작성|Frontend-Domain-Tech-Spec]]

### CLOUD

- [[Cloud Wiki|Cloud-Wiki]]

- [[1. EC2 + Docker Compose 기반 초기 배포 설계|1단계.-EC2---Docker-Compose-기반-초기-배포-설계]]
  <details>
  <summary>1단계 상세 문서</summary>

  - [[1. 요구사항 및 목표|1.-요구사항-및-목표]]
  - [[1.1. RPS 산정 과정|1.1.-RPS-산정-과정]]
  - [[2. CSP 및 서버 구성 요소|2.-CSP-및-서버-구성-요소]]
  - [[3. 배포 전략 및 컨테이너 구성|3.-배포-전략-및-컨테이너-구성]]
  - [[4. Docker Compose 기반 배포 구조 설계|4.-Docker-Compose-기반-배포-구조-설계]]
  - [[5. 예상 비용 및 현재 구조 한계|5.-예상-비용-및-현재-구조-한계]]

  </details>

- [[2. CI(지속적 통합) 파이프라인 설계|2단계.-CI(지속적-통합)-파이프라인-설계]]

- [[3. CD(지속적 배포) 파이프라인 설계|3단계.-CD(지속적-배포)-파이프라인-설계]]

- [[4. 컨테이너 기반 서비스 확장 및 운영 자동화 설계|4단계.-컨테이너-기반-서비스-확장-및-운영-자동화-설계]]
  <details>
  <summary>4단계 상세 문서</summary>

  - [[1. 서비스 확장 MAU 및 RPS 가정|1.-서비스-확장-MAU-및-RPS-가정]]
  - [[2. 한계 지점 분석|2.-한계-지점-분석]]
  - [[3. 한계 지점 우선순위 설정|3.-한계-지점-우선순위-설정]]
  - [[4. BE 애플리케이션 인프라 설계 변경|4.-BE-애플리케이션-인프라-설계-변경]]
  - [[5. REST 서버 — ECS Fargate 태스크 사이즈, 오토스케일링 정책|5.-REST-서버-—-ECS-Fargate-태스크-사이즈,-오토스케일링-정책]]
  - [[6. DB 사이징 및 분리 여부 설계|6.-DB-사이징-및-분리-여부-설계]]

  </details>

- [[5. Kubernetes 기반 운영 플랫폼 설계|5단계.-Kubernetes-기반-운영-플랫폼-설계]]
  <details>
  <summary>5단계 상세 문서</summary>

  - [[1. 서비스 및 조직 성장 규모 가정|1.-서비스-및-조직-성장-규모-가정]]
  - [[2. Kubernetes 도입 여부|2.-Kubernetes-도입-여부]]
  - [[3. Kubernetes 아키텍처 설계|3.-Kubernetes-아키텍처-설계]]
  - [[4. 네트워크 설계|4.-네트워크-설계]]
  - [[5. 노드 설계|5.-노드-설계]]
  - [[6. 워크로드 운영 설계|6.-워크로드-운영-설계]]
  - [[7. 트래픽 설계|7.-트래픽-설계]]
  - [[8. 배포 설계|8.-배포-설계]]
  - [[9. 보안과 격리 설계|9.-보안과-격리-설계]]
  - [[10. 데이터 설계|10.-데이터-설계]]
  - [[1 1. V3 RPS 산정|1-1.-V3-RPS-산정]]

  </details>

- [[6. 운영 안정성과 장기 운영 아키텍처 설계|6단계.-운영-안정성과-장기-운영-아키텍처-설계]]

### AI
- [[1. 모델 API 설계|AI-API-Design]]
- [[2. 모델 추론 성능 최적화|Model Inference Optimization]]
- [[3. 서비스 아키텍처 모듈화|Service Architecture Modularization]]
- [[4. 멀티스텝 AI/파이프라인 구현 검토|Multistep AI Pipeline]]
- [[5. 데이터/컨텍스트 보강 설계|Data Context Augmentation]]
- [[6. 표준화된 도구 통합 및 외부 API 활용 설계|Tool API Integration]]
- [[7. 서비스 인프라 확장성과 모니터링 설계|Infrastructure monitoring]]