# 검색 결과를 합치고 다음 질의 정하기

영문 원문 후보의 어휘와 질문 표현 차이가 크면 `scripts.retrieval.rank_candidates(query, candidates, method="hybrid")`를 사용할 수 있다. 선택적 의존성은 저장소의 benchmarks/public/requirements.txt에 있다. 개인 환경에 별도 런타임을 둔 경우 Windows에서는 `~/.codex/skill-runtimes/adaptive-search/Scripts/python.exe`를 사용한다. 최초 실행 시 공개 모델 파일을 내려받고 추론은 로컬 CPU에서 실행한다.

이미 열람한 한국어 후보가 많다면 각 문서를 id·text가 있는 JSON 배열로 저장하고 `python scripts/korean_rank.py candidates.json "검색어"`로 본문 재정렬을 실행한다(scikit-learn 필요). 어절과 글자 2~4그램을 함께 써서 조사·띄어쓰기 차이를 일부 흡수한다. 반환 점수는 읽기 순서에 활용하고 상품 옵션·세대·날짜 같은 필수 조건은 원문과 대조한다.

복잡한 조사에서 작업 폴더의 UTF-8 run.json에 아래 형식으로 기록한다. 실제 검색은 현재 제공된 웹 도구, 포털 또는 사이트 내부 검색으로 수행한다. 기록과 재생에는 표준 Python만 필요하다.

```json
{
  "conditions": ["세대", "수리 성공"],
  "searches": [
    {"provider": "naver-cafe", "query": "힌지 소리", "scope": "예시 카페 글+댓글",
     "status": "applied", "results": [{"rank": 2, "url": "https://example.org/article/1"}]}
  ],
  "evidence": [
    {"url": "https://example.org/article/1", "kind": "lead", "read": "comment",
     "observation": "구형에서 쩍쩍소리가 났다는 댓글", "conditions": []}
  ],
  "terms": [
    {"url": "https://example.org/article/1", "phrase": "쩍쩍소리",
     "query": "힌지 쩍쩍소리", "provider": "naver-cafe", "scope": "예시 카페 글+댓글"}
  ]
}
```

`python scripts/search_run.py run.json`을 실행한다. 검색어·범위가 실제 화면에 적용된 목록만 applied, 확인한 빈 목록은 empty, 접근 제한은 blocked, 최신 목록이 돌아오거나 적용 여부를 판독할 수 없으면 unverified다. rank는 필터 전 원래 위치다. RRF 점수는 먼저 읽을 후보를 정하는 보조 값이다. 사용자 제공 링크는 evidence에 직접 넣고 검색 결과로 만들지 않는다.

출력에서 미확인 조건과 pending_queries를 확인한다. 다음 질의를 실제 실행해 원문/댓글에서 달라진 점을 기록한다. 셋 이상의 조건이 같은 사례에 동시에 성립해야 하면 하나의 결합 조건 ID로 검증한다. 입력 자료는 경로·가격·개인정보가 포함될 수 있으므로 기본적으로 작업 폴더 밖에 공유하지 않는다.

선택적으로 Tavily를 사용할 때 호출 환경의 TAVILY_API_KEY를 사용해 `python scripts/tavily_search.py "검색어" --domain example.org`로 목록을 얻는다. 네트워크 호출과 API 크레딧이 발생한다. 키가 없어도 다른 검색 경로와 로컬 분석은 사용할 수 있다. 답변의 출처는 각 URL의 원문을 따로 읽어 확인한다.
