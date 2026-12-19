/** Read-only, bounded pagination for already-open public article comments. */
import {articleKey} from "./engine_sites.mjs";
import {randomUUID} from "node:crypto";
const MAX=5;
const COUNT=v=>Number.isInteger(v)&&v>=0?v:null;
const STOP=/user.control|user.takeover|agentDelegatedToUser|handoff|tab is not under/i;
const BLOCK=/captcha|access denied|challenge|sign.?in|로그인|권한/i;
const MARK="data-adaptive-comment-read";

function controlView({mark, previous, mode, frameKey}) {
  const doc=frameKey ? document.querySelector("#cafe_main,#mainFrame")?.contentDocument : document;
  if(!doc || (frameKey && doc.location.href!==frameKey))return mode==="wait" || {changed:true};
  const rootSelectors=".CommentBox,.comment_box,.u_cbox,.gall_comment,#comments";
  const visible=e=>!!e.getClientRects().length&&!e.closest("[hidden],[aria-hidden=true]")&&doc.defaultView.getComputedStyle(e).visibility==="visible";
  const roots=[...doc.querySelectorAll(rootSelectors)].filter(visible);
  const block=[...doc.querySelectorAll(".ArticleError,#captcha,#challenge-running,iframe[src*='recaptcha']")].some(visible);
  if(block)return mode==="wait" || {blocked:true,url:location.href};
  const rows=roots.flatMap(root=>[...root.querySelectorAll(".CommentItem,[id^=comment_li_],[data-comment-id]")])
    .filter(visible);
  const snapshot=[...new Set(rows.map(e=>e.getAttribute("data-comment-id")||e.id).filter(Boolean))].join("|");
  if(mode==="wait")return snapshot!==previous;
  if(!roots.length)return {url:location.href,container:false,snapshot};
  const buttons=[...new Set(roots.flatMap(root=>[...root.querySelectorAll(
    ".u_cbox_btn_more,.u_cbox_reply_btn,.paging a,.paging button,.paginate a,.paginate button,.bottom_paging_box a,button,a[role=button]"
  )]))].filter(visible);
  const nextLabels=/^(?:댓글\s*더보기|더보기|다음(?:\s*(?:댓글|페이지|쪽))?|다음\s*보기|답글\s*(?:\d+\s*개\s*)?(?:보기|더보기|펼치기)|대댓글\s*(?:보기|더보기|펼치기))$/u;
  const candidates=buttons.filter(e=>{
    const text=(e.getAttribute("aria-label")||e.innerText||"").trim().replace(/\s+/g," ");
    const href=e.getAttribute("href");
    if(doc.location.hostname==="gall.dcinside.com" && e.closest(".comment_box .cmt_paging")){
      const cur=Number(e.closest(".cmt_paging").querySelector("em")?.innerText);
      const target=href?.match(/^javascript:viewComments\((\d+),'[DA]',true\);?$/);
      return Number.isSafeInteger(cur) && cur>=1 && text===String(cur+1) && target?.[1]===text;
    }
    if(!nextLabels.test(text)||e.disabled||e.getAttribute("aria-disabled")==="true"||
       e.closest("form, [contenteditable=true], .CommentWriter, .u_cbox_write, .reply_write,.CommentItem .text_comment,.cmt_txtbox,.reply_txtbox,.write_div,.se-main-container,.dory_rolling_btn")||
       e.getAttribute("target")==="_blank"||
       e.matches("[type=submit],[onclick*='login'],[onclick*='write']"))return false;
    if(!href||href==="#"||/^#comments?$/.test(href))return true;
    try {
      const u=new URL(href,doc.location.href),now=new URL(doc.location.href);
      if(u.protocol!=="https:"||u.origin!==now.origin||u.pathname!==now.pathname)return false;
      for(const k of ["id","no","articleid","clubid"])if(u.searchParams.get(k)!==now.searchParams.get(k))return false;
      const remaining=[...u.searchParams.keys()].filter(k=>!now.searchParams.has(k));
      return remaining.every(k=>["page","comment_page","commentPage","cpage"].includes(k))&&
        (remaining.length>0||["page","comment_page","commentPage","cpage"].some(k=>u.searchParams.get(k)!==now.searchParams.get(k)));
    } catch {return false;}
  });
  if(!candidates.length)return {url:location.href,container:true,snapshot,target:false};
  const chosen=candidates[0];
  chosen.setAttribute("data-adaptive-comment-read",mark);
  return {url:location.href,container:true,snapshot,target:true};
}
function validRows(result) {
  return (Array.isArray(result.comment_rows)?result.comment_rows:[]).filter(x=>
    typeof x.id==="string"&&x.id.trim()&&!/^(?:comment_li_)?0$/.test(x.id)&&typeof x.text==="string"&&x.text.trim());
}

/** Collect public comments, never fabricate reply IDs, and preserve original article fields. */
export async function expandComments(page,first,readCurrent,maxExtra=0) {
  if(!Number.isInteger(maxExtra)||maxExtra<0||maxExtra>MAX)throw new TypeError("maxExtra must be 0..5");
  if(!first||typeof readCurrent!=="function")throw new TypeError("first and readCurrent are required");
  const key=articleKey(first.href??first.url), rows=new Map(), unkeyed=new Set();
  let unresolved=false, conflict=false, attempts=0, pages=first.status==="body-read"?1:0;
  let declared=COUNT(first.comment_count),more=Boolean(first.comment_more),current=first;
  const add=result=>{
    let count=0;
    const observed=validRows(result);
    if (Array.isArray(result.comments)&&result.comments.length>observed.length){
      unresolved=true;
      const textIds=new Set(observed.map(x=>x.text));
      for(const text of result.comments)if(typeof text==="string"&&text.trim()&&!textIds.has(text))unkeyed.add(text);
    }
    for(const x of observed) {
      const existing=rows.get(x.id);
      const parent=typeof x.parent==="string"&&x.parent!==x.id?x.parent:null;
      if(existing) {
        if(existing.text!==x.text||(existing.parent&&parent&&existing.parent!==parent))conflict=true;
        if(!existing.parent&&parent)existing.parent=parent;
      } else {
        rows.set(x.id,{id:x.id,parent,text:x.text}); count++;
      }
    }
    return count;
  };
  add(first);
  const finish=stop=>{
    const all=[...rows.values()];
    const missingParents=new Set(all.map(r=>r.parent).filter(id=>id&&!rows.has(id)));
    const missingParent=missingParents.size>0;
    if(stop==="count-verified" && missingParent)stop="parent-unavailable";
    const premature=["blocked","user-control","identity-changed","identity-unverified","read-error","click-error","first-unverified"].includes(stop);
    const complete=declared===all.length&&!more&&!unresolved&&!conflict&&!missingParent&&!premature;
    return {...first,comment_rows:all,comments:[...all.map(r=>r.text),...unkeyed],
      comment_count:declared,comment_more:more,comment_pages:pages,comment_attempts:attempts,comment_stop:stop,
      missing_comment_parents:missingParents.size,
      comments_status:complete?(all.length?"visible-count-matched":"none"):
        all.length||more||declared>0||unresolved?"partial":premature?"unverified":"unread"};
  };
  const errorStop=err=>STOP.test(String(err))?"user-control":BLOCK.test(String(err))?"blocked":null;
  try {if(!key||articleKey(await page.url())!==key)return finish("identity-unverified");}
  catch(e){return finish(errorStop(e)??"identity-unverified");}
  if (first.status!=="body-read")return finish(first.status==="blocked"?"blocked":"first-unverified");
  const frameKey=first.frame_url;
  if(frameKey) {
    const frame=articleKey(frameKey);
    const [kind,club,id]=key.split(":");
    if(!frame || (frame!==key && !(kind==="naver-cafe" && !/^\d+$/.test(club) &&
        first.cafe_id && frame==="naver-cafe:"+first.cafe_id+":"+id)))return finish("identity-unverified");
  }
  if (!more&&declared===rows.size&&!unresolved)return finish("count-verified");
  for(let idx=0;idx<maxExtra;idx++) {
    try {
      if(articleKey(await page.url())!==key)return finish("identity-changed");
      const mark="read-"+randomUUID();
      const view=await page.evaluate(controlView,{mark,mode:"pick",frameKey});
      if(view.blocked)return finish("blocked");
      if(view.changed)return finish("identity-changed");
      if(articleKey(view.url)!==key)return finish("identity-changed");
      if(!view.target){
        // Missing or unsupported control cannot verify exhaustion of pages.
        if(!more&&declared===rows.size&&!unresolved)return finish("count-verified");
        return finish(view.container?"no-verified-control":"container-unverified");
      }
      const selector='css=['+MARK+'="'+mark+'"]';
      attempts++;
      try {await page.click(selector);} catch(e){return finish(errorStop(e)??"click-error");}
      try {await page.waitForFunction(controlView,{previous:view.snapshot,mode:"wait",frameKey},{timeout:2200});}
      catch(e){const stop=errorStop(e);if(stop)return finish(stop);}
      if(articleKey(await page.url())!==key)return finish("identity-changed");
      const next=await readCurrent();
      if(next.status==="blocked")return finish("blocked");
      if(next.status==="user-control")return finish("user-control");
      if(next.status!=="body-read")return finish("read-error");
      if(articleKey(next.href??next.url)!==key || (next.frame_url||null)!==(frameKey||null))return finish("identity-changed");
      more=Boolean(next.comment_more);
      const count=COUNT(next.comment_count);
      if(count!==null&&declared!==null&&count!==declared) conflict=true;
      if(count!==null)declared=count;
      current=next;
      if(!add(current))return finish("unchanged");
      pages++;
      if(!more&&declared===rows.size&&!unresolved&&!conflict)return finish("count-verified");
    } catch(e){return finish(errorStop(e)??"read-error");}
  }
  return finish("budget");
}
