import fs from "node:fs/promises";
import {buildPortalSearchLinks} from "../../scripts/korean_portals.mjs";
const w=new URL("../../runs/blind-portals/",import.meta.url);
const t=await taskSpace("Public result referral replay"),p=t.page("p1");
const rows=JSON.parse(await fs.readFile(new URL("referral-opens.json",w),"utf8"));
const data=[],audit=[];
try {
for(const r of rows){
 const link=buildPortalSearchLinks(r.query).find(x=>x.portal===r.portal&&x.channel===r.channel);
 const clean=new URL(r.url);
 let text="",title="",status="link_not_seen";
 try{
  await p.goto(link.url);
  const path=clean.pathname;
  const href=await p.evaluate(path=>[...document.links].find(a=>
     /^(m\.)?cafe\.naver\.com$/.test(a.hostname)&&a.pathname===path&&a.getClientRects().length&&a.innerText.trim())?.href,path);
  if(href){
   // Use only the link actually rendered by the public search page.
   await p.goto(href);
   await p.waitForFunction(()=>[document,document.querySelector("#cafe_main")?.contentDocument].some(d=>d?.querySelector(".se-main-container,.ContentRenderer")),undefined,{timeout:5000}).catch(()=>{});
   const doc=await p.evaluate(()=>{
    const d=[document,document.querySelector("#cafe_main")?.contentDocument].find(x=>x?.querySelector(".se-main-container,.ContentRenderer"));
    return {body:d?.querySelector(".se-main-container,.ContentRenderer")?.innerText||"",title:d?.querySelector(".title_text")?.innerText||""};
   });
   text=doc.body.trim().replace(/https?:\/\/\S+/gu,"[링크]").slice(0,6500);title=doc.title;
   status=text?"body_read":"unread";
  }
 }catch{status="unverified";}
 audit.push({id:r.id,status});
 if(text)data.push({id:r.id,question:r.question,title,body:text});
}
await fs.writeFile(new URL("referral-packet.json",w),JSON.stringify(data,null,2));
await fs.writeFile(new URL("referral-audit.json",w),JSON.stringify(audit,null,2)+"\n");
console.log(audit);

} finally {
  await t.finish({keep:[]});
}
