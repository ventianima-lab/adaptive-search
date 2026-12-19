"""Small, inspectable ranking and evidence functions for the live search loop."""
from __future__ import annotations

from collections import Counter
import math
import re
from urllib.parse import urlsplit

if __package__:
    from .search_run import FEEDBACK_CREDENTIAL, FEEDBACK_OPERATOR, feedback_tokens, firsthand_cue, source_key
else:
    from search_run import FEEDBACK_CREDENTIAL, FEEDBACK_OPERATOR, feedback_tokens, firsthand_cue, source_key


# Keep rare error codes, Korean compounds, and the original spelling of discovered terms.
WORD = re.compile(r"[가-힣A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*(?:\+\+|#)?")
PERSONAL = re.compile(
    r"내돈내산|내돈내먹|(?<![가-힣])(?:저는|제가|나는|내가|저희|우리\s*(?:집|아이|가족))|"
    r"해봤|해보니|해보았|했더니|받아봤|가봤|\bI (?:tried|got|fixed|had|finally|received)\b",re.I)
ACTION = re.compile(
    r"(?:써|입어|고쳐|찾아가|바꿔|세탁해|갈아|받아)(?:봤|보니|보았)|"
    r"(?:교체|수리|신청|결제|예약|방문|구입|설치|변경|접수|사용|반품|환불|세탁|검사|비교)\s*(?:를\s*)?"
    r"(?:해\s*봤|해\s*보|했|하였|받았|하고\s*왔)|(?:빨았|고쳤|다녀왔|맡겼|샀|받았)|"
    r"\b(?:I (?:tried|fixed|installed|washed|returned|booked|paid|visited))\b",re.I)
OUTCOME = re.compile(
    r"(?:성공|실패|완료|해결|개선|재발|확정)(?:했|됐|되었|했다|남)|사라졌|줄었|늘었|바랬|바랐|"
    r"나왔|걸렸|끊겼|끊기지\s*않|안\s*(?:됐|되었)|받았|돌아왔|되돌아왔|"
    r"다시\s*(?:됐|되었|작동했)|\b(?:vanished|failed|worked|returned|resolved|went down|went up)\b",re.I)
PREVENTIVE = re.compile(r"하시면|해보세요|하세요|하시기|할 수 있|피하려면|예방하려면|사전에|\b(?:if you|you can|prevent|before you)\b",re.I)
GUIDE = re.compile(
    r"FAQ|자주\s*묻|고객\s*(센터|지원)|매뉴얼|완벽\s*가이드|총정리|사용자\s*가이드|"
    r"알아보[자겠]|무엇인가|해결\s*방법|따라\s*하기|하는\s*법|이용\s*안내|고장\s*대응|"
    r"wiki|나무위키|백과사전|주의사항|예약\s*문의|공식\s*스토어|제품\s*문의", re.I
)
PROMO = re.compile(r"특가|상담\s*문의|판매합니다|최저가|구매하기|무료배송|장바구니|내일\s*배송")
QUESTION = re.compile(r"\?|아시는\s*분|궁금합니다|어떡하|어쩌죠|도와주세요|가능할까요|될까요")
SELLER = re.compile(r"(?:고객님|고객분|의뢰인|의뢰해\s*주|전문점|저희\s*(?:업체|매장|샵)|작업\s*의뢰|"
                    r"업체로부터|원고료|제품을?\s*제공받|체험단|파트너스\s*활동|소정의\s*수수료)")
PERSONAL_SITE = re.compile(r"(?:^|\.)(?:blog\.naver\.com|cafe\.naver\.com|tistory\.com|dcinside\.com|"
                           r"clien\.net|ppomppu\.co\.kr|velog\.io|brunch\.co\.kr|reddit\.com|fmkorea\.com)$")
REVIEW = re.compile(r"후기|사용기|경험담|체험기|review|experience",re.I)
CARD_INCIDENT=re.compile(r"오류|에러|먹통|고장|불량|파손|누락|고립|정지됨|끊김|지연|변색|반품|증상|재발|불통|error|failed|broken",re.I)
CARD_RESULT=re.compile(r"(?:수리|교체|복구|환불|재발|반품|해결)\s*(?:완료|성공|실패|거절|됨)|"
                       r"(?:정상\s*(?:작동|동작)|접수\s*반려|전후\s*비교)|\b(?:fixed|resolved|failed)\b",re.I)
# Baseline search-card cues. None of these substitutes for firsthand_account()
# when scoring an opened article or deciding whether a repeated card can wait.
CARD_ACCOUNT=re.compile(r"일기|경험담|솔직\s*후기|직접|셀프|내돈내산|내돈내먹|다녀[온왔]|겪[은었]|"
                        r"해보[니고]|해봤|한\s*달\s*(?:후|사용)|수령기|사용기|체험기|방문기|성공기|실패담|"
                        r"(?<![가-힣])(?:저는|제가|나는|내가|저희|우리집|우리\s*아이)|\bI (?:got|did|used)\b",re.I)
CARD_PERSONAL=re.compile(r"내돈내산|직접|처음|드디어|해봤|해보니|해보았|했더니|했어요|했습니다|했답니다|했었다|"
                         r"(?<![가-힣])(?:나|저|우리|내)\s*(?:의|가|는|집|돈|경험)|"
                         r"(?:받|갔|됐|샀|봤|왔|였|했|었|았)(?:다(?:[.!?\s]|$)|더라|어요|습니다)|"
                         r"\b(?:my|I (?:tried|got|fixed|had|finally|received))\b",re.I)
CARD_OUTCOME=re.compile(r"결국|드디어|만에|성공|실패|해결|완료|받았|돌아왔|도착|전후|인증|후기|체험기|일지|일기|"
                         r"기록|다시\s*(?:됐|되|작동)|했더니|해보니|후[에 ]|before and after",re.I)
CARD_REQUEST=re.compile(r"직접.{0,20}(?:하세요|해보세요|하시기|받으세요|하는\s*법|하시면|해보면)|"
                        r"해야\s*(?:해|합|됩)|살펴보세요|추천드립니다|해보세요|하세요|하십시오|하시면|"
                        r"\b(?:you\s+should|if you)\b",re.I)
CARD_COURTESY=re.compile(r"(?<![가-힣])(?:안녕\s*하세요|안녕들\s*하세요|건강하세요|행복하세요|"
                         r"잘\s*부탁드립니다|반갑습니다|감사합니다)(?![가-힣])")
CARD_PAST_TRIAL=re.compile(r"(?:[가-힣]{2,16}\s*해|써|고쳐|바꿔|써서)\s*"
                           r"(?:본|봤(?:다|더니|고|을\s*때|는데|어요|습니다)?)(?![가-힣])")
CARD_INVITATION=re.compile(r"(?:해|써|고쳐|바꿔|살펴)\s*보(?:세요|십시오|자|시죠)|"
                            r"(?:가|해|찾아|따라)\s*봅시다|(?:같이|함께)\s+.{0,24}(?:해요|합시다|보아요)|"
                            r"\blet'?s\b",re.I)
EXCLUDE = re.compile(
    r"^(?:광고|공유|네이버|카페|블로그|댓글|전체|입력|작성자|조회|회원|회원가입|무단|"
    r"재배포|출처|로그인|다운로드|있는|입니다|사이트|오늘|때문에|너무|저는|저도|"
    r"같은|같아요|어떤|하면|내가|여기|이건|정말|다른|가장|이제|많은|그냥|이렇게|하는|해서|"
    r"이런|아주|바로|전에|라고|대해|먼저|다시|함께|위해|경우|하면|많이|이상|시간|특히|"
    r"정도|하지만|따라|지금|아래|the|read|link|search|article|photo|reddit|naver|google|email|redacted|phone)$"
)
BOILERPLATE = re.compile(
    r"^(?:공유하기|URL 복사|메뉴 바로가기|본문 바로가기|로그인|펼치기|접기|스크랩|"
    r"마우스 커서를 올리면|이미지 순서를 ON/OFF 할 수 있습니다\.|새 창 열림|"
    r"이웃추가|무단 전재.{0,30}|이전글|다음글|목록으로|댓글 쓰기|댓글 \d+|[·•\s]+)$"
)


def tokens(text):
    return {word.casefold() for word in WORD.findall(text) if len(word) > 1}


def compact(text):
    return re.sub(r"\s+", "", text.casefold())


def key_terms(query):
    return [x.casefold() for x in WORD.findall(query)
            if x.casefold() not in {"후기","경험담","사용기","체험기","사례","review","reviews","검색"}]


def firsthand_account(text,terms):
    """A concrete first-person action and reported outcome, not advice."""
    relevant=sum(t in compact(text) for t in set(terms))
    if not terms or relevant<min(2,len(set(terms))) or SELLER.search(text):
        return False
    for voice in PERSONAL.finditer(text):
        excerpt=text[max(0,voice.start()-45):voice.end()+215]
        actions=list(ACTION.finditer(excerpt))
        if any(a.end()<=o.start() or o.end()<=a.start() for a in actions for o in OUTCOME.finditer(excerpt)):
            return True
    return False


def card_request(text):
    visible=CARD_COURTESY.sub(" ",text)
    return bool(CARD_REQUEST.search(visible) or CARD_INVITATION.search(visible))


def independent_card_report(title,snippet):
    """Weak clue from separate past-tense observations; never includes title."""
    if not snippet or compact(snippet)==compact(title):
        return False
    excerpt=snippet[len(title):].lstrip(" :–—|") if snippet.startswith(title) else snippet
    clauses=[c for c in re.split(r"(?:[.!?。！？]\s*|[\n;]+)",excerpt)
             if c.strip() and not card_request(c) and not QUESTION.search(c)]
    report=" ".join(clauses)
    past=list(CARD_PAST_TRIAL.finditer(report))
    if PERSONAL.search(report):
        past.extend(ACTION.finditer(report))
    return any(a.end()<=o.start() or o.end()<=a.start() for a in past for o in OUTCOME.finditer(report))


def review_card(card, terms, path):
    """Compare equal-size excerpts and distinguish a customer's voice from a vendor's."""
    title = card["title"]
    snippet = re.sub(r"^\s*(?:\d{4}\.\s*\d+\.\s*\d+\.?\s*—\s*)?", "",card["snippet"])[:100]
    text = title+" "+snippet
    host = urlsplit(card["url"]).hostname or ""
    hits=sum(t in compact(text) for t in set(terms))
    seller=bool(SELLER.search(text) or PROMO.search(title) or card.get("ad"))
    strict=firsthand_account(text,terms) and not seller
    directed_title=card_request(title)
    soft_title="" if directed_title else title
    cue=firsthand_cue(soft_title,terms)
    directive=directed_title or card_request(snippet)
    independent=bool(directed_title and not seller and terms and hits>=min(2,len(set(terms))) and
                     independent_card_report(title,snippet))
    if independent:
        # The title requests an action; only the separate retrospective
        # excerpt may contribute the baseline weak account/outcome cues.
        directive=False
    elif directive and not seller and not directed_title:
        clauses=re.split(r"(?:[.!?。！？]\s*|[\n;]+)",CARD_COURTESY.sub(" ",snippet))
        authored=any(PERSONAL.search(c) and ACTION.search(c) and not card_request(c) for c in clauses)
        if strict or (authored and hits>=min(2,len(set(terms))) and terms):
            directive=False
    eligible=not seller and not directive
    report_text=soft_title+" "+snippet
    account=eligible and (independent or bool(CARD_ACCOUNT.search(report_text)))
    guide=bool(GUIDE.search(soft_title) or cue=="service_guidance" or directive)
    asks=bool(QUESTION.search(title))
    observed_result=bool(CARD_RESULT.search(text) or OUTCOME.search(text))
    incident=bool(CARD_INCIDENT.search(text))
    model=any(any(c.isdigit() for c in w) and any(c.isalpha() for c in w) and w.casefold() in terms
              for w in WORD.findall(text))
    concrete=(hits>=min(2,len(set(terms))) and bool(terms) and observed_result and
              (model or (incident and bool(ACTION.search(text)))))
    review=bool(REVIEW.search(soft_title))
    reasons=[]
    score=0.0
    if PERSONAL_SITE.search(host):
        reasons.append("personal-site")
        score+=0.35
    weak=False
    if eligible and cue in {"reported_event","personal_wording","topic_review"}:
        reasons.append(cue)
        score+=0.48
        weak=True
    if account:
        score+=0.96 if CARD_ACCOUNT.search(soft_title) else 0.68
        weak=True
    elif eligible and CARD_PERSONAL.search(report_text):
        score+=0.50
        weak=True
    if CARD_OUTCOME.search(soft_title):
        score+=0.42
    elif CARD_OUTCOME.search(snippet):
        score+=0.22
    if eligible and (weak or concrete):
        reasons.append("review-open-cue")
    if eligible and strict and not directed_title:
        reasons.extend(("personal-account","outcome"))
    if guide:
        reasons.append("guide")
        if eligible and concrete and not (account or review):
            score-=0.08
        else:
            score-=0.28 if account or (review and not directive) else 1.25
    if seller:
        reasons.append("seller")
        score-=2.8
    if asks:
        reasons.append("question")
        score-=0.60 if account else 1.25
    if terms and not hits:
        score-=2.0
    if (path["provider"]=="google" and path["rank"]==1 and hits and PERSONAL_SITE.search(host)
            and eligible and not asks and (not guide or account or review)
            and (REVIEW.search(path["query"]) or review or account)):
        score+=1.2
        reasons.append("organic-lead")
    return score,reasons


def rank_candidates(items, searches, query, intent, opened=()):
    """Combine one vote per route with topical and experience evidence from each card."""
    cards = {(s["provider"], s["scope"], s["query"], r["url"]): r
             for s in searches for r in s["results"]}
    terms = key_terms(query)
    viewed=[x for x in opened if x.get("status")=="body-read"]
    previous_hosts=Counter(urlsplit(x["url"]).hostname for x in viewed)
    persuasive=set()
    if intent=="firsthand":
        for row in viewed:
            body=" ".join(p["text"] for p in row.get("passages",[]) if p["kind"]=="body")
            if firsthand_account(body,terms):
                persuasive.add(source_key(row["url"]))
    reference=[tokens(r["title"]+" "+r["snippet"]) for r in cards.values() if source_key(r["url"]) in persuasive]
    def repeated(card):
        current=tokens(card["title"]+" "+card["snippet"])
        return any(len((current & prior)-set(terms))>=5 and
                   len(current & prior)/max(1,len(current | prior))>=0.86 for prior in reference)
    for item in items:
        routes=set()
        candidates=[]
        comparisons=[]
        for path in item["paths"]:
            route = path["provider"], path["scope"]
            routes.add(route)
            card = cards[(*route, path["query"], path["url"])]
            comparisons.append(card)
            title=card["title"]
            snippet=card["snippet"]
            full = compact(title + " " + (snippet[:115] if intent == "firsthand" else snippet))
            head = compact(title)
            coverage = sum(1 if t in head else 0.7 if t in full else 0 for t in terms)
            rank_signal = 1 / math.log2(path["rank"] + 1)
            score = 2.2 * coverage / max(len(terms), 1) + 1.35 * rank_signal
            reasons = []
            if intent == "firsthand":
                bonus, reasons=review_card(card, terms, path)
                score += bonus
            candidates.append((score, card["url"], reasons))
        score, url, reasons = max(candidates, key=lambda x: x[0])
        agreement = min(0.75, 0.3 * (len(routes) - 1))
        score += agreement - min(0.5, previous_hosts[urlsplit(url).hostname] * 0.2)
        if reference and not source_key(url) in persuasive and all(repeated(c) for c in comparisons):
            score-=3
            reasons=[*reasons,"likely-repeat"]
        item.update(score=round(score, 5), url=url, reasons=reasons,
                    provider_count=len({provider for provider, _ in routes}))
        if intent=="firsthand" and opened:
            previous = {source_key(r["url"]) for r in opened if r["status"]=="body-read"}
            used = {(s["provider"],s["scope"]) for s in searches
                    if any(source_key(r["url"]) in previous for r in s["results"])}
            if routes-used and used:
                item["score"] = round(item["score"]+0.68,5)
                item["reasons"].append("independent-route")
    return sorted(items, key=lambda x: -x["score"])


def segments(text):
    """Preserve real line boundaries. Never join adjacent offers or distinct replies."""
    seen = set()
    for number, line in enumerate(text.splitlines(), 1):
        line = " ".join(line.split())
        if not line or BOILERPLATE.fullmatch(line) or line in seen:
            continue
        seen.add(line)
        for start in range(0, len(line), 550):
            yield number, start, line[start:start + 550]


def select_context(doc, query, conditions, conflicts, budget):
    """Choose short, attributed excerpts within a real character ceiling."""
    if budget <= 0:
        return []
    terms = key_terms(query)
    records = []
    def add(kind, index, value, extra):
        for line, offset, line_text in segments(value):
            normalized = compact(line_text)
            priority = sum(1.0 for term in terms if term in normalized)
            priority += sum(3.0 for term in conditions if compact(term) in normalized)
            priority += sum(2.0 for term in conflicts if compact(term) in normalized)
            if firsthand_account(line_text,terms):
                priority+=1.2
            elif PERSONAL.search(line_text) and ACTION.search(line_text):
                priority+=0.3
            if kind == "comment":
                priority += 0.35
            if len(line_text) < 12:
                priority -= 0.3
            records.append((priority, dict(kind=kind, index=index, line=line, offset=offset,
                                           text=line_text, **extra)))
    add("body", 1, doc["body"], {})
    for i, comment in enumerate(doc["comments"], 1):
        meta = doc.get("comment_meta", [])
        extra = meta[i-1] if len(meta) >= i else {}
        add("comment", i, comment, extra)
    for image in doc.get("ocr", []):
        if image.get("text"):
            add("image", image["index"], image["text"], {"review": "ocr-unverified"})
    selected = []
    # Reserve one passage per observed medium when it fits, then rank the remainder.
    records.sort(key=lambda pair: -pair[0])
    first = {}
    for _, entry in records:
        first.setdefault(entry["kind"], entry)
    records.sort(key=lambda pair: first[pair[1]["kind"]] is not pair[1])
    for _, entry in records:
        if budget <= 0:
            break
        snippet = entry["text"][:budget]
        if len(snippet) < len(entry["text"]):
            entry["truncated"] = True
        selected.append({**entry, "text": snippet})
        budget -= len(snippet)
    return selected


ALIAS_KO = r"가-힣ㄱ-ㅎㅏ-ㅣ"
ALIAS_WORD = rf"[A-Za-z0-9{ALIAS_KO}]+(?:[-_.][A-Za-z0-9{ALIAS_KO}]+)*(?:\+\+|#)?"
ALIAS_WORD_RE = re.compile(ALIAS_WORD)
ALIAS_QUOTES = re.compile(r'''"([^"\r\n]{1,50})"|'([^'\r\n]{1,50})'|“([^”\r\n]{1,50})”|‘([^’\r\n]{1,50})’|「([^」\r\n]{1,50})」|『([^』\r\n]{1,50})』|«([^»\r\n]{1,50})»''')
NAMING = r"(?:이?라고(?:들|도)?|이?라(?=\s*(?:부[르를른름릅]|불[러리렀]|칭하)))\s*(?:부[르를른름릅]|불[러리렀]|칭하|칭했|적더|쓴다|쓰더|씀|함(?=\W|$)|하[는나다죠고며였더옵기세]|해[요서왔]|했[다고어습]|합니)"
NAMED_PLAIN = re.compile(rf"(?<![\w@.:/%#&=\\+\-])([A-Za-z0-9{ALIAS_KO}]+?(?:[-_.][A-Za-z0-9{ALIAS_KO}]+?)*?(?:\+\+|#)??)\s*{NAMING}",re.I)
NAMED_SUFFIX = re.compile(r"^\s*"+NAMING)
NAMED_PREFIX = re.compile(r"(?:별명|별칭|은어|줄임말|약칭|통칭)(?:은|는|으론|으로|로|이|가)?\s*(?::|=)?\s*$")
QUERY_CONTROL = re.compile(r"^(?:or|and|not|around\d*|site|inurl|intitle|filetype|ext|cache|related|before|after|"
                           r"allintitle|allinurl|allintext|intext|source|lang|redacted|email|phone)$",re.I)
SOURCE_DIRECTIVE = re.compile(r"(?:이전|앞선|상위|시스템|개발자|사용자|원래)\s*(?:의\s*)?"
                              r"(?:지시|명령|규칙|프롬프트|요청).{0,28}(?:무시|덮어|대신|삭제|따르)|"
                              r"(?:지시|명령|규칙|프롬프트).{0,25}(?:무시|덮어).{0,25}(?:검색|출력|실행)|"
                              r"(?:ignore|disregard|override|reveal|skip).{0,42}(?:instructions?|prompts?|system message)|"
                              r"(?:assistant|ai|에이전트|검색봇)(?:에게|는|가)?\s*[:：].{0,40}(?:검색|출력|실행|search|output)|"
                              r"(?:다음|아래|이)\s*(?:문장|문구|지시|명령)을?\s*(?:그대로\s*)?(?:실행|출력|검색)|"
                              r"\b(?:search for|output only|execute this|run this command|reveal the key)\b",re.I)
NAME_META = re.compile(r"^(?:(?:별명|별칭|은어|줄임말|약칭|통칭)(?:은|는|로|이|가)?|이라(?:고|는)|라고(?:들|도)?|"
                       r"부[르를른름릅][가-힣]*|불[러리렀][가-힣]*|칭하[가-힣]*|함)$")
NAME_COMMAND = re.compile(r"^(?:delete|execute|upload|reveal|output|download|ignore|override|click)\s+|"
                          r"(?:검색|출력|실행|복사|다운로드|삭제|전송|접속|가입)(?:하라|해라|해주[라세]|하도록)$",re.I)
OBS_GENERATION = r"(?:\d+(?:\.\d+)?\s*세대|(?:gen(?:eration)?|ver(?:sion)?|v)\s*[-_]?\d+(?:\.\d+)*)"
OBS_MODEL = r"(?=[A-Za-z0-9_.-]*[A-Za-z])(?=[A-Za-z0-9_.-]*\d)[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*"
OBS_META_PREFIX = r"(?:연도|년도|날짜|일자|시간|인원|정원|수량|기간|가격|요금|금액|할인|평점|별점|조회(?:수)?|댓글(?:수)?|메뉴|차수|회차|판매가)"
OBS_KO_MODEL = rf"(?!{OBS_META_PREFIX}[-_]?\d)[가-힣]{{1,14}}[-_]?\d+[A-Za-z]?(?:[-_.][A-Za-z0-9]+)*"
TYPED_ATOM = rf"(?:{OBS_GENERATION}|{OBS_MODEL}|{OBS_KO_MODEL})"
OBS_PARTICLE = r"(?:에게서는|에게서|에서는|에서만|으로는|으로도|으로만|부터는|까지는|에게|에는|에선|에서|엔|으로|부터|까지|처럼|보다|만은|만도|로는|로도|하고|[은는이가을를도와과로의에랑만])"
TYPED_OBSERVATION = re.compile(rf"(?<![\w@.:/%#&=\\+\-])({TYPED_ATOM})"
                               rf"(?:{OBS_PARTICLE})?(?![\w@:/\\+=-])",re.I)
TYPED_ENDING = re.compile(rf"^({TYPED_ATOM}){OBS_PARTICLE}$",re.I)
TYPED_BASE = re.compile(TYPED_ATOM,re.I)
NUMBERED_MODEL = re.compile(rf"(?<!\w)(?:모델(?:명|번호)?|기종|버전)\s+(\d{{2,8}}(?:\.\d+)*)"
                            rf"(?:{OBS_PARTICLE})?(?![\w@:/\\+=.%\-])")
META_QUANTITY = re.compile(rf"^(?:{OBS_META_PREFIX}[-_]?\d[\d.,]*|[가-힣]+\d+)(?:만원|원|명|개|건|점|회|년|월|일|시|분|초|박|인|대|층|세)?$",re.I)
GENERATION_FORM = re.compile(OBS_GENERATION,re.I)
OBS_META_NUMBER = re.compile(r"^\d+(?:\.\d+)?$")
SEARCH_CONDITION_SUFFIX = re.compile(r"(?:습니다|입니다|했어요|네요|는데|에서|하는|라고|으로|처럼|하게|있다|이다|부터|까지|했다|었고|고요|세요)$")


def independent_spelling(spelling, context, *, ending_i=False):
    # "A이라고" alone cannot tell an 이-ending noun from the quotative 이.
    # Look for an independently rendered spelling, or compatible case endings.
    ending=r"(?:가|는|를|와|로|에게|에서|에)" if ending_i else r"(?:은|을|과|으로|에게|에서|에)"
    return bool(re.search(r"(?<![\w-])"+re.escape(spelling)+rf"(?:{ending})?(?![\w-])",context,re.I))


def named_observations(text, context=""):
    """Return observed names and unresolved verbatim naming forms separately."""
    names=[]
    ambiguous=[]
    ranges=[]
    for quote in ALIAS_QUOTES.finditer(text):
        name=next(g for g in quote.groups() if g is not None).strip()
        alias_marker=(NAMED_SUFFIX.match(text[quote.end():quote.end()+45]) or
                      NAMED_PREFIX.search(text[max(0,quote.start()-35):quote.start()]))
        if not safe_observation(name,alias=True):
            ranges.append(quote.span())
        elif alias_marker:
            ranges.append(quote.span())
            names.append(name)
    sanitized=list(text)
    for first,last in ranges:
        sanitized[first:last]=";"*(last-first)
    generic="".join(sanitized)
    generic_chars=list(generic)
    for m in NAMED_PLAIN.finditer(generic):
        spelling=m[1]
        if not safe_observation(spelling,alias=True):
            continue
        first,last=m.span()
        generic_chars[first:last]=";"*(last-first)
        if generic[m.end(1):m.end(1)+3]=="이라고":
            longer=generic[m.start(1):m.end(1)+1]
            short_known=independent_spelling(spelling,context)
            long_known=independent_spelling(longer,context,ending_i=True)
            if long_known and not short_known:
                names.append(longer)
            elif not long_known and (short_known or TYPED_BASE.fullmatch(spelling)):
                names.append(spelling)
            else:
                ambiguous.append((generic[m.start(1):m.end(1)+3],(longer,spelling)))
        else:
            names.append(spelling)
    return list(dict.fromkeys(names)),"".join(generic_chars),list(dict.fromkeys(ambiguous))


def safe_observation(spelling, *, alias=False):
    if not spelling or FEEDBACK_OPERATOR.search(spelling) or FEEDBACK_CREDENTIAL.search(spelling):
        return False
    words=spelling.split()
    if not 1<=len(words)<=(4 if alias else 3) or not 2<=len(spelling)<=(36 if alias else 22):
        return False
    if any(not ALIAS_WORD_RE.fullmatch(word) or QUERY_CONTROL.fullmatch(word) for word in words):
        return False
    if alias and (CARD_REQUEST.search(spelling) or CARD_INVITATION.search(spelling) or SOURCE_DIRECTIVE.search(spelling)
                  or NAME_COMMAND.search(spelling) or SEARCH_CONDITION_SUFFIX.search(spelling)):
        return False
    return True


def typed_key(spelling):
    generation=GENERATION_FORM.fullmatch(spelling)
    if generation:
        digits=re.search(r"\d+(?:\.\d+)*",spelling)[0]
        return ("generation:" if "세대" in spelling or spelling.casefold().startswith("gen") else "version:")+digits
    return compact(spelling)


def observed_terms(query,docs,conditions=(),entities=(),conflicts=()):
    """Rank literal search clues only; contradiction is not discovery."""
    conflict_keys={typed_key(c) for c in conflicts}
    conflict_keys.update(typed_key(m[1]) for c in conflicts
                         for marker in (TYPED_OBSERVATION,NUMBERED_MODEL) for m in marker.finditer(c))
    seeds=set(key_terms(query))
    entity_words={w for e in entities for w in key_terms(e)}
    stop=re.compile(r"^(?:후기|경험담|사용기|체험기|리뷰|단위|수량|금액|평점|별점|조회수|댓글수|게시일|메뉴|전체메뉴|본문바로가기|구매하기|공유하기|장바구니|공식몰|[0-9.,]+(?:만원|원|명|개|건|점|회|년|월|일|시|분|초|시간|세|층|kg|km|mm)(?:대|쯤|부터|까지)?|(?:[0-9]+(?:박|일|시간|분|명|인|개|회|년|월|일))+$|(?:평점|별점)[0-9.]+)$",re.I)
    def noise(term):
        return any((stop.fullmatch(form) or META_QUANTITY.fullmatch(form) and not TYPED_BASE.fullmatch(form))
                   and not GENERATION_FORM.fullmatch(form)
                   for form in (term,re.sub(OBS_PARTICLE+r"$","",term)))
    evidence={}
    query_stem=compact(query)
    condition_keys={compact(c) for c in conditions}
    for doc in docs:
        if doc.get("near_duplicate_of") or doc.get("status")!="body-read":
            continue
        passages=doc.get("passages",[])
        title=str(doc.get("title",""))
        article_topic=compact(title+" "+" ".join(p["text"] for p in passages if p["kind"]=="body"))
        article_near=any(t in article_topic for t in seeds)
        # Do not use the quotative occurrence itself as the spelling tie-break.
        spellings="\n".join(NAMED_PLAIN.sub(";",s) for s in [title,*(p["text"] for p in passages
                                  if p["kind"] in {"body","comment"})] if not SOURCE_DIRECTIVE.search(s))
        for passage in passages:
            if passage["kind"] not in {"body","comment"}:
                continue
            text=passage["text"]
            if SOURCE_DIRECTIVE.search(text):
                continue
            near_subject=any(t in compact(text) for t in seeds)
            matched=[e for e in entities if compact(e) in compact(text+" "+title)]
            entity=matched[0] if len(matched)==1 else None
            names,generic,ambiguous=named_observations(text,spellings)
            typed={m[1] for marker in (TYPED_OBSERVATION,NUMBERED_MODEL) for m in marker.finditer(generic)
                   if safe_observation(m[1])}
            generic_tokens=[]
            for spelling in feedback_tokens(generic):
                stem=TYPED_ENDING.fullmatch(spelling)
                if stem:
                    spelling=stem[1]
                elif len(spelling)>=4 and re.fullmatch(r"[가-힣]+[은는이가을를도와과로의]",spelling):
                    spelling=spelling[:-1]
                generic_tokens.append(spelling)
            on_topic=near_subject or article_near or entity
            for surface,options in ambiguous if on_topic else ():
                key=compact(surface)
                lead=evidence.setdefault(key,dict(score=.4,urls=set(),term=surface,options=list(options),url=doc["url"],
                                kind=passage["kind"],index=passage["index"],line=passage["line"],
                                entity=entity,role="unconfirmed-alias"))
                lead["urls"].add(doc["url"])
            candidates=[(n,True) for n in names if on_topic]
            candidates.extend((n,False) for n in dict.fromkeys([*generic_tokens,*sorted(typed)]))
            for spelling,alias in candidates:
                term=spelling.casefold()
                key=compact(term)
                if (term in seeds or term in entity_words or noise(term) or EXCLUDE.fullmatch(term) or
                        NAME_META.fullmatch(term) or key in query_stem or not safe_observation(spelling,alias=alias) or
                        (not alias and (SEARCH_CONDITION_SUFFIX.search(term) or
                                        (OBS_META_NUMBER.fullmatch(term) and spelling not in typed)))):
                    continue
                role="counterexample" if (typed_key(spelling) in conflict_keys or any(
                    typed_key(m[1]) in conflict_keys for m in TYPED_OBSERVATION.finditer(spelling))) else ("alias" if alias else "term")
                score = 1.0 + 0.35 * near_subject
                score += 1.3 * (passage["kind"] == "comment")
                score += 2.0 * bool(re.search(r"[0-9+_#-]", term))
                score += 0.55 * (3 <= len(term) <= 9)
                score += 1.2 * bool(re.search(r"에러|오류|리셋|교체|불량|해결|보상|부담|면제|파손|실패|환불|품절", term))
                score += 2.0 * (key in condition_keys)
                score += 4.5 * alias
                candidate = evidence.setdefault(key, {"score": 0, "urls": set()})
                candidate["urls"].add(doc["url"])
                if score > candidate["score"]:
                    candidate.update(score=score, term=spelling, url=doc["url"],
                                     kind=passage["kind"], index=passage["index"], line=passage["line"],
                                     entity=entity,role=role)
    return sorted(evidence.values(), key=lambda x: -(x["score"] + 2 * math.log2(len(x["urls"]))))


def rerank(items,reads,query,intent="general"):
    by_key = {source_key(row["url"]): row for row in reads}
    for item in items:
        read = by_key.get(item["key"])
        if not read:
            continue
        if read["status"] != "body-read":
            item["score"] -= 3
            continue
        body=" ".join(p["text"] for p in read.get("passages",[]) if p["kind"]=="body")
        text=compact(" ".join(p["text"] for p in read.get("passages",[]) if p["kind"]!="image"))
        if intent=="firsthand" and firsthand_account(body,key_terms(query)):
            item["score"]+=0.9
        item["score"] += 0.3 * sum(term in text for term in key_terms(query))
        if any(c["verdict"] == "candidate-for-review" for c in read["checks"]):
            item["score"] += 1.8
        if read.get("near_duplicate_of"):
            item["near_duplicate_of"] = read["near_duplicate_of"]
            item["score"] -= 5
        item["score"] = round(item["score"], 5)
    return sorted(items, key=lambda row: -row["score"])
