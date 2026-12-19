import {buildPortalSearchLinks, canonicalizeNaverCafePostUrl, findNaverCafeReadHref, inferActualScope, naverArticleResults, naverBlogPostUrl, verifyAppliedSearch} from "./korean_portals.mjs";

import {articleKey,visibleNode,articleGate,daumCafeDocument,articleDocument,articleImages} from "./engine_sites.mjs";

const data = globalThis.__adaptiveRequest;
const tag = "ADAPTIVE_JSON:";
const knownOwnership = value => value==="user" || value==="agentDelegatedToUser";

function ownershipError(error) {
  for (const part of [error,error?.cause,error?.data,error?.details]) {
    if (knownOwnership(part?.ownership)) return part.ownership;
  }
  const signal=[typeof error==="string"?error:"",error?.name,error?.code,error?.message,error?.cause?.message].join(" ");
  if (/\bagentDelegatedToUser(?:Error)?\b/i.test(signal)) return "agentDelegatedToUser";
  if (/\bownership["']?\s*[:=]\s*["']?user\b/i.test(signal)) return "user";
  return /user.?control|takeover|taken over/i.test(signal) ? "unknown" : null;
}

function controlReport(ownership,space) {
  const control={ownership:knownOwnership(ownership)?ownership:"unknown"};
  if (typeof space==="string" && /^adaptive-search-[a-f0-9]{12}$/.test(space)) control.workspace=space;
  return {status:"user-control",control};
}

export async function dispatchAdaptive(data,ego) {
  let page;
  try {
    const entry=(await ego.listTaskSpaces()).find(s=>s.name===data.space);
    // Reuse or finish only a positively agent-owned matching workspace.
    if (entry && entry.ownership!=="agent") return controlReport(entry.ownership,data.space);
    if (data.op==="finish") {
      if (entry) await (await ego.useTaskSpace(data.space)).finish({keep:[]});
      return {status:"finished"};
    }
    const task=entry ? await ego.useTaskSpace(data.space) : await ego.createTaskSpace(data.space);
    page=task.page("p1");
    let result;
    if (data.op==="board" || data.op==="images") {
      const sites=await import("./engine_sites.mjs");
      result=await (data.op==="board" ? sites.searchBoard(page,data) : sites.captureImages(page,data));
    } else if (data.op==="korea") {
      const {searchKorea}=await import("./engine_korea.mjs");
      result=await searchKorea(page,data);
    } else if (data.op==="search") {
      result=await search(page,data);
    } else if (data.op==="open") {
      result=await open(page,data.url,data.comment_pages,data.collect_links,data.allow_images);
    } else {
      return {status:"unsupported-operation"};
    }
    if (result.status==="user-control" || result.comment_stop==="user-control")
      return controlReport(result.control?.ownership,data.space);
    return result;
  } catch (error) {
    const ownership=ownershipError(error);
    if (ownership) return controlReport(ownership,data.space);
    // Closing a site prompt is not a way to retrieve a delegated workspace.
    if (page && (error?.name==="PageDialogOpenedError" || error?.constructor?.name==="PageDialogOpenedError")) {
      try {
        await page.dismissDialog();
        return {status:"dialog-blocked"};
      } catch (dismissError) {
        const handedOff=ownershipError(dismissError);
        return handedOff?controlReport(handedOff,data.space):{status:"dialog-unresolved"};
      }
    }
    return {status:"navigation-or-render-error"};
  }
}

if (data) {
  const result=await dispatchAdaptive(data,{
    listTaskSpaces:()=>listTaskSpaces(),
    useTaskSpace:space=>useTaskSpace(space),
    createTaskSpace:space=>createTaskSpace(space)
  });
  console.log(tag + JSON.stringify(result));
}

function serp({provider, ready = false}) {
  const visible = e => e?.getClientRects().length && getComputedStyle(e).visibility === "visible" && !e.closest("[hidden],[aria-hidden=true]");
  const google = provider === "google";
  const blocked = /unusual traffic|비정상적인 트래픽|자동입력 방지/i.test(document.body?.innerText ?? "") ||
    [...document.querySelectorAll("#captcha, #challenge-running, form#captcha-form, iframe[src*='recaptcha']")].some(visible);
  const input = [...document.querySelectorAll(google ? "textarea[name=q],input[name=q]" : "input[name=query]")].find(visible);
  const entries = google
    ? [...document.querySelectorAll("#search a h3")].filter(h => visible(h)&&!h.closest("#tads,#tadsb,[data-text-ad]")&&resultUrl(h.closest("a")?.href))
      .map(h => ({href:h.closest("a").href,text:resultText(h.innerText),
        snippet:resultText(h.closest(".MjjYud")?.querySelector(".VwiC3b")?.innerText)}))
    : [...document.querySelectorAll("#main_pack a[href^=http]")].filter(a=>visible(a)&&resultUrl(a.href)&&
        !a.closest(".ad_section,.ad_area,.power_link,#powerlink,[data-ad-id],[data-ad='true'],[rel~='sponsored'],[class*=superSavingProduct]"))
      .map(a=>{
        const ownCard=a.closest("li,.view_wrap,.sds-comps-vertical-layout");
        const card=ownCard??a.closest(".api_subject_bx");
        const ad=ownCard&&[...ownCard.querySelectorAll(".ico_ad,.badge_ad,.ad_mark,[aria-label='광고'],[class*=adBadge]")].some(visible);
        if(ad)return null;
        return {href:a.href,text:resultText(a.innerText),profile:!!a.closest("[class*=profile-info],.user_info,.sub_area"),
          label:resultText(a.getAttribute("aria-label")),desc:!!a.querySelector(".sds-comps-text-type-body1"),
          snippet:resultText(card?.querySelector(".sds-comps-text-type-body1,.dsc_txt,[class*=snippet]")?.innerText)};
      }).filter(Boolean);
  const empty = !entries.length && /did not match any documents|no results found|검색\s*결과가\s*없/i.test(document.querySelector("#main_pack,#search,#topstuff,#content")?.innerText ?? "");
  if (ready) return blocked || !!(input && (entries.length || empty));
  const tab = [...document.querySelectorAll("#lnb a[aria-selected=true], #lnb a[aria-current], #lnb .on a")].find(visible);
  return {url:location.href,query:input?.value,tab:tab?.innerText,entries:entries.slice(0,150),empty,blocked};
}

function resultUrl(value) {
  try {
    const u = new URL(value);
    if (!["http:","https:"].includes(u.protocol) || u.username || u.password) return null;
    if (/^(www\.)?google\.com$|^(?:search|ader|adcr|cr\d*|help)\.naver\.com$|^cr\d*\.shopping\.naver\.com$/.test(u.hostname))return null;
    // A Clip player/profile is not a verified text article, even if its
    // caption resembles the query. This guard is exact-host only.
    if(u.hostname==="clip.naver.com"||(u.hostname==="m.naver.com"&&/^\/shorts(?:\/|$)/i.test(u.pathname)))return null;
    if(/^(?:(?:www|m)\.)?naver\.com$/.test(u.hostname)&&
       /^\/(?:$|(?:home|profile)(?:\/|$))/i.test(u.pathname))return null;
    if(/^(?:m\.)?(?:blog|cafe)\.naver\.com$/.test(u.hostname)&&
       /^\/(?:$|(?:myblog|profile|userprofile|home)(?:[./]|$))/i.test(u.pathname))return null;
    return u.href;
  } catch {return null;}
}

function resultText(value) {
  return String(value??"").replace(/\bhttps?:\/\/[^\s<>"')]+/giu,u=>resultUrl(u)?u:"");
}

export function usefulTitle(row) {
  const title=resultText(row.text).replace(/\bopen in new window\b|새 창 열림|새창열기/giu,"").trim();
  if (row.ad || row.profile || row.desc || !/[\p{L}]{2,}/u.test(title) ||
      /^(?:네이버\s*)?(?:카페|블로그|프로필|더보기|이동|광고|새창)$/u.test(title)) return null;
  return title;
}
export function resultRows(entries, scope, limit) {
  const eligible=entries.map(a=>({...a,href:resultUrl(a.href),text:usefulTitle(a)})).filter(a=>a.href&&a.text);
  const grouped = ["blog","cafe"].includes(scope)
    ? naverArticleResults(eligible,scope,limit).map(a=>{
        const ref = scope==="cafe" ? findNaverCafeReadHref(eligible,a.url) : eligible.find(x=>{
          try {return naverBlogPostUrl(new URL(x.href))===a.url;} catch {return false;}
        })?.href;
        return {href:a.url,read_href:ref,text:a.title,snippet:eligible.find(x=>x.href===(ref??a.url))?.snippet??""};
      }) : eligible;
  const seen=new Set(),results=[];
  for (const row of grouped) {
    let url=resultUrl(row.href);
    if (!url) continue;
    const observed=new URL(url), original=resultUrl(row.read_href)??url;
    if (/^(?:m\.)?(?:blog|cafe)\.naver\.com$/.test(observed.hostname)) {
      try {
        url=observed.hostname.includes("blog") ? naverBlogPostUrl(observed) : canonicalizeNaverCafePostUrl(observed).url;
        if (!url) continue;
      } catch { continue; }
    }
    if (seen.has(url)) continue;
    seen.add(url);
    results.push({rank:results.length+1,url,title:row.text.slice(0,300),snippet:resultText(row.snippet).slice(0,500),
      ...(original!==url?{read_url:original}:{})});
    if (results.length>=limit) break;
  }
  return results;
}
export function preferredBody(doc, visible) {
  // querySelectorAll with a selector list returns document order, not selector priority.
  const portal=/(?:^|\.)(?:(?:cafe|blog)\.naver\.com|dcinside\.com)$/.test(doc.location?.hostname||"");
  for (const selector of [".write_div",".ContentRenderer",".se-main-container",".se_component_wrap",".post_article",
    "#postViewArea",".post-view",".article_view",".entry-content","[itemprop~='articleBody']",
    ".tt_article_useless_p_margin",".contents_style",".article-view",".board-view-body",".board-view-cnt",
    ".board_view .view_cont",".fr-view",".post-content",".article-body","#articleBody",".post_content",
    ".board-view",".board_view",".article_body",".article-body-content","#article-view-content-div",
    "article","main","[role=main]","#contents","#content",".content-area",".sub_content"]) {
    const generic=["article","main","[role=main]","#contents","#content",".content-area",".sub_content"].includes(selector);
    if (portal && generic) break;
    const node=[...doc.querySelectorAll(selector)].find(e=>visible(e)&&e.innerText?.trim().length>(generic?80:20)
      && !e.closest?.("[aria-modal=true],nav,footer,aside,[role=dialog]"));
    if (node) return node;
  }
  if (portal || !doc.body) return null;
  // A page without a semantic main element may contain a conventional article.
  // Avoid whole-document and link-list fallbacks.
  const groups=new Map();
  for (const p of [...doc.querySelectorAll("p,blockquote,pre,td")].slice(0,800)) {
    if(!visible(p)||p.closest("aside,footer,header,nav,form,[aria-modal=true],[role=dialog]"))continue;
    const length=p.innerText.trim().length;
    const parent=p.parentElement;
    if(length<45||!parent||parent===doc.body)continue;
    groups.set(parent,(groups.get(parent)||0)+Math.min(length,500));
  }
  for (const [node,weight] of [...groups].sort((a,b)=>b[1]-a[1])) {
    if(weight<160 || node.innerText.length>weight*8)continue;
    const links=[...node.querySelectorAll("a")].reduce((n,e)=>n+e.innerText.length,0);
    if(links < node.innerText.length*.3)return node;
  }
  return null;
}
function publicCommerceMain(main, visible) {
  // A non-semantic main wrapper is not evidence on its own. Use only visible
  // titled sections with real prose, not navigation, link lists or forms.
  const excluded="nav,header,footer,aside,form,[role=navigation],[role=menu],[role=search],[aria-modal=true],[role=dialog],.ad_area,.ad_section,[rel=sponsored]";
  const physical=e=>visible(e)&&Array.from(e.getClientRects()).some(r=>r.width>0&&r.height>0);
  const text=e=>(e.innerText??"").trim();
  const gate=/^(?:로그인(?:$|이 필요| 후 (?:이용|열람))|접근 권한이 없습니다|자동입력 방지|access denied|sign[ -]?in(?:$|\r?\n| required| to (?:continue|proceed))|log[ -]?in(?:$|\r?\n| required| to (?:continue|proceed))|verify (?:that )?you are human)/i;
  if(!physical(main)||main.closest(excluded))return null;
  const headings=[...main.querySelectorAll("h1")].filter(e=>physical(e)&&!e.closest(excluded));
  if (/(?:^|\/)(?:sign[-_]?in|log[-_]?in|captcha|challenge|access-denied)(?:\/|$)/i.test(main.ownerDocument.location.pathname) ||
      headings.some(e=>gate.test(text(e))) ||
      [...main.querySelectorAll("input[type=password]")].some(physical))return {blocked:true};
  const title=headings.map(text).find(value=>value.length>=4);
  if(!title)return null;
  const sections=[];
  for(const part of main.querySelectorAll("section")){
    if(!physical(part)||part.closest(excluded)||sections.some(parent=>parent.contains(part)))continue;
    const content=text(part);
    if(content.length<160||gate.test(content))continue;
    if([...part.querySelectorAll(excluded)].some(physical))continue;
    const excludedLength=selectors=>[...part.querySelectorAll(selectors)].filter(physical).reduce((sum,e)=>sum+text(e).length,0);
    const linkLength=excludedLength("a,[role=link]");
    const listLength=excludedLength("ul,ol,dl,[role=list]");
    if(linkLength>content.length*.3||listLength>content.length*.65||
        content.length-Math.max(linkLength,listLength)<160)continue;
    // Text may be laid out with blocks other than paragraphs. A long text
    // line or a sentence is stronger evidence than a "section" of UI labels.
    if(!/(?:[.!?。！？](?:\s|$)|[^\r\n]{120})/u.test(content))continue;
    sections.push(part);
  }
  if(!sections.length)return null;
  const parts=sections.map(text);
  return {title,sections,body:(parts.some(part=>part===title||part.startsWith(title+"\n"))?parts:[title,...parts]).join("\n\n")};
}
function officialFareCalendar(doc,requested,visible) {
  // Extend only the observed first-party route landing family. Do not infer
  // airline ownership from advertising copy or an arbitrary canonical tag.
  const routeUrl=raw=>{
    try {
      const u=new URL(raw);
      if(u.origin!=="https://www.koreanair.com"||u.username||u.password||
          [...u.searchParams.keys()].some(k=>/^(?:from|to|orig(?:in)?|dest(?:ination)?|depart\w*|arriv\w*|market|route|segments?)$/i.test(k)))return null;
      const m=u.pathname.match(/^\/flights\/[a-z]{2}-[a-z]{2}\/flights-from-([a-z0-9]+(?:-[a-z0-9]+)*)-to-([a-z0-9]+(?:-[a-z0-9]+)*)\/?$/i);
      return m?{href:u.href,path:u.pathname.replace(/\/$/,"").toLowerCase(),cities:[m[1],m[2]]}:null;
    } catch { return null; }
  };
  const asked=routeUrl(requested), landed=routeUrl(doc.location?.href);
  if(!asked||!landed||asked.path!==landed.path)return null;
  const canonical=doc.querySelector("link[rel=canonical]")?.href;
  if(canonical&&routeUrl(canonical)?.path!==asked.path)return null;
  const main=doc.querySelector("div#main");
  const excluded="nav,header,footer,aside,form,[role=navigation],[role=menu],[role=search],[role=dialog],[aria-modal=true],.ad_area,.ad_section,.promo,.promotion,.ads,.advertisement,.sponsored,[rel~=sponsored],[data-ad-id],[data-ad-slot],[class*=search-widget],[class*=booking-widget]";
  const physical=e=>!!e&&visible(e)&&Array.from(e.getClientRects()).some(r=>r.width>1&&r.height>1);
  const shown=e=>physical(e)&&!e.closest(excluded);
  if(!shown(main)||[...main.querySelectorAll("input[type=password]")].some(e=>visible(e)&&
     Array.from(e.getClientRects()).some(r=>r.width>0&&r.height>0)))return null;
  const text=e=>String(e?.innerText??"").replace(/\s+/g," ").trim();
  const compact=s=>s.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]/gu,"");
  const endpoint=raw=>{
    const m=raw.trim().match(/^(\p{L}[\p{L}\p{N} .’'-]{0,55}?)(?:\s*\(([A-Z]{3})\))?$/u);
    if(!m)return null;
    return {name:compact(m[1]),label:m[1].trim(),code:m[2]??(/^[A-Z]{3}$/.test(m[1])?m[1]:null)};
  };
  const direction=s=>{
    const m=s.match(/^(.{1,62}?)\s*(?:에서|출발|발)\s*(?:[-–→]\s*)?(.{1,62}?)\s*(?:으로|까지|도착|행)(?=\s|[|,:]|$)/u)
      ??s.match(/\bfrom\s+(.{1,62}?)\s+to\s+(.{1,62}?)(?=\s+(?:flights?|fares?|tickets?|round.trip|starting)|[|,:]|$)/i)
      ??s.match(/^(.{1,55}?)\s*(?:[→–—]|\s-\s)\s*(.{1,55}?)$/u)
      ??s.match(/^([A-Z]{3})\s*-\s*([A-Z]{3})$/);
    const pair=m?.slice(1,3).map(endpoint);
    return pair?.every(Boolean)&&pair[0].name!==pair[1].name?pair:null;
  };
  const same=(a,b)=>a&&b&&a.every((v,i)=>
    !(v.code&&b[i].code&&v.code!==b[i].code) &&
    (v.name===b[i].name || v.code&&v.code===b[i].code));
  const headings=[...main.querySelectorAll("h1")].filter(shown).map(text);
  if(headings.length!==1)return null;
  const route=direction(headings[0]);
  if(!route)return null;
  const anchors=[...new Set([...main.querySelectorAll('a[aria-current="page"][href],a[aria-current="true"][href]'),
                             ...doc.querySelectorAll('a[aria-current="page"][href]')])];
  const routeLinks=anchors.filter(a=>visible(a)&&Array.from(a.getClientRects()).some(r=>r.width>0&&r.height>0)&&
      !a.closest("form,[role=dialog],[aria-modal=true],.ad_area,.ad_section,.promo,.promotion,[rel~=sponsored]"))
    .filter(a=>routeUrl(a.href)?.path===asked.path).map(a=>direction(text(a))).filter(Boolean);
  if(routeLinks.some(link=>!same(route,link)))return null;
  const sections=[...main.querySelectorAll("section")].slice(0,50);
  // The Korean landing template can corroborate its localized city names in
  // the visible route form instead of a breadcrumb. Read only the two exact
  // endpoint roles, validate against both headings, retain only the codes.
  const routeInputs='input[type="text"][placeholder="출발지"],input[type="text"][placeholder="도착지"]';
  const inputExcluded="[role=dialog],[aria-modal=true],.ad_area,.ad_section,.promo,.promotion,.sponsored,[rel~=sponsored]";
  const inputProof=[];
  let sawRouteForm=false;
  if(asked.path.startsWith("/flights/ko-kr/")&&asked.href===landed.href&&canonical&&routeUrl(canonical)?.href===asked.href){
    for(const section of sections.filter(shown)){
      const titles=[...section.querySelectorAll("h2")].filter(shown).map(text);
      if(titles.length!==1||!/일자별.{0,12}(?:운임|가격)/u.test(titles[0]))continue;
      const sectionRoute=direction(titles[0]);
      if(!same(route,sectionRoute))continue;
      const inputs=[...section.querySelectorAll(routeInputs)].filter(e=>physical(e)&&!e.closest(inputExcluded));
      if(!inputs.length)continue;
      sawRouteForm=true;
      const codes=["출발지","도착지"].map((label,i)=>{
        const candidates=inputs.filter(e=>e.getAttribute("placeholder")===label);
        if(candidates.length!==1)return null;
        const raw=String(candidates[0].value??"").trim();
        if(raw.length>76)return null;
        // The code-first comma layout is exactly "IATA, city[/airport],
        // country". Only the city is corroborated by the ordered headings;
        // neither the airport descriptor nor the country is fare output.
        const full=raw.match(/^([A-Z]{3}), (\p{L}(?:[\p{L}\p{M}\p{N} .’'-]{0,46}[\p{L}\p{M}\p{N}])?)(?:\/\p{L}(?:[\p{L}\p{M}\p{N} .’'-]{0,46}[\p{L}\p{M}\p{N}])?)?, \p{L}(?:[\p{L}\p{M} .’'-]{0,34}[\p{L}\p{M}])?$/u);
        const end=raw.match(/^([\p{L}][\p{L}\p{N} .’'-]{0,55}?)\s*(?:\(([A-Z]{3})\)|(?:\s+|\s*[,-]\s*)([A-Z]{3}))$/u);
        const begin=raw.match(/^([A-Z]{3})(?:\s+|\s*-\s*)([\p{L}][\p{L}\p{N} .’'-]{0,55})$/u);
        const city=full?.[2]??end?.[1]?.trim()??begin?.[2]?.trim();
        const code=full?.[1]??end?.[2]??end?.[3]??begin?.[1];
        const name=city&&compact(city);
        return name===route[i].name&&(!full||name===sectionRoute[i].name)&&
          (!sectionRoute[i].code||sectionRoute[i].code===code)?code:null;
      });
      if(inputs.length!==2||!codes.every(Boolean)||codes[0]===codes[1])return null;
      inputProof.push({section,codes});
    }
  }
  if(sawRouteForm&&!inputProof.length)return null;
  if(!route.every((v,i)=>v.name===compact(asked.cities[i]))&&!routeLinks.length&&!inputProof.length)return null;
  const codeVariants=route.map((v,i)=>new Set([v.code,...routeLinks.map(link=>link[i].code),
                                                    ...inputProof.map(proof=>proof.codes[i])].filter(Boolean)));
  if(codeVariants.some(set=>set.size>1))return null;
  const expected=route.map((v,i)=>({...v,code:[...codeVariants[i]][0]??null}));

  const promo=/특가\s*(?:행사|프로모션)|프로모션|이벤트|쿠폰|할인\s*코드|회원\s*전용|로그인\s*(?:필요|후)|광고|sponsored|promo(?:tion| code)|members? only|sign in required/i;
  const price=s=>{
    const amount=String.raw`(?:\d{1,3}(?:,\d{3})+|\d{1,9})(?:\.\d{1,2})?`;
    return /[1-9]/.test(s)&&new RegExp("^\\s*(?:(?:표시\\s*운임|운임|최저가|from)\\s*[:：]?\\s*)?(?:(?:KRW|JPY|USD|EUR|GBP|CNY|CAD|AUD|HKD|SGD|TWD|THB|₩)\\s*"+amount+"|"+amount+
                      "\\s*(?:KRW|JPY|USD|EUR|GBP|CNY|CAD|AUD|HKD|SGD|TWD|THB|원))(?:\\s*(?:부터|~))?\\s*$","i").test(s);
  };
  const dates=s=>{
    const values=[];
    for(const m of s.matchAll(/(?<![\d.])((?:19|20)\d{2})\s*(?:년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일|[./-]\s*(\d{1,2})\s*[./-]\s*(\d{1,2})(?!\d))/gu)){
      const y=Number(m[1]), mo=Number(m[2]??m[4]), day=Number(m[3]??m[5]);
      const d=new Date(Date.UTC(y,mo-1,day));
      if(!mo||!day||d.getUTCMonth()!==mo-1||d.getUTCDate()!==day)return null;
      values.push(d.toISOString().slice(0,10));
    }
    return [...new Set(values)];
  };
  const month=s=>{
    const m=s.match(/^(?:((?:19|20)\d{2})\s*년\s*(\d{1,2})\s*월|((?:19|20)\d{2})-(\d{2}))$/u);
    const value=Number(m?.[2]??m?.[4]);
    return value>=1&&value<=12?(m[1]??m[3])+"-"+String(value).padStart(2,"0"):null;
  };
  const fareHeading=/일자별.{0,12}(?:운임|가격)|월별.{0,12}(?:운임|가격|최저가)|최저.{0,4}운임|fare calendar|fares? by (?:day|month)|monthly.{0,8}fares?/i;
  const monthlyHeading=/월별|monthly|by month/i;
  const fareNotice=/(?:운임|가격|요금|금액|세금|할증료|fare|price|tax|surcharge).{0,132}(?:변동|변경|달라|제외|별도|포함|갱신|기준|보장|may|vary|included|excluding|subject to)/i;
  const sampleLines=[],noticeLines=[];
  const addNotice=e=>{
    const line=text(e);
    if(shown(e)&&line.length>=12&&line.length<=260&&!promo.test(line)&&fareNotice.test(line)&&
       !/(?:https?:|@|[?&](?:token|auth|session|key)=)/i.test(line)&&!noticeLines.includes(line))noticeLines.push(line);
  };
  const seen=new Set(), acceptedSections=new Set();
  if(inputProof.length) {
    const monthLabel=s=>{
      const explicit=month(s);
      if(explicit)return explicit;
      const m=s.match(/^(\d{1,2})\s*월(?:\s+((?:19|20)\d{2}))?$/u);
      if(!m||Number(m[1])<1||Number(m[1])>12)return null;
      return m[2]?m[2]+"-"+m[1].padStart(2,"0"):Number(m[1])+"월 (연도 미표시)";
    };
    const tripWord=/^(?:왕복|편도)$/u;
    const cabinWord=/^(?:일반석|이코노미(?:석)?|프레스티지(?:석)?|비즈니스(?:석)?|일등석|economy|business|first class)$/iu;
    const recency=/^(?:(?:최근\s*)?(?:업데이트|조회|확인|검색)(?:\s*시각)?\s*[:：]?\s*)?(?:\d+\s*(?:초|분|시간|일)\s*전|(?:오늘|어제)(?:\s+\d{1,2}:\d{2})?|\d{4}[-./]\d{1,2}[-./]\d{1,2}(?:\s+\d{1,2}:\d{2})?)$/u;
    for(const {section} of inputProof){
      const start=sampleLines.length;
      const cards=new Set([...section.querySelectorAll(":scope section div")].slice(0,240));
      for(const card of cards) {
        if(!shown(card)||promo.test(text(card))||[...card.querySelectorAll(excluded)].some(e=>visible(e)))continue;
        const pieces=Array.from(card.children??[]);
        if(pieces.map(e=>e.tagName).join(",")!=="BUTTON,DIV,DIV"||!pieces.slice(1).every(shown)||text(pieces[0]))continue;
        const nested=card.closest("section");
        if(nested&&nested!==section){
          const hints=[...nested.querySelectorAll("h2,h3,h4")].filter(shown).map(text);
          if(hints.some(h=>/다른\s*노선|other\s+routes/i.test(h)||direction(h)&&!same(expected,direction(h))))continue;
        }
        if(pieces.slice(1).some(block=>[...block.querySelectorAll("span,div,p,small,li,[aria-hidden],[hidden]")]
             .some(e=>!shown(e)&&text(e))))continue;
        const period=monthLabel(text(pieces[1]));
        if(!period)continue;
        const lines=String(pieces[2].innerText??"").split(/\r?\n/).map(s=>s.trim().replace(/\s+/g," "))
                     .filter(s=>s&&s.length<=110);
        const prices=[...new Set([...lines.filter(price),...lines.flatMap((line,i)=>
          /^[A-Z]{3}$/.test(line)&&/^\d[\d,.]*(?:\s*부터)?$/u.test(lines[i+1]??"")&&price(line+" "+lines[i+1])?
            [line+" "+lines[i+1]]:[])])];
        const fields=lines.flatMap(line=>line.split(/\s*[·,|/]\s*/u));
        const trips=[...new Set(fields.filter(s=>tripWord.test(s)))];
        const cabins=[...new Set(fields.filter(s=>cabinWord.test(s)))];
        const updates=[...new Set(lines.filter(s=>recency.test(s)))];
        const panelRoute=fields.map(direction).filter(Boolean);
        // This specific template is a monthly sample, not an individual
        // itinerary. Reject conflicting row route or ambiguous fare fields.
        if(prices.length!==1||trips.length!==1||cabins.length!==1||updates.length>1||
             panelRoute.some(pair=>!same(expected,pair)))continue;
        const display=[expected.map(x=>x.label).join(" → "),period+" (월별 표시가)",prices[0],
                       trips[0],cabins[0],updates[0]].filter(Boolean).join(" · ");
        if(!seen.has(display)&&sampleLines.length<32){seen.add(display);sampleLines.push(display);}
      }
      if(sampleLines.length>start){
        for(const n of [...section.querySelectorAll("ul > li,p,small,[role=note],[class*=notice],[class*=disclaimer]")].slice(0,120))addNotice(n);
      }
    }
    if(!sampleLines.length)return null;
    return {title:expected.map(x=>x.label).join(" → ")+" 항공편 표시 운임",monthlyOnly:true,
      body:["항공사 표시 운임 표본 (최종 결제액·재고 미확인)",...sampleLines,
        ...noticeLines.slice(0,8).map(x=>"운임 유의사항: "+x)].join("\n")};
  }
  for(const section of sections){
    if(!shown(section))continue;
    const h=[...section.querySelectorAll("h2")].filter(shown).map(text);
    if(h.length!==1||!fareHeading.test(h[0])||promo.test(h[0]))continue;
    const sectionRoute=direction(h[0]);
    if(sectionRoute&&!same(expected,sectionRoute))continue;
    const monthly=monthlyHeading.test(h[0]);
    let accepted=0;
    for(const row of [...section.querySelectorAll("ul > li,table tbody > tr,[role=row]")].slice(0,120)){
      if(!shown(row)||promo.test(text(row))||[...row.querySelectorAll(excluded)].some(e=>visible(e)))continue;
      // Observe separate visible fields; a lone link, label or row blob
      // cannot supply price, date and origin/destination by itself.
      const fields=[...new Set([...row.querySelectorAll("time,dd,dt,span,p,strong,div,td")]
        .filter(shown).map(text).filter(s=>s&&s.length<=125))];
      const routes=fields.map(direction).filter(Boolean);
      const rowRouteHints=String(row.innerText??"").split(/\r?\n/).map(x=>direction(x.trim())).filter(Boolean);
      if([...routes,...rowRouteHints].some(pair=>!same(expected,pair))||(!routes.length&&(!monthly||!sectionRoute)))continue;
      const prices=fields.filter(price);
      if(prices.length!==1)continue;
      const explicitDates=dates(fields.filter(s=>!price(s)).join(" "));
      if(!explicitDates||explicitDates.length>2||explicitDates.length===2&&explicitDates[0]>explicitDates[1])continue;
      const months=[...new Set(fields.map(month).filter(Boolean))];
      if(!explicitDates.length&&(!monthly||months.length!==1||!fields.some(x=>/^(?:최저가|lowest fare|from)$/i.test(x))))continue;
      if(explicitDates.length&&months.length&& !months.includes(explicitDates[0].slice(0,7)))continue;
      const period=explicitDates.length?explicitDates.join(" ~ "):months[0]+" (월별 표시 최저가)";
      const trip=fields.find(x=>/^(?:왕복|편도|round[\s-]?trip|one[\s-]?way)$/i.test(x));
      const cabin=fields.find(x=>/^(?:일반석|이코노미|프레스티지|비즈니스|일등석|economy|business|first class)$/i.test(x));
      const updated=fields.find(x=>/^(?:최근\s*)?(?:업데이트|조회|확인|updated|seen)\s*[:：]?\s*(?:\d+\s*(?:초|분|시간|일)\s*전|(?:오늘|어제)(?:\s+\d{1,2}:\d{2})?|\d{4}[-./]\d{1,2}[-./]\d{1,2}(?:\s+\d{1,2}:\d{2})?)$/i.test(x));
      const rowText=[expected.map(x=>x.label).join(" → "),period,prices[0],trip,cabin,updated].filter(Boolean).join(" · ");
      if(!seen.has(rowText)&&sampleLines.length<32){seen.add(rowText);sampleLines.push(rowText);}
      accepted++;
    }
    if(accepted) {
      acceptedSections.add(section);
      for(const n of [...section.querySelectorAll("p,small,[role=note],[class*=notice],[class*=disclaimer]")].slice(0,30))addNotice(n);
    }
  }
  if(!sampleLines.length)return null;
  for(const n of [...main.querySelectorAll("small,[role=note],[class*=fare-notice],[class*=fare-disclaimer]")].slice(0,30)) {
    const owner=n.closest("section");
    if(!owner||acceptedSections.has(owner))addNotice(n);
  }
  const notices=noticeLines.slice(0,8);
  return {title:headings[0],body:["항공사 표시 운임 표본 (최종 결제액·재고 미확인)",...sampleLines,
    ...notices.map(x=>"운임 유의사항: "+x)].join("\n")};
}
export function normalizeComments(rows, declared, more) {
  const unique=new Map();
  for (const r of rows) {
    if (!r.id || /^(?:comment_li_)?0$/.test(r.id)||!r.text || unique.has(r.id)) continue;
    unique.set(r.id,r);
  }
  const comments=[...unique.values()];
  const status=declared===0 && !comments.length&&!more ? "none":
    declared===comments.length&&comments.length&&!more ? "visible-count-matched":
    comments.length||more||declared>0 ? "partial":"unread";
  return {comments, status};
}
export function portableSerp(){
  return new Function("args","const resultUrl="+resultUrl.toString()+";const resultText="+resultText.toString()+
    ";return ("+serp.toString()+")(args);");
}
async function search(page,{provider,scope,query,limit}) {
  const route = buildPortalSearchLinks(query).find(r => r.portal === provider && r.channel === scope);
  if (!route || !["google","naver"].includes(provider)) return {status:"unsupported-route"};
  await page.goto(route.url);
  const inPage=portableSerp();
  await page.waitForFunction(inPage,{provider,ready:true},{timeout:5500}).catch(e=>{
    if(ownershipError(e)||/dialog/i.test(String(e?.name??"")))throw e;
  });
  const view=await page.evaluate(inPage,{provider});
  if (view.url !== await page.url()) return {status:"stale-dom"};
  const url = new URL(view.url);
  if (view.blocked || /\/(?:sorry|captcha)(?:\/|$)/i.test(url.pathname)) return {status:"blocked", reason:"challenge"};
  if (url.hostname !== new URL(route.url).hostname || url.pathname !== new URL(route.url).pathname)
    return {status:"unexpected-route"};
  const actual = inferActualScope(provider,view.url);
  const check = v => verifyAppliedSearch({expectedQuery:query,visibleQuery:v,expectedScope:scope,actualScope:actual}).applied;
  const tabs = {blog:"블로그",cafe:"카페"};
  if (!check(view.query) || !check(url.searchParams.get(provider==="google"?"q":"query")) ||
      (view.tab && tabs[scope] && !view.tab.includes(tabs[scope])))
    return {status:"scope-or-query-unverified",actual_scope:actual};
  const results = resultRows(view.entries,scope,limit);
  return {status:results.length?"applied":view.empty?"empty":"results-unverified",actual_scope:actual,results};
}

function article({ready=false,collect=false,wanted,allowImages=false,requested}) {
  const visible=visibleNode;
  const state={url:location.href,status:"body-unverified",comments_status:"unread",images_status:"unread"};
  let checked=null;
  if(articleGate(document))return ready || {...state,status:"blocked"};
  if(wanted){
    checked=articleDocument(document,wanted);
    if(checked.status!=="verified")
      return ready ? checked.status==="blocked" : {...state,status:checked.status};
  }
  if(checked?.provider==="daum-cafe"){
    const doc=checked.doc;
    const body=doc.querySelector("#bbs_contents #user_contents.board_post.tx-content-container");
    if(!visible(body)||!body.innerText?.trim())return ready?false:state;
    const c=[...document.querySelectorAll("#comment-btn"),...doc.querySelectorAll("#comment-btn")].filter(visible);
    const knownZero=c.length>0&&c.every(e=>/^(?:댓글\s*)?0(?:\s*개)?$/.test(e.innerText?.trim()??""));
    return ready||{...state,status:"body-read",frame_url:checked.frame_url,daum_meta_url:checked.daum_meta_url,
      extraction:"rendered-frame",title:doc.title,body:body.innerText.slice(0,24000),
      comment_count:knownZero?0:null,comments_status:knownZero?"none":"unread"};
  }
  if(checked?.provider==="danawa-product"){
    const name=checked.doc.querySelector(".dnw-pricecompare-info h1");
    const specs=checked.doc.querySelector("#bookmark_product_information");
    if(!visible(name)||!name.innerText?.trim()||!visible(specs)||!specs.innerText?.trim())return ready?false:state;
    return ready||{...state,status:"body-read",extraction:"product-specs-only",
      title:name.innerText.slice(0,300),body:(name.innerText+"\n"+specs.innerText).slice(0,24000)};
  }
  const docs=[checked?.doc??document];
  for (const doc of docs) {
    let node = preferredBody(doc,visible), commerceMain=null;
    const fare=collect&&!checked?officialFareCalendar(doc,requested,visible):null;
    if(fare?.monthlyOnly)return ready||{...state,status:"body-read",title:fare.title,body:fare.body,
      extraction:"rendered-fare-calendar",images_status:"unread"};
    if(collect&&!node){
      const main=checked?null:doc.querySelector("div#main");
      node=[...doc.querySelectorAll("#sct,#sit,#item_list,#item_info,.product-list,.shopList,#container,.product-detail")]
        .find(e=>visible(e)&&e.innerText.trim().length>=50&&
          !(main&&e.id==="container"&&(e.contains(main)||main.contains(e))));
      if(!node&&main){
        commerceMain=publicCommerceMain(main,visible);
        if(commerceMain?.blocked)return ready||{...state,status:"blocked"};
        if(commerceMain)node=main;
      }
    }
    if(!node&&fare)return ready||{...state,status:"body-read",title:fare.title,body:fare.body,
      extraction:"rendered-fare-calendar",images_status:"unread"};
    const media=checked?articleImages(doc,checked.provider):[];
    if(!node){
      if(!allowImages||!media.length)continue;
      return ready || {...state,status:"image-only",frame_url:checked.frame_url,cafe_id:checked.cafe_id,
        canonical:document.querySelector("link[rel=canonical]")?.href,title:doc.title,
        images_status:"present-not-interpreted",image_count:media.length,
        extraction:checked.frame?"rendered-frame":"site-body"};
    }
    const counts=[...doc.querySelectorAll(".gall_comment,.gall_comment_cnt,.button_comment,.comment_count,.u_cbox_count,[data-comment-count]")].filter(visible);
    const declared=counts.map(e=>(e.getAttribute("data-comment-count")??e.textContent).trim().replace(/,/g,""))
      .map(t=>t.match(/^(?:전체\s*)?(?:댓글\s*)?(\d+)(?:개)?$/u)?.[1]).filter(Boolean).map(Number);
    let count=declared.length ? Math.max(...declared) : null;
    // Cafe mounts a zero counter before the async list arrives.
    const cafe=/(^|\.)cafe\.naver\.com$/.test(location.hostname);
    if (cafe && count===0 && ![...doc.querySelectorAll(".CommentBox .no_comment,.CommentBox .nodata")].some(visible)) count=null;
    if (ready) return (!cafe && !(count>0)) || count===0 ||
        !!doc.querySelector(".text_comment,.usertxt,.u_cbox_contents,.cmt_txtbox,.reply_txtbox");
    const containers=[...doc.querySelectorAll(".CommentBox,.comment_box,#comments,.reply_list,.u_cbox,.gall_comment")].filter(visible);
    const collected=containers.flatMap(c=>[...c.querySelectorAll(".text_comment,.usertxt,.u_cbox_contents,.cmt_txtbox,.reply_txtbox")]);
    const candidates=[...new Set(collected)].filter(visible).map(e=>{
      const el=e.closest("li[id],[data-comment-id],.CommentItem");
      const id=el?.getAttribute("data-comment-id")??el?.id??null;
      const outer=el?.parentElement?.closest("li[id],[data-comment-id]");
      let parent=outer?.getAttribute("data-comment-id")??outer?.id??null;
      const thread=el?.closest(".reply_list")?.id.match(/^reply_list_(\d+)$/)?.[1];
      if (thread && el?.id.startsWith("reply_li_")) parent="comment_li_"+thread;
      if (!parent && el?.matches(".CommentItem--reply")) {
        let root=el.previousElementSibling;
        while (root?.matches(".CommentItem--reply")) root=root.previousElementSibling;
        if (root?.matches(".CommentItem[id]")) parent=root.id;
      }
      return {id,parent,text:e.innerText.trim()};
    });
    const images=checked?media:commerceMain?[...new Set(commerceMain.sections.flatMap(e=>[...e.querySelectorAll("img")]))].filter(visible):
      [...node.querySelectorAll("img")].filter(visible);
    const more=new Set(declared).size>1 || containers.some(c=>[...c.querySelectorAll(".paging a,.cmt_paging a,.u_cbox_btn_more,[aria-label*='다음 댓글'],.CommentBox .paginate a")].some(a=>{
      if (!visible(a))return false;
      const dcPage=a.closest(".cmt_paging");
      return !dcPage||Number(a.innerText)>Number(dcPage.querySelector("em")?.innerText);
    }));
    const normalized=normalizeComments(candidates,count,more);
    const commentRows=normalized.comments.slice(0,120);
    const present=new Set(commentRows.map(c=>c.id));
    const missing=new Set(commentRows.map(c=>c.parent).filter(x=>x&&!present.has(x)));
    const links=collect?[...doc.querySelectorAll("a[href]")].filter(a=>visible(a)&&a.origin===location.origin&&
      !a.closest("form,footer,[rel=sponsored],.ad_area,.ad_section,.comment_box,.CommentBox"))
      .map(a=>({url:a.href,title:(a.innerText||a.querySelector("img")?.alt||a.title||"").slice(0,220)}))
      .filter(a=>a.title.trim()).slice(0,180):undefined;
    return {...state,status:"body-read",frame_url:doc===document?null:doc.location.href,
      links,
      canonical:document.querySelector("link[rel=canonical]")?.href,
      extraction:fare?"rendered-fare-calendar":commerceMain?"rendered-main-section":doc!==document?"rendered-frame":node.matches?.(".write_div,.ContentRenderer,.se-main-container,.contents_style,.entry-content,.article-view,#postViewArea")?"site-body":"rendered",
      cafe_id:checked?.cafe_id??null,
      title:commerceMain?.title??doc.querySelector(".title_subject,.title_text,.se-title-text")?.innerText??doc.title,
      body:(fare?[fare.body,commerceMain?.body??node.innerText].join("\n\n"):(commerceMain?.body??node.innerText)).slice(0,24000),
      comments:commentRows.map(x=>x.text),comment_rows:commentRows,
      comment_count:count,comments_status:normalized.comments.length>120||missing.size?"partial":normalized.status,comment_more:more||normalized.comments.length>120,
      missing_comment_parents:missing.size,
      images_status:images.length?"present-not-interpreted":"none-visible", image_count:images.length,
      image_alt:images.map(i=>i.alt.trim()).filter(Boolean).slice(0,15)};
  }
  return ready ? false : state;
}

export function portableArticle() {
  // Only repository-authored functions are serialized; page strings are never executable.
  const helpers=[preferredBody,publicCommerceMain,officialFareCalendar,normalizeComments,articleKey,visibleNode,articleGate,daumCafeDocument,articleDocument,articleImages];
  return new Function("args",helpers.map(f=>f.toString().replace(/^export /,"")).join("\n")+
    "\nreturn ("+article.toString()+")(args);");
}

async function open(page,url,extra=0,collect=false,allowImages=false) {
  if(!resultUrl(url))return {status:"invalid-url"};
  const host=new URL(url).hostname;
  const wanted=articleKey(url);
  if(!wanted&&/^(?:(?:m\.)?(?:blog|cafe)\.naver\.com|(?:gall|m)\.dcinside\.com|cafe\.daum\.net|prod\.danawa\.com)$/.test(host))
    return {status:"identity-unverified"};
  await page.goto(url);
  const inPage=portableArticle(), args={collect,wanted,allowImages,requested:url};
  await page.waitForFunction(inPage,{...args,ready:true},{timeout:4500}).catch(e=>{
    if(ownershipError(e)||/dialog/i.test(String(e?.name??"")+" "+String(e?.message??"")))throw e;
  });
  const result=await page.evaluate(inPage,args);
  if(result.url !== await page.url())return {status:"stale-dom"};
  if(extra && result.status==="body-read"){
    if (wanted && /^(?:dcinside|naver-blog|naver-cafe):/.test(wanted) && articleKey(result.url)===wanted){
      const {expandComments}=await import("./engine_comments.mjs");
      return expandComments(page,result,()=>page.evaluate(inPage,args),extra);
    }
  }
  return result;
}
