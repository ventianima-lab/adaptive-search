/** Additional public Korean search surfaces. A returned price is a lead, never a quote. */
import {buildPortalSearchLinks,inferActualScope} from "./korean_portals.mjs";

const clean = value=>String(value??"").normalize("NFC").trim().replace(/\s+/g," ");
export function koreaRoute(provider,scope,query){
  if(!clean(query))throw new TypeError("missing query");
  if(provider==="daum"){
    const r=buildPortalSearchLinks(query).find(l=>l.portal===provider&&l.channel===scope);
    if(r)return new URL(r.url);
    if(scope==="integrated"){
      const u=new URL("https://search.daum.net/search");
      u.search=new URLSearchParams({w:"tot",q:query});
      return u;
    }
  }
  if(provider==="shopping"&&["naver","danawa"].includes(scope)){
    const u=new URL(scope==="naver"?"https://search.shopping.naver.com/search/all":"https://search.danawa.com/dsearch.php");
    u.searchParams.set("query",query);
    return u;
  }
  throw new TypeError("unsupported public route");
}

function readView({provider,scope,ready=false}){
  const visible=e=>!!e?.getClientRects().length&&getComputedStyle(e).visibility==="visible"&&!e.closest("[hidden],[aria-hidden=true]");
  const visibleNodes=s=>[...document.querySelectorAll(s)].filter(visible);
  const isGate=s=>/비정상적인\s*(?:트래픽|접근)|검색 서비스 이용이 제한|자동입력 방지|일시적으로 접근이 제한|접근이 불가합니다|서비스\s*접속이\s*불가|요청이\s*제한|보안문자|접근 권한이 없습니다|access denied|too many requests/i.test(s);
  // A result about CAPTCHA is not a CAPTCHA. Prefer visible challenge/error UI;
  // a short full-page gate is also evidence if there is no search control.
  const gateNodes=visibleNodes("#captcha,#challenge-running,form#captcha-form,iframe[src*='recaptcha'],iframe[src*='hcaptcha']");
  const notice=visibleNodes("[role=alert],.error_content,.error_area,#errorPage").some(n=>isGate(n.innerText||""));
  const titleGate=/^(?:로그인(?:\s*[:|\-]|$)|403(?:\s|$)|429(?:\s|$)|Forbidden|Access Denied)|쇼핑 서비스 접속 불가/i.test(document.title);
  const isDaum=provider==="daum";
  const preferredInput=visibleNodes(isDaum?"#q":scope==="danawa"?"input[id^='search-input-']":"input[name=query]").find(e=>e.value);
  const input=preferredInput??visibleNodes("input[name=q],input[name=query],#q,#AKCSearch,#searchInput,input[type=search],input[class*=searchInput]").find(e=>e.value);
  const body=(document.body?.innerText||"").trim();
  const denied=titleGate||gateNodes.length>0||notice||(!input&&body.length<1600&&isGate(body));
  const mode=new URL(location.href).searchParams.get("w");
  const labels=nodes=>nodes.map(n=>n.innerText?.trim()||n.getAttribute("aria-label")?.trim()).filter(Boolean);
  const scoped=isDaum&&mode!=="tot"?visibleNodes("#daumContent .c-sub-sort .on,.c-sub-sort .on"):[];
  const primary=isDaum?visibleNodes("#daumGnb li.on a.tab_tit"):[];
  const legacy=isDaum?visibleNodes("#daumGnb [aria-current=page],#gnbMenu .on,#daumGnb [aria-selected=true],#gnbMenu [aria-selected=true],#gnbMenu [aria-current=page]"):[];
  // In a Daum scoped result, the document filter owns the scope; the site-wide
  // '통합' tab stays selected. Do not fall back to that tab for the fusion route.
  const active=labels(scoped.length?scoped:mode==="fusion"?[]:primary.length?primary:legacy);
  const cardSelector=scope==="danawa"?"#DnwSearchContents li[data-product-seq],.product_list .prod_item,#productListArea .prod_item":
    "[class*='product_item__'],[class~='product_item'],[class*='basicList_item__'],[class*='superSavingProduct']";
  const adSelector="[data-ad-id],.ad_area,.ad_item,.ad_section,.ad_prod,[class*=adProduct],.ad_section_related,.ad_sch,.c-list-ad,.list_ad,.c-item-ad,[class*=superSavingProduct]";
  const adBadge=".ico_ad,.badge_ad,.ad_mark,[class*=adBadge],[aria-label='광고']";
  const ad=(a,item)=>!!a?.closest(adSelector)||!!item?.closest(adSelector)||
    (item&&[...(item.querySelectorAll?.(adBadge)??[])].some(visible));
  const actualDaumTitle=".c-item-doc .item-title a,.c-item-doc a.item-title,.c-item-doc .tit-g a,.c-item-doc a.tit-g,.c-item-doc .tit_main a,.c-item-doc a.tit_main,.c-item-doc a.f_link_b,.c-item-doc [class*='title'] a";
  const legacyDaumTitle="#daumContent .tit-g a,#daumContent a.tit-g,#daumContent .tit_main a,#daumContent .item-title a,#daumContent .wrap_tit a,#daumContent a.f_link_b,#daumContent a.tit_main,#daumContent [class*=title] a";
  const selector=isDaum?actualDaumTitle:
    scope==="naver"?"[class*=product_title] a,a[class*=product_link],[class*=basicList_title] a,a[href*='/catalog/'],a[href*='/products/']":
    "#DnwSearchContents li[data-product-seq] .prod_name a,#DnwSearchContents li[data-product-seq] p a[href*='/info/']";
  let links=visibleNodes(selector).filter(a=>a.href);
  if(!links.length){
    const fallback=isDaum?mode==="fusion"?"":legacyDaumTitle:
      scope==="danawa"?".product_list .prod_name a,.prod_main_info .prod_name a,#productListArea .prod_name a":"";
    if(fallback)links=visibleNodes(fallback).filter(a=>a.href);
  }
  const cardRoots=new Set(isDaum?[]:visibleNodes(cardSelector).slice(0,150));
  const nonAd=new Set([...cardRoots].filter(item=>!ad(item,item)));
  const cards=[];
  for(const a of links.slice(0,150)){
    const profile=a.closest(".user_info,.profile,.profile_info,[class*='profile-info'],header,footer,nav,[role=navigation]");
    if(profile)continue;
    const item=a.closest(isDaum?".c-item-doc,.c-item-content,.item-bundle-mid,li":cardSelector)??
      (isDaum?null:a.closest(".prod_item,.prod_main_info,[class*='product_info'],[class*='product_inner']"));
    if(!isDaum&&!item)continue;
    const sponsored=!!ad(a,item);
    if(!isDaum&&item){
      if(cardRoots.size<150)cardRoots.add(item);
      if(nonAd.size<150&&!sponsored)nonAd.add(item);
    }
    const caption=item?.querySelector(".desc,.item-desc,.desc-g,.spec_list,[class*=price_area],.prod_pricelist")?.innerText;
    const newList=scope==="danawa"&&a.closest("#DnwSearchContents");
    const nearestProduct=newList?a.closest("li"):null;
    const productSeq=nearestProduct?.getAttribute("data-product-seq");
    const title=(a.innerText||a.title||a.getAttribute("aria-label")||"").slice(0,256);
    if(newList&&!/^\d+$/.test(productSeq??""))continue;
    cards.push({title,href:a.href,snippet:caption?.slice(0,400)||"",ad:sponsored,
      ...(productSeq?{productSeq}:{})});
  }
  const empty=!links.length&&!cardRoots.size&&visibleNodes(".no_result,.no_results,.no-result,.noResult,.search_no,#noResult,.no_data,[class*='noResult'],[class*='no_result'],[role=status],#daumContent .cont_noresult")
    .some(n=>/검색\s*결과가\s*없|일치하는 상품이 없|검색된 상품이 없|검색 결과를 찾을 수 없/.test(n.innerText||""));
  if(ready)return denied||!!(input&&(links.length||cardRoots.size||empty));
  return {url:location.href,visibleQuery:input?.value,active:[...new Set(active)],denied,empty,cards,
    ...(isDaum?{}:{candidateCount:nonAd.size,observedCards:cardRoots.size})};
}

function articleURL(raw,provider,scope){
  try{
    const u=new URL(raw);
    if(!["http:","https:"].includes(u.protocol)||u.username||u.password||u.port)return null;
    if(provider==="daum"){
      if(/^(?:search|track|ad|adcl|click|log|m\.search|r1|logins|top|t1)\.daum\.net$|(^|\.)kakaocdn\.net$|^(?:adfit|track)\.kakao\.com$|^(?:ader|adcr|cr\.shopping)\.naver\.com$/.test(u.hostname))return null;
      if(/^(?:m\.)?cafe\.daum\.net$/.test(u.hostname)){
        // Public article permalink, not a cafe root, board, profile or menu.
        // No opaque redirects and no inferred IDs.
        const path=/^\/([\w.-]+)\/([\w.-]+)\/(\d+)\/?$/.exec(u.pathname);
        if(!path||["profile","user","users","menu","search","_c21_"].includes(path[1].toLowerCase()))return null;
        return "https://cafe.daum.net/"+path.slice(1).join("/");
      }
      if(scope==="cafe"||(!u.search&&u.pathname==="/")||/^\/(?:login|profile|search|redirect)(?:[/.]|$)/i.test(u.pathname))return null;
      u.hash="";
      return u.href;
    }
    if(scope==="danawa"&&u.hostname==="prod.danawa.com"&&u.pathname==="/info/"&&u.searchParams.getAll("pcode").length===1&&/^\d+$/.test(u.searchParams.get("pcode")||"")){
      const code=u.searchParams.get("pcode");
      return "https://prod.danawa.com/info/?"+new URLSearchParams({pcode:code});
    }
    if(scope==="naver"){
      const catalog=/^\/(catalog)\/(\d+)\/?$/.exec(u.pathname);
      const product=/^\/([\w.-]+)\/products\/(\d+)\/?$/.exec(u.pathname);
      if(catalog&&/^(?:search\.shopping|shopping)\.naver\.com$/.test(u.hostname))
        return "https://search.shopping.naver.com/catalog/"+catalog[2];
      if(product&&/^(?:smartstore|brand|m\.smartstore)\.naver\.com$/.test(u.hostname))
        return "https://"+u.hostname.replace(/^m\./,"")+"/"+product[1]+"/products/"+product[2];
    }
    return null;
  }catch{return null;}
}

export function interpretKorea(view,{provider,scope,query,limit=10}){
  const expected=koreaRoute(provider,scope,query);
  let current;
  try{current=new URL(view.url);}catch{return {status:"unverified",results:[]};}
  if(view.denied)return {status:"blocked",results:[]};
  const acceptedPath=current.pathname.replace(/\/$/,"")===expected.pathname.replace(/\/$/,"")||
    (provider==="shopping"&&scope==="danawa"&&current.pathname==="/");
  if(current.username||current.password||current.origin!==expected.origin||!acceptedPath)
    return {status:"unexpected-route",results:[]};
  const q=current.searchParams.getAll(provider==="daum"?"q":"query");
  const actual=provider==="daum"?inferActualScope(provider,current.href):scope;
  const bareTab=s=>clean(s).replace(/^(?:선택된\s+항목|현재\s+선택)\s+/u,"")
    .replace(/\s+(?:선택됨|선택된\s+항목)$/u,"").replace(/\s+/g,"");
  const active=[...new Set([].concat(view.active||[]).map(bareTab).filter(Boolean))];
  const label={web:/^웹(?:문서|검색|사이트)?$/,cafe:/^카페(?:글|검색)?$/,integrated:/^(?:통합(?:검색)?|전체)$/};
  const tabMismatch=provider==="daum"&&(active.length>0?!active.every(s=>label[scope].test(s)):scope!=="integrated");
  if(actual!==scope||q.length!==1||clean(q[0])!==clean(query)||clean(view.visibleQuery)!==clean(query)||tabMismatch){
    return {status:"scope-or-query-unverified",actual_scope:actual,results:[]};
  }
  const results=[],seen=new Set();
  for(const row of view.cards??[]){
    const url=articleURL(row.href,provider,scope), title=clean(row.title);
    if(row.ad||row.profile||!url||!title||seen.has(url)||/^(?:광고|더보기|바로가기|최저가|쇼핑몰별)$/u.test(title))continue;
    if(provider==="shopping"&&scope==="danawa"&&
      (/^(?:최저가?\s*)?(?:[₩$€]\s*)?[0-9,.\s]+\s*(?:원|KRW|USD|엔)?$/iu.test(title)||
       (row.productSeq!==undefined&&new URL(url).searchParams.get("pcode")!==row.productSeq)))continue;
    results.push({rank:results.length+1,url,title,snippet:clean(row.snippet)});
    seen.add(url);
    if(results.length>=limit)break;
  }
  const observed=Number.isSafeInteger(view.observedCards)&&view.observedCards>0;
  const status=results.length?"applied":observed?"cards-without-direct-results":view.empty?"empty":"results-unverified";
  return {status,actual_scope:actual,results,
    ...(provider==="shopping"&&Number.isSafeInteger(view.candidateCount)&&view.candidateCount>=0&&view.candidateCount<=150?
      {candidate_count:view.candidateCount}:{})};
}

export async function searchKorea(page,request){
  const {provider,scope,query}=request;
  const receipt=await page.goto(koreaRoute(provider,scope,query).href);
  if(receipt?.dialog){
    const dismissed=await page.dismissDialog().then(()=>true,()=>false);
    return {status:dismissed?"dialog-blocked":"dialog-unresolved",results:[]};
  }
  await page.waitForFunction(readView,{provider,scope,ready:true},{timeout:6200}).catch(e=>{
    if(/user.?control|takeover|dialog/i.test(String(e?.name??"")+" "+String(e?.message??"")))throw e;
  });
  const view=await page.evaluate(readView,{provider,scope});
  if(view.url!==await page.url())return {status:"stale-dom",results:[]};
  return interpretKorea(view,request);
}
