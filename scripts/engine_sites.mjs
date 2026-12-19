/** Public normal-browser board search and bounded post image capture. No credentials or OCR. */
import {lstat, readdir, writeFile} from "node:fs/promises";
import {randomUUID} from "node:crypto";
import {isAbsolute, join} from "node:path";

const DC="https://gall.dcinside.com";
const NAVER="https://cafe.naver.com";
const CAFE="ARTICLE_COMMENT";
const tidy = s => String(s??"").trim().replace(/\s+/g," ");
const scopes = {dcinside:/^[a-z][a-z0-9_]{0,49}$/i, "naver-cafe":/^[1-9]\d{0,11}$/};
const MAX=30;

export function boardRoute(provider, scope, query, mode=CAFE) {
  scope=String(scope);
  query=tidy(query);
  if (!Object.hasOwn(scopes,provider)||!scopes[provider].test(scope)||!query||query.length>200)
    throw new TypeError("Invalid public board scope or query");
  if (provider==="naver-cafe" && ![CAFE,"COMMENT","SUBJECT"].includes(mode))
    throw new TypeError("Invalid cafe search mode");
  const u=provider==="dcinside"?new URL("/mgallery/board/lists/",DC):
    new URL("/f-e/cafes/"+scope+"/menus/0",NAVER);
  u.search=new URLSearchParams(provider==="dcinside"
    ? {id:scope,s_type:"search_subject_memo",s_keyword:query}
    : {viewType:"L",ta:mode,page:"1",q:query});
  return u;
}

/** Compare public article identity, never only the post number. */
export function articleKey(raw) {
  try {
    const u=new URL(raw);
    if (u.protocol!=="https:"||u.username||u.password||u.port) return null;
    const one=name=>u.searchParams.getAll(name).length===1?u.searchParams.get(name):null;
    if (u.origin==="https://gall.dcinside.com" && /^\/(?:mgallery\/|mini\/)?board\/view\/?$/.test(u.pathname)) {
      const id=one("id"), n=one("no");
      if (/^[a-z][a-z0-9_]{0,49}$/i.test(id??"") && /^\d+$/.test(n??"")) return "dcinside:"+id+":"+n;
    }
    if (u.origin==="https://m.dcinside.com") {
      const m=/^\/board\/([A-Za-z][A-Za-z0-9_]{0,49})\/(\d+)\/?$/.exec(u.pathname);
      if (m) return "dcinside:"+m[1]+":"+m[2];
    }
    if (["https://cafe.naver.com","https://m.cafe.naver.com"].includes(u.origin)) {
      const m=/^\/(?:f-e\/|ca-fe\/(?:web\/)?)?cafes\/([1-9]\d{0,11})\/articles\/(\d+)\/?$/.exec(u.pathname);
      if (m) return "naver-cafe:"+m[1]+":"+m[2];
      const slug=/^\/([a-zA-Z][\w-]*)\/(\d+)\/?$/.exec(u.pathname);
      if(slug)return "naver-cafe:"+slug[1]+":"+slug[2];
      if (/^\/ArticleRead\.(?:nhn|naver)$/i.test(u.pathname)) {
        const id=one("clubid"), no=one("articleid");
        if (/^[1-9]\d{0,11}$/.test(id??"")&&/^\d+$/.test(no??"")) return "naver-cafe:"+id+":"+no;
      }
    }
    if (u.origin==="https://cafe.daum.net"){
      const path=/^\/([\w.-]+)\/([\w.-]+)\/(\d+)\/?$/.exec(u.pathname);
      if(path)return "daum-cafe:"+path.slice(1).join(":");
    }
    if (u.origin==="https://prod.danawa.com"&&/^\/info\/?$/.test(u.pathname)&&/^\d+$/.test(one("pcode")??""))
      return "danawa-product:"+one("pcode");
    if (["https://blog.naver.com","https://m.blog.naver.com"].includes(u.origin)){
      const path=/^\/([\w.-]+)\/(\d+)\/?$/.exec(u.pathname);
      if(path)return "naver-blog:"+path[1]+":"+path[2];
      if(/^\/PostView\.(?:nhn|naver)$/i.test(u.pathname)){
        const id=one("blogId"), no=one("logNo");
        if(/^[\w.-]+$/.test(id??"")&&/^\d+$/.test(no??""))return "naver-blog:"+id+":"+no;
      }
    }
    return null;
  } catch { return null; }
}

export function reduceBoard(provider,scope,query,expected,view,limit) {
  const state=(status,verified=false)=>({status,actual_scope:verified?scope:null,results:[]});
  if (view.blocked) return state("blocked");
  let u;
  try {u=new URL(view.url);} catch {return state("unverified");}
  const dc=provider==="dcinside";
  const sameRoute=u.origin===expected.origin&&u.pathname.replace(/\/$/,"")===expected.pathname.replace(/\/$/,"");
  const routeQuery=u.searchParams.get(dc?"s_keyword":"q");
  const expectedMode=dc?"search_subject_memo":expected.searchParams.get("ta");
  if (!sameRoute||tidy(routeQuery)!==query||tidy(view.visibleQuery)!==query||
      (dc&&u.searchParams.get("id")!==scope)||u.searchParams.get(dc?"s_type":"ta")!==expectedMode||
      view.mode!==expectedMode) return state("unverified");
  const results=[],seen=new Set();
  for (const r of view.rows??[]) {
    const key=articleKey(r.href), title=tidy(r.title);
    if (!key||!key.startsWith(provider+":"+scope+":")||!title||seen.has(key)||r.notice) continue;
    const [,id,n]=key.split(":");
    const url=dc?DC+"/mgallery/board/view/?id="+id+"&no="+n:NAVER+"/f-e/cafes/"+id+"/articles/"+n;
    results.push({rank:results.length+1,url,title:title.slice(0,250),snippet:tidy(r.snippet).slice(0,400),
      ...(r.href!==url?{read_url:r.href}:{})});
    seen.add(key);
    if (results.length>=limit) break;
  }
  return results.length?{...state("applied",true),results}:state(view.empty?"empty":"unverified",true);
}

function boardView({provider,ready=false}) {
  const dc=provider==="dcinside";
  const visible=e=>!!e?.getClientRects().length&&!e.closest("[hidden],[aria-hidden=true]")&&getComputedStyle(e).visibility==="visible";
  const text=document.body?.innerText??"";
  const blocked=/^(?:Access Denied|Forbidden|로그인)/i.test(document.title)||
    /카페 멤버만 볼 수|접근 권한이 없습니다|비정상적인 트래픽|자동입력 방지/.test(text)||
    [...document.querySelectorAll("#captcha,#challenge-running,iframe[src*='recaptcha']")].some(visible)||
    /(?:nid\.naver\.com|login\.dcinside\.com)$/.test(location.hostname);
  const input=[...document.querySelectorAll(dc?"input[name=search_keyword],input[name=s_keyword],#search_keyword":
    ".SearchBox input.input_text,.SearchBoxLayout input, input[type=search], input[name=q]")].find(e=>visible(e)&&e.value);
  const control=dc?document.querySelector("select[name=s_type],#search_type"):
    [...document.querySelectorAll(".FormSelectBox.target .FormSelectButton button,.SearchBoxLayout [aria-selected=true],.SearchBoxLayout .select_list .selected,.SearchBoxLayout .selectbox_button")].find(visible);
  const modeText=(control?.innerText??"").trim();
  const dcText=document.querySelector("#search_type_txt")?.innerText?.trim();
  const mode=dc?(control?.value==="search_subject_memo"&&/^제목\s*\+\s*내용$/.test(dcText||modeText)?"search_subject_memo":null):
    (/^댓글\s*내용$/.test(modeText)?"COMMENT":/^제목만$/.test(modeText)?"SUBJECT":
      /^(?:게시)?글\s*\+\s*댓글$|^제목\s*\+\s*내용\s*\+\s*댓글$/.test(modeText)?"ARTICLE_COMMENT":null);
  const anchors=[...document.querySelectorAll(dc?".gall_list .gall_tit a[href*='/board/view']":
    "a.article[href*='/articles/'][href*='inCafeSearch=true']")].filter(visible);
  const empty=/검색\s*결과가\s*없|검색된\s*게시글이\s*없|등록된 게시글이 없습니다/.test(text);
  if(ready) return blocked||!!(input&&(anchors.length||empty));
  const rows=anchors.slice(0,100).map(a=>{
    const row=a.closest("tr, li");
    return {href:a.href,title:a.innerText,
      snippet:row?.querySelector(".search_snippet,.search_detail,.article_summary,.dsc_txt,.snippet")?.innerText??"",
      notice:!!row?.querySelector(".gall_num")?.innerText.match(/공지|설문|AD/)};
  });
  return {url:location.href,visibleQuery:input?.value,mode,rows,empty,blocked};
}

export async function searchBoard(page,{provider,scope,query,limit=10,mode}) {
  if (!Number.isSafeInteger(limit)||limit<1||limit>MAX) throw new TypeError("Invalid result limit");
  query=tidy(query); scope=String(scope);
  const expected=boardRoute(provider,scope,query,mode);
  try {
    await page.goto(expected.href);
    await page.waitForFunction(boardView,{provider,ready:true},{timeout:6000}).catch(()=>{});
    const view=await page.evaluate(boardView,{provider});
    if(view.url!==await page.url())return {status:"unverified",actual_scope:null,results:[]};
    return {...reduceBoard(provider,scope,query,expected,view,limit),actual_mode:view.mode};
  } catch {
    return {status:"unverified",actual_scope:null,results:[]};
  }
}

export function visibleNode(e) {
  return !!e?.getClientRects().length &&
    e.ownerDocument?.defaultView?.getComputedStyle(e).visibility==="visible" &&
    !e.closest("[hidden],[aria-hidden=true]");
}

export function articleGate(doc) {
  const u=doc.location;
  const present=e=>visibleNode(e)&&Array.from(e.getClientRects()).some(r=>r.width>0&&r.height>0);
  const gateText=/로그인이 필요|로그인 후 (?:이용|열람)|카페 멤버만 볼 수|접근 권한이 없습니다|삭제된 게시|비공개 게시|비정상적인 트래픽|자동입력 방지|access denied|sign[ -]?in required/i;
  const formGate=[...doc.querySelectorAll("form[action*='login' i],form[action*='signin' i]")]
    .some(f=>(present(f)&&gateText.test(f.innerText??""))||
      [...f.querySelectorAll("input[type=password],input[type=submit],input[autocomplete=username],button[type=submit]")]
        .some(present));
  const dialogGate=[...doc.querySelectorAll("[role=dialog],[aria-modal=true],.login_required")]
    .some(e=>present(e)&&gateText.test(e.innerText??""));
  return /^(?:nid\.naver\.com|login\.dcinside\.com)$/.test(u?.hostname??"") ||
    /^(?:401\b|403\b|404\b|429\b|Forbidden|Access denied|로그인(?:이 필요|\s*[-|:]|$)|접근 권한|멤버만 볼 수|비공개 게시|삭제된 게시|Not found|홈페이지 시스템 점검|서비스 점검)/i.test(doc.title??"") ||
    [...doc.querySelectorAll(".ArticleError,.article_error,.error_content,#challenge-running,#captcha,form#captcha-form,iframe[src*='recaptcha'],iframe[src*='hcaptcha']")].some(present) ||
    formGate || dialogGate ||
    (!doc.querySelector(".write_div,.ContentRenderer,.se-main-container,#postViewArea") &&
      /^(?:게시글을 보려면 로그인|카페 멤버만 볼 수|비정상적인 트래픽|접근 권한이 없습니다|자동입력 방지)/.test((doc.body?.innerText??"").trim()));
}

export function daumCafeDocument(doc,wanted){
  const frame=doc.querySelector("iframe#down");
  if(!visibleNode(frame))return {status:"frame-identity-unverified"};
  let content;
  try{content=frame.contentDocument;}catch{}
  if(!content)return {status:"frame-identity-unverified"};
  if(articleGate(content))return {status:"blocked"};
  const keys=raw=>{
    try{
      const u=new URL(raw);
      if(u.origin!==doc.location.origin||u.username||u.password||u.pathname!=="/_c21_/bbs_read")return null;
      const one=k=>u.searchParams.getAll(k).length===1?u.searchParams.get(k):null;
      const group=one("grpid"), board=one("fldid"), post=one("datanum");
      return /^[\w-]+$/.test(group??"")&&/^[\w.-]+$/.test(board??"")&&/^\d+$/.test(post??"")?[group,board,post]:null;
    }catch{return null;}
  };
  const frameKeys=keys(content.location.href);
  const tags=[...doc.querySelectorAll("meta[property='og:url']")];
  const [, ,board,post]=wanted.split(":");
  if(!frameKeys||frameKeys[1]!==board||frameKeys[2]!==post||!tags.length||
    tags.some(tag=>keys(tag.content)?.join(":")!==frameKeys.join(":")))
    return {status:"frame-identity-unverified"};
  const params=new URLSearchParams({grpid:frameKeys[0],fldid:board,datanum:post});
  const confirmed=doc.location.origin+"/_c21_/bbs_read?"+params;
  return {status:"verified",doc:content,frame,frame_url:confirmed,daum_meta_url:confirmed,provider:"daum-cafe"};
}

/** Resolve the exact article frame before touching its contents; the frame is
 * not an independent source of the numeric ID used to validate that frame. */
export function articleDocument(doc,wanted) {
  if(articleGate(doc))return {status:"blocked"};
  if(!wanted||articleKey(doc.location.href)!==wanted)return {status:"identity-unverified"};
  const [provider,owner,post]=wanted.split(":");
  if(provider==="daum-cafe")return daumCafeDocument(doc,wanted);
  if(provider==="danawa-product")return {status:"verified",doc,frame:null,frame_url:null,provider};
  const numeric=provider==="naver-cafe"&&/^\d+$/.test(owner);
  const state={status:"verified",doc,frame:null,frame_url:null,cafe_id:numeric?owner:null,provider};
  const metadata=d=>Array.from(d.querySelectorAll("link[rel=canonical],meta[property='og:url']"),
    e=>articleKey(e.href||e.content)).filter(Boolean);
  const aliases=new Set([wanted]);
  const ids=new Set();
  for(const k of metadata(doc)){
    if(k===wanted)continue;
    const [kind,id,number]=k.split(":");
    if(numeric||kind!=="naver-cafe"||provider!==kind||!/^\d+$/.test(id)||number!==post)
      return {status:"identity-unverified"};
    ids.add(id);
  }
  if(provider==="naver-cafe"){
    // Only verified navigation in the outer cafe document may corroborate a
    // slug/number mapping. Neither iframe metadata nor arbitrary links count.
    for(const a of doc.querySelectorAll("#cafe-menu a[href],#cafe-info a[href],.CafeHeader a[href],#cafeHead a[href],#cafe_gnb a[href],#special-menu .special-menu a.link_special")){
      if(!visibleNode(a))continue;
      let href;
      try {href=new URL(a.href);} catch {continue;}
      if(href.origin!==doc.location.origin||href.username||href.password)continue;
      const regular=href.pathname.match(/^\/(?:f-e\/|ca-fe\/(?:web\/)?)?cafes\/([1-9]\d{0,11})(?:\/menus\/\d+)?\/?$/)?.[1];
      const popular=a.closest("#special-menu .special-menu")&&
        href.pathname.match(/^\/f-e\/cafes\/([1-9]\d{0,11})\/popular\/?$/)?.[1];
      const id=regular||popular;
      if(id)ids.add(id);
    }
  }
  if(ids.size>1||(numeric&&ids.size&&!ids.has(owner)))return {status:"identity-unverified"};
  if(ids.size===1){
    state.cafe_id=[...ids][0];
    aliases.add("naver-cafe:"+state.cafe_id+":"+post);
  }
  if(provider==="dcinside")return state;
  const frame=doc.querySelector(provider==="naver-cafe"?"#cafe_main":"#mainFrame");
  if(!frame||!visibleNode(frame))return state;
  let content;
  try{content=frame.contentDocument;}catch{}
  if(!content)return {status:"frame-identity-unverified"};
  if(articleGate(content))return {status:"blocked"};
  const frameKey=articleKey(content.location.href);
  if(frameKey!==wanted){
    if(provider!=="naver-cafe"||numeric||!frameKey)return {status:"frame-identity-unverified"};
    const cafe=[...ids][0];
    if(ids.size!==1||frameKey!=="naver-cafe:"+cafe+":"+post)return {status:"frame-identity-unverified"};
    state.cafe_id=cafe;
    aliases.add(frameKey);
  }
  if(metadata(content).some(k=>!aliases.has(k)))return {status:"frame-identity-unverified"};
  return {...state,doc:content,frame,frame_url:content.location.href};
}

export function articleImages(doc,provider) {
  if(!["dcinside","naver-cafe","naver-blog"].includes(provider))return [];
  const selector=provider==="dcinside"?".write_div":
    provider==="naver-cafe"?".ContentRenderer,.se-main-container,.ArticleContentBox .article_view":
    "#postViewArea,.se-main-container,.se_component_wrap,.post-view,.post_article";
  const roots=[...doc.querySelectorAll(selector)].filter(visibleNode);
  return [...new Set(roots.flatMap(root=>[...root.querySelectorAll("img")]))].filter(e=>{
    const r=e.getBoundingClientRect();
    const hint=[e.alt,e.className,e.getAttribute("src"),e.getAttribute("data-src")].join(" ");
    return visibleNode(e)&&
      !e.closest("button,a[role=button],[role=dialog],[aria-modal=true],.CommentBox,.comment_box,.u_cbox,[class*=advertisement]") &&
      !/\b(?:emoticon|icon|profile|avatar|advertisement|banner|tracking|sticker)\b/i.test(hint)&&
      (r.width>=56&&r.height>=38||!!e.getAttribute("data-src")||e.loading==="lazy");
  });
}

function dcSafeInterior(img,doc,r,visible){
  const wrap=img.closest(".write_div .imgwrap");
  if(!wrap)return {candidates:[visible],masks:[],blockers:[],clear:()=>false};
  const masks=[];
  const sequenceSelector="button.btn.sp_btnimg.sunseon";
  const intersects=b=>b.right>visible.left&&b.left<visible.right&&b.bottom>visible.top&&b.top<visible.bottom;
  const pointInside=b=>[(Math.max(b.left,visible.left)+Math.min(b.right,visible.right))/2,
                        (Math.max(b.top,visible.top)+Math.min(b.bottom,visible.bottom))/2];
  const directlyBelow=(badge,x,y)=>{
    const stack=doc.elementsFromPoint?.(x,y)??[];
    let i=0;
    while(i<stack.length&&(stack[i]===badge||badge.contains(stack[i])))i++;
    return i>0&&stack[i]===img;
  };
  for(const badge of wrap.querySelectorAll("span.num.img,button.btn_imgcmtopen,"+sequenceSelector)){
    if(!visibleNode(badge)||badge.closest(".write_div .imgwrap")!==wrap)continue;
    const b=badge.getBoundingClientRect();
    if(!intersects(b))continue;
    const sequence=badge.matches(sequenceSelector);
    const upper=sequence||badge.matches("span.num.img");
    if(sequence&&(!img.parentElement||badge.parentElement!==img.parentElement))return null;
    const wh=sequence?[114,28]:upper?[26,26]:[92,28];
    const atEdge=upper?b.top-r.top<=(sequence?Math.min(45,r.height*0.12):16):r.bottom-b.bottom<=16;
    if(!atEdge||r.right-b.right>16||b.left<r.left||b.top<r.top||b.right>r.right||b.bottom>r.bottom||
      b.width<=0||b.height<=0||b.width>Math.min(wh[0],r.width*0.15)||b.height>Math.min(wh[1],r.height*0.10)||
      !directlyBelow(badge,...pointInside(b)))
      return null;
    masks.push({badge,b,upper});
  }
  // Detect nearby unknown controls even if they sit between the five sample
  // points. They cannot create a crop; an existing candidate must exclude them.
  const blockers=[];
  for(const el of wrap.querySelectorAll("button,span")){
    if(!visibleNode(el)||el.closest(".write_div .imgwrap")!==wrap||
       masks.some(m=>m.badge===el||m.badge.contains(el)))continue;
    const b=el.getBoundingClientRect();
    if(!intersects(b))continue;
    const hit=doc.elementFromPoint(...pointInside(b));
    if(hit===el||el.contains(hit))blockers.push(b);
  }
  if(!masks.length)return {candidates:[visible],masks:[],blockers,clear:()=>false};
  const top=Math.max(visible.top,...masks.filter(m=>m.upper).map(m=>m.b.bottom+2));
  const bottom=Math.min(visible.bottom,...masks.filter(m=>!m.upper).map(m=>m.b.top-2));
  const right=Math.min(visible.right,...masks.map(m=>m.b.left-2));
  const candidates=[
    {left:visible.left,top,right:visible.right,bottom,width:visible.width,height:bottom-top},
    {left:visible.left,top:visible.top,right,bottom:visible.bottom,width:right-visible.left,height:visible.height},
  ].filter(b=>b.width>=56&&b.height>=38&&b.width*b.height>=visible.width*visible.height*0.65);
  if(!candidates.length)return null;
  candidates.sort((a,b)=>b.width*b.height-a.width*a.height);
  return {candidates,blockers,masks:masks.map(({b})=>[b.left,b.top,b.right,b.bottom]),
    clear:(x,y)=>masks.some(({badge,b})=>x>=b.left&&x<b.right&&y>=b.top&&y<b.bottom&&directlyBelow(badge,x,y))};
}

function dcVisibleBounds(r,win,doc,frame,fx,fy){
  const viewport=(w,d)=>{
    const vw=w.visualViewport;
    const left=Number.isFinite(vw?.offsetLeft)?Math.max(0,vw.offsetLeft):0;
    const top=Number.isFinite(vw?.offsetTop)?Math.max(0,vw.offsetTop):0;
    return {left,top,
      right:Math.min(w.innerWidth,d.documentElement?.clientWidth||w.innerWidth,Number.isFinite(vw?.width)?left+vw.width:Infinity),
      bottom:Math.min(w.innerHeight,d.documentElement?.clientHeight||w.innerHeight,Number.isFinite(vw?.height)?top+vw.height:Infinity)};
  };
  const outer=viewport(window,document),inner=frame?viewport(win,doc):outer;
  const width=frame?Math.min(inner.right,frame.clientWidth,outer.right-fx):outer.right;
  const height=frame?Math.min(inner.bottom,frame.clientHeight,outer.bottom-fy):outer.bottom;
  const minX=frame?Math.max(inner.left,outer.left-fx):outer.left;
  const minY=frame?Math.max(inner.top,outer.top-fy):outer.top;
  if(![width,height].every(Number.isFinite)||width<=minX||height<=minY)return null;
  const left=Math.max(r.left,minX),right=Math.min(r.right,width),top=Math.max(r.top,minY),bottom=Math.min(r.bottom,height);
  const w=right-left,h=bottom-top;
  // Reject slivers even on a very large source. Measure area against the
  // source's maximum possible visible intersection, not its off-screen pixels.
  const maximum=Math.min(r.width,width-minX)*Math.min(r.height,height-minY);
  if(w<56||h<38||w>4096||h>8192||w*h<0.65*maximum)return null;
  return {left,right,top,bottom,width:w,height:h};
}

function imageView({wanted,expectedFrame,index,scroll=false,cropSession,release=false}) {
  const top=articleKey(location.href);
  // An evaluator-only property holds opaque DOM object identity and source in
  // the document. Return neither image URLs nor frame URLs from crop receipts.
  if(release) {
    if(cropSession)delete document[cropSession];
    return {status:"released"};
  }
  const target=articleDocument(document,wanted);
  if(target.status!=="verified")return {status:target.status,top};
  const {doc,frame,provider}=target, frameUrl=target.frame_url;
  if(expectedFrame!==undefined && (frameUrl?articleKey(frameUrl):null)!==expectedFrame)
    return {status:"frame-identity-unverified",top};
  const imgs=articleImages(doc,provider);
  if(index===undefined){
    if(cropSession&&imgs.length)Object.defineProperty(document,cropSession,{value:new Map(),configurable:true});
    return {status:"listed",top,count:imgs.length};
  }
  const img=imgs[index];
  if(!img)return {status:"not-found",top};
  if(scroll){img.scrollIntoView({block:"center",inline:"nearest"});return {status:"scrolled",top};}
  const r=img.getBoundingClientRect(), f=frame?.getBoundingClientRect();
  const fx=f?f.left+(frame.clientLeft||0):0, fy=f?f.top+(frame.clientTop||0):0;
  const vx=r.left+fx, vy=r.top+fy, x=vx+window.scrollX, y=vy+window.scrollY;
  const win=doc.defaultView;
  const unobscured=(el,dr,px,py)=> {
    const hit=dr.elementFromPoint(px,py);
    return hit===el || !!el.contains(hit);
  };
  const dc=provider==="dcinside";
  if(!img.complete||img.naturalWidth<56||img.naturalHeight<38||r.width<56||r.height<38||
      win.getComputedStyle(img).visibility!=="visible"||(!dc&&(x<0||y<0||r.width>4096||r.height>8192))||
      ![x,y,r.width,r.height].every(Number.isFinite))
    return {status:"load-unverified",top};
  if(!dc&&f&&(r.left<0||r.top<0||r.right>frame.clientWidth||r.bottom>frame.clientHeight))
    return {status:"image-clipped",top};
  const visible=dc?dcVisibleBounds(r,win,doc,frame,fx,fy):r;
  if(!visible)return {status:"image-clipped",top};
  const points=[[0.5,0.5],[0.03,0.03],[0.97,0.03],[0.03,0.97],[0.97,0.97]];
  const allowed=dc?dcSafeInterior(img,doc,r,visible):{candidates:[r],masks:[],clear:()=>false};
  if(!allowed)return {status:"image-obscured",top};
  const sample=b=>points.map(([px,py])=>[b.left+b.width*px,b.top+b.height*py]);
  const blockers=[...(allowed.blockers??[])];
  const clearAt=([sx,sy],known)=>{
    if(frame&&!unobscured(frame,document,sx+fx,sy+fy))return false;
    const hit=doc.elementFromPoint(sx,sy);
    if(hit===img||img.contains(hit)||(known&&allowed.clear(sx,sy)))return true;
    const rect=hit?.getBoundingClientRect?.();
    if(rect&&[rect.left,rect.top,rect.right,rect.bottom].every(Number.isFinite)&&
       rect.right>rect.left&&rect.bottom>rect.top&&sx>=rect.left&&sx<rect.right&&sy>=rect.top&&sy<rect.bottom)
      blockers.push(rect);
    else blockers.push(null);
    return false;
  };
  const outside=(b,obstacle)=>obstacle&&
    (obstacle.right<=b.left||obstacle.left>=b.right||obstacle.bottom<=b.top||obstacle.top>=b.bottom);
  if(dc)for(const xy of sample(visible))clearAt(xy,true);
  // Try only the previously measured candidate rectangles. An obstacle is
  // never whitelisted; every known blocker must lie wholly outside the saved
  // crop, whose five points must all still hit the same image.
  const b=allowed.candidates.find(b=>blockers.every(o=>outside(b,o))&&sample(b).every(xy=>clearAt(xy,false)));
  if(!b)return {status:"image-obscured",top};
  const cx=b.left+fx+window.scrollX,cy=b.top+fy+window.scrollY;
  if(cx<0||cy<0||![cx,cy].every(Number.isFinite))return {status:"image-clipped",top};
  if(cropSession){
    const source=img.currentSrc||img.src||"";
    if(!source)return {status:"load-unverified",top};
    const identity={img,doc,frame,topURL:location.href,frameUrl,source,width:img.naturalWidth,height:img.naturalHeight};
    const states=document[cropSession];
    if(!states)return {status:"image-identity-unverified",top};
    const previous=states.get(index);
    if(previous&&Object.keys(identity).some(k=>identity[k]!==previous[k]))
      return {status:"image-identity-changed",top};
    if(!previous)states.set(index,identity);
  }
  const partial=b.width!==r.width||b.height!==r.height;
  return {status:"loaded",top,partial,layout:[x,y,r.width,r.height,visible.left,visible.top,visible.right,visible.bottom,allowed.masks,
    blockers.map(o=>o&&[o.left,o.top,o.right,o.bottom])],
    clip:{x:cx,y:cy,width:b.width,height:b.height,scale:1}};
}

function portableImages(ready=false){
  const helpers=[articleKey,visibleNode,articleGate,daumCafeDocument,articleDocument,articleImages,dcSafeInterior,dcVisibleBounds];
  return new Function("args",helpers.map(f=>f.toString().replace(/^export /,"")).join("\n")+
    "\nreturn ("+imageView.toString()+")(args)"+(ready?".status==='loaded'":"")+";");
}

export async function captureImages(page,{directory,limit=8,url,frame_url}) {
  const wanted=articleKey(url);
  if(!wanted||!Number.isSafeInteger(limit)||limit<1||limit>MAX||!isAbsolute(directory))
    return {status:"invalid-input",images:[]};
  const original=await page.url();
  if(articleKey(original)!==wanted)return {status:"identity-unverified",images:[]};
  try {
    const dir=await lstat(directory);
    if(!dir.isDirectory()||dir.isSymbolicLink()||(await readdir(directory)).length)
      return {status:"directory-not-empty-or-unsafe",images:[]};
  } catch {return {status:"directory-unavailable",images:[]};}
  const expectedFrame=frame_url===undefined?undefined:frame_url?articleKey(frame_url):null;
  if(frame_url&&!expectedFrame)return {status:"frame-identity-unverified",images:[]};
  const base={wanted,expectedFrame,cropSession:"__adaptive_crop_"+randomUUID().replaceAll("-","")}, images=[];
  const exact=async()=>articleKey(await page.url())===wanted;
  const inspect=portableImages();
  const list=await page.evaluate(inspect,base);
  if(list.status!=="listed")return {status:list.status,images};
  if(list.top!==wanted)return {status:"identity-unverified",images};
  if(!list.count)return {status:"empty",images};
  const stop=v=>["blocked","identity-unverified","frame-identity-unverified"].includes(v.status);
  const sameGeometry=(a,b)=>JSON.stringify([a.clip,a.layout,a.partial])===JSON.stringify([b.clip,b.layout,b.partial]);
  let userControl=false;
  try{
    for(let index=0;index<Math.min(list.count,limit);index++) {
      try {
      if(!await exact())return {status:"identity-changed",images:[]};
      const options={...base,index};
      const scrolled=await page.evaluate(inspect,{...options,scroll:true});
      if(stop(scrolled))return {status:scrolled.status,images:[]};
      if(scrolled.status!=="scrolled")continue;
      await page.waitForFunction(portableImages(true),options,{timeout:3300}).catch(e=>{
        if(/user.?control|takeover|dialog/i.test(String(e?.name??"")+" "+String(e?.message??"")))throw e;
      });
      let lastObservation=null;
      for(let attempt=0;attempt<2;attempt++){
        const v=await page.evaluate(inspect,options);
        if(stop(v))return {status:v.status,images:[]};
        if(v.status!=="loaded"||v.top!==wanted||!await exact())break;
        // A scrollbar/layout shift may settle. Require the second pre-crop
        // observation to match the prior post-crop one, then recheck it again.
        if(lastObservation&&!sameGeometry(lastObservation,v))
          return {status:images.length?"partial":"capture-unverified",images};
        const shot=await page.cdp("Page.captureScreenshot",{format:"png",clip:v.clip,
          captureBeyondViewport:!wanted.startsWith("dcinside:"),fromSurface:true});
        const after=await page.evaluate(inspect,options);
        if(stop(after))return {status:after.status,images:[]};
        if(!await exact()||after.top!==wanted)return {status:"identity-changed",images:[]};
        if(after.status!=="loaded")break;
        if(!sameGeometry(v,after)){
          if(attempt===1)return {status:images.length?"partial":"capture-unverified",images};
          lastObservation=after;
          continue;
        }
        const png=Buffer.from(shot?.data??"","base64");
        if(png.length<32||png.length>20*1024*1024||png.subarray(0,8).toString("hex")!=="89504e470d0a1a0a")break;
        const file=(index+1)+".png";
        await writeFile(join(directory,file),png,{flag:"wx"});
        images.push({index:index+1,file,...(v.partial?{partial:true}:{})});
        break;
      }
      } catch(e) {
        if(/user.?control|takeover/i.test(String(e?.name??"")+" "+String(e?.message??""))){
          userControl=true;
          return {status:"user-control",images:[]};
        }
        if(/dialog/i.test(String(e?.name??"")+" "+String(e?.message??"")))throw e;
        /* Missing crop is not evidence of missing image. */
      }
    }
    return {status:images.length===list.count&&!images.some(i=>i.partial)?"captured":images.length?"partial":"capture-unverified",images};
  }finally{
    if(!userControl)await page.evaluate(inspect,{cropSession:base.cropSession,release:true}).catch(()=>{});
  }
}
