# 오픈소스 조사와 원문 기반 후속 검색

2026년 12월 9일, 웹 검색에서 `query expansion`과 `article extraction benchmark`를 조사하고 GitHub 저장소 검색에서 기능명으로 후보를 비교했다. `keyword extraction`에서는 YAKE와 KeyBERT를, `metasearch engine`에서는 SearXNG를 찾았다. PyTerrier 문서에서 발견한 `RM3`와 `fb_lambda`를 따라가 구현을 확인했다. GitHub CLI 코드 검색은 이번 환경에서 401을 반환했다. 공개 저장소의 기본 브랜치 커밋, 파일 트리, 해당 버전의 소스를 직접 열어 확인했다.

| 확인한 프로젝트 | 확인한 구현과 이번 적용 판단 |
|---|---|
| [PyTerrier](https://github.com/terrier-org/pyterrier/blob/425c660e3dfa4d48ab192a2fb0f18b682cd45da5/pyterrier/terrier/rewrite.py) · [Pyserini](https://github.com/castorini/pyserini/blob/d963e5fac93f164a9734a42bc481a30e37506f72/pyserini/search/lucene/rerank/rm3_reranker.py) | 두 프로젝트에서 RM3의 피드백 문서·용어 선택 및 원 질의와의 결합을 확인했다. 웹 조사에서는 읽은 글의 관찰 기록에서 공통 어휘를 찾아 원 질의에 하나씩 붙인다. 통계 모델을 재현하거나 두 패키지를 호출하는 기능은 아니다. |
| [YAKE](https://github.com/INESCTEC/yake/blob/f7944f645106d8c37c6999a1ba66d222f215a151/yake/core/yake.py) · [KeyBERT](https://github.com/MaartenGr/KeyBERT/blob/68b4c7f87ae7432e230c3924116ba28d70b74ebb/keybert/_mmr.py) | YAKE의 단일 문서 키워드 추출·유사어 중복 제거와 KeyBERT의 임베딩 기반 다양성 선택을 검토했다. 이번 입력은 짧은 관찰 기록이므로 출처 수와 원문 표기를 이용하는 표준 Python 방식을 선택했다. YAKE의 GitHub 라이선스 표시는 `NOASSERTION`이었고, [해당 커밋의 LICENSE](https://github.com/INESCTEC/yake/blob/f7944f645106d8c37c6999a1ba66d222f215a151/LICENSE)에서 AGPL v3 이상을 확인했다. |
| [SearXNG 네이버](https://github.com/searxng/searxng/blob/41017942909eb759cf3f0ed820d7b8001582ef0a/searx/engines/naver.py) · [GitHub 엔진](https://github.com/searxng/searxng/blob/41017942909eb759cf3f0ed820d7b8001582ef0a/searx/engines/github.py) | 네이버 어댑터의 분기는 일반·이미지·뉴스·동영상이다. 카페 내부 글·댓글을 확인할 때는 기존 네이버 경로를 쓴다. GitHub 어댑터는 저장소를 별 수로 정렬한다. 기능 구현을 확인할 때는 별 수 외에 소스·테스트를 열어 본다. |
| [kiwipiepy](https://github.com/bab2min/kiwipiepy/blob/5ef9adb058a0dd54fae1b806abe03c02cf1824a2/kiwipiepy/_wrap.py#L1278) | 한국어 문서 집합에서 반복되는 미등록 단어를 찾는 `extract_words`를 확인했다. 짧은 댓글 하나에만 등장한 은어는 사람이 남긴 원문 표기로도 다음 검색을 진행할 수 있다. 이번 변경은 형태소 분석기나 모델 다운로드를 요구하지 않는다. |
| [Trafilatura](https://github.com/adbar/trafilatura/blob/8bb9337f9c9dc32e52d667a0c7379a51f78a8a45/trafilatura/core.py) · [article-extraction-benchmark](https://github.com/scrapinghub/article-extraction-benchmark/blob/4a3bc979f76c0df73cb95fe272e2fc1b96f9f010/evaluate.py) | 기존 선택적 추출기가 본문과 댓글을 구분하도록 명시적으로 호출하는 것을 대조했다. 벤치의 정밀도·재현율은 추출 평가용이다. 해당 벤치는 조회 시 아카이브 상태였고, 그 점수를 국내 후기 발견 성능으로 옮겨 쓰지 않았다. |

## 재현

저장소 루트에서 `python -X utf8 scripts/search_run.py benchmarks/query-feedback/run.json`을 실행한다. 입력은 위 두 공식 문서에서 읽은 짧은 발췌와 원 검색어다. `suggested_queries`에서 다음 질의와 단서의 출처를 확인할 수 있다. 이 오프라인 명령은 검색을 보내지 않는다.

실제로 생성된 단일 후보는 `query expansion RM3`였고 두 공식 문서의 URL이 함께 반환됐다. GitHub 저장소 검색에서 원 질의와 후속 질의를 한 번씩 실행했다. 두 검색 모두 README 범위, 포크·아카이브 제외, 기본 관련도 순, 상위 10개였다. 두 상위 목록에서 겹친 저장소는 0개였다. 후속 5위의 Relevance-Model은 원 질의 상위 10개에 없었다. 공개 체크아웃에서 [RM3 구현](https://github.com/dwaipayanroy/Relevance-Model/blob/df79ccd4798590c40c832431ddb624bdfff4d81f/src/RelevanceFeedback/RLM.java#L326)과 [호출부](https://github.com/dwaipayanroy/Relevance-Model/blob/df79ccd4798590c40c832431ddb624bdfff4d81f/src/RelevanceFeedback/RelevanceBasedLanguageModel.java#L255)를 확인했다. 해당 체크아웃의 LICENSE·COPYING 파일과 README에서는 재사용 허가를 확인하지 못해 구현 위치만 기록했다. [실제 질의와 순위](github-results.json)

이 사례는 용어를 아는 조사자가 고른 두 발췌를 입력으로 썼다. 확인된 결과는 짧은 기록에서 후속 질의가 생겨 추가 구현 하나를 찾았다는 것이다. 나머지 후보의 관련도나 다양한 주제의 검색 우위를 측정한 실험은 별도로 필요하다.
