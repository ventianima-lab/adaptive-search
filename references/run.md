# 검색 결과를 합치고 다음 질의 정하기

실제 공개 질의를 보내고 후보 원문까지 열려면 [검색 엔진 CLI](engine.md)를 사용한다. `engine.py --replay`는 그 엔진용 관측 입력을 로컬에서 읽는다. 반면 이 문서의 `search_run.py run.json`은 직접 기록한 목록·근거를 **합치고 다음 질의를 제안**할 뿐, 웹을 열거나 결과를 새로 얻지 않는다. 두 입력 JSON은 호환 형식이 아니다.

영문 원문 후보의 어휘와 질문 표현 차이가 크면 `scripts.retrieval.rank_candidates(query, candidates, method="hybrid")`를 사용할 수 있다. 선택적 의존성은 저장소의 benchmarks/public/requirements.txt에 있다. 개인 환경에 별도 런타임을 둔 경우 Windows에서는 `~/.codex/skill-runtimes/adaptive-search/Scripts/python.exe`를 사용한다. 최초 실행 시 공개 모델 파일을 내려받고 추론은 로컬 CPU에서 실행한다.

이미 열람한 한국어 후보가 많다면 각 문서를 id·text가 있는 JSON 배열로 저장하고 `python scripts/korean_rank.py candidates.json "검색어"`로 본문 재정렬을 실행한다(scikit-learn 필요). 어절과 글자 2~4그램을 함께 써서 조사·띄어쓰기 차이를 일부 흡수한다. 반환 점수는 읽기 순서에 활용하고 상품 옵션·세대·날짜 같은 필수 조건은 원문과 대조한다.

복잡한 조사에서 작업 폴더의 UTF-8 run.json에 아래 형식으로 기록한다. 실제 검색은 현재 제공된 웹 도구, 포털 또는 사이트 내부 검색으로 수행한다. 기록과 재생에는 표준 Python만 필요하다.

```json
{
  "intent": "firsthand",
  "topic_terms": ["힌지", "경첩"],
  "conditions": ["세대", "수리 성공"],
  "searches": [
    {"provider": "naver-cafe", "query": "힌지 소리", "scope": "예시 카페 글+댓글",
     "status": "applied", "results": [{"rank": 2, "title": "힌지 교체 후기", "url": "https://example.org/article/1"}]}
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


후기를 찾을 때 각 검색의 실제 제목을 results의 title에 넣고 `intent`를 `firsthand`로 정한다. `topic_terms`에는 제목을 판독할 때 참고할 증상·행동의 대체 표현을 넣는다. 어느 표기와도 일치하지 않는 제목은 원 순위 점수를 유지한다. `ranked`는 기존 순위 결합 결과이고, `read_order`는 당사자 표현이나 조치 후기를 고려한 열람 순서다. '했다', '받아본'처럼 행동이나 결과가 드러나는 표현을 고려한다. 조사어와 '후기'가 붙거나 슬래시 등으로 이어지면 약한 단서로 쓴다. 안내나 판매 문구에 '후기'만 붙은 제목에는 안내 점수를 적용하고, 같은 제목에 작성자의 완료 경험이 드러나면 경험 표현을 살린다.

같은 글은 한 번만 올라오며 이미 본문·댓글·첨부를 읽은 글은 다음 열람 목록에서 빠진다. 글을 고른 이유와 원 순위는 각 항목의 reason과 path에서 확인한다. 본인 경험, 수리점 작업기, 일반 안내, 접근 제한을 원문에서 판정한 뒤에만 evidence에 기록한다. 가격·정책 조사에는 일반 순위 결합을 사용한다.

다른 물건에서 같은 증상을 겪은 글이 섞이면 `subject_terms`에 요청한 물건의 표기를 넣는다. 예를 들어 가방 지퍼 벌어짐은 `topic_terms: ["지퍼", "자크"]`와 `subject_terms: ["가방", "백팩", "배낭"]`으로 읽기 순서를 다시 정한다. 제목에서 대상이 생략된 후보도 원 순위로 남기고, 대상을 확인할 때는 본문을 읽는다.

## 이미 읽은 근거에서 후속 질의 제안 받기

`python scripts/search_run.py run.json`의 입력 또는 `analyze(run)`에 최상위 `query_feedback` 객체를 넣으면 `suggested_queries`가 추가된다. 객체를 생략하면 기존 출력 형식을 사용한다.

| `query_feedback` 필드 | 입력 형식 |
|---|---|
| `seed` | 필수 문자열. 내용이 있는 한 줄이며 양끝 공백을 제거한다. 짧은 원 질의를 권장하며, 입력한 어절과 내부 공백을 모두 보존한다. |
| `provider` | 필수 문자열. 제안 질의를 보낼 검색 제공자. |
| `scope` | 필수 문자열. 제안 질의를 보낼 범위. 범위를 따로 주지 않으면 `""`를 쓴다. |
| `source` | 선택 객체. 근거 출처를 제한하려면 `{"provider": "…", "scope": "…"}`로 지정한다. 두 값은 실제 `applied` 검색 기록과 정확히 일치해야 한다. |
| `min_sources` | 선택 정수. 최소 2, 기본 2. |
| `max_suggestions` | 선택 정수. 1~10, 기본 3. |

알 수 없는 필드나 잘못된 값은 입력 오류다. `direct` 또는 `lead`로 기록한 `body`, `comment`, `attachment`의 짧은 `observation`(최대 500자)을 사용한다. 제목·검색 요약, `unknown`·`conflict` 기록은 제안 집계에서 빠진다. `required_channel`을 지정했다면 그 값이 제안 대상 `provider` 또는 `scope`와 일치할 때만 제안한다.

`source`를 생략하면 README에서 따라간 문서나 사용자가 제공한 링크도 읽은 기록으로 사용할 수 있다. 이 경우 일반 웹 문서로 GitHub 질의를 제안할 수 있으며 입력의 `searches`는 빈 배열이어도 된다. `source`를 지정하면 그 경로의 `applied` 목록에서 확인한 출처만 사용한다. `source.scope`가 `repo:owner/repo`, `https://github.com/owner/repo` 또는 제공자가 `github`일 때 `owner/repo`이면 읽은 근거에 `discovered_from`으로 실제 목록의 부모 URL을 적을 수 있다. 부모 URL과 열린 문서가 지정한 GitHub 저장소에 속할 때만 근거를 인정한다. 검색 결과에는 실제 표시된 부모만 기록한다. 그 외 범위에서는 실제 결과 URL로 출처를 확인한다.

한글·영문 어휘와 `SM-F966N`, `ERR_CONN_RESET` 같은 식별자를 추려 일반적인 표현과 알려진 API 키 접두사가 붙은 토큰을 거른다. 같은 글은 어휘당 한 표를 얻는다. 여러 글에서 관측된 어휘를 지지 출처 수 순으로 제안하며, 각 질의는 `seed` 뒤에 어휘 하나를 붙인다. `source_urls`에는 출처별로 입력에 기록한 URL 하나가 들어가며, `source_count`는 URL 배열의 길이다. 같은 대상 경로에서 이미 시도했거나 `pending_queries`에 들어간 질의는 건너뛴다. 한 출처에서 찾은 별칭은 기존 `terms`에 기록해 `pending_queries`로 다룰 수 있다. 제안이 없으면 빈 배열을 반환한다.

아래 가상 기록을 UTF-8 `run.json`으로 저장해 같은 명령으로 실행한다.

```json
{
  "conditions": ["Fold7 적용"],
  "query_feedback": {"seed": "KT 올갈이", "provider": "forum", "scope": "galaxy"},
  "searches": [
    {"provider": "forum", "scope": "galaxy", "query": "KT 올갈이", "status": "applied",
     "results": [{"rank": 1, "url": "https://example.org/1"}, {"rank": 2, "url": "https://example.org/2"}]}
  ],
  "evidence": [
    {"url": "https://example.org/1", "kind": "lead", "read": "body", "observation": "Fold8 자기부담금"},
    {"url": "https://example.org/2", "kind": "lead", "read": "comment", "observation": "자기부담금"}
  ]
}
```

```json
{
  "suggested_queries": [
    {"provider": "forum", "scope": "galaxy", "query": "KT 올갈이 자기부담금", "term": "자기부담금",
     "source_count": 2, "source_urls": ["https://example.org/1", "https://example.org/2"]}
  ]
}
```

검토할 질의만 추가하는 로컬 어휘 집계다. 검색을 실행하려면 호출자가 별도로 판단하고, 그 결과는 실행 후 관측한 상태로 기록한다. 예시의 `Fold7 적용`은 `unverified_conditions`에 남는다.

## Google 첫 페이지에서 두 번째 질의 고르기

Google을 첫 경로로 쓰는 2회 검색 비교에서는 실제 적용된 첫 페이지의 자연 검색 결과를 UTF-8 JSON으로 `python scripts/search_run.py --plan-followup`의 표준 입력에 넘긴다. 입력에는 Google의 실제 `query`, 원래 순위·제목·URL을 담은 `results`, `topic_terms`, `subject_terms`를 넣는다. 사용자가 채널을 지정했으면 `required_channel`에 그 이름을 넣는다. 이 명령은 다음 질의만 제안하며 검색은 별도로 수행한다.

| 응답의 `reason` | 다음 행동 |
|---|---|
| `required_channel` | 사용자가 지정한 채널에 예정된 질의를 보낸다. |
| `rich_firsthand` | 서로 다른 경험 후보가 둘 이상이고 안내 비중이 절반 이하면 예정한 네이버 블로그·카페 질의를 유지한다. |
| `advice_dominates` | 관련 제목에서 안내가 과반이면 동일한 Google에 짧은 변형 질의를 보낸다. |
| `sparse_firsthand` | 관련 제목에서 서로 다른 경험 후보가 둘 미만이면 동일한 Google에 짧은 변형 질의를 보낸다. |

`use_broad_google`이 참이면 `query`에 정확한 제안 문자열이 들어간다. 기본 질의 뒤에 '후기'를 붙이고, 이미 마지막 단어가 '후기' 또는 '경험담'이면 서로 바꾼다. 거짓이면 `query`는 `null`이고 호출자의 기존 계획을 따른다. 같은 글의 주소 변형은 한 후보로 센다. 관측한 빈 목록은 `empty`로 기록하고, 차단되었거나 질의 반영을 확인할 수 없는 화면은 해당 상태를 기록한다.

첫 Google 자연 결과 1위의 제목이 대상과 행동에 맞고 안내 중심이 아니면 그 글을 먼저 열어 작성자의 행동과 결과를 기록한다. 두 번째 질의 결과는 남은 열람에 쓴다. `analyze`는 적용된 목록 둘이 같은 Google 범위이고 두 번째 질의가 플래너의 제안과 정확히 같을 때, 아직 열지 않은 유력한 최초 1위를 `planned_seed`로 먼저 보여준다. 원래 URL·질의·순위와 이미 기록한 근거는 그대로 쓴다.

지정 채널이 없고 첫 Google 목록이 `rich_firsthand`이면, 최초 질의의 '첫'이나 '처음'을 열람 단서로 쓸 수 있다. 1위 제목에 대상·행동과 당사자 표현이 있고, 자연 결과 2–3위에 같은 단서가 드러나는 별개의 관련 경험 글이 있어야 이 규칙이 작동한다. '첫'은 어절 처음에 붙은 형태도 인식한다. '새'는 새 제품이나 변경 사항도 가리킬 수 있어 이 단서에서 제외한다.

일치하는 후기·경험 제목은 `read_order`에서 0.5점을 더 받고 `first_experience_match`로 표시된다. 최초 목록에서는 2–3위에 적용되고, 후속 목록에서도 조건을 충족한 후보에 같은 점수를 준다. 첫 1위와 그 주소 변형은 기존 점수를 쓴다. 명시적 안내·판매 문구를 담은 제목은 당사자 표현이 있어도 추가 점수에서 제외된다. 열람 순서는 종합 점수로 결정한다. 누가 무엇을 했고 어떤 결과를 받았는지는 본문으로 확인한다.

두 번 모두 Google을 쓰면 그 비교에서 네이버 경로는 미실행으로 기록한다. 일반 국내 조사의 포털 범위는 [국내 포털](korean-portals.md)에 따른다. 결과가 네이버 원문을 가리켜도 Google에 보낸 질의는 Google 발견 경로로 센다. 이미 저장된 다른 비교 경로의 결과를 사용한 재생에는 사후 검증이라고 표시한다. 후보가 저장된 목록에 없으면 발견 범위 문제로, 목록에 있었으나 열지 않았으면 열람 선택 문제로 기록한다.
