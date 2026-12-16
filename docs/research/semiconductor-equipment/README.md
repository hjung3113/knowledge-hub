# Semiconductor equipment productivity research (draft)

공개 자료 기반 배경지식과 합성 분석 fixture를 보관하는 연구 폴더. 제품 구현 계약, 생산 설비 매뉴얼, 실제 분석 결과 또는 사내 지식 정본이 아니다. 공개 GitHub에는 공개 문헌의 자체 요약과 독립 생성 합성 자료만 저장한다. 회사 로그, 설정값, 실제 모델/식별자, 스펙, 매핑, 내부 데이터셋 및 분석 결과는 사내 승인 저장소에만 유지한다. 이 폴더는 포털 MDX 및 자동 외부 LLM 수집 allowlist에 추가하지 않는다.

| 문서 | 담당 역할 |
|---|---|
| [설비 동작 배경지식](equipment-behavior.md) | 공개 근거 및 공통 동작 vocabulary |
| [공정 계열별 동작과 Wafer Flow](process-family-flows.md) | 공정별 예시 경로, 자원/모션/비제품활동, 사내 확인 항목 |
| [연구 근거와 적용 방법](research-methods.md) | 문헌, 오픈소스와 알고리즘, 적용 한계 |
| [원천 데이터셋 명세](source-dataset-catalog.md) | 원천별 grain, 논리 컬럼·타입·관계 |
| [분석 데이터셋 명세](analysis-dataset-catalog.md) | 조합, 계산 컬럼 및 분석 질문/드릴 경로 |
| [데이터 의미·조인·지표](dataset-semantics.md) | 속성, 안전한 집계/조인, 시간·신뢰성 |
| [One-shot diagnosis](diagnosis-design.md) | 분석 엔진, 구성 영향 및 개선 후보 흐름 |
| [분석 경험·유사성·LLM](knowledge-and-analysis-workflow.md) | 사례 지식화, 재사용, 검색 및 도구 경계 |
| [검증·사내 인계](dataset-validation.md) | 반례, 테스트 기대값, 역할 및 Feasibility |
| [합성 다중 Lot 사례](fixtures/multi-lot-wait.json) | 독립 합성 시간·경합·설정 반례 |

관리 경계: Knowledge Hub는 공개 연구/합성 fixture 문서의 검토용 초안, 제품 기능과 등록 분석 계약은 analytics-platform, 실제 데이터 가공/지식 매핑/학습 및 평가 자료는 내부 도메인 저장소. 기존 Hub의 Atlas와 RAG 범위/자동화는 변경하지 않는다. [플랫폼 연구 #4336](https://github.com/hjung3113/analytics-platform/issues/4336), [#4338](https://github.com/hjung3113/analytics-platform/issues/4338) 연계 후보. [#4339](https://github.com/hjung3113/analytics-platform/issues/4339) 진단, [#3205](https://github.com/hjung3113/analytics-platform/issues/3205) 사내 grain 검증도 참조.

문헌은 공개 근거에 대한 요약이며 검증된 공장 동작의 보편적 규칙이 아니다. 특허는 특정 실시예를 입증할 뿐 전체 장비 적용을 보장하지 않는다. 설계와 수치는 제안이며 실제 성능 측정값이 아니다.
