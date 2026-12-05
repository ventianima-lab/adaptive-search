import fs from "node:fs/promises";
import {buildPortalSearchLinks, inferActualScope, naverArticleResults, findNaverCafeReadHref, verifyAppliedSearch} from "../../scripts/korean_portals.mjs";
import {publicResultUrl,articleKey} from "../blind/article_url.mjs";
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
export async function runStage(task,stage,readLinks=new Map(),destination=stage){
  const page=task.page("p1");
  const rows=[];
  const topics=stage==="live" ? JSON.parse((await fs.readFile(new URL("./live-cases.json",import.meta.url),"utf8")).replace(/^\uFEFF/,""))
    : stage==="additional" ? JSON.parse((await fs.readFile(new URL("./additional-cases.json",import.meta.url),"utf8")).replace(/^\uFEFF/,""))
    : stage==="reserve"?cases.slice(4):cases.slice(0,4);
  for(const topic of topics){
    const i=topics.indexOf(topic);
    const order=["google","naver","adaptive"];
    for(const arm of order.slice(i%3).concat(order.slice(0,i%3))){
      let query=topic.query;
      for(let step=0;step<2;step++){
        const portal=arm==="naver"||arm==="adaptive"&&step===1?"naver":"google";
        const channel=portal==="google"?"web":arm==="naver"?"integrated":topic.channel;
        const link=buildPortalSearchLinks(query).find(x=>x.portal===portal&&x.channel===channel);
        try { await page.goto(link.url); } catch(error){
          if(new URL(await page.url()).searchParams.get(portal==="google"?"q":"query")!==query)throw error;
        }
        await page.waitForFunction(portal=>portal==="google"?!!document.querySelector("a h3"):
          !!document.querySelector("#main_pack a[href^=http]"),portal,{timeout:8000}).catch(()=>{});
        const view=await page.evaluate(portal=>{
          const input=document.querySelector(portal==="google"?"textarea[name=q],input[name=q]":"input[name=query],input[placeholder='검색어를 입력해 주세요.']");
          const anchors=portal==="google"?[...document.querySelectorAll("a h3")].filter(h=>!h.closest("#tads,#tadsb,[data-text-ad]")).map(h=>({href:h.closest("a").href,text:h.innerText})):
            [...document.querySelectorAll("#main_pack a[href^=http]")].filter(a=>a.getClientRects().length&&!a.closest(".ad_section,[data-ad-id]")).map(a=>({href:a.href,text:a.innerText||"",profile:!!a.closest("[class*=profile-info],.user_info,.sub_area"),desc:!!a.querySelector(".sds-comps-text-type-body1")}));
          return {query:input?.value,anchors};
        },portal);
        const actual=inferActualScope(portal,await page.url());
        const applied=verifyAppliedSearch({expectedQuery:query,visibleQuery:view.query,expectedScope:channel,actualScope:actual}).applied;
        if(!applied) throw new Error("Unverified search "+topic.id+" "+channel);
        const candidates=["blog","cafe"].includes(channel)?naverArticleResults(view.anchors,channel,10).map(x=>({href:x.url,text:x.title})):view.anchors;
        const seen=new Set(),results=[];
        for(const row of candidates){
          const url=publicResultUrl(row.href);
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
          const key=articleKey(u.href);
          if(!key||seen.has(key))continue;
          seen.add(key);results.push({rank:results.length+1,title:title.slice(0,160),url:u.href});
          if(results.length===10)break;
        }
        for (const result of results) {
          if (!/^(?:m\.)?cafe\.naver\.com$/.test(new URL(result.url).hostname)) continue;
          const href=findNaverCafeReadHref(view.anchors,result.url);
          if(href) readLinks.set([topic.id,arm,result.url].join("|"),href);
        }
        rows.push({case:topic.id,arm,portal,channel,query,verified:applied,results});
        if(step===0){
          let pivot;
          if(arm==="adaptive") for(const r of results){pivot=topic.pivots.find(x=>r.title.includes(x)&&!query.includes(x));if(pivot)break;}
          const base=topic.query.replace(/\s+후기$/u,"");
          const suffix=base!==topic.query && !pivot ? "경험담" : "후기";
          query=[base,pivot,suffix].filter(Boolean).join(" ");
        }
      }
    }
    console.log(topic.id,rows.filter(r=>r.case===topic.id).map(r=>r.results.length));
    await fs.writeFile(destination instanceof URL ? destination : new URL("./"+destination+".json",import.meta.url),JSON.stringify(rows,null,2)+"\n");
  }
}
