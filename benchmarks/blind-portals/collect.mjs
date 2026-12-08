import fs from "node:fs/promises";
import {buildPortalSearchLinks, inferActualScope, naverArticleResults, findNaverCafeReadHref, verifyAppliedSearch} from "../../scripts/korean_portals.mjs";
import {publicResultUrl,articleKey} from "../blind/article_url.mjs";
import {isSearchRoute, prospectiveKey, publicArticleUrl, referralKey, resultDestination, secondSearch, writeJson} from "./prospective.mjs";
export const cases = JSON.parse((await fs.readFile(new URL("./cases.json",import.meta.url),"utf8")).replace(/^\uFEFF/,""));
// Keep resource IDs, omit portal referral and impression identifiers from the archive.
export function cleanTransport(url) {
  if (!url.hostname.endsWith(".naver.com")) return;
  for (const key of ["rvid","h","recId","seedMediaId","kinsrch_src","targetKeyword","isHttpsRedirect"]) {
    url.searchParams.delete(key);
  }
  if (url.hostname==="cr3.shopping.naver.com") {
    for (const key of ["t","query","frm"]) url.searchParams.delete(key);
  }
}
function legacyFollowup(topic, arm, results) {
  let pivot;
  if (arm === "adaptive") {
    for (const {title} of results) {
      pivot = topic.pivots.find(term => title.includes(term) && !topic.query.includes(term));
      if (pivot) break;
    }
  }
  const base = topic.query.replace(/\s+후기$/u, "");
  const suffix = base !== topic.query && !pivot ? "경험담" : "후기";
  return [base, pivot, suffix].filter(Boolean).join(" ");
}

function renderedSearch({portal, ready = false}) {
  const visible = el => el && el.getClientRects().length &&
    getComputedStyle(el).visibility === "visible" && !el.closest("[hidden],[aria-hidden=true]");
  const google = portal === "google";
  const input = [...document.querySelectorAll(google ? "textarea[name=q],input[name=q]" :
    "input[name=query],input[placeholder='검색어를 입력해 주세요.']")].find(visible);
  const resultsContainer = document.querySelector(google ? "#search" : "#main_pack");
  const blocked = [...document.querySelectorAll("#captcha,form#captcha-form,iframe[src*='recaptcha'],#challenge-running")]
    .some(visible) || /unusual traffic|비정상적인 트래픽|자동입력 방지|검색 서비스 이용이 제한/u.test(document.body?.innerText ?? "");
  const anchors = google ?
    [...document.querySelectorAll("#search a h3")].filter(h => visible(h) && !h.closest("#tads,#tadsb,[data-text-ad]"))
      .map(h => ({href: h.closest("a").href, text: h.innerText})) :
    [...document.querySelectorAll("#main_pack a[href^=http]")].filter(a => visible(a) && !a.closest(".ad_section,[data-ad-id]"))
      .map(a => ({href: a.href, text: a.innerText || "",
        profile: !!a.closest("[class*=profile-info],.user_info,.sub_area"), desc: !!a.querySelector(".sds-comps-text-type-body1")}));
  const emptyText = /(?:did not match any documents|no results found for|no results found\s*$|검색\s*결과가\s*없(?:습니다|어요)|일치하는\s*검색\s*결과가\s*없)/iu;
  const empty = !anchors.length && [resultsContainer, document.querySelector(google ? "#topstuff" : "#content")]
    .some(el => visible(el) && emptyText.test(el.innerText));
  if (ready) return blocked || !!(input && (anchors.length || empty));
  return {href: location.href, query: input?.value, anchors, empty, blocked};
}

async function collectProspectiveSearch(page, {portal, channel, query}) {
  const link = buildPortalSearchLinks(query).find(x => x.portal === portal && x.channel === channel);
  try {
    await page.goto(link.url);
  } catch {
    return {status: "unverified", verification: "navigation-error"};
  }
  try {
    await page.waitForFunction(renderedSearch, {portal, ready: true}, {timeout: 8000}).catch(() => {});
    const view = await page.evaluate(renderedSearch, {portal});
    if (view.href !== await page.url()) return {status: "unverified", verification: "stale-dom"};
    if (view.blocked || /\/(?:sorry|captcha)(?:\/|$)/i.test(new URL(view.href).pathname)) {
      return {status: "blocked", verification: "challenge"};
    }
    if (!isSearchRoute(portal, view.href)) return {status: "unverified", verification: "unexpected-route"};
    const actual = inferActualScope(portal, view.href);
    const routeQuery = new URL(view.href).searchParams.get(portal === "google" ? "q" : "query");
    if (!verifyAppliedSearch({expectedQuery: query, visibleQuery: routeQuery,
      expectedScope: channel, actualScope: actual}).applied ||
      !verifyAppliedSearch({expectedQuery: query, visibleQuery: view.query,
        expectedScope: channel, actualScope: actual}).applied) {
      return {status: "unverified", verification: "query-or-scope-mismatch"};
    }
    return {status: view.empty ? "empty" : "applied", verification: "rendered-query", view};
  } catch {
    return {status: "unverified", verification: "render-error"};
  }
}

export async function runStage(task,stage,readLinks=new Map(),destination=stage,options={}){
  const page=task.page("p1");
  const rows=[];
  const prospective=stage==="prospective";
  const topics=prospective ? options.topics
    : stage==="live" ? JSON.parse((await fs.readFile(new URL("./live-cases.json",import.meta.url),"utf8")).replace(/^\uFEFF/,""))
    : stage==="additional" ? JSON.parse((await fs.readFile(new URL("./additional-cases.json",import.meta.url),"utf8")).replace(/^\uFEFF/,""))
    : stage==="reserve"?cases.slice(4):cases.slice(0,4);
  for(const topic of topics){
    const i=topics.indexOf(topic);
    const order=["google","naver","adaptive"];
    for(const arm of order.slice(i%3).concat(order.slice(0,i%3))){
      let query=topic.query;
      let next;
      for(let step=0;step<2;step++){
        const portal=next?.portal ?? (arm==="naver"||arm==="adaptive"&&step===1?"naver":"google");
        const channel=next?.channel ?? (portal==="google"?"web":arm==="naver"?"integrated":topic.channel);
        let view, status, verification;
        if (prospective) {
          ({view, status, verification} = await collectProspectiveSearch(page, {portal, channel, query}));
        } else {
        const link=buildPortalSearchLinks(query).find(x=>x.portal===portal&&x.channel===channel);
        try { await page.goto(link.url); } catch(error){
          if(new URL(await page.url()).searchParams.get(portal==="google"?"q":"query")!==query)throw error;
        }
        await page.waitForFunction(portal=>portal==="google"?!!document.querySelector("a h3"):
          !!document.querySelector("#main_pack a[href^=http]"),portal,{timeout:8000}).catch(()=>{});
        view=await page.evaluate(portal=>{
          const input=document.querySelector(portal==="google"?"textarea[name=q],input[name=q]":"input[name=query],input[placeholder='검색어를 입력해 주세요.']");
          const anchors=portal==="google"?[...document.querySelectorAll("a h3")].filter(h=>!h.closest("#tads,#tadsb,[data-text-ad]")).map(h=>({href:h.closest("a").href,text:h.innerText})):
            [...document.querySelectorAll("#main_pack a[href^=http]")].filter(a=>a.getClientRects().length&&!a.closest(".ad_section,[data-ad-id]")).map(a=>({href:a.href,text:a.innerText||"",profile:!!a.closest("[class*=profile-info],.user_info,.sub_area"),desc:!!a.querySelector(".sds-comps-text-type-body1")}));
          return {query:input?.value,anchors};
        },portal);
        const actual=inferActualScope(portal,await page.url());
        const applied=verifyAppliedSearch({expectedQuery:query,visibleQuery:view.query,expectedScope:channel,actualScope:actual}).applied;
        if(!applied) throw new Error("Unverified search "+topic.id+" "+channel);
        }
        const anchors = view?.anchors ?? [];
        const candidates=["blog","cafe"].includes(channel)?naverArticleResults(anchors,channel,10).map(x=>({href:x.url,text:x.title})):anchors;
        const observed = new Map();
        if (prospective) {
          for (const anchor of anchors) {
            if (anchor.profile || anchor.desc) continue;
            const target = resultDestination(anchor.href);
            const key = target && prospectiveKey(target);
            if (key && !observed.has(key)) observed.set(key, anchor.href);
          }
        }
        const seen=new Set(),results=[];
        for(const row of candidates){
          const target = prospective ? resultDestination(row.href) : row.href;
          const url=prospective ? publicArticleUrl(target) : publicResultUrl(target);
          if(!url||row.profile||row.desc)continue;
          const u=new URL(url);
          if(/(?:^|\.)(?:ader|adcr|nid|search|m\.search|m\.pay)\.naver\.com$/.test(u.hostname))continue;
          let title=row.text.replace(/새\s*창\s*열림/g,"").trim();
          if(channel==="integrated"){
            const lines=title.split(/\n/).map(s=>s.trim()).filter(s=>s.length>=5&&!/^(?:네이버 (?:블로그|카페)|\d+[일주년월분시간]+ 전)$/.test(s));
            title=lines.find(s=>s.length>=9)||lines[0]||"";
          }
          if(title.length<3||/^(?:\d+|\d{4}[.\-\d\s]+)$/.test(title))continue;
          if(/(?:^|\.)cafe\.naver\.com$/.test(u.hostname))u.searchParams.delete("art");
          cleanTransport(u);
          const key=prospective ? prospectiveKey(u.href) : articleKey(u.href);
          if(!key||seen.has(key))continue;
          seen.add(key);results.push({rank:results.length+1,title:title.slice(0,160),url:u.href});
          if (prospective) {
            const cafeHref = findNaverCafeReadHref(anchors, u.href);
            const href = cafeHref ?? (["blog", "cafe"].includes(channel) ? observed.get(key) : row.href);
            if (href) readLinks.set(referralKey(topic.id, arm, step, u.href), href);
          }
          if(results.length===10)break;
        }
        for (const result of results) {
          if (prospective) break;
          if (!/^(?:m\.)?cafe\.naver\.com$/.test(new URL(result.url).hostname)) continue;
          const href=findNaverCafeReadHref(view.anchors,result.url);
          if(href) readLinks.set([topic.id,arm,result.url].join("|"),href);
        }
        if (prospective && status === "applied" && !results.length) {
          status = "unverified";
          verification = "no-extractable-results";
        }
        const record = {case:topic.id,arm,portal,channel,query,
          verified:!prospective || ["applied", "empty"].includes(status), results};
        if (prospective) Object.assign(record, {step, status, verification, decision:next?.decision ?? "first"});
        rows.push(record);
        if(step===0){
          if (prospective) next = secondSearch(topic, arm, record, legacyFollowup, options.planner);
          query = next?.query ?? legacyFollowup(topic,arm,results);
        }
      }
    }
    console.log(topic.id,rows.filter(r=>r.case===topic.id).map(r=>r.results.length));
    if (!prospective) await writeJson(destination instanceof URL ? destination : new URL("./"+destination+".json",import.meta.url), rows);
  }
  if (prospective) await writeJson(destination, rows);
}
