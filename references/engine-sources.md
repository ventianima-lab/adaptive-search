# 검색 엔진을 설계할 때 확인한 공개 구현

2026-12-19 KST에 검색으로 찾은 저장소의 실제 구현·테스트·모델 안내를 확인했다. 링크는 확인한 파일의 고정 리비전을 가리킨다. 표의 라이선스는 저장소 메타데이터 기준이다. 모델 파일·학습 데이터·개별 의존성 조건은 별도 확인해야 한다.

| 공개 프로젝트 | 라이선스 | 검토한 부분 | 이번 적용 범위와 결정 |
|---|---|---|---|
| [jina-ai/node-DeepResearch](https://github.com/jina-ai/node-DeepResearch/blob/5ece300e77c84c871f4f46a5ab13414ab53aae9f/src/agent.ts#L522) | Apache-2.0 | 질문별 미해결 항목과 전체 예산 | 후속 질의를 실제로 실행하고 요청·시간·문맥 중단 사유를 기록한다. |
| [dzhng/deep-research](https://github.com/dzhng/deep-research/blob/1f8f3e285bbc23e80b98a66a64effab9069f3ad4/src/deep-research.ts#L230) | MIT | 깊이별 후속 질문 수 조절 | 처음에는 독립된 두 경로를 지나고 이후 관측어와 미충족 조건에 열람 예산을 배정한다. |
| [langchain-ai/open_deep_research](https://github.com/langchain-ai/open_deep_research/blob/1b7d2e80db9faa586165c60e09096dbbfd483a64/src/open_deep_research/deep_researcher.py#L511) | MIT | 중간 결과 압축과 출처 보전 | 자료를 압축해도 원문·댓글·이미지의 위치를 함께 보낸다. 열람 당시 보관 상태인 저장소다. |
| [searxng/searxng](https://github.com/searxng/searxng/blob/f1f69fe65001de5f02b325c04257c223351b4a12/searx/results.py#L167) | AGPL-3.0 | 검색 엔진과 순위를 보존하는 병합 | 동일 원문의 발견 경로를 모두 유지한다. 여러 공급자에서 나온 같은 글을 독립 근거 여러 건으로 세지 않는다. |
| [adbar/trafilatura](https://github.com/adbar/trafilatura/blob/a127766501e450eafaccfffdd8561ba577428d0c/trafilatura/deduplication.py#L91) | Apache-2.0 | SimHash를 이용한 중복 검출 | 기존 정적 추출기의 선택 의존성이다. 소량의 실검색 원문은 본문 해시와 토큰 집합의 정확한 Jaccard 유사도로 비교한다. |
| [mozilla/readability](https://github.com/mozilla/readability/blob/ab4027a8b37669745016869a37a504727992b2ba/Readability.js#L1041) | Apache-2.0 | 문서 후보 선택과 정제 | 게시판별 본문을 먼저 찾고 일반 컨테이너는 후순위로 둔다. 광고와 접근 제한 화면을 검증한다. |
| [unclecode/crawl4ai](https://github.com/unclecode/crawl4ai/blob/67b33bd827ca110c171d1e28100c26c03de0946f/crawl4ai/content_filter_strategy.py#L382) | Apache-2.0 | BM25 문맥 필터 | 짧은 댓글·본문 문단별로 검색어, 미충족 조건, 직접 경험 표현을 점수화한다. 별도 브라우저를 추가하지 않는다. |
| [bab2min/kiwipiepy](https://github.com/bab2min/kiwipiepy/blob/bfd22dc84ea73482238c3fb121c1dc711ad43e70/kiwipiepy/_wrap.py#L1834) | Apache-2.0 | 한국어 형태소 분석 | 조사와 띄어쓰기 처리를 검토했다. 라이브 경로는 표준 라이브러리와 원문 표기를 유지한다. |
| [FlagOpen/FlagEmbedding](https://github.com/FlagOpen/FlagEmbedding/blob/897baa67c0ffddbfccf4e6776ff55310d67809d4/FlagEmbedding/inference/reranker/encoder_only/base.py#L79) | MIT | 질의·문서 쌍 재정렬 | 열람 전 카드 점수와 읽은 뒤 본문 점수를 분리한다. 이 모델의 가중치는 배포하거나 점수에 사용하지 않았다. |
| [ekzhu/datasketch](https://github.com/ekzhu/datasketch/blob/46c4fc7368cd999cf7b228d7bbe0084cb9b84f5b/datasketch/minhash.py#L540) | MIT | MinHash와 집합 유사도 | 작은 열람 예산에서 직접 집합 비교를 사용한다. 매우 큰 색인으로 확장할 때의 참고 대상이다. |
| [princeton-nlp/ALCE](https://github.com/princeton-nlp/ALCE/blob/246c476a4edfc564266b7346b6e29ef4861ae937/eval.py#L301) | MIT | 인용 근거의 기여도 평가 | 조건 충족 판정과 원문 열람 성공을 구분한다. 블라인드 직접 경험 판정은 행동과 결과의 원문 위치를 별도로 검사한다. |
| [PaddlePaddle/PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR/blob/5cf92330404ea5860077b488557bdce2268e980e/mcp_server/paddleocr_mcp/inference/ocr/local.py#L53) | Apache-2.0 | 온디바이스 OCR 실행 경계 | 캡처 성공과 글자 인식을 구분한다. 무거운 추론 패키지 설치를 기본 전제에 넣지 않았다. |
| [uju777/mcp-server-naver-search](https://github.com/uju777/mcp-server-naver-search/blob/f5ae4b12ac24c023aa6d0841fed9867a88eb8501/server.py#L18) | MIT | 네이버 블로그·카페 API 분기 | 탭별 경로를 분리하고 카페 내부의 실제 활성 필터와 게시글 신원을 확인한다. |
| [assafelovic/gpt-researcher](https://github.com/assafelovic/gpt-researcher/blob/149aadd22b24f0cd3043d461a3591dea09e2b257/gpt_researcher/skills/deep_research.py#L77) | Apache-2.0 | 후속 검색의 중복 질의 제거 | 검색 문자열과 포털·채널의 조합으로 중복 요청을 관리한다. |
| [deepset-ai/haystack](https://github.com/deepset-ai/haystack/blob/1b4ec409daa9017e8d5823ca37d9f34a3be85cca/haystack/components/joiners/document_joiner.py#L267) | Apache-2.0 | 결과 집합별 순위 결합 | 순위 척도가 달라도 출처와 원래 순위를 남긴다. 검색 기록의 RRF와 엔진의 열람 우선순위 점수를 구분한다. |
| [tesseract-ocr/tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast/blob/87416418657359cb625c412a48b6e1d6d41c29bd/README.md#L5) | Apache-2.0 | Tesseract의 경량 인식 데이터 | Tesseract 실행 경로는 한국어와 영어 언어팩을 요구한다. Windows에서는 내장 인식기를 우선 사용한다. |
| [opendatalab/WebMainBench](https://github.com/opendatalab/WebMainBench/blob/996a4feed920f557e2c0f6bf93bce96a74b1dcf1/tests/test_extractors.py#L12) | Apache-2.0 | 추출기별 성공·실패 테스트 | 검색 성공, 적용 필터, 본문, 댓글, 이미지의 검사 결과를 나눠 회귀를 확인한다. |

## 재검증하는 순서

- 의존성을 추가하기 전 현재 실패가 검색 목록, 후보 선택, 원문 접근, 잘못된 조건 결합 중 어느 단계에 있는지 분리한다.
- [오픈소스 검색 절차](open-source.md)로 같은 문제를 해결하는 구현을 찾는다. 언어·지역·콘텐츠 유형이 맞는지 확인한다. 코드·테스트·라이선스를 동일 리비전에서 읽고, 보관된 리포지터리는 유지보수 상태까지 남긴다.
- 별도 서비스나 모델을 추가할 때는 기존 입력과 예산을 고정하고 접근 성공과 직접 근거 수를 함께 측정한다. 대화형 브라우저, 로컬 처리, 외부 API의 정보 전달 범위를 구분한다.
- 이번 실험은 [실검색 비교 규격](https://github.com/ventianima-lab/adaptive-search/blob/main/benchmarks/engine/protocol.md)을 썼다. 표의 17개 프로젝트 자체를 서로 경쟁시키거나 그 성능을 측정한 결과로 해석할 수 없다.
