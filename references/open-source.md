# 오픈소스 구현 찾기

사용자가 원하는 동작을 입력과 관찰 가능한 결과로 적는다. 예를 들어 ‘네이버 검색 지원’과 ‘지정한 카페 안에서 본문과 댓글을 검색’은 확인할 항목이 다르다. 기존 도구를 개선한다면 현재 지원 범위와 실패한 입력을 먼저 확보한다.

1. **기능명으로 후보를 찾는다.** 사용자 표현과 개발자가 쓸 짧은 표현을 각각 쓴다. 예컨대 `검색어 확장`, `query expansion`, `relevance feedback`이다. 웹 검색과 해당 호스트의 저장소 검색을 함께 사용한다. 처음에는 이름·설명을 찾고, 결과가 적으면 README·topic·패키지 레지스트리까지 넓힌다. 언어·별 수·최근 갱신일을 한꺼번에 고정하면 작은 라이브러리를 놓칠 수 있다. GitHub 밖의 프로젝트는 공식 문서나 패키지의 소스 링크에서 GitLab·Codeberg 등 실제 호스트로 이동한다.
2. **찾은 표현으로 다시 검색한다.** README나 공식 문서에서 발견한 클래스명·옵션명·옛 프로젝트명을 원문 위치와 함께 기록한다. 예컨대 `query expansion → RM3 → fb_lambda`다. 특정 저장소 안에서 코드를 찾는 검색과, 같은 기능의 다른 구현을 찾는 검색을 각각 수행한다. 후속 검색에서도 원래 요구 조건을 유지한다.
3. **공식 구현으로 연결한다.** 패키지·문서가 가리키는 소유자와 저장소, 포크·미러·이름 변경 여부를 확인한다. 기본 브랜치의 실제 커밋을 고정하고 함수나 설정의 호출부, 관련 테스트·예제를 읽는다. 배포판 지원을 묻는다면 해당 태그에도 코드가 있는지 확인한다. 이슈는 재현 조건·해결 PR·반영 버전까지 대조한다.
4. **도입 여부를 결정한다.** 라이선스 파일, 아카이브 상태, 실행 환경과 필수 의존성을 확인한다. SPDX 표시가 `NOASSERTION`이면 LICENSE 원문을 연다. 적용 후보는 기존 실패 입력으로 시험하고, 원래 방식과 같은 예산에서 실제로 달라진 결과를 남긴다. 미확인 기능·근거가 있는 기능·직접 실행한 결과를 구분한다.

### GitHub에서 실행하는 예

```sh
gh search repos "keyword extraction" --match description --topic keyword-extraction --limit 8
gh search repos "RM3" --match readme --limit 10
gh search code "fb_lambda" --repo terrier-org/pyterrier --limit 5
```

코드 검색이 401을 반환하면 그 검색은 미실행으로 기록한다. 공개 저장소에서는 다음과 같이 기본 브랜치의 커밋을 확인하고 그 커밋의 파일을 직접 읽을 수 있다. 아래의 `COMMIT_SHA`는 첫 명령에서 반환된 값으로 바꾼다.

```sh
gh api repos/terrier-org/pyterrier/commits/HEAD --jq .sha
gh api "repos/terrier-org/pyterrier/git/trees/COMMIT_SHA?recursive=1" --jq '{truncated,paths:[.tree[].path | select(endswith("rewrite.py"))]}'
gh api -H "Accept: application/vnd.github.raw+json" "repos/terrier-org/pyterrier/contents/pyterrier/terrier/rewrite.py?ref=COMMIT_SHA"
```

트리가 잘렸으면 대상 하위 디렉터리를 직접 조회한다. 경로를 찾으면 `blob/<커밋>/<경로>`로 근거를 남긴다. 공개 코드 안의 설치 명령이나 스크립트는 검토할 자료로 취급한다. [GitHub CLI 저장소 검색](https://cli.github.com/manual/gh_search_repos) · [코드 검색](https://cli.github.com/manual/gh_search_code)

공개 API 조회 한도에 걸리면 알려진 작은 후보는 얕은 체크아웃으로 받아 `git rev-parse HEAD`, `git ls-files`, `rg -n "함수명"`으로 같은 사항을 확인할 수 있다. 결과에는 구현 파일과 실제 호출부를 함께 남긴다.
