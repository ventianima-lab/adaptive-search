# 원문과 댓글을 읽는 경로

## 공통

실제 Google 결과 비교는 ego-browser에서 google.com/search의 q에 짧은 질의를 URL 인코딩해 연다. 일반 결과 제목과 연결 주소를 원래 순서로 읽고 광고·메뉴·중복을 제외한다. 다른 검색엔진이나 제공받은 글의 직접 열기로 대체하면 비교군 이름도 바꾼다.

공개 검색으로 후보를 찾고 사이트 검색의 범위(제목/본문/댓글)를 직접 확인한다. 검색엔진의 site:는 색인된 일부만 반환한다. 댓글만 검색할 수 없으면 넓게 찾은 게시물을 열어 댓글 안에서 찾는다. 공식 API·연결 도구가 필요한 내용과 권한을 제공하면 우선 사용한다. 화면 열람에는 설치된 ego-browser 스킬과 지정 프로필을 따른다. 단계가 끝나면 본인이 연 자원을 정리하고 확인한다.

1. 원문 식별자, 게시·수정·사건 시점, 본문, 표시 댓글 수와 정렬을 확인한다. 작성자의 추가 글, 고정 댓글, 인용 링크, 답변 뒤 정정에 주목한다.
2. 핵심 스레드는 인기순 밖의 댓글까지 확인한다. 더 보기·접힘·답글을 펼치고 다음 페이지/커서를 따라간다. 가상 스크롤은 이동 전 각 구간의 ID를 모은다. 페이지가 반복되면 로딩, 정렬 변경, 실제 다음 위치를 확인한다.
3. 댓글 ID와 부모를 연결한다. “안 됨”의 대상이 어느 방법인지 확인한다. 관련 첨부·스크린샷은 직접 읽고 판독 불가 부분을 표시한다. 댓글 링크가 없으면 게시글 URL에 댓글 날짜·짧은 식별 문구를 곁들인다.
4. 표시 수가 답글·삭제를 포함하는지 확인하고 고유 열람 수와 대조한다. 끝 페이지/커서와 답글 소진이 확인되어야 full. 표본·수 불일치·미열람 분기는 partial, 접근 실패는 blocked, 댓글 없음이 명시된 경우만 none. 미시도는 unread. 본문·댓글·이미지는 각각 판정한다. 로그인/권한/호출 제한 때 허용된 다른 경로를 찾고 누락을 남긴다.

## 사이트별 출발점

### 네이버 블로그·카페·카페 내부 검색

단독 설치 환경에서는 [국내 포털](korean-portals.md)의 내장 도구와 이용 가능한 브라우저로 진행한다. 아래 ego-browser와 naver-cafe-search 절차는 해당 도구가 설치된 환경의 추가 경로다.

1. 네이버 검색에서 블로그와 카페글을 각각 선택한다. 현재 검색 URL은 search.naver.com/search.naver의 where=blog 또는 where=article, query=검색어다. 실제 화면 제목·입력·글 링크로 검색 적용을 확인한다. 프로필과 날짜·제목·요약의 중복 링크를 빼고 고유 글을 센다.
2. 블로그는 원문을 열고 편집기 본문(.se-main-container)을 읽는다. PC 화면이 외곽 프레임이면 본문 프레임 또는 같은 글의 모바일 페이지를 확인한다. 제목과 요약만 나타나는 경우 본문 미열람으로 기록한다.
3. 카페글 검색에서 발견한 글은 화면에서 제공한 원래 링크로 연다. 검색을 통한 공개 범위와 카페 안에서 직접 열 수 있는 범위가 다를 수 있다. 추적·접근 매개변수를 임의 생성하거나 장기 기록에 보관하지 않는다. 읽을 때 사용한 링크와 중복 판정용 카페 ID·글 번호는 구분한다. #cafe_main 내부의 본문, 댓글 목록, 접힌 답글·페이지와 표시 수를 확인한다.
4. 카페 내부 검색에는 설치된 naver-cafe-search의 scripts/cafe.mjs를 활용한다. 해당 카페 화면의 /f-e/cafes/{숫자ID}/ 링크에서 ID를 확인하고 searchCafe(page,{cafeId,query})로 글+댓글을 조회한다. rows, status, pagination, 실제 검색 범위를 확인한다. 회원·등급 제한이면 그 경로를 부분 열람으로 기록하고 다른 공개 글을 계속 본다.
5. 검색 목록 제목에서 얻은 표현도 발견 위치를 명시해 다음 질의로 시험할 수 있다. 예컨대 ‘힌지 수리’에서 나온 ‘쩍쩍소리’로 같은 카페에서 재검색하고, 세대가 다른 글은 관련 단서로 표시한다. 검색 목록·본문·댓글에서 각각 무엇을 확인했는지 구분한다.

### 본문 누락 진단

공개 페이지에서 원문이 누락되면 응답의 실제 바이트 수, 최종 URL, 본문 프레임을 확인한다. 브라우저로 확인한 원문의 HTML을 작업 폴더에 저장한 경우 `python scripts/read_article.py article.html`로 본문과 댓글 상태를 분리해 검사할 수 있다. 접근 제한은 그대로 기록한다.

같은 URL에서 검색 결과 포함 여부, 원문 열기, 본문 영역 추출, 댓글 렌더링을 차례로 대조한다. 웹 도구의 짧은 발췌가 메뉴에서 끝나면 본문 표제 위치부터 추가 열람하거나 해당 글의 본문 DOM을 읽는다. 추출기 비교는 같은 URL과 같은 확인 문구로 수행한다. HTML 수신 성공, 본문 열람 성공, 댓글 열람 성공을 따로 기록한다.

디시인사이드 모바일 /board/{갤러리}/{글번호}와 PC view의 id·no가 모두 같으면 같은 글로 집계한다. 통합 검색과 해당 갤러리 제목+내용 검색은 별개다. 오래된 글은 게시판 검색의 기간·다음 구간을 확인한다. 본문 상단 댓글 수와 HTML 목록이 다르면 렌더된 목록을 대조하고, 불일치가 남으면 미확인 수를 기록한다.

GitHub 공개 이슈는 웹 도구가 댓글을 생략하거나 API 주소를 열지 못할 수 있다. 공개 API 호출이 허용된 PowerShell 7에서는 아래처럼 페이지를 합쳐 html_url과 발언을 함께 확인한다. 실제 저장소·이슈로 바꾸고, 개수 불일치나 요청 실패 시 누락을 조사한다.

```powershell
$issueUrl = 'https://api.github.com/repos/microsoft/vscode/issues/286870'
$issue = Invoke-RestMethod $issueUrl -ErrorAction Stop
$pages = Invoke-RestMethod "$issueUrl/comments?per_page=100" -FollowRelLink -ErrorAction Stop
$comments = @(foreach ($page in $pages) { foreach ($comment in $page) { $comment } })
$comments = @($comments | Sort-Object id -Unique)
"$($comments.Count) / $($issue.comments)"
$comments | Select-Object html_url, created_at, body | ConvertTo-Json -Depth 4
```

- 네이버 카페는 설치된 naver-cafe-search를 읽고 그대로 사용한다. 글+댓글 검색, 기간·게시판, 마지막 페이지, 대댓글·사진과 기존 조사 기록 모듈을 활용한다. 발견어를 전체 조사의 후속 검색에 반영한다.
- 디시인사이드·클리앙·국내 게시판은 게시판 내부 검색에서 제목+내용과 댓글 옵션을 확인한다. 디시에서는 갤러리 id와 글 no를 함께 보존한다. 정적 본문에 댓글이 없으면 브라우저에서 댓글 수·등록순·답글순·페이지를 확인한다. IP 등 조사와 무관한 식별정보는 저장하지 않는다.
- Reddit은 커뮤니티 검색과 제공되는 댓글 탭을 함께 본다. 글의 전체 토론으로 돌아가 상위 댓글, 추가 답글, 다른 스레드로 이어지는 링크와 수정 내역을 확인한다. YouTube는 설명·영상·고정 댓글·최신순·답글을 별도 확인한다. 댓글 사용 중지와 로딩 실패를 구분한다.
- GitHub는 저장소 내 Issues/Discussions와 닫힌 이슈까지 검색한다. 중복 처리된 이슈에서 원 이슈를 따라간다. 이슈 대화는 `GET https://api.github.com/repos/{owner}/{repo}/issues/{number}/comments?per_page=100`의 Link 헤더에서 rel=next를 따라간다. html_url로 인용하고 인용문·멘션으로 답변 대상을 확인한다. PR 인라인 리뷰와 Discussions 답글은 별도 열람한다. [공식 문서](https://docs.github.com/en/rest/issues/comments)
- Hacker News는 `https://hn.algolia.com/api/v1/search?tags=comment&query={URL인코딩한검색어}`로 댓글을 찾는다. objectID를 `https://hacker-news.firebaseio.com/v0/item/{id}.json`에서 확인한다. parent로 문맥을 복원하고 kids를 따라 해당 분기를 읽는다. deleted/dead/null을 구분한다. `https://news.ycombinator.com/item?id={id}`로 인용한다. [공식 API](https://github.com/HackerNews/API)
- 쇼핑몰·앱스토어는 제품 옵션·국가·버전·작성일·업데이트 후 수정·판매자 답변을 대조한다. 낮은 평점과 최신순에서도 같은 조건을 찾는다. 표본의 빈도를 전체 발생률로 환산하지 않는다.

네이버 블로그 PC 주소를 읽은 결과가 `method=article-frame`이면 반환된 프레임 이름으로 실제 문서를 열어 본문을 다시 확인한다. 공개 후기 224473176939에서 바깥 HTML은 2,808자이고 본문 추출은 0자였다. 같은 글의 모바일 HTML에서는 본문 2,015자가 추출됐다. 프레임이나 모바일 페이지가 로그인 화면을 반환하면 해당 경로는 미열람으로 남긴다.

카페 글의 PC 외곽 문서에서 메뉴만 보이면 실제 글 프레임의 로딩을 기다린다. 같은 출처에서 접근 가능한 `document.querySelector("#cafe_main")?.contentDocument` 안의 `.se-main-container` 또는 `.ContentRenderer`를 확인한다. 로그인 안내나 메뉴, 바깥 페이지 제목만 보일 때는 글 본문을 읽은 것으로 집계하지 않는다.
