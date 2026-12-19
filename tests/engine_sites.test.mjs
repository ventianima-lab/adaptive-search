import test from "node:test";
import assert from "node:assert/strict";
import {mkdtemp,readdir,rm,rmdir} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {articleKey,boardRoute,reduceBoard,searchBoard,captureImages} from "../scripts/engine_sites.mjs";

test("public board routes restrict scope and preserve exact filter/query",()=>{
  assert.equal(boardRoute("dcinside","galaxy","폴드 힌지").searchParams.get("s_type"),"search_subject_memo");
  assert.equal(boardRoute("naver-cafe","123","수리").searchParams.get("ta"),"ARTICLE_COMMENT");
  assert.throws(()=>boardRoute("naver-cafe","../123","수리"));
  assert.throws(()=>boardRoute("unknown","galaxy","수리"));
});

test("public article keys compare origin, board, and post across aliases",()=>{
  const dc=articleKey("https://m.dcinside.com/board/galaxy/42");
  assert.equal(dc,articleKey("https://gall.dcinside.com/mgallery/board/view/?id=galaxy&no=42"));
  assert.notEqual(dc,articleKey("https://m.dcinside.com/board/other/42"));
  assert.equal(articleKey("https://cafe.naver.com/f-e/cafes/123/articles/45"),
               articleKey("https://m.cafe.naver.com/ArticleRead.nhn?clubid=123&articleid=45"));
  assert.equal(articleKey("https://cafe.naver.com.bad.example/f-e/cafes/123/articles/45"),null);
});

test("URL-only all mode cannot turn a title-only cafe page into a comment search",()=>{
  const href="https://cafe.naver.com/f-e/cafes/123/articles/45?inCafeSearch=true";
  const view={visibleQuery:"수리",mode:"SUBJECT",rows:[{href,title:"수리"}]};
  for(const mode of ["ARTICLE_COMMENT","SUBJECT","COMMENT"]){
    const route=boardRoute("naver-cafe","123","수리",mode);
    assert.equal(reduceBoard("naver-cafe","123","수리",route,{...view,url:route.href},10).status,
      mode==="SUBJECT"?"applied":"unverified");
    assert.equal(reduceBoard("naver-cafe","123","수리",route,{...view,mode,url:route.href},10).status,"applied");
  }
  assert.throws(()=>boardRoute("naver-cafe","123","수리","wrong"));
  assert.equal(articleKey("https://cafe.naver.com/ca-fe/cafes/123/articles/45"),articleKey(href));
});

test("valid rendered path and active filter required; preserves clean and read links",()=>{
  const route=boardRoute("naver-cafe","123","수리");
  const href="https://cafe.naver.com/f-e/cafes/123/articles/45?inCafeSearch=true&art=R";
  const view={url:route.href,visibleQuery:"수리",mode:"ARTICLE_COMMENT",rows:[
    {href,title:"자료",snippet:"검색 상세"},
    {href,title:"중복"},
    {href:href.replace("/123/","/125/"),title:"다른 게시판"}]};
  const result=reduceBoard("naver-cafe","123","수리",route,view,10);
  assert.deepEqual(result,{status:"applied",actual_scope:"123",results:[
    {rank:1,url:href.split("?")[0],read_url:href,title:"자료",snippet:"검색 상세"}]});
  assert.equal(reduceBoard("naver-cafe","123","수리",route,{...view,mode:null},10).status,"unverified");
  assert.equal(reduceBoard("naver-cafe","123","수리",route,{...view,visibleQuery:"다름"},10).actual_scope,null);
  assert.equal(reduceBoard("naver-cafe","123","수리",route,{...view,blocked:true},10).status,"blocked");
  assert.equal(reduceBoard("naver-cafe","123","수리",route,{...view,rows:[],empty:true},10).status,"empty");
});

test("stale board snapshot is never counted as a result",async ()=>{
  const url=boardRoute("dcinside","galaxy","수리").href;
  const page={goto:async()=>{},url:async()=>url,waitForFunction:async()=>{},evaluate:async()=>({url:url+"&unexpected=1"})};
  assert.equal((await searchBoard(page,{provider:"dcinside",scope:"galaxy",query:"수리"})).status,"unverified");
});

const imageUrl="https://m.dcinside.com/board/galaxy/42";
const sample="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
const fakePage=(url=imageUrl)=>({url:async()=>url,waitForFunction:async()=>true,
  evaluate:async(_,a)=>a.index===undefined?{status:"listed",top:articleKey(url),count:2}:a.scroll?{status:"scrolled"}:
    ({status:"loaded",top:articleKey(url),clip:{x:10,y:30,width:100,height:100,scale:1}}),
  cdp:async()=>({data:sample})});

test("captures bounded matching clips to exclusive numbered files",async()=>{
  const dir=await mkdtemp(join(tmpdir(),"adaptive-site-test-"));
  try{
    const r=await captureImages(fakePage(),{directory:dir,limit:1,url:imageUrl});
    assert.deepEqual(r,{status:"partial",images:[{index:1,file:"1.png"}]});
    assert.deepEqual(await readdir(dir),["1.png"]);
    assert.equal((await captureImages(fakePage(),{directory:dir,limit:1,url:imageUrl})).status,"directory-not-empty-or-unsafe");
  } finally {await rm(join(dir,"1.png"),{force:true});await rmdir(dir);}
});

test("does not crop mismatched pages or save invalid screenshot payloads",async()=>{
  const dir=await mkdtemp(join(tmpdir(),"adaptive-site-test-"));
  try{
    assert.equal((await captureImages(fakePage("https://m.dcinside.com/board/other/42"),{directory:dir,url:imageUrl})).status,"identity-unverified");
    const page=fakePage();page.cdp=async()=>({data:"not-a-png"});
    assert.deepEqual(await captureImages(page,{directory:dir,url:imageUrl}),{status:"capture-unverified",images:[]});
    assert.deepEqual(await readdir(dir),[]);
  } finally {await rmdir(dir);}
});


const testBlog="https://blog.naver.com/reader/45";
const testCafe="https://cafe.naver.com/readers/45";
const blogFrame="https://blog.naver.com/PostView.naver?blogId=reader&logNo=45";
const cafeFrame="https://cafe.naver.com/ArticleRead.nhn?clubid=123&articleid=45";
const verifiedCafe="https://cafe.naver.com/f-e/cafes/123/articles/45";

function makeImageDOM(top,{frameUrl,canonical,frameGate=false,topGate=false,loginForm,popular=[],text="",left=10}={}){
  const location=new URL(top);
  const style=()=>({visibility:"visible"});
  const bounds={left,top:30,width:100,height:100,right:left+100,bottom:130};
  const child=frameUrl?{location:new URL(frameUrl),title:"게시글",defaultView:{getComputedStyle:style}}:null;
  const doc={location,title:topGate?"Forbidden":"게시글",defaultView:{getComputedStyle:style}};
  const owner=child??doc;
  const safe=ownerDocument=>({ownerDocument,getClientRects:()=>[bounds],closest:()=>null});
  const img={...safe(owner),getBoundingClientRect:()=>bounds,alt:"사진",getAttribute:()=>null,complete:true,
    naturalWidth:100,naturalHeight:100,currentSrc:"https://example.org/image.png?opaque=private-attribute",
    scrollIntoView:()=>{},contains:()=>false};
  const root={...safe(owner),innerText:text,matches:()=>true,querySelectorAll:s=>s==="img"?[img]:[]};
  const menu=popular.map(href=>({...safe(doc),href,closest:s=>s==="#special-menu .special-menu"?{}:null}));
  const height=loginForm==="hidden"?0:28;
  const gateBox={width:150,height};
  const gateInput={...safe(owner),getClientRects:()=>loginForm==="hidden"?[{width:0,height:0}]:[gateBox]};
  const form={...safe(owner),getClientRects:()=>[gateBox],innerText:loginForm==="visible"?"로그인이 필요합니다":"",
    querySelectorAll:()=>[gateInput]};
  const frame=child?{...safe(doc),getBoundingClientRect:()=>({...bounds,left:0,top:0}),clientWidth:600,clientHeight:600,
    contentDocument:child,contains:()=>false}:null;
  doc.querySelectorAll=s=>s.startsWith(".ArticleError")?[]:
    s.startsWith("link[rel=canonical]")&&canonical?[{href:canonical}]:
    s.includes("#special-menu")?menu:
    !child&&(/write_div|ContentRenderer|postViewArea/.test(s))?[root]:[];
  doc.querySelector=s=>s==="#mainFrame"||s==="#cafe_main"?frame:
    s==="link[rel=canonical]"&&canonical?{href:canonical}:
    !child&&/write_div|ContentRenderer|postViewArea/.test(s)?root:null;
  doc.elementFromPoint=()=>frame??img;
  if(child){
    child.querySelectorAll=s=>s.startsWith(".ArticleError")?(frameGate?[safe(child)]:[]):
      s.startsWith("form[action")&&loginForm?[form]:
      /ContentRenderer|postViewArea/.test(s)?[root]:[];
    child.querySelector=s=>/ContentRenderer|postViewArea/.test(s)?root:null;
    child.elementFromPoint=()=>img;
  }
  return {document:doc,location,window:{scrollX:0,scrollY:0,innerWidth:1280,innerHeight:900},bounds,img};
}

test("serialized article adapter distinguishes image-only, options off, and a blocked top/frame",async()=>{
  const vm=await import("node:vm");
  const {portableArticle}=await import("../scripts/engine_portals.mjs");
  const read=(top,options={},allowImages=true)=>vm.runInNewContext("("+portableArticle().toString()+")(args)",{
    URL,args:{wanted:articleKey(top),allowImages},...makeImageDOM(top,options)});
  assert.equal(read(imageUrl).status,"image-only");
  assert.equal(read(imageUrl,{},false).status,"body-unverified");
  assert.equal(read(imageUrl).body,undefined);
  assert.equal(read(imageUrl,{topGate:true}).status,"blocked");
  assert.equal(read(testBlog,{frameUrl:blogFrame}).status,"image-only");
  assert.equal(read(testBlog,{frameUrl:blogFrame.replace("reader","stranger")}).status,"frame-identity-unverified");
  assert.equal(read(testBlog,{frameUrl:blogFrame.replace("45","46")}).status,"frame-identity-unverified");
  assert.equal(read(testBlog,{frameUrl:blogFrame,frameGate:true}).status,"blocked");
  assert.equal(read(testBlog,{frameUrl:"https://nid.naver.com/login"}).status,"blocked");
  assert.equal(read(testCafe,{frameUrl:cafeFrame}).status,"frame-identity-unverified");
  assert.equal(read(testCafe,{frameUrl:cafeFrame,canonical:verifiedCafe}).cafe_id,"123");
  assert.equal(read(testCafe,{frameUrl:cafeFrame,canonical:verifiedCafe.replace("123","555")}).status,"frame-identity-unverified");
  assert.equal(read(testCafe,{frameUrl:cafeFrame,canonical:verifiedCafe.replace("/45","/99")}).status,"identity-unverified");
  assert.equal(read(testBlog,{frameUrl:blogFrame,canonical:testBlog.replace("reader","stranger")}).status,"identity-unverified");
  assert.equal(articleKey(blogFrame+"&logNo=46"),null);
});

test("serialized screenshot verifies blog and cafe frame immediately before and after crop",async()=>{
  const vm=await import("node:vm");
  for(const [url,frame_url,canonical,replaceAfter] of [
      [testBlog,blogFrame,null,false],
      [testCafe,cafeFrame,verifiedCafe,false],
      [testCafe,cafeFrame,verifiedCafe,true],
      [testCafe,cafeFrame,null,false]]){
    const dir=await mkdtemp(join(tmpdir(),"adaptive-frame-test-"));
    let context=makeImageDOM(url,{frameUrl:frame_url,canonical}),shots=0;
    const invoke=(fn,args)=>vm.runInNewContext("("+fn.toString()+")(args)",{URL,...context,args});
    const page={url:async()=>url,evaluate:async(fn,args)=>invoke(fn,args),waitForFunction:async(fn,args)=>invoke(fn,args),
      cdp:async()=>{shots++;if(replaceAfter)context=makeImageDOM(url,{frameUrl:frame_url.replace("123","555"),canonical});return {data:sample};}};
    try{
      const r=await captureImages(page,{url,frame_url,directory:dir,limit:1});
      assert.equal(r.status,replaceAfter||url===testCafe&&!canonical?"frame-identity-unverified":"captured");
      assert.equal(shots,canonical||url===testBlog?1:0);
      assert.deepEqual(await readdir(dir),r.status==="captured"?["1.png"]:[]);
    }finally{await rm(join(dir,"1.png"),{force:true});await rmdir(dir);}
  }
});

test("control handoff aborts screenshot rather than retrying",async()=>{
  const dir=await mkdtemp(join(tmpdir(),"adaptive-control-test-"));
  try{
    const page=fakePage();
    page.waitForFunction=async()=>{throw Error("user-control");};
    page.cdp=async()=>{throw Error("must not capture");};
    assert.deepEqual(await captureImages(page,{url:imageUrl,directory:dir,limit:1}),{status:"user-control",images:[]});
    assert.deepEqual(await readdir(dir),[]);
  }finally{await rmdir(dir);}
});


test("public PostView body survives a zero-height auxiliary login form, but visible login and gates block",async()=>{
  const vm=await import("node:vm");
  const {portableArticle}=await import("../scripts/engine_portals.mjs");
  const text="이 공개 블로그 글의 본문에는 실제로 확인한 사용 기록과 충분히 긴 설명이 들어 있습니다.";
  const read=(extra)=>vm.runInNewContext("("+portableArticle().toString()+")(args)",{
    URL,args:{wanted:articleKey(testBlog)},...makeImageDOM(testBlog,{frameUrl:blogFrame,text,...extra})});
  assert.equal(read({loginForm:"hidden"}).status,"body-read");
  assert.equal(read({loginForm:"hidden"}).body,text);
  assert.equal(read({loginForm:"visible"}).status,"blocked");
  assert.equal(read({loginForm:"hidden",frameGate:true}).status,"blocked");
  for(const gate of ["접근 권한이 없는 글","삭제된 게시글","403 Forbidden"]){
    const fixture=makeImageDOM(testBlog,{frameUrl:blogFrame,text,loginForm:"hidden"});
    fixture.document.querySelector("#mainFrame").contentDocument.title=gate;
    assert.equal(vm.runInNewContext("("+portableArticle().toString()+")(args)",{
      URL,args:{wanted:articleKey(testBlog)},...fixture}).status,"blocked");
  }
});

test("same-origin Cafe special popular navigation corroborates the ID but does not replace post identity",async()=>{
  const vm=await import("node:vm");
  const {portableArticle}=await import("../scripts/engine_portals.mjs");
  const popular="https://cafe.naver.com/f-e/cafes/123/popular";
  const read=(extra)=>vm.runInNewContext("("+portableArticle().toString()+")(args)",{
    URL,args:{wanted:articleKey(testCafe),allowImages:true},...makeImageDOM(testCafe,{frameUrl:cafeFrame,...extra})});
  const good=read({popular:[popular],frameUrl:"https://cafe.naver.com/ArticleRead.nhn?articleid=45&clubid=123"});
  assert.equal(good.status,"image-only");
  assert.equal(good.cafe_id,"123");
  assert.equal(read({popular:[popular,popular]}).status,"image-only");
  assert.equal(read({popular:[popular,popular.replace("123","888")]}).status,"identity-unverified");
  assert.equal(read({popular:[popular],canonical:verifiedCafe.replace("123","888")}).status,"identity-unverified");
  assert.equal(read({popular:[popular],frameUrl:cafeFrame.replace("45","99")}).status,"frame-identity-unverified");
  assert.equal(read({popular:[popular.replace("cafe.naver.com","m.cafe.naver.com")]}).status,"frame-identity-unverified");
});

test("capture discards one transient shift, retries only stable same-image, rejects recurring shift/source/occlusion",async()=>{
  const vm=await import("node:vm");
  const raw="https://m.dcinside.com/board/galaxy/42?opaque=must-not-leak";
  for(const change of ["one","twice","before-retry","image","occluded"]){
    const dir=await mkdtemp(join(tmpdir(),"adaptive-geometry-test-"));
    const context=makeImageDOM(raw,{left:366.5});let shots=0,afterReads=0;
    const observations=[];
    const evaluate=(fn,args)=>{
      if(change==="before-retry"&&shots===1&&!args.scroll&&!args.release&&++afterReads===2){
        context.bounds.left=375; context.bounds.right=475;
      }
      const r=vm.runInNewContext("("+fn.toString()+")(args)",{URL,...context,args});
      observations.push(r);
      return r;
    };
    const page={url:async()=>raw,evaluate:async(fn,args)=>evaluate(fn,args),
      waitForFunction:async(fn,args)=>evaluate(fn,args),cdp:async(_,args)=>{
        shots++;
        if(change==="image")context.img.currentSrc="https://example.org/replacement.png?opaque=hidden";
        if(change==="occluded")context.document.elementFromPoint=(x,y)=>x<args.clip.x+10?{}:context.img;
        if(change==="one"||change==="before-retry"||change==="twice"){
          context.bounds.left=shots===1||change==="one"?374:381.5;
          context.bounds.right=context.bounds.left+100;
        }
        return {data:sample};
      }};
    try{
      const out=await captureImages(page,{url:raw,directory:dir,limit:1});
      assert.equal(out.status,change==="one"?"captured":"capture-unverified",change);
      assert.equal(shots,change==="one"||change==="twice"?2:1,change);
      assert.deepEqual(await readdir(dir),change==="one"?["1.png"]:[],change);
      assert.ok(!JSON.stringify(observations).includes("must-not-leak"),change);
      assert.ok(!JSON.stringify(observations).includes("private-attribute"),change);
      assert.ok(!Object.getOwnPropertyNames(context.document).some(k=>k.startsWith("__adaptive_crop_")),change);
    }finally{await rm(join(dir,"1.png"),{force:true});await rmdir(dir);}
  }
});



test("DC screenshot can crop only its own measured counter and comment-button decorations",async()=>{
  const vm=await import("node:vm");
  for(const variant of ["own","other-image","unknown","large","pop-up","unstable","alternate","unknown-inside"]){
    const dir=await mkdtemp(join(tmpdir(),"adaptive-dc-interior-"));
    const context=makeImageDOM(imageUrl,{left:0});
    Object.assign(context.bounds,{left:0,top:0,right:850,bottom:566,width:850,height:566});
    Object.assign(context.img,{naturalWidth:850,naturalHeight:566});
    const make=(left,top,width,height)=>{
      const rect={left,top,width,height,right:left+width,bottom:top+height};
      return {ownerDocument:context.document,rect,getBoundingClientRect:()=>rect,getClientRects:()=>[rect],
        contains:()=>false,closest:s=>s===".write_div .imgwrap"?wrap:null,matches:s=>s==="span.num.img"&&top<100};
    };
    const number=make(819,8,23,23), button=make(754,533,88,25);
    const other={};
    const alternateBlock=make(20,13,4,9),insideBlock=make(400,260,40,60);
    const wrap={querySelectorAll:()=>variant==="unknown"?[button]:[number,button]};
    context.img.closest=s=>s===".write_div .imgwrap"?wrap:null;
    if(variant==="large")Object.assign(button.rect,{left:600,width:242});
    context.document.elementsFromPoint=(x,y)=>{
      if(variant==="pop-up"&&x>810&&y<40)return [other,number,context.img];
      const extra=variant==="alternate"?alternateBlock:variant==="unknown-inside"?insideBlock:null;
      const badge=[number,button,...(extra?[extra]:[])].find(a=>
        x>=a.rect.left&&x<a.rect.right&&y>=a.rect.top&&y<a.rect.bottom);
      return badge?[badge,variant==="other-image"?other:context.img]:[context.img];
    };
    context.document.elementFromPoint=(x,y)=>context.document.elementsFromPoint(x,y)[0];
    const trace=[];
    const invoke=(fn,args)=>{
      try{
        const value=vm.runInNewContext("("+fn.toString()+")(args)",{URL,...context,args});
        trace.push(value);return value;
      }catch(e){trace.push(String(e));throw e;}
    };
    const shots=[];
    const page={url:async()=>imageUrl,evaluate:async(fn,args)=>invoke(fn,args),
      waitForFunction:async(fn,args)=>invoke(fn,args),
      cdp:async(_,args)=>{
        shots.push(args.clip);
        if(variant==="unstable"){
          button.rect.left-=1;button.rect.width+=1;
        }
        return {data:sample};
      }};
    try{
      const result=await captureImages(page,{url:imageUrl,directory:dir,limit:1});
      const accepted=["own","unknown","alternate"].includes(variant);
      assert.equal(result.status,accepted?"partial":"capture-unverified",variant+" "+JSON.stringify(trace));
      if(accepted){
        assert.deepEqual(result.images,[{index:1,file:"1.png",partial:true}]);
        assert.equal(shots.length,1);
        const cropped=shots[0];
        if(variant==="alternate")assert.ok(cropped.y>number.rect.bottom&&cropped.y+cropped.height<button.rect.top);
        assert.ok(cropped.x+cropped.width<=button.rect.left ||
          (cropped.y>number.rect.bottom&&cropped.y+cropped.height<button.rect.top));
      }else{
        assert.deepEqual(await readdir(dir),[],variant);
        assert.equal(shots.length,variant==="unstable"?2:0,variant);
      }
    }finally{await rm(join(dir,"1.png"),{force:true});await rmdir(dir);}
  }
});



test("tall DC image clips to visible viewport only; slivers, overlays and identity changes are not captured",async()=>{
  const vm=await import("node:vm");
  for(const scenario of ["visible","viewport-smaller","visual-inset","offscreen","sliver","overlay","different-image","unstable-view"]){
    const dir=await mkdtemp(join(tmpdir(),"adaptive-viewport-"));
    const ctx=makeImageDOM(imageUrl,{left:10});
    let viewport=600;
    Object.assign(ctx.window,{innerHeight:viewport,scrollY:900});
    ctx.document.documentElement={clientWidth:1250,clientHeight:scenario==="viewport-smaller"?580:600};
    if(scenario==="visual-inset")ctx.window.visualViewport={offsetLeft:0,offsetTop:50,width:1200,height:500};
    const top=scenario==="offscreen"?-2600:scenario==="sliver"?580:-600;
    Object.assign(ctx.bounds,{top,bottom:top+2000,width:850,height:2000,right:860});
    Object.assign(ctx.img,{naturalWidth:850,naturalHeight:2000});
    let opens=0;
    const clips=[],checked=[];
    const overlayRect={left:200,top:200,right:800,bottom:430};
    const overlay={getBoundingClientRect:()=>overlayRect};
    ctx.document.elementFromPoint=(x,y)=>{
      checked.push([x,y]);
      if(x<0||y<0||x>=1250||y>=Math.min(viewport,ctx.document.documentElement.clientHeight))return null;
      if(scenario==="overlay"&&x>=200&&x<800&&y>=200&&y<430)return overlay;
      return ctx.img;
    };
    const invoke=(fn,args)=>vm.runInNewContext("("+fn.toString()+")(args)",{URL,...ctx,args});
    const page={url:async()=>imageUrl,evaluate:async(fn,args)=>invoke(fn,args),
      waitForFunction:async(fn,args)=>invoke(fn,args),cdp:async(_,args)=>{
        opens++;clips.push(args.clip);
        assert.equal(args.captureBeyondViewport,false);
        if(scenario==="different-image")ctx.img.currentSrc="https://example.org/new.png";
        if(scenario==="unstable-view"){
          viewport-=12;
          ctx.window.innerHeight=viewport;
        }
        return {data:sample};
      }};
    try{
      const result=await captureImages(page,{url:imageUrl,directory:dir,limit:1});
      const good=["visible","viewport-smaller","visual-inset"].includes(scenario);
      assert.equal(result.status,good?"partial":"capture-unverified",scenario);
      if(good){
        assert.deepEqual(result.images,[{index:1,file:"1.png",partial:true}]);
        const inset=scenario==="visual-inset"?50:0;
        const height=scenario==="viewport-smaller"?580:scenario==="visual-inset"?500:600;
        assert.deepEqual(clips.map(c=>({...c})),[{x:10,y:900+inset,width:850,height,scale:1}]);
        assert.ok(checked.every(([x,y])=>x>=10&&x<=860&&y>=inset&&y<inset+height));
      }else{
        assert.deepEqual(await readdir(dir),[],scenario);
        const expected=scenario==="different-image"?1:scenario==="unstable-view"?2:0;
        assert.equal(opens,expected,scenario);
      }
    }finally{await rm(join(dir,"1.png"),{force:true});await rmdir(dir);}
  }
});



test("verified DC same-parent sort decoration is excluded without clicking or hiding; lookalikes stay blocked",async()=>{
  const vm=await import("node:vm");
  const exact="button.btn.sp_btnimg.sunseon";
  for(const variant of ["own","wrong-parent","other-image","oversized","unknown","unrelated-overlay"]){
    const dir=await mkdtemp(join(tmpdir(),"adaptive-sort-crop-"));
    const ctx=makeImageDOM(imageUrl,{left:0});
    Object.assign(ctx.bounds,{left:0,top:0,width:850,height:566,right:850,bottom:566});
    const parent={};
    ctx.img.parentElement=parent;
    const obstruct={};
    let moved=0;
    const control=(left,top,width,height)=>{
      const rect={left,top,width,height,right:left+width,bottom:top+height};
      return {ownerDocument:ctx.document,getBoundingClientRect:()=>rect,getClientRects:()=>[rect],
        closest:s=>s===".write_div .imgwrap"?wrap:null,contains:()=>false,
        matches:s=>s===exact&&variant!=="unknown",parentElement:variant==="wrong-parent"?{}:parent,
        click(){throw Error("no click permitted");},rect};
    };
    const newButton=control(732,36,variant==="oversized"?117:110,25);
    const unrelated=control(300,190,60,25);
    const wrap={querySelectorAll:s=>s==="button,span"?
      (variant==="unrelated-overlay"?[newButton,unrelated]:[newButton]):
      s.includes(exact)&&variant!=="unknown"?[newButton]:[]};
    ctx.img.closest=s=>s===".write_div .imgwrap"?wrap:null;
    ctx.img.scrollIntoView=()=>moved++;
    const area=(rect,x,y)=>x>=rect.left&&x<rect.right&&y>=rect.top&&y<rect.bottom;
    ctx.document.elementsFromPoint=(x,y)=>{
      if(area(newButton.rect,x,y))return [newButton,variant==="other-image"?obstruct:ctx.img];
      if(variant==="unrelated-overlay"&&area(unrelated.rect,x,y))return [unrelated,ctx.img];
      return [ctx.img];
    };
    ctx.document.elementFromPoint=(x,y)=>ctx.document.elementsFromPoint(x,y)[0];
    const evaluate=(fn,args)=>vm.runInNewContext("("+fn.toString()+")(args)",{URL,...ctx,args});
    const shots=[];
    const page={url:async()=>imageUrl,evaluate:async(fn,args)=>evaluate(fn,args),
      waitForFunction:async(fn,args)=>evaluate(fn,args),
      cdp:async(_,args)=>{shots.push({...args.clip});return {data:sample};}};
    try{
      const result=await captureImages(page,{url:imageUrl,directory:dir,limit:1});
      assert.equal(moved,1,variant);
      assert.equal(result.status,variant==="own"?"partial":"capture-unverified",variant);
      if(variant==="own"){
        assert.deepEqual(result.images,[{index:1,file:"1.png",partial:true}]);
        const [{x,y,width,height}]=shots;
        assert.ok(x+width<=newButton.rect.left||y>=newButton.rect.bottom||
                  x>=newButton.rect.right||y+height<=newButton.rect.top);
      }else{
        assert.deepEqual(shots,[],variant);
        assert.deepEqual(await readdir(dir),[],variant);
      }
    }finally{await rm(join(dir,"1.png"),{force:true});await rmdir(dir);}
  }
});
