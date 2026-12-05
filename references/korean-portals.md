# Korean portal search protocol

This reference and `scripts/korean_portals.mjs` are standalone. A public repository user can import the module directly; no private Codex skill, account, cookie, API key, or MCP server is required for link generation and evidence bookkeeping.

## Query planning

Keep the question's mandatory conditions in an evidence checklist, not in every query. Start with the user's short wording and the requested portal. Then change one expression family per branch. For a phone repair/insurance search, possible branches are:

| Meaning | Query alternatives |
|---|---|
| Whole repair | `올갈이`, `전체교체`, `액정 교체`, `프레임 교체` |
| Damage | `힌지 찍힘`, `외관파손`, `충격 흔적` |
| Cover | `보험`, `365 폰케어 폴드`, `폰체인지` |
| Cost | `면제`, `자부담`, `자기부담금` |

These are query suggestions, not proof that users use each phrase interchangeably. Record which terms were actually observed in a result and use those terms in a later query. Keep device generation, exact product, enrollment/incident date, and whether a post is a firsthand repair report as separate verification fields. Do not require all of them in the first query.

## Search links and proof of applied scope

Use `buildPortalSearchLinks(query)` to make direct links for Google, Naver integrated search, Naver Blog, Naver Cafe, Daum web, and Daum Cafe. It preserves the exact query string and keeps each channel in a separate record.

After navigation, record both the requested URL and the browser's final URL, visible search-box value, selected tab/filter, and result section. A URL that was requested is not proof that its filter applied. If the visible query differs, the page resets to integrated results, a consent/login wall appears, or the result card is only a generated summary, mark that channel accordingly. Do not count an AI summary or a result snippet as an opened source.

Current Naver search uses tabs whose observed links include `ssc=tab.blog.all` and `ssc=tab.cafe.all`. The legacy `where=article` request can remain on integrated results; verify the highlighted tab. Naver Blog and Cafe are separate result scopes. Within a named Cafe, use that Cafe's visible search form and confirm the selected board and search field (title/body/comment) before treating it as an internal search. Do not invent a private endpoint when the public form does not expose one.

Daum's public web page may normalize `w=web` or `w=cafe` to `w=tot` and show mixed sections (web, Cafe, Blog) on one page. If so, report `integrated` as the actual scope and record which result section supplied each candidate. Do not label an integrated page as Cafe-only. A direct result URL remains a candidate until the opened page confirms its source and content.

Google is a separate engine and comparison condition. Open `google.com/search` itself when the question compares Google discovery. Do not count a web-search tool's snippets as Google results.

## Naver Cafe posts, iframe, and comments

1. Save the result link as returned, then open it. A public Cafe page can be an outer shell with article content in `iframe#cafe_main` (`ArticleRead.nhn`). Inspect the frame body; shell text, menus, or an empty outer snapshot do not prove the post was unreadable.
2. Record the Cafe name, article number, title, post date, and canonical public link. For duplicate detection, `canonicalizeNaverCafePostUrl` removes the Naver `art` transport token and fragment while retaining the Cafe and article identity. Keep the originally returned link separately if needed to reproduce navigation. A clean URL is not an access workaround: only record it as readable after it opens the same public article.
3. Keep post-body and comment status separate. Record the displayed comment count, unique visible comment IDs, parent/reply structure, sort, pagination state, and access outcome. A count mismatch or missing page is `partial`; login/grade denial is `blocked`; not attempted is `unread`. Use `none` only when the page explicitly shows zero comments. A count at the top without an enumerated list is not proof that all comments were read.
4. Link a comment only when the page/tool provides its actual comment anchor or ID and its text/parent can be checked on the live page. Otherwise link the post and identify the comment by visible date/order. Never manufacture a comment ID or permalink.
5. A result's search snippet can expose the post body while the post itself is blocked. Record `snippet_seen` and `body=blocked` separately; do not upgrade snippet exposure into a full read.

## Daum Cafe and other pages

Open only the result URL supplied by the portal or a verified canonical URL. Distinguish a Daum Cafe post from a Daum Blog, Tistory, DC Inside, or other web result even when they share the same query page. If comments do not render, record them as `blocked` or `unread` depending on the observed state, not `none`. Do not synthesize comment links.

For DC Inside, preserve gallery ID and post number for duplicate detection across mobile and desktop URLs. A Fold8 insurance promotion found while searching for Fold7 is a related lead with a generation mismatch; it is not Fold7 application evidence. A Fold7 firsthand repair post may support that particular user's reported event but still does not establish a different damage type, insurance product, enrollment date, or policy outcome.

## Result ledger and failure attribution

For every branch keep: query ID, portal/channel, exact query, requested URL, final URL, visible query, actual filter, returned candidate URLs and rank, unique post IDs, snippet/body/comments status, and the next action. Separate these causes:

- query not run;
- query ran but candidate was outside returned results;
- result appeared but URL/identity normalization missed it;
- candidate was found but discarded or misclassified;
- candidate was read but omitted from the answer;
- original page or comments were inaccessible/partly rendered.

“Not found in this result set” does not mean “does not exist” or “not indexed.” Keep result found through search separate from a user-provided link opened directly.

## Official routes and public OSS reviewed (checked 2026-12-05)

- **NAVER API HUB Cafe search**: the official API Hub documents `/search/v1/cafearticle`, `query`, `display`, `start`, and `sort`, with result links, titles, snippets, Cafe name, and Cafe URL. Use it only with a legitimately provisioned API key, within current terms/quota, and never commit credentials. A snippet is not the full post and this API does not establish comment coverage. [Official Cafe search API](https://api.ncloud-docs.com/docs/naver-api-hub-search-cafearticle)
- **NAVER migration**: the older Developers Search API is scheduled to stop on 2027-06-30; new applications moved to NAVER API HUB starting 2026-07-31. The old `openapi.naver.com` instructions should not be copied as the default for a new public-repository setup. [Official migration notice](https://developers.naver.com/notice/article/32530)
- **Daum Search API**: Kakao's notice says new use stops 2027-01-02 and the API ends 2027-04-02; only apps with qualifying recent calls keep access during the grace period. The listed endpoints include Cafe/web/blog and do not provide the public portal's full comment thread. Therefore this repository uses the live public search page for smoke checks and keeps the API as a dated, temporary option only. Recheck the notice before any future API integration. [Official Kakao notice](https://devtalk.kakao.com/t/daum-api-daum-search-api-new-usage-suspension-and-end-of-service/152877)
- **Naver Search MCP examples**: [uju777/mcp-server-naver-search](https://github.com/uju777/mcp-server-naver-search) demonstrates a small tool wrapper for Naver Search, and [kimgeonhee317/simple-naver-search-mcp](https://github.com/kimgeonhee317/simple-naver-search-mcp) documents channel, sort, and pagination fields. They require API credentials and do not replace live page/filter verification or comment reading. Reuse their interface ideas, not credentials or stale legacy endpoints.
- **Public post reader**: [tjdwls101010/Agentic-Blog](https://github.com/tjdwls101010/Agentic-Blog) documents bounded reading of public Naver Blog posts and comments, but GitHub marks it archived (2026-10-28); it is not a Cafe/Daum search solution. Treat it as a design reference only.
- **Access boundary**: [ucyang/NaverCafeFreePass](https://github.com/ucyang/NaverCafeFreePass) describes bypassing Cafe read blocks. It was inspected and explicitly rejected for this workflow. Do not bypass login, membership/grade controls, robots rules, rate limits, or provider restrictions. Use only public results and pages that open under the account's current normal access.

The chosen public-repository path is therefore a dependency-free query-link and evidence helper, backed by official API documentation for future authorized use and by normal browser/UI search for actual discovery. No unofficial crawler, account automation, private endpoint, or access-bypass code is included.

## Live smoke record

네이버 블로그·카페글 목록에서는 `naverArticleResults(anchors, channel)`에 화면의 링크 `{href, text}`를 순서대로 넘긴다. 링크 말미의 접근성 문구 ‘새 창 열림’을 제거하고 날짜·프로필·중복을 제외한다. 원문으로 이동할 때는 실제 화면의 링크를 사용한다. ‘로봇청소기 물걸레 냄새’ 블로그 탭에서 고유 게시물 10개를 확인했다.

Observed in a normal browser session on 2026-12-05. This is a small functionality check, not a Google comparison, coverage estimate, or claim of general search superiority.

| Portal route | Requested query/scope | Actual result | Verified sample |
|---|---|---|---|
| Naver integrated | `KT 올갈이` | Search box showed the exact query. Mixed integrated result sections. | Naver Cafe post **“폴드7 올갈이 후기(삼케플+KT)”**, posted 2026-05-06: [public article](https://cafe.naver.com/anycallusershow/5178333). The clean URL opened the same article in `#cafe_main`; body and displayed 15-comment thread rendered. |
| Naver integrated | `KT 올갈이` | Candidate title/body snippet named Fold8 and a combined phone-care/insurance promotion, dated 2026-08-12. | [Naver Cafe article 5232308](https://cafe.naver.com/anycallusershow/5232308). Relevant search lead only; Fold8 mismatch, no Fold7 inference. Normal open navigated to Naver login, so full body/comments are blocked in this smoke session. |
| Daum web request | `KT 올갈이` | Requested `w=web` normalized to `w=tot`; actual page was integrated and included a DC/web result. | [DC Galaxy post 2326937](https://gall.dcinside.com/mgallery/board/view/?id=galaxy&no=2326937), dated 2026-08-08, “삼케플+KT보험=올갈이 무료”; snippet describes Fold5 and Edge, so it is a generation-mismatched lead. |
| Daum Cafe request | `KT 올갈이` | Requested `w=cafe` normalized to `w=tot`; no Cafe-only claim. | The mixed page showed Cafe/Blog/Web sections. Scope was recorded as integrated. |

The supplied DC post 2301754 (“kt 보험 궁금한애들 정리해줌”) remains a separately user-provided regression clue: its title omits Fold7/올갈이, its body is a Fold8 promotion, and its correct search classification is related lead / generation mismatch. It is not counted as discovered by this smoke run and is not Fold7 policy evidence. A one-query smoke result cannot establish recall or outperform Google.

네이버 카페 목록에서는 같은 글로 연결되는 숫자 배지와 제목 링크가 연달아 나올 수 있다. 숫자 링크를 먼저 중복 제거하면 실제 제목이 사라진다. 숫자만 있는 링크는 제목 요소임을 확인한 경우에만 제목으로 쓰고, 같은 글의 실제 제목을 찾은 뒤 결과 수 상한을 적용한다.

카페 글을 열 때는 `findNaverCafeReadHref(anchors, publicUrl)`에 검색 목록에서 실제 관찰한 링크들과 인용할 공개 주소를 넘긴다. 같은 글의 원래 링크를 찾으면 그 링크로 이동하고, 찾지 못하면 공개 주소의 본문 접근 여부를 확인한다. 검색 경유 매개변수는 열람 중에만 유지하고 기록·인용에는 공개 주소를 쓴다.
