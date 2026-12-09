# Adaptive Search

Codex에서 질문의 필수 조건을 유지하면서 검색어를 바꾸고, 여러 출처의 원문과 댓글을 검증하는 검색 스킬이다. 국내 포털과 카페 내부 검색, 상품·중고차 비교, 항공권 탐색 절차를 포함한다.

## 사용 예

- “검색어 확장에 쓸 오픈소스를 찾아줘. 실제 구현과 라이선스를 확인하고, 읽은 문서에서 나온 용어로 다른 후보도 찾아봐.” [오픈소스 검색 절차](references/open-source.md) · [실제 검색 기록](benchmarks/query-feedback/README.md)

- “네이버 블로그와 카페에서 이 증상의 해결 후기를 찾아줘. 댓글에만 나온 해결책도 확인해.”
- “이 모델 1TB 새 제품을 찾아서 배송비를 더한 금액순으로 비교해.”
- “오사카에서 출발하는 교토 버스투어를 찾아줘. 운영사 공식몰과 판매처에서 코스, 날짜별 예약 가능 여부, 입장권 포함 조건을 확인해.” [예약 상품 비교 절차](references/commerce.md) · [교토 공식몰 재검색 기록](benchmarks/official-store/README.md)
- “같은 연식·트림의 중고차를 비교하고 판매가 끝난 매물은 표시해.”
- “부산 출발 오사카 왕복 2명, 위탁 수하물 포함 최저가를 확인해. 날짜를 바꾼 대안은 따로 보여줘.”

## 설치

저장소의 SKILL.md, agents, references, scripts를 한 폴더에 두고 Codex 개인 스킬 폴더 아래 adaptive-search로 설치한다. 기존 설치를 업데이트할 때는 로컬 변경 사항을 먼저 대조한다. 새 세션에서 `$adaptive-search`로 호출할 수 있다. 실제 웹 탐색에는 해당 환경의 검색 도구와 브라우저가 필요하다.

## 실행 경로

| 목적 | 시작점 |
|---|---|
| 국내 포털, 블로그, 카페 본문·댓글 | [국내 포털 검색](references/korean-portals.md) |
| 상품·중고차의 총액과 상태 확인 | [쇼핑과 중고차](references/commerce.md) |
| 항공권 여정·승객·수하물과 운임 비교 | [항공권](references/flights.md) |
| 실제 결과의 순위 병합·출처 추적·후속 질의 | [실행 예제](references/run.md) |
| 본문 및 댓글 접근 진단 | [사이트별 절차](references/sites.md) |
| 재현 실험 | [평가 규격](references/evaluation.md) |

브라우저에서 검색을 실행한 뒤 `python scripts/search_run.py run.json`으로 여러 목록의 순위와 미확인 조건을 확인한다. 공개 HTML 파일은 `python scripts/read_article.py article.html`로 본문만 추출할 수 있다. 지역 커뮤니티의 알려진 본문 구조를 먼저 읽고, 다른 HTML에는 설치된 경우 Trafilatura를 이용한다. 댓글과 답글은 별도 열람한다. Tavily API는 선택 사항이다.

## 구현에 참고한 공개 기술

- 순위 척도가 다른 검색 목록의 결합에는 Reciprocal Rank Fusion을 사용한다. 같은 글의 모바일·PC 주소는 한 결과로 합치고 발견 경로는 유지한다. [원 논문](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf)
- Trafilatura는 정적 문서 본문 추출에 선택적으로 사용한다. SearXNG는 복수 엔진을 묶을 때 활용할 수 있고, 인스턴스별 검색 엔진과 JSON 지원 여부를 확인해야 한다. [Trafilatura](https://github.com/adbar/trafilatura) · [SearXNG](https://docs.searxng.org/dev/search_api.html)
- 문서 검색의 오프라인 점수와 웹에서 글을 실제로 발견하는 능력을 따로 평가한다. BEIR의 고정 문서·질의·관련성 판정을 이용하면 같은 입력으로 재실행할 수 있다. [BEIR](https://github.com/beir-cellar/beir)
- 포털·상거래·항공권에 참고한 오픈소스와 실제 확인 범위는 각 분야의 문서에 기록했다.

## 개발 검증

| 평가 | 실제 측정 범위 | 결과 위치 |
|---|---|---|
| 한국어 단락 검색 | 공개 개발 5,774문항과 기본값 선택 뒤 분리한 5,946문항. 분리 표본에서 문자 검색 Hit@1 94.05%, 단어 기준선 80.00% | [KorQuAD 재현](benchmarks/korean/README.md) |
| 영어 과학·의학 문서 | 공개 BEIR 순위 평가. SciFact 300질의에서 BM25 nDCG@10 0.6519, BM25+MiniLM 순위 결합 0.6841 | [공개 벤치](benchmarks/public/README.md) |
| 실제 국내 후기 | 질의 3회씩 비교. 사전 판정한 관련 글 4건 중 고정 질의 3건, 후속 질의 활용 2건 발견 | [실검색 비교](benchmarks/blind/README.md) |
| 독립 검색자 | 정답을 제공하지 않은 담당자가 만든 질의 3개 재생. 고유 URL 28개 중 사전 등록 목표 2/4 | [독립 실행 기록](benchmarks/independent/README.md) |

국내 후속 실검색에서 두 번째 질의를 넓게 유지하자 로봇청소기 사례는 2/4에서 3/4로 고정 검색어와 같아졌다. 새 이어폰 사례에서 각 검색 1위의 당사자 경험담은 고정 검색어 3/3, 개선 방식 1/3이었다. 실제 질의·원문·추출 실패 원인은 [국내 후속 검증](benchmarks/followup/README.md)에 기록했다.

후기 조사에서는 결과의 제목·원 순위를 보존한 채 실제 경험이 담겼을 가능성이 높은 글의 열람 순서를 만든다. 이어폰 사례에서 같은 원문 세 건 예산으로 확인한 서로 다른 경험담이 1건에서 3건으로 늘었다. 처음 시험한 두 주제는 3/6으로 같았다. [원문 선택 평가와 재현 방법](benchmarks/firsthand/README.md)

한국어 본문 후보 재정렬은 `python scripts/korean_rank.py candidates.json "검색어"`로 실행한다. 기본 문자 2~4그램 방식은 [KorQuAD 검증 기록](benchmarks/korean/README.md)의 개발 세트와 중복 제거 표본에서 단어 기준선보다 높은 점수를 기록했다. 상품·중고차 검색 링크는 `python scripts/commerce.py --category vehicle --query "그랜저 IG 3.0"`, 활성 매물의 관측 가격 범위는 `python scripts/commerce.py --range offers.json --identity model trim year`로 확인한다. 가격 범위는 입력 매물의 호가 기준이다.

저장소 루트에서 Python 단위 테스트는 `python -m unittest discover -s tests`, Node 테스트는 `node --test`로 실행한다. 검색 기록과 사용자 API 키는 공개 저장소 밖에서 관리한다.

새 주제 8개에서 방식마다 두 번 검색하고 원문 두 건을 열었을 때 실제 후기가 확인된 횟수는 Google 기본 9/16, 네이버 통합 기본 6/16, 스킬 9/16이었다. [주제별 결과와 검색 누락 원인](benchmarks/blind-portals/README.md)

12월 8일에는 밥솥·필름에서 빠졌던 원래 Google 후기를 복원하고 새 주제로 두 차례 실검색했다. 최종 버전의 별도 8개 주제에서 확인한 실제 후기는 스킬 8/16, Google 기본 7/16, 네이버 통합 기본 6/16이었다. [검색어부터 원문까지의 경로와 블라인드 비교](benchmarks/blind-portals/dec8-results.md)
