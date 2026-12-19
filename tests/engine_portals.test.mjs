import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import {normalizeComments, portableArticle, preferredBody, resultRows, usefulTitle} from "../scripts/engine_portals.mjs";

test("rejects non-title entries without discarding linked article title",()=>{
  const href="https://cafe.naver.com/example/123?art=one-use-ref";
  const entries=[{href,text:"새 창 열림"},{href,text:"42"},{href,text:"닉네임",profile:true},
    {href,text:"KT 폴드 수리 후기 새 창 열림",snippet:"힌지와 교체 비용을 설명한 사례"},
    {href:"https://cafe.naver.com/",text:"카페 홈"}];
  assert.deepEqual(resultRows(entries,"integrated",10),[
    {rank:1,url:"https://cafe.naver.com/example/123",read_url:href,title:"KT 폴드 수리 후기",snippet:"힌지와 교체 비용을 설명한 사례"}]);
  assert.equal(usefulTitle({text:"배지",desc:true}),null);
});

test("blog ref is passed separately from canonical article identity",()=>{
  const href="https://m.blog.naver.com/PostView.naver?blogId=user&logNo=123&tracking=9";
  assert.deepEqual(resultRows([{href,text:"검색한 글 제목",snippet:"검색 결과 요약"}],"blog",5),[
    {rank:1,url:"https://blog.naver.com/user/123",read_url:href,title:"검색한 글 제목",snippet:"검색 결과 요약"}]);
});

test("specific article wins over enclosing generic shell",()=>{
  const a={innerText:"navigation, other articles, menus, comments all in shell"};
  const b={innerText:"Actual article body with enough text"};
  const d={querySelectorAll:s=>s==="article"?[a]:s===".write_div"?[b]:[]};
  assert.equal(preferredBody(d,()=>true),b);
});

test("count matching excludes advertising and duplicate rows; pagination stays partial",()=>{
  const rows=[{id:"comment_li_0",text:"ad"},{id:"comment_li_1",text:"first"},{id:"comment_li_1",text:"duplicate"},
    {id:"reply_2",parent:"comment_li_1",text:"second"}];
  assert.deepEqual(normalizeComments(rows,2,false),{comments:[rows[1],rows[3]],status:"visible-count-matched"});
  assert.equal(normalizeComments(rows,2,true).status,"partial");
  assert.equal(normalizeComments(rows,3,false).status,"partial");
  assert.equal(normalizeComments([],null,false).status,"unread");
});

test("Ego evaluator callback is portable to isolated page context",()=>{
  const node={innerText:"Verified original post body with enough characters",querySelectorAll:()=>[],
    getClientRects:()=>[{}],closest:()=>null};
  const document={title:"Selected post",querySelector:()=>null,querySelectorAll:s=>s===".write_div"?[node]:[],
    location:{href:"https://example.org/article"},defaultView:{getComputedStyle:()=>({visibility:"visible"})}};
  node.ownerDocument=document;
  const context={document,location:document.location};
  const result=vm.runInNewContext("("+portableArticle().toString()+")({})",context);
  assert.equal(result.status,"body-read");
  assert.equal(result.body,node.innerText);
});


function detailEl(doc,text){
  return {ownerDocument:doc,innerText:text,getClientRects:()=>[{width:200,height:50}],closest:()=>null};
}
function detailDoc(url){
  return {location:new URL(url),title:"공개 상세",defaultView:{getComputedStyle:()=>({visibility:"visible"})},
    querySelectorAll:()=>[],querySelector:()=>null};
}
async function detailResult(url,doc){
  const {articleKey}=await import("../scripts/engine_sites.mjs");
  return vm.runInNewContext("("+portableArticle().toString()+")(args)",{
    document:doc,location:doc.location,URL,URLSearchParams,args:{wanted:articleKey(url),collect:true}});
}

test("Danawa detail requires product code and visible spec panel, never price panel",async()=>{
  const url="https://prod.danawa.com/info/?pcode=1745209893";
  const live=detailDoc(url+"&track=something");
  let showSpecs=true,priceTouched=false;
  live.querySelector=s=>{
    if(s===".dnw-pricecompare-info h1")return detailEl(live,"헤드폰 모델 A");
    if(s==="#bookmark_product_information"&&showSpecs)return detailEl(live,"무게 150g · 블루투스 5.3");
    if(s==="#bookmark_price_compare"){priceTouched=true;return detailEl(live,"99,000원");}
    return null;
  };
  const good=await detailResult(url,live);
  assert.equal(good.status,"body-read");
  assert.equal(good.extraction,"product-specs-only");
  assert.equal(good.body,"헤드폰 모델 A\n무게 150g · 블루투스 5.3");
  showSpecs=false;
  assert.equal((await detailResult(url,live)).status,"body-unverified");
  assert.equal((await detailResult(url.replace("893","894"),live)).status,"identity-unverified");
  assert.equal(priceTouched,false);
});

test("Daum Cafe iframe needs independent same-origin metadata for all three keys; comments require an observed zero",async()=>{
  const outer="https://cafe.daum.net/friends/Bd/55";
  const inner="https://cafe.daum.net/_c21_/bbs_read?grpid=ABC&fldid=Bd&datanum=55";
  const d=detailDoc(outer), frame=detailDoc(inner+"&art=masked");
  let meta=inner,zero="댓글 0",sawBody=false;
  d.querySelectorAll=s=>s==="meta[property='og:url']"&&meta?[{content:meta}]:[];
  d.querySelector=s=>s==="iframe#down"?{...detailEl(d,""),contentDocument:frame}:null;
  frame.querySelector=s=>{
    if(s==="#bbs_contents #user_contents.board_post.tx-content-container"){
      sawBody=true;return detailEl(frame,"원문 본문에서 직접 확인한 기록");
    }
    return null;
  };
  frame.querySelectorAll=s=>s==="#comment-btn"&&zero?[detailEl(frame,zero)]:[];
  const good=await detailResult(outer,d);
  assert.equal(good.status,"body-read"); assert.equal(good.comment_count,0);
  assert.equal(good.frame_url.includes("masked"),false);
  zero=null;
  assert.equal((await detailResult(outer,d)).comments_status,"unread");
  for(const bad of [null,outer,inner.replace("ABC","XYZ"),inner.replace("Bd","Cd"),inner.replace("55","56"),
    inner.replace("cafe.daum.net","m.cafe.daum.net"),inner+"&fldid=Cd"]){
    meta=bad;sawBody=false;
    assert.equal((await detailResult(outer,d)).status,"frame-identity-unverified");
    assert.equal(sawBody,false);
  }
  meta=inner;frame.title="삭제된 게시글";
  assert.equal((await detailResult(outer,d)).status,"blocked");
  assert.equal((await detailResult(outer.replace("/55","/56"),d)).status,"identity-unverified");
});



test("rejects exact Naver redirect hosts, shorts and profile shells without suppressing unrelated brands",()=>{
  const redirects=["ader.naver.com","adcr.naver.com","cr.shopping.naver.com","cr42.shopping.naver.com","cr42.naver.com"]
    .map(h=>"https://"+h+"/measure?redirect=https%3A%2F%2Fexample.org%2Fproduct&auth=never-log");
  const shells=["https://m.naver.com/shorts","https://m.naver.com/shorts/list","https://www.naver.com/",
    "https://m.naver.com/profile/66","https://blog.naver.com/reader","https://blog.naver.com/profile/66",
    "https://cafe.naver.com/cafehome","https://cafe.naver.com/profile/777"];
  const good=["https://blog.naver.com/reader/42","https://cafe.naver.com/leaders/123",
    "https://smartstore.naver.com/reader/products/222","https://search.shopping.naver.com/catalog/222",
    "https://ader.naver.com.example.org/blog/1","https://cr42.shopping.naver.com.example.org/products/22",
    "https://m.naver.com.example.org/shorts/list"];
  const rows=[...redirects,...shells,...good].map(href=>({href,text:"공개 상품 또는 글의 실제 제목",
    snippet:"설명 "+redirects[0]}));
  rows.push({href:"https://example.org/legit-product",text:"광고로 표시된 실제 상품 URL",ad:true});
  const organic=resultRows(rows,"integrated",30);
  assert.deepEqual(organic.map(r=>r.url),good);
  assert.equal(organic.length,7);
  assert.ok(!JSON.stringify(organic).includes("never-log"));
});

test("serialized Naver DOM drops visible ad cards and trackers before returning any entry",async()=>{
  const {portableSerp}=await import("../scripts/engine_portals.mjs");
  const query="상품 비교", selector="#main_pack a[href^=http]";
  const el=(fields={})=>({getClientRects:()=>[{width:100,height:30}],innerText:"제목",closest:()=>null,
    querySelector:()=>null,querySelectorAll:()=>[],getAttribute:()=>null,...fields});
  const transparent=el({getClientRects:()=>[]});
  const markedCard=el({querySelectorAll:()=>[el()]});
  const normalCard=el({querySelectorAll:()=>[transparent]});
  const actual="https://blog.naver.com/reader/42";
  const normal=el({href:actual,closest:s=>s.startsWith("li,")?normalCard:null});
  const badges=el({href:"https://smartstore.naver.com/reader/products/555",closest:s=>s.startsWith("li,")?markedCard:null});
  const sponsor=el({href:"https://smartstore.naver.com/reader/products/999",
    closest:s=>s.includes("[data-ad-id]")?el():null});
  const tracker=el({href:"https://cr96.shopping.naver.com/adcr?token=never-log"});
  const shorts=el({href:"https://m.naver.com/shorts?token=never-log"});
  const doc={body:{innerText:"검색 목록"},querySelector:()=>null,querySelectorAll:s=>s===selector?
    [normal,badges,sponsor,tracker,shorts]:s==="input[name=query]"?[el({value:query})]:[]};
  const view=vm.runInNewContext("("+portableSerp().toString()+")({provider:'naver'})",{
    URL,document:doc,location:new URL("https://search.naver.com/search.naver?query="+encodeURIComponent(query)),
    getComputedStyle:()=>({visibility:"visible"})});
  assert.deepEqual(Array.from(view.entries,r=>r.href),[actual]);
  assert.ok(!JSON.stringify(view).includes("never-log"));
});


test("exact Naver Clip players and profiles are not text discoveries; unrelated video-named hosts and articles survive",()=>{
  const hrefs=[
    "https://clip.naver.com/shorts/clipid?tracking=private-clip",
    "https://clip.naver.com/player/21?tracking=private-clip",
    "https://clip.naver.com/profile/reviewer?tracking=private-clip",
    "https://clip.naver.com/",
    "https://blog.naver.com/clipauthor/21",
    "https://cafe.naver.com/clipclub/22",
    "https://clip.naver.com.example.org/archive/23",
    "https://videos.example.org/profile/reviewer",
  ];
  const cards=hrefs.map(href=>({href,text:"실제 사례와 읽을 만한 제목",
    snippet:"참고 영상 "+hrefs[0]+" 링크"}));
  const rows=resultRows(cards,"integrated",15);
  assert.deepEqual(rows.map(row=>row.url),hrefs.slice(4));
  assert.ok(!JSON.stringify(rows).includes("private-clip"));
});



function commerceFixture({url="https://booking.example.org/routes/information", title="노선 안내와 수하물 규정",
    body, mode="normal", wrapper=true}={}){
  const menuRows="목록 링크를 차례로 늘어놓은 안내 ".repeat(45).trim();
  const prose=body??(["list","links"].includes(mode)?menuRows:
    "이 노선은 오전에 출발하며 탑승 전에는 서류와 수하물 조건을 확인해야 합니다. ".repeat(35).trim());
  const doc=detailDoc(url);
  const el=(innerText,options={})=>({
    ...detailEl(doc,innerText),closest:()=>null,querySelectorAll:()=>[],contains:()=>false, ...options
  });
  const h1=el(title);
  const outsideImg=el("",{alt:"외부 메뉴 배너"});
  const image=el("",{alt:"본문 이미지"});
  const links=el(menuRows);
  const nav=el("본문으로 반환하면 안 되는 메뉴");
  const secret=el("숨겨진 예약 입력란", {getClientRects:()=>[]});
  const part=el(prose,{querySelectorAll:s=>s==="img"?[image]:
    s==="a,[role=link]"&&mode==="links"?[links]:
    s==="ul,ol,dl,[role=list]"&&mode==="list"?[links]:
    s.startsWith("nav,")&&mode==="form-only"?[nav]:
    s.startsWith("nav,")?[secret]:[]});
  const main=el(title+"\n외부 메뉴는 본문 아님\n"+prose,{
    querySelectorAll:s=>s==="h1"?[h1]:s==="section"?(mode==="no-sections"?[]:[part]):
      s==="img"?[outsideImg,image]:s==="input[type=password]"&&mode==="password"?[el("")]:[]
  });
  const wrap=el("화면 전체 링크 목록 ".repeat(30),{id:"container",contains:x=>x===main});
  const actual=el("기존 구체 본문이 우선해야 합니다. ".repeat(17));
  let preferred=null;
  doc.querySelector=s=>s==="div#main"?main:null;
  doc.querySelectorAll=s=>s==="article"?[preferred==="article"?actual:el("")]:
    s.startsWith("#sct,#sit")?[...(wrapper?[wrap]:[]),...(preferred==="product"?[actual]:[])]:
    s.startsWith(".ArticleError,")&&mode==="challenge"?[el("접근 제한")]:[];
  doc.body=el("전체 body 영역은 읽은 내용에 넣지 않아야 합니다. ".repeat(90));
  const get=(collect,options={})=>vm.runInNewContext("("+portableArticle().toString()+")(args)",{
    document:doc,location:doc.location,URL,URLSearchParams,args:{collect,...options}});
  return {get,title,prose,actual,setPreferred:type=>{preferred=type;}};
}
test("comparison fallback reads a visible H1 and real sections under div#main, excluding wrapper text and images",()=>{
  const f=commerceFixture();
  assert.equal(f.get(false).status,"body-unverified");
  assert.equal(f.get(false,{ready:true}),false);
  const read=f.get(true);
  assert.equal(read.status,"body-read");
  assert.equal(read.extraction,"rendered-main-section");
  assert.equal(read.title,f.title);
  assert.equal(read.body,f.title+"\n\n"+f.prose);
  assert.deepEqual(Array.from(read.image_alt),["본문 이미지"]);
  assert.ok(!read.body.includes("외부 메뉴"));
  assert.equal(f.get(true,{ready:true}),true);
  assert.ok(!("price" in read));
});
test("div#main is not a fallback for menu, list, short labels, nested widgets or absent sections",()=>{
  for(const mode of ["links","list","form-only","no-sections"]){
    const f=commerceFixture({mode});
    assert.equal(f.get(true).status,"body-unverified",mode);
    assert.equal(f.get(true,{ready:true}),false,mode);
  }
  const fragments=commerceFixture({body:Array.from({length:30},(_,i)=>"노선 "+i+" 안내 보기").join("\n")});
  assert.equal(fragments.get(true).status,"body-unverified");
});
test("comparison fallback refuses visible login and challenge even if a useful-looking section is present",()=>{
  for(const settings of [{title:"로그인이 필요합니다"},{title:"Sign in to continue"},
    {mode:"password"},{mode:"challenge"},{url:"https://booking.example.org/auth/login"}]){
    const f=commerceFixture(settings);
    assert.equal(f.get(true).status,"blocked",JSON.stringify(settings));
    assert.equal(f.get(true,{ready:true}),true);
  }
});
test("existing concrete body and commerce block still take priority over public div#main",()=>{
  const f=commerceFixture();
  for(const type of ["article","product"]){
    f.setPreferred(type);
    const result=f.get(true);
    assert.equal(result.status,"body-read");
    assert.equal(result.extraction,"rendered");
    assert.equal(result.body,f.actual.innerText,type);
  }
  const protectedPost=commerceFixture({url:"https://blog.naver.com/two/44",wrapper:false});
  assert.equal(protectedPost.get(true,{wanted:"naver-blog:one:44"}).status,"identity-unverified");
  assert.equal(protectedPost.get(true,{wanted:"naver-blog:two:44"}).status,"body-unverified");
});

test("dispatch suspends exact owned or delegated workspace, including cleanup, without navigating",async()=>{
  const {dispatchAdaptive}=await import("../scripts/engine_portals.mjs");
  const space="adaptive-search-012345abcdef";
  for (const ownership of ["user","agentDelegatedToUser","unknown"]){
    for (const op of ["open","finish"]){
      const ego={
        listTaskSpaces:async()=>[{name:"unrelated",ownership:"user"},{name:space,ownership}],
        useTaskSpace:()=>assert.fail("must not use"),createTaskSpace:()=>assert.fail("must not create")
      };
      assert.deepEqual(await dispatchAdaptive({op,space},ego),{status:"user-control",control:{ownership,workspace:space}});
    }
  }
  let finished=0;
  const owned=await dispatchAdaptive({op:"finish",space},{
    listTaskSpaces:async()=>[{name:space,ownership:"agent"}],
    useTaskSpace:async name=>({finish:async options=>{
      assert.equal(name,space); assert.deepEqual(options,{keep:[]}); finished++;
    }})
  });
  assert.deepEqual(owned,{status:"finished"});
  assert.equal(finished,1);
});
test("control during Ego acquisition, waits, or cleanup returns only typed metadata",async()=>{
  const {dispatchAdaptive}=await import("../scripts/engine_portals.mjs");
  const space="adaptive-search-012345abcdef";
  const sensitive="https://example.org/?token=never-copy";
  const typed=Object.assign(new Error("unhandled wrapper "+sensitive),{name:"AgentDelegatedToUserError"});
  const generic=new Error("User control or takeover: "+sensitive);
  const structured=Object.assign(new Error(sensitive),{details:{ownership:"user",workspace:"unauthorized"}});
  let attempts=0;
  const check=(result,ownership)=>assert.deepEqual(result,{status:"user-control",control:{ownership,workspace:space}});
  check(await dispatchAdaptive({op:"search",space},{listTaskSpaces:async()=>{attempts++;throw structured;}}),"user");
  assert.equal(attempts,1);
  for (const [op,error,ownership] of [["search",typed,"agentDelegatedToUser"],["open",generic,"unknown"]]){
    let evals=0;
    const task={page:()=>({goto:async()=>{},waitForFunction:async()=>{throw error;},evaluate:()=>{evals++;}})};
    const result=await dispatchAdaptive({op,space,url:"https://example.org/post/1",provider:"google",scope:"web",
      query:"공개 주제",limit:3},{listTaskSpaces:async()=>[],createTaskSpace:async()=>task});
    check(result,ownership);
    assert.equal(evals,0);
    assert.ok(!JSON.stringify(result).includes("never-copy"));
  }
  const result=await dispatchAdaptive({op:"finish",space:"delegation?token=never-copy"},{
    listTaskSpaces:async()=>[{name:"delegation?token=never-copy",ownership:"agent"}],
    useTaskSpace:async()=>({finish:async()=>{throw typed;}})
  });
  assert.deepEqual(result,{status:"user-control",control:{ownership:"agentDelegatedToUser"}});
});

const syntheticFarePath="/flights/ko-kr/flights-from-gaon-to-nuri";
const officialFareUrl="https://www.koreanair.com"+syntheticFarePath;
function fareFixture(o={}) {
  const doc=detailDoc(o.url??officialFareUrl), el=(value,options={})=>({
    ...detailEl(doc,value),querySelectorAll:()=>[],querySelector:()=>null,contains:()=>false,...options
  });
  const inView=s=>el(s);
  const notShown=s=>el(s,{getClientRects:()=>[]});
  const row=(spec,traps={})=>{
    const fragments=spec.map(x=>typeof x==="string"?inView(x):x);
    return el(fragments.map(x=>x.innerText).join("\n"),{
      querySelectorAll:s=>s==="time,dd,dt,span,p,strong,div,td"&&!traps.linkOnly?fragments:[],
      ...(traps.reject?{closest:s=>s.includes("nav,header")?inView("hidden context"):null}:{}),
      ...(traps.hidden?{getClientRects:()=>[]}:{}),
    });
  };
  const dailyRows=o.dailyRows?.(row,notShown)??[row(["XAA–YBB","2027년 4월 11일 – 2027년 4월 16일","KRW 274,800","왕복","일반석"])];
  const monthlyRows=o.monthlyRows?.(row)??[row(["2027년 5월","최저가","328,000원","왕복","Economy","업데이트: 7시간 전"])];
  const warning=o.warning??"표시된 운임은 조회 이후 변경될 수 있습니다.";
  const notice=el(warning);
  const generalNote=el("유류할증료와 세금이 요금에 포함되거나 별도로 부과될 수 있습니다.");
  const unusedNotice=el("다른 노선 요금이 과금에 포함될 수 있습니다.");
  const section=(head,rows,note)=>el(head+"\n"+rows.map(x=>x.innerText).join("\n"),{
    querySelectorAll:s=>s==="h2"?[inView(head)]:s==="ul > li,table tbody > tr,[role=row]"?rows:
      s==="p,small,[role=note],[class*=notice],[class*=disclaimer]"&&note?[note]:[]
  });
  const daily=section(o.dailyHeading??"가온 출발 누리행 항공편의 다양한 일자별 가격을 확인하세요",dailyRows,notice);
  const monthly=section(o.monthlyHeading??"가온 출발 누리행 월별 최저가",monthlyRows);
  const unrelated=section("새로나 출발 한결행 월별 최저가",[],unusedNotice);
  unusedNotice.closest=s=>s==="section"?unrelated:null;
  const breadcrumb=el(o.breadcrumb??"가온 (XAA) → 누리 (YBB)",{href:o.breadcrumbUrl??officialFareUrl});
  const main=el("외부 메뉴와 검색 안내 문구 포함",{
    querySelectorAll:s=>s==="h1"?[inView(o.heading??"가온 출발 누리행 항공권")]:
      s==='a[aria-current="page"][href],a[aria-current="true"][href]'&&o.breadcrumb!==false?[breadcrumb]:
      s==="input[type=password]"&&o.password?[inView("로그인")]:
      s==="section"?[daily,monthly,unrelated]:
      s==="small,[role=note],[class*=fare-notice],[class*=fare-disclaimer]"?[generalNote,unusedNotice]:[]
  });
  doc.title=o.docTitle??"가상 노선 운임";
  doc.querySelector=s=>s==="div#main"?main:s==="link[rel=canonical]"&&o.canonical?{href:o.canonical}:null;
  const prose=el("일반 본문에서 노선 규정과 서비스 이용 조건을 설명합니다. ".repeat(8));
  doc.querySelectorAll=s=>s==="article"&&o.prose?[prose]:
    s.startsWith(".ArticleError,")&&o.challenge?[inView("접근 제한")]:[];
  const get=(collect=true,ready=false)=>vm.runInNewContext("("+portableArticle().toString()+")(args)",{
    document:doc,location:doc.location,URL,URLSearchParams,args:{collect,ready,requested:o.requested??officialFareUrl}
  });
  return {get,daily,monthly,prose};
}
const noFareRows=()=>[];
test("verified airline route emits separate dated fare and monthly observations, never a certified total",()=>{
  const f=fareFixture();
  assert.equal(f.get(false).status,"body-unverified");
  const result=f.get();
  assert.equal(result.status,"body-read");
  assert.equal(result.extraction,"rendered-fare-calendar");
  assert.match(result.body,/항공사 표시 운임 표본 \(최종 결제액·재고 미확인\)/u);
  assert.match(result.body,/가온 → 누리 · 2027-04-11 ~ 2027-04-16 · KRW 274,800 · 왕복 · 일반석/u);
  assert.match(result.body,/2027-05 \(월별 표시 최저가\) · 328,000원 · 왕복 · Economy · 업데이트: 7시간 전/u);
  assert.match(result.body,/운임 유의사항: 표시된 운임은 조회 이후 변경/u);
  assert.match(result.body,/유류할증료와 세금/u);
  assert.doesNotMatch(result.body,/외부 메뉴|다른 노선 요금/u);
  assert.equal(f.get(true,true),true);
  assert.ok(!("verified_price" in result));
});
test("unknown host, actual/requested route, localized direction, and IATA disagreement fail closed",()=>{
  const otherPath=syntheticFarePath.replace("-to-nuri","-to-river");
  const missing=noFareRows;
  const cases=[
    {url:"https://www.koreanair.com.example.org"+syntheticFarePath,
     requested:"https://www.koreanair.com.example.org"+syntheticFarePath},
    {url:"https://www.koreanair.com"+otherPath},
    {requested:"https://www.koreanair.com"+otherPath},
    {url:officialFareUrl+"?origin=XXX"},
    {canonical:"https://www.koreanair.com"+otherPath},
    {dailyHeading:"노을 출발 누리행 항공편 일자별 가격",monthlyRows:missing},
    {breadcrumb:false},
    {breadcrumb:"바다 (XAA) → 누리 (YBB)"},
    {breadcrumbUrl:"https://www.koreanair.com"+otherPath},
    {dailyRows:row=>[row(["ZCC–YBB","2027-04-11","KRW 274,800"])],monthlyRows:missing},
    {breadcrumb:"가온 → 누리",monthlyRows:missing},
  ];
  for(const scenario of cases){
    const f=fareFixture(scenario);
    assert.equal(f.get().status,"body-unverified",JSON.stringify(scenario));
    assert.equal(f.get(true,true),false);
  }
});
test("plain links, ordinary lists, ads, widgets, hidden dates, and invalid dates are not fare rows",()=>{
  for(const dailyRows of [
    row=>[row(["XAA–YBB","2027-04-11","KRW 20,000"],{linkOnly:true})],
    row=>[row(["XAA–YBB","2027-04-11","KRW 20,000","프로모션 쿠폰"])],
    row=>[row(["XAA–YBB","2027-04-11","KRW 20,000"],{reject:true})],
    row=>[row(["XAA–YBB","2027-04-11","KRW 20,000"],{hidden:true})],
    (row,hide)=>[row(["XAA–YBB",hide("2027-04-11"),"KRW 20,000"])],
    row=>[row(["XAA–YBB","2027-02-29","KRW 20,000"])],
    row=>[row(["XAA–YBB","2027-04-11","가격 입력","20,000"])],
    row=>[row(["XAA–YBB","2027-05-11 – 2027-04-16","KRW 20,000"])],
    row=>[row(["XAA–YBB","2027-04-11","KRW 20,000","KRW 64,000"])],
  ]){
    assert.equal(fareFixture({dailyRows,monthlyRows:noFareRows}).get().status,"body-unverified");
  }
  const agenda=fareFixture({dailyHeading:"가온 출발 누리행 예약 검색 위젯",monthlyRows:noFareRows});
  assert.equal(agenda.get().status,"body-unverified");
  assert.notEqual(fareFixture({password:true}).get().extraction,"rendered-fare-calendar");
  assert.equal(fareFixture({challenge:true}).get().status,"blocked");
});
test("an existing verified body remains when the fare calendar is present or rejected",()=>{
  const f=fareFixture({prose:true});
  assert.equal(f.get(false).body,f.prose.innerText);
  assert.match(f.get().body,/일반 본문에서 노선 규정/u);
  assert.match(f.get().body,/2027-04-11/u);
  const rejected=fareFixture({prose:true,requested:"https://example.org/fare"});
  assert.equal(rejected.get().extraction,"rendered");
  assert.equal(rejected.get().body,rejected.prose.innerText);
});

test("Latin route heading may match the verified slugs; unlabeled monthly rows need a full month and route heading",()=>{
  const english=fareFixture({heading:"Flights from Gaon (XAA) to Nuri (YBB)",breadcrumb:false,
    dailyHeading:"Flights from Gaon to Nuri, fare calendar",monthlyRows:noFareRows});
  assert.match(english.get().body,/Gaon → Nuri · 2027-04-11/u);
  for(const options of [
    {monthlyHeading:"월별 최저가"},
    {monthlyRows:row=>[row(["5월","최저가","328,000원"])]},
    {monthlyRows:row=>[row(["가온 → 다른 곳","2027년 5월","최저가","328,000원"])]},
  ]){
    assert.equal(fareFixture({dailyRows:noFareRows,...options}).get().status,"body-unverified");
  }
});

function liveMonthlyFixture(options={}) {
  const doc=detailDoc(options.url??officialFareUrl);
  const covered={id:"__next",getAttribute:key=>key==="aria-hidden"?"true":null};
  const el=(txt,spec={})=>({...detailEl(doc,txt),querySelectorAll:()=>[],querySelector:()=>null,
    closest:selector=>options.cookie&&selector.includes("[aria-hidden=true]")?covered:null,
    getAttribute:()=>null,contains:()=>false,children:[],...spec});
  const input=(role,value,spec={})=>el("",{tagName:"INPUT",value,getAttribute:k=>k==="placeholder"?role:null,...spec});
  const inputs=options.inputs?.(input)??[input("출발지","가온 (XAA)"),input("도착지","누리 (YBB)")];
  const card=(month,panel,spec={})=>el(month+"\n"+panel,{
    children:[el("",{tagName:"BUTTON"}),el(month,{tagName:"DIV"}),el(panel,{tagName:"DIV"})],...spec
  });
  const standard="최저가\nKRW 302,400\n8시간 전\n왕복\n일반석";
  const cards=options.cards?.(card,standard)??[
    card("2027년 5월",standard),card("6월",standard.replace("302,400","321,400")),
    card("2027년 7월",standard.replace("302,400","111,000"),{getClientRects:()=>[{width:1,height:1}]}),
  ];
  const screenReader=el("2027년 5월 3일 – 2027년 5월 9일\n가온-누리\nKRW 1,111\n왕복",
    {tagName:"LI",getClientRects:()=>[{width:1,height:1}]});
  const misleadNotice=el("표시 운임과 세금이 면제되거나 포함될 수 있는지 미확인.",
    {tagName:"LI",getClientRects:()=>[{width:1,height:1}]});
  const goodNotice=el("표시된 운임은 바뀔 수 있으며 세금 및 유류할증료가 별도로 부과될 수 있습니다.",{tagName:"LI"});
  const fareH2=options.secondary??"가온 출발 누리행 항공편의 다양한 일자별 가격을 확인하세요";
  const outer=el(fareH2,{
    querySelectorAll:s=>s==="h2"?[el(fareH2)]:
      s==='input[type="text"][placeholder="출발지"],input[type="text"][placeholder="도착지"]'?inputs:
      s===":scope section div"?cards:
      s.startsWith("ul > li,p,small")?[goodNotice,misleadNotice]:
      s.startsWith("ul > li,table")?[screenReader]:[]
  });
  const main=el("전체 화면, 숨겨진 내용, 일반 위젯",{
    querySelectorAll:s=>s==="section"?[outer]:s==="h1"?[el(options.title??"가온 출발 누리행 항공권 - KRW 300,000 부터")]:[]
  });
  doc.querySelector=s=>s==="div#main"?main:
    s==="link[rel=canonical]"&&options.canonical!==false?{href:options.canonical??officialFareUrl}:null;
  const leakedLegacy=el("기존 가이드 본문과 숨은 날짜를 합친 모의 일반 추출 " + screenReader.innerText.repeat(5));
  const cookie=detailEl(doc,"쿠키 사용 설정을 확인하세요");
  doc.querySelectorAll=s=>s==="article"&&options.generic?[leakedLegacy]:
    options.cookie&&s==="[role=dialog],[aria-modal=true],.login_required"?[cookie]:[];
  const get=(collect=true,ready=false)=>vm.runInNewContext("("+portableArticle().toString()+")(args)",{
    document:doc,location:doc.location,URL,URLSearchParams,args:{collect,ready,requested:options.requested??officialFareUrl}});
  return {get,standard};
}
test("known Korean input-bound template emits only real monthly cards and visible fare notices",()=>{
  const fixture=liveMonthlyFixture({generic:true});
  const got=fixture.get();
  assert.equal(got.extraction,"rendered-fare-calendar");
  assert.equal(got.title,"가온 → 누리 항공편 표시 운임");
  assert.match(got.body,/가온 → 누리 · 2027-05 \(월별 표시가\) · KRW 302,400 · 왕복 · 일반석 · 8시간 전/u);
  assert.match(got.body,/6월 \(연도 미표시\) \(월별 표시가\) · KRW 321,400/u);
  assert.match(got.body,/세금 및 유류할증료가 별도로/u);
  assert.doesNotMatch(got.body,/2027년 5월 3일|2027-05-03|KRW 1,111|111,000|300,000|면제되거나|XAA|YBB|기존 가이드/u);
  assert.equal(fixture.get(true,true),true);
  assert.equal(fixture.get(false).extraction,"rendered");
});
test("localized route input proof uses only unique visible role-bound endpoints and exact three URLs",()=>{
  const other=officialFareUrl.replace("-to-nuri","-to-hangyeol");
  for(const flags of [
    {requested:other},{url:other},{canonical:other},{canonical:false},
    {requested:officialFareUrl+"?utm_source=query",url:officialFareUrl+"?utm_source=query"},
    {inputs:i=>[i("출발지","누리 (YBB)"),i("도착지","가온 (XAA)")]},
    {inputs:i=>[i("출발지","가온"),i("도착지","누리 (YBB)")]},
    {inputs:i=>[i("출발지","가온 (XAA)",{getClientRects:()=>[{width:1,height:1}]}),i("도착지","누리 (YBB)")]},
    {inputs:i=>[i("출발지","가온 (XAA)"),i("출발지","가온 (ZCC)"),i("도착지","누리 (YBB)")]},
    {inputs:i=>[i("출발지","가온 (XAA) secret-input"),i("도착지","누리 (YBB)")]},
    {secondary:"누리 출발 가온행 항공편의 일자별 가격"},
  ]){
    const got=liveMonthlyFixture(flags).get();
    assert.equal(got.status,"body-unverified",JSON.stringify(flags));
    assert.ok(!JSON.stringify(got).includes("secret-input"));
  }
  const reorderedForm=liveMonthlyFixture({title:"가온에서 누리까지 항공권 - KRW 300,000 부터",
    inputs:i=>[i("도착지","YBB 누리"),i("출발지","가온 XAA")]});
  assert.equal(reorderedForm.get().extraction,"rendered-fare-calendar");
});
const commaInputs=i=>[i("도착지","YBB, 누리/다른공항, 일본"),i("출발지","XAA, 가온/가상공항, 대한민국")];

test("official Korean comma endpoint format corroborates ordered cities without leaking other input fields",()=>{
  for(const inputs of [commaInputs,i=>[i("출발지","XAA, 가온, 대한민국"),i("도착지","YBB, 누리, 일본")]]){
    const fixture=liveMonthlyFixture({inputs});
    const got=fixture.get();
    assert.equal(got.extraction,"rendered-fare-calendar");
    assert.equal(got.title,"가온 → 누리 항공편 표시 운임");
    assert.match(got.body,/가온 → 누리 · 2027-05 \(월별 표시가\) · KRW 302,400/u);
    assert.doesNotMatch(JSON.stringify(got),/XAA|YBB|가상공항|다른공항|대한민국|일본/u);
    assert.equal(fixture.get(true,true),true);
    assert.equal(fixture.get(false).status,"body-unverified");
  }
});

test("comma endpoint proof fails closed on malformed entries, contradictory cities/codes, or wrong URLs",()=>{
  const bad=[
    "XAA, 가온/가상공항","XAA, 가온/가상공항,","XAA, 가온/가상공항, ",
    "XAA, 가온/, 대한민국","XAA, /가상공항, 대한민국","XAA, 가온/가상/공항, 대한민국",
    "XAA, 가온/가상공항, 대한민국, 빈 필드","XAA,가온/가상공항,대한민국",
    "XAA, 가온/가상공항, 1234","X1A, 가온/가상공항, 대한민국",
    "xaa, 가온/가상공항, 대한민국","XAAA, 가온/가상공항, 대한민국",
    "XAA, 누리/가온, 대한민국","XAA, 다른곳/가온, 대한민국",
    "YBB, 가온/가상공항, 대한민국","XAA, 가온/가상공항, https://example.org?token=private-shape",
  ];
  for(const raw of bad){
    const result=liveMonthlyFixture({inputs:i=>[i("출발지",raw),i("도착지","YBB, 누리, 일본")]}).get();
    assert.equal(result.status,"body-unverified",raw);
    assert.doesNotMatch(JSON.stringify(result),/private-shape|가상공항|대한민국/u);
  }
  const wrongCitySameHeadingCode={title:"가온 (XAA) 출발 누리 (YBB)행 항공권",
    secondary:"새빛 (XAA) 출발 누리 (YBB)행 항공편 일자별 가격"};
  const wrongInputCode={title:"가온 (ZCC) 출발 누리 (YBB)행 항공권"};
  for(const flags of [wrongCitySameHeadingCode,wrongInputCode,{canonical:false},
    {canonical:officialFareUrl+"?from=XAA"},{requested:officialFareUrl+"?x=one",url:officialFareUrl+"?x=one"},
    {url:officialFareUrl.replace("-to-nuri","-to-hangyeol")}]){
    assert.equal(liveMonthlyFixture({inputs:commaInputs,...flags}).get().status,"body-unverified");
  }
});

test("a cookie modal with hidden application never exposes the underlying comma-route fares or prose",()=>{
  const fixture=liveMonthlyFixture({inputs:commaInputs,cookie:true,generic:true});
  for(const collect of [true,false]){
    assert.equal(fixture.get(collect).status,"body-unverified");
    assert.equal(fixture.get(collect,true),false);
    assert.doesNotMatch(JSON.stringify(fixture.get(collect)),/302,400|KRW|XAA|YBB|본문/u);
  }
});

test("one-pixel, misshapen, ambiguous and transaction-incomplete month panels are not results",()=>{
  for(const cards of [
    (card,s)=>[card("2027년 5월",s,{getClientRects:()=>[{width:1,height:1}]})],
    card=>[card("2027년 5월","KRW 302,400\nKRW 325,400\n왕복\n일반석")],
    card=>[card("2027년 5월","KRW 302,400\n왕복")],
    card=>[card("2027년 5월","KRW 302,400\n왕복\n일반석\n다른 곳 → 가온")],
    card=>[card("2027년 5월","KRW 302,400\n회원 전용\n왕복\n일반석")],
    (card,s)=>[card("2027년 5월 10일",s)],
    (card,s)=>[card("2027년 5월",s,{children:[]})],
    (card,s)=>{
      const e=card("2027년 5월",s);
      e.children[2].querySelectorAll=()=>[{innerText:"KRW 1,100",getClientRects:()=>[{width:1,height:1}]}];
      return [e];
    },
    (card,s)=>{
      const e=card("2027년 5월",s);
      e.closest=selector=>selector==="section"?{querySelectorAll:()=>[{
        innerText:"누리 출발 가온행 다른 노선",getClientRects:()=>[{width:100,height:20}],
        ownerDocument:e.ownerDocument,closest:()=>null
      }]}:null;
      return [e];
    },
  ]){
    assert.equal(liveMonthlyFixture({cards}).get().status,"body-unverified");
  }
});
