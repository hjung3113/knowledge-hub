# Semiconductor equipment productivity research (draft)

공개 자료 기반 배경지식과 합성 분석 fixture를 보관하는 연구 폴더. 제품 구현 계약, 생산 설비 매뉴얼, 실제 분석 결과 또는 사내 지식 정본이 아니다. 공개 GitHub에는 공개 문헌의 자체 요약과 독립 생성 합성 자료만 저장한다. 회사 로그, 설정값, 실제 모델/식별자, 스펙, 매핑, 내부 데이터셋 및 분석 결과는 사내 승인 저장소에만 유지한다. 이 폴더는 포털 MDX 및 자동 외부 LLM 수집 allowlist에 추가하지 않는다.

- [설비 동작 배경지식](equipment-behavior.md)
- [연구 근거와 적용 방법](research-methods.md)
- [One-shot diagnosis 및 데이터셋 설계](diagnosis-design.md)
- [합성 다중 Lot 사례](fixtures/multi-lot-wait.json)

관리 경계: Knowledge Hub는 공개 연구/합성 fixture 문서의 검토용 초안, 제품 기능과 등록 분석 계약은 analytics-platform, 실제 데이터 가공/지식 매핑/학습 및 평가 자료는 내부 도메인 저장소. 기존 Hub의 Atlas와 RAG 범위/자동화는 변경하지 않는다. [플랫폼 연구 #4336](https://github.com/hjung3113/analytics-platform/issues/4336), [#4338](https://github.com/hjung3113/analytics-platform/issues/4338) 연계 후보.

문헌은 공개 근거에 대한 요약이며 검증된 공장 동작의 보편적 규칙이 아니다. 특허는 특정 실시예를 입증할 뿐 전체 장비 적용을 보장하지 않는다. 설계와 수치는 제안이며 실제 성능 측정값이 아니다.
