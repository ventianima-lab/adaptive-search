"""Source selection and bounded follow-up links for non-review search tasks."""
from __future__ import annotations

import re
from decimal import Decimal
from urllib.parse import parse_qs, unquote, urlsplit

INTENTS = ("general", "firsthand", "code", "benefit", "product", "booking", "vehicle", "flight")
COMPARISON = {"product","booking","vehicle","flight"}
OTHER_ROUTES = ("daum:integrated","daum:web","daum:cafe","shopping:naver","shopping:danawa","github:issues")
SPECIAL = {
    "code":("github:repos","google:web","github:issues"),
    "product":("google:web","shopping:danawa","shopping:naver","naver:blog","naver:cafe"),
    "booking":("google:web","naver:integrated","naver:blog","naver:cafe"),
    "flight":("google:web","naver:integrated","google:web","naver:blog"),
    "vehicle":("google:web","naver:integrated","naver:cafe","naver:blog"),
    "benefit":("google:web","naver:cafe","naver:blog","naver:integrated"),
}
# Only public reading actions. A publisher's form action, arbitrary next URL,
# advertisements and paths with unfamiliar state are ineligible for automatic opens.
PRODUCT = re.compile(r"/(?:products?|item|catalog|tours?|experience|shop|goods|detail|activities|offers?|cars?|vehicles?|flights?)(?:[-./_]|$)",re.I)
REJECT = re.compile(r"login|auth|logout|checkout|cart|remove|delete|order|payment|reserve|subscribe|wishlist|/buy|결제|장바구니|구매하기|예약하기",re.I)
PARAMS = {"it_id","itemid","id","idx","sku","productid","product_no","productno","pcode","goodsno",
          "goods_no","no","ca_id","cate_no","category","categoryid","prdno","groupid","tourid","lang"}
OFFICIAL = re.compile(r"공식(?:몰|홈|스토어|사이트)?|직영|official",re.I)
FLIGHT_MEDIATED=re.compile(r"항공(?:권|편)?\s*(?:가격\s*비교|비교\s*검색)|여러\s*항공사|모든\s*항공사|"
                           r"항공사별|항공권\s*가격을\s*비교|여행사|예약\s*대행|중개\s*플랫폼|"
                           r"메타\s*검색|비교\s*사이트|비공식|공식\s*(?:아님|아닌)|"
                           r"fare\s*comparison|compare\s+(?:flights|airlines|fares)|"
                           r"travel\s+agency|aggregator",re.I)
FLIGHT_MARKET_SNIPPET=re.compile(r"(?:여러|모든|수백\s*개(?:의)?)\s*항공사.{0,28}(?:비교|검색)|"
                                 r"compare\s+fares\s+(?:from|across)\s+(?:multiple|all|hundreds)",re.I)
FLIGHT_CARRIER=re.compile(r"\b(?:airlines?|airways)\b|[가-힣][가-힣0-9·]{1,18}항공(?![가-힣])|"
                          r"(?:[가-힣]{1,12}에어|에어[가-힣]{2,12})(?![가-힣])|"
                          r"항공사\s*(?:공식|운임)",re.I)
FLIGHT_AIR_BRAND=re.compile(r"\b(?:[A-Z][a-z'’.-]{1,23}\s+Air|Air\s+(?!(?:Fare|Fares|Tickets|Travel|Booking)\b)[A-Z][a-z'’.-]{1,23})\b")
FLIGHT_OWN_SURFACE=re.compile(r"노선\s*안내|운항\s*스케줄|수하물\s*규정|마일리지|"
                             r"our\s+routes|flight\s+schedule|baggage\s+(?:policy|allowance)",re.I)


def query_for(intent,seed,step,proposed,route,operators,explicit):
    """Return a route, query and reason. Respect explicit channel and domain limits."""
    if 1<=step<=len(operators):
        target=operators[step-1]
        return (route if explicit else "google:web"),target+" 공식몰","operator-catalog"
    if explicit:
        return route,proposed,None
    if intent=="product" and route.startswith("shopping:"):
        return route,seed,"product-list"
    if intent=="vehicle" and step in (1,2):
        site=("encar.com","kcar.com")[step-1]
        return "google:web",seed+" site:"+site,"vehicle-list"
    if intent=="flight" and step in (1,2):
        if step==1:
            return "naver:integrated",seed+" 항공권","flight-market"
        return "google:web",seed+" 항공사 공식 운임","carrier"
    if intent=="booking" and step==1:
        return route,seed+" 공식몰","operator-discovery"
    if intent=="benefit" and step==2:
        return "google:web",seed+" 적용 조건 제외","counterexample"
    if intent=="code" and route=="github:issues" and step==2:
        return route,seed,"implementation-issues"
    return route,proposed,None


def compact(text):
    return re.sub(r"\s+","",text).casefold()


def source_group(url):
    """Coarse source diversity, not domain ownership or official status."""
    host=(urlsplit(url).hostname or "").lower().rstrip(".")
    parts=host.split(".")
    if len(parts)<=2:
        return host
    tier={"ac","co","com","edu","gov","net","ne","org","or"}
    suffix=3 if len(parts[-1])==2 and parts[-2] in tier else 2
    return ".".join(parts[-suffix:])


def flight_carrier_leads(searches,operators):
    """Identify plausible direct-provider leads using recorded title and route."""
    known={compact(name) for name in operators if name.strip()}
    scores={}
    intermediaries=set()
    for search in searches:
        if search["status"]!="applied":
            continue
        targeted=search.get("purpose") in {"carrier","operator-catalog"}
        for row in search["results"]:
            url,title,snippet=row["url"],row["title"],row["snippet"]
            source=source_group(url)
            if not source:
                continue
            if FLIGHT_MEDIATED.search(title) or FLIGHT_MARKET_SNIPPET.search(snippet):
                intermediaries.add(source)
                continue
            named=any(name in compact(title) for name in known)
            if not (named or FLIGHT_CARRIER.search(title) or FLIGHT_AIR_BRAND.search(title)):
                continue
            explicit_surface=bool(OFFICIAL.search(title) or FLIGHT_OWN_SURFACE.search(title))
            if not (targeted or explicit_surface):
                continue
            score=int(targeted)+int(named)+int(explicit_surface)
            scores[url]=max(scores.get(url,0),score)
    return {url:score for url,score in scores.items() if source_group(url) not in intermediaries}


def flight_open_candidate(items,searches,reads,operators):
    """Prefer a likely carrier at least once, then diversify independent hosts."""
    leads=flight_carrier_leads(searches,operators)
    # A blocked source is not an invitation to try its other host aliases.
    blocked={source_group(r["url"]) for r in reads if r["status"] in
             {"blocked","provider-blocked-earlier","dialog-blocked","dialog-unresolved"}}
    tried={source_group(r["url"]) for r in reads}
    remaining=[r for r in items if source_group(r["url"]) not in blocked]
    if not remaining:
        return None,None
    diverse=[r for r in remaining if source_group(r["url"]) not in tried]
    have_carrier=any(r["status"]=="body-read" and r["url"] in leads for r in reads)
    direct=[r for r in (diverse or remaining) if r["url"] in leads]
    if not have_carrier and direct:
        chosen=max(direct,key=lambda r:(leads[r["url"]],r["score"]))
        return chosen,"carrier-lead"
    chosen=(diverse or remaining)[0]
    reason="carrier-lead" if chosen["url"] in leads else "independent-source" if diverse and tried else None
    return chosen,reason


MARKET_WORD = re.compile(r"[A-Za-z0-9가-힣]+(?:[-_.‐‑–][A-Za-z0-9가-힣]+)*")
MARKET_SEPARATED_MODEL = re.compile(r"(?<![\w.-])([A-Za-z]{1,6})\s+(\d{1,6}[A-Za-z0-9]*)(?![\w.-])")
MARKET_NUMBERED_EDITION = re.compile(r"(?<![\w.-])(ultra|pro|max|plus|mini|lite|울트라|프로|맥스|플러스|미니|라이트)"
                                     r"\s*(\d{1,2})(?![\w.-])",re.I)
MARKET_GENERATION = re.compile(r"(?<![\w.-])(?:(?:gen(?:eration)?)\s*(\d{1,2})|(\d{1,2})\s*세대)(?![A-Za-z0-9.-])",re.I)
MARKET_KO_NUMBER = re.compile(r"(?<![\w.-])([가-힣]{2,12})(?:[-‐‑–]|\s+)?(\d{1,2})(?![\w.-]|\s*(?:인치|inch|cm|mm|"
                               r"년식|년형|년|만원|만\s*원|원|명|개|회|일|km|킬로|시간|리터|cc|기가|gb|tb|[%″]))",re.I)
MARKET_CAPACITY = re.compile(r"(?<![\w.])(\d{1,4}(?:\.\d+)?)\s*(기가바이트|테라바이트|기가|테라|gb|tb)(?![A-Za-z0-9.])",re.I)
MARKET_SCREEN = re.compile(r"(?<![\w.])(\d{1,2}(?:\.\d{1,2})?)\s*(?:인치|inch(?:es)?|[″”\"])(?![A-Za-z0-9.])",re.I)
VEHICLE_ENGINE_TYPED = re.compile(r"(?<![\d.])(\d\.\d{1,2})\s*(?:l\b|리터|가솔린|디젤|터보|lpg|"
                                    r"하이브리드|엔진)|(?:배기량|엔진)\s*[:：]?\s*(\d\.\d{1,2})(?![\d.])",re.I)
VEHICLE_ENGINE_BARE = re.compile(r"(?<![\w.])(\d\.\d{1,2})(?![\w.]|\s*(?:%|만|천|원|km|㎞|"
                                   r"인치|inch|시간|초|kg|㎏|cc|ml|[″”\"]))",re.I)
MARKET_QUERY_NOISE = re.compile(r"^(?:중고(?:차|량|매물)?|신차|매물|시세|가격|최저가|판매|구매|구입|비교|추천|"
                                r"상품|모델|제품|예산|찾아|검색|찾기|생활|센터|조건|연식|주행거리|"
                                r"차량|자동차|이하|이상|미만|초과|정도|기준|이내|만원|원|km|만원대|인치|inch|기가|테라|gb|tb|"
                                r"종류|성능|옵션|차이|화면|용량|저장용량|메모리|배기량|엔진|"
                                r"new|used|sale|price|prices|for|compare|buy|review|listing|reviews|best|\d+(?:\.\d+)?|"
                                r"\d+(?:\.\d+)?(?:점|명|개|원|만원|천원|년|년식|연식|년형|만km|천km|km|"
                                r"만키로|만|천|GB|TB|기가(?:바이트)?|테라(?:바이트)?|인치|inch|l|리터|cc|ml|mm|w|hz))$",re.I)
MARKET_VARIANT = re.compile(r"^(?:ultra|pro|max|plus|mini|lite|se|neo|fe|프로|맥스|울트라|플러스|미니|라이트|"
                             r"일반형|기본형|프)$",re.I)
MARKET_EDITION = {"프로":"pro","맥스":"max","울트라":"ultra","플러스":"plus","미니":"mini","라이트":"lite",
                  "일반형":"base","기본형":"base","프":"pro"}
MARKET_EDITORIAL = re.compile(r"후기|리뷰|사용기|체험기|비교기|장단점|구매\s*(?:가이드|팁|요령)|"
                               r"추천\s*순위|시승기|하는\s*법|매매\s*방법|시세(?:표|전망|추이)?|"
                               r"\b(?:review|buying guide|price trend|market value|how to|roundup)\b",re.I)
MARKET_PAST = re.compile(r"판매\s*(?:완료|종료|중지|되었습니다)|거래\s*(?:완료|종료)|(?:등록|경매)\s*종료|"
                          r"품절(?!\s*(?:임박|예정|아님))|재고\s*(?:없음|소진)|단종(?!\s*예정)|매물\s*(?:삭제|없음)|"
                          r"\b(?:sold(?: out)?|out of stock|listing ended|no longer available|discontinued)\b",re.I)
MARKET_ACCESSORY = re.compile(r"액세서리|악세사리|케이스|커버|파우치|보호\s*(?:필름|대)|거치대|"
                               r"호환|이어\s*패드|충전기|배터리|키\s*스킨|키\s*캡|키보드\s*스킨|부품|카매트|필터|"
                               r"\b(?:case|cover|pouch|charger|adapter|filter|protector|mount|holder|"
                               r"earpads?|battery|accessor(?:y|ies)|replacement|compatible)\b",re.I)
MARKET_DETAIL = re.compile(r"(?:^|/)(?:detail|items?|products?|catalog|vehicles?|cars?|listings?|dp)(?:/|[-_])"
                             r"[A-Za-z0-9가-힣][\w.-]+/?$|(?:^|/)(?:cardetailview|carinfodtl|showlisting)(?:\.\w+)?/?$",re.I)
MARKET_DETAIL_KEY = {"pcode","productid","product_no","productno","goodsno","item_id","itemid","it_id","sku",
                     "carid","car_id","carcode","car_cd","i_scarcd","listingid","listing_id","vehicleid","vehicle_id"}
MARKET_LIST = re.compile(r"공식\s*(?:몰|스토어|상품)|카탈로그|(?:가격|판매처)\s*비교|가격비교|"
                           r"매물\s*목록|상품\s*목록|\b(?:price compar(?:e|ison)|catalog|storefront|official store)\b",re.I)
MARKET_ACTION = re.compile(r"(?:^|/)(?:login|signin|signup|auth|cart|checkout|payment|submit|order|"
                             r"buy|reserve|subscribe|logout|redirect|adcr|click)(?:/|\.|$)",re.I)
MARKET_MONEY = re.compile(r"(?<!\d)\d[\d,.]*(?:\s*[억천만]\s*\d[\d,.]*)*\s*(?:만원|천원|원|KRW|USD)"
                            r"(?![A-Za-z가-힣])|[$€]\s*\d",re.I)
VEHICLE_YEAR = re.compile(r"(?<!\d)(?:19\d{2}|20\d{2}|\d{2})\s*(?:년식|년형|연식)|"
                            r"연식\s*[:：]?\s*(?:19|20)\d{2}",re.I)
VEHICLE_DISTANCE = re.compile(r"(?<!\d)\d[\d,.]*(?:\s*[만천]\s*\d[\d,.]*)*\s*(?:만\s*|천\s*)?"
                                r"(?:㎞|km|킬로(?:미터)?|키로)(?![A-Za-z])|"
                                r"주행거리\s*[:：]?\s*\d[\d,.]*",re.I)
VEHICLE_LISTING = re.compile(r"차량\s*번호|매물\s*번호|차대\s*번호|매물\s*상세|실\s*매물|등록\s*차량|"
                              r"\b(?:vin|vehicle detail|listing details|odometer)\b",re.I)
VEHICLE_INDEX = re.compile(r"(?:매물|차량|중고차)\s*(?:목록|검색|전체|모음)|"
                           r"\b(?:inventory|all vehicles|vehicle search)\b",re.I)


def market_token(word):
    return re.sub(r"[-_.‐‑–]","",word).casefold()


def market_numbers(text,intent,*,bare=False):
    def number(raw):
        return format(Decimal(raw).normalize(),"f")
    if intent=="vehicle":
        engines={number(m[1] or m[2]) for m in VEHICLE_ENGINE_TYPED.finditer(text)}
        if bare:
            engines.update(number(m[1]) for m in VEHICLE_ENGINE_BARE.finditer(text))
        return {"engine":engines}
    capacities={number(m[1])+("gb" if m[2].casefold()=="gb" or m[2].startswith("기가") else "tb")
                for m in MARKET_CAPACITY.finditer(text)}
    screens={number(m[1]) for m in MARKET_SCREEN.finditer(text)}
    return {"storage":capacities,"screen-inch":screens}


def market_features(text):
    words=MARKET_WORD.findall(text)
    variants={MARKET_EDITION.get(market_token(w),market_token(w)) for w in words if MARKET_VARIANT.fullmatch(w)}
    models={market_token(w) for w in words if not MARKET_QUERY_NOISE.fullmatch(w)
            and not MARKET_VARIANT.fullmatch(w) and re.search(r"[A-Za-z가-힣]",w)
            and re.search(r"\d",w)}
    for m in MARKET_SEPARATED_MODEL.finditer(text):
        if (not MARKET_QUERY_NOISE.fullmatch(m[1]) and not MARKET_VARIANT.fullmatch(m[1]) and
            (m[2].isdigit() and (len(m[2])>1 or len(m[1])<=2) or not MARKET_QUERY_NOISE.fullmatch(m[2])) and
            m[1].casefold() not in {"gen","usb","hdmi"}):
            models.discard(m[2].casefold())
            models.add((m[1]+m[2]).casefold())
    for m in MARKET_KO_NUMBER.finditer(text):
        if not MARKET_QUERY_NOISE.fullmatch(m[1]) and not MARKET_VARIANT.fullmatch(m[1]):
            models.add(m[1]+m[2])
    for m in MARKET_NUMBERED_EDITION.finditer(text):
        edition=MARKET_EDITION.get(m[1].casefold(),m[1].casefold())
        variants.add(edition)
        models.discard(market_token(m[0]))
        models.add(edition+m[2])
    for m in MARKET_GENERATION.finditer(text):
        models.discard(market_token(m[0]))
        models.add("gen"+(m[1] or m[2]))
    return words,models,variants


def market_detail(url):
    target=urlsplit(url)
    path=unquote(target.path)
    pairs=parse_qs(target.query,keep_blank_values=True)
    detail_key=any(k.casefold() in MARKET_DETAIL_KEY and len(values)==1 and
                   re.fullmatch(r"[A-Za-z0-9_-]{1,80}",values[0])
                   for k,values in pairs.items())
    # It is a URL-shape cue, not identity or merchant validation.
    return bool(MARKET_DETAIL.search(path) or (path not in {"/",""} and detail_key))


def market_card(intent,profile,card,provider):
    q_words,q_models,q_variants,q_accessories,q_operators,q_numbers=profile
    url,title=card["url"],card["title"]
    snippet=card.get("snippet","")
    display=title+" "+snippet
    parsed=urlsplit(url)
    source_path=unquote(parsed.path)
    if MARKET_ACTION.search(source_path) or MARKET_PAST.search(display):
        return None
    visible=market_numbers(title,intent,bare=True)
    more=market_numbers(snippet,intent)
    # Use displayed title data when present; a snippet can add missing fields
    # but never repair an explicit different title configuration.
    observed_numbers={kind:visible[kind] or more[kind] for kind in q_numbers}
    for kind,target in q_numbers.items():
        if target and observed_numbers[kind] and observed_numbers[kind].isdisjoint(target):
            return None
    numbers_complete=all(not target or observed_numbers[kind] and observed_numbers[kind]<=target
                         for kind,target in q_numbers.items())
    accessory_title=re.sub(r"(?:\d+\s*(?:시간|h|mAh|Wh|V)\s*배터리|배터리\s*(?:수명|지속|용량|\d+\s*(?:시간|h|mAh|Wh|V)))",
                           "",title,flags=re.I)
    accessories={compact(a[0]) for a in MARKET_ACCESSORY.finditer(accessory_title)
                 if q_accessories or not re.match(r"\s*(?:탑재|내장|포함)",accessory_title[a.end():])}
    if ((accessories and (not q_accessories or accessories-q_accessories)) or
        (q_accessories and not accessories&q_accessories)):
        return None
    title_words,models,variants=market_features(title)
    title_set={market_token(w) for w in title_words}
    def mentioned(word):
        return word in title_set or bool(len(word)>=2 and re.search(r"[가-힣]",word) and
                                        any(t.startswith(word) for t in title_set))
    hits=sum(mentioned(w) for w in q_words)
    anchor=bool(q_words and mentioned(q_words[-1]))
    exact_model=bool(q_models and q_models<=models)
    named_catalog=bool(MARKET_LIST.search(title))
    entry_catalog=named_catalog and (OFFICIAL.search(title) or any(n in compact(title) for n in q_operators)) and not models
    if ((q_models and not exact_model) or (q_variants and not q_variants<=variants) or
        (intent=="product" and q_models and any(v.isalpha() and v not in {"base"} for v in variants-q_variants))):
        # An observed official catalog may lead to the requested item without
        # naming it in the landing page; another identified model cannot.
        return (2,hits,None) if entry_catalog and (hits or any(n in compact(title) for n in q_operators)) else None
    if q_models and models-q_models and re.search(r"\b(?:vs|versus)\b|모델별|옵션\s*선택|택\s*1",title,re.I):
        return None
    if q_words and not (hits or exact_model):
        return None
    title_compact=re.sub(r"\s+","",market_token(title))
    joined_topic=bool(len(q_words)>1 and "".join(q_words) in title_compact)
    ascii_pair=bool(q_variants and any(re.fullmatch(r"[a-z]{2,}",a) and re.fullmatch(r"[a-z]{2,}",b) and
                   re.search(r"(?<![\w-])"+re.escape(a)+r"\s+"+re.escape(b)+r"(?![\w-])",title,re.I)
                   for a,b in zip(q_words,q_words[1:])))
    topical=exact_model or joined_topic or ascii_pair or (anchor and hits>=min(2,len(q_words)))
    if intent=="vehicle" and not q_models and anchor:
        # Specific vehicle name may appear without the maker in a short card.
        topical=True
    detail=market_detail(url)
    editorial=bool(MARKET_EDITORIAL.search(title) or
                   re.match(r"^(?:blog|cafe|forum)\.",parsed.hostname or "",re.I) or
                   re.search(r"(?:^|/)(?:blog|forum|posts?|reviews?)(?:/|$)",source_path,re.I))
    if editorial:
        return (1,hits,None) if topical or not q_words else None
    if intent=="vehicle":
        cues=sum((bool(VEHICLE_YEAR.search(display)),bool(VEHICLE_DISTANCE.search(display)),
                  bool(MARKET_MONEY.search(display))))
        if topical and numbers_complete and not VEHICLE_INDEX.search(title):
            if (detail and cues>=2) or (cues==3 and VEHICLE_LISTING.search(display)):
                return 4,cues*2+hits,"vehicle-listing-lead"
            if detail and cues==1 and VEHICLE_LISTING.search(display):
                return 3,cues+hits,"vehicle-listing-lead"
    elif topical:
        if provider=="catalog-link" and detail:
            # Same-origin observed detail is worth reading, even if the list
            # omits specs; explicit conflicts were rejected above.
            return 5,hits,None
        compare=bool(re.search(r"(?:가격|판매처)\s*비교|\bprice compar",title,re.I))
        pricing=bool(MARKET_MONEY.search(display) or compare)
        if numbers_complete and detail and (pricing or provider=="shopping"):
            return 4,int(pricing)*2+hits,"product-compare-lead" if compare else "product-purchase-lead"
        if numbers_complete and named_catalog and compare:
            return 3,hits,"product-compare-lead"
    if named_catalog or (not detail and re.search(r"(?:^|/)(?:shop|catalog|store)/?$",source_path,re.I)):
        return 2,hits,None
    if topical or hits or not q_words:
        return 1,hits,None
    return None


def market_open_candidate(items,searches,reads,query,intent,operators=()):
    """Choose which public lead to inspect; never verify prices or inventory here."""
    words,models,variants=market_features(query)
    topics=tuple(dict.fromkeys(market_token(w) for w in words if not MARKET_QUERY_NOISE.fullmatch(w)
                              and not MARKET_VARIANT.fullmatch(w) and market_token(w) not in models))
    accessories={compact(a[0]) for a in MARKET_ACCESSORY.finditer(query)}
    profile=(topics,models,variants,accessories,{compact(o) for o in operators if o.strip()},
             market_numbers(query,intent,bare=True))
    cards={(s["provider"],s["scope"],s["query"],r["url"]):r
           for s in searches if s["status"]=="applied" for r in s["results"]}
    blocked={source_group(r["url"]) for r in reads if r["status"] in
             {"blocked","provider-blocked-earlier","dialog-blocked","dialog-unresolved","access-denied"}}
    tried={source_group(r["url"]) for r in reads}
    candidates=[]
    for item in items:
        host=source_group(item["url"])
        if host in blocked:
            continue
        observed=[(p["provider"],cards.get((p["provider"],p["scope"],p["query"],p["url"]))) for p in item["paths"]]
        if any(card and MARKET_PAST.search(card["title"]) for _,card in observed):
            continue
        labels=[grade for provider,card in observed if card and (grade:=market_card(intent,profile,card,provider))]
        if labels:
            grade=max(labels,key=lambda l:(l[0],l[1]))
            candidates.append((item,grade,host))
    if not candidates:
        return None,None
    anchors=[c for c in candidates if c[1][0]==5]
    specific=[c for c in candidates if c[1][0]>=3]
    # An observed owner-catalog detail can finish a catalog→detail chain.
    # Otherwise explore a second credible origin rather than platform siblings.
    catalog_details={card["url"] for (provider,_,_,_),card in cards.items()
                     if provider=="catalog-link" and market_detail(card["url"])}
    has_inspected_detail=any(r["url"] in catalog_details or
        r.get("selection") in {"vehicle-listing-lead","product-purchase-lead","product-compare-lead"} for r in reads)
    if anchors and not has_inspected_detail:
        pool=anchors
    elif specific:
        pool=[c for c in specific if c[2] not in tried] or specific
    else:
        catalogs=[c for c in candidates if c[1][0]==2]
        if catalogs:
            pool=[c for c in catalogs if c[2] not in tried] or catalogs
        elif any(r["origin"]=="discovered" and not r.get("selection") for r in reads):
            # A broad guide is useful context at most once, not a substitute for listings.
            return None,None
        else:
            pool=candidates
    chosen,grade,_=max(pool,key=lambda c:(c[1][0],c[1][1],c[0]["score"]))
    return chosen,grade[2]


def link_cards(page,links,query,conditions,operators,limit=10):
    """A same-origin category or product anchor must be ranked as a lead, never as verified."""
    if __package__:
        from .engine import public_url, scrub
    else:
        from engine import public_url, scrub
    src=urlsplit(page)
    terms=[compact(x) for x in (*query.split(),*conditions) if len(compact(x))>=2]
    deny=set(map(compact,operators))
    terms=[x for x in terms if not any(x in op for op in deny)] or terms
    by_url={}
    for link in links[:180]:
        url=public_url(link.get("url"))
        name=scrub(link.get("title"))[:220].strip()
        if not url or not name or len(name)<2 or name==src.hostname:
            continue
        target=urlsplit(url)
        path=unquote(target.path)
        if (target.scheme!="https" or target.netloc!=src.netloc or url==page or target.fragment
                or REJECT.search(path+" "+name) or not PRODUCT.search(path)):
            continue
        fields=parse_qs(target.query,keep_blank_values=True)
        if any(k.lower() not in PARAMS or len(v)!=1 or not re.fullmatch(r"[\w.-]{1,80}",v[0]) for k,v in fields.items()):
            continue
        matched=sum(t in compact(name) for t in terms)
        catalog=bool(re.search(r"(?:^|/)(?:shop|products?|tours?|catalog)/?$",path,re.I))
        if not matched and not catalog:
            continue
        score=matched+int(not catalog)+0.2*bool(OFFICIAL.search(name))
        if url not in by_url or score>by_url[url][0]:
            by_url[url]=(score,name)
    ordered=sorted(by_url,key=lambda u:-by_url[u][0])
    return [dict(rank=i,url=u,title=by_url[u][1],snippet="") for i,u in enumerate(ordered[:limit],1)]


def operator_checks(operators,searches,reads):
    rows=[]
    for operator in operators:
        attempts=[s for s in searches if s.get("purpose")=="operator-catalog" and
                  s["base_query"]==operator+" 공식몰"]
        leads=[r["url"] for s in attempts for r in s["results"] if compact(operator) in compact(r["title"]+" "+r["snippet"])]
        opened=[r["url"] for r in reads if r["url"] in leads and r["status"]=="body-read"]
        state="unattempted" if not attempts else "needs-authority-check" if opened else "not-verified"
        rows.append(dict(operator=operator,status=state,attempts=[s["status"] for s in attempts],read_leads=opened))
    return rows
