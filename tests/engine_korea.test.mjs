import test from "node:test";
import assert from "node:assert/strict";
import {interpretKorea,koreaRoute} from "../scripts/engine_korea.mjs";

const query="실사용 후기";
function simulate(provider,scope,cards,changes={}){
  const url=koreaRoute(provider,scope,query).href;
  return interpretKorea({url,visibleQuery:query,cards,...changes},{provider,scope,query,limit:10});
}

test("Daum requires the actual requested scope and typed phrase",()=>{
  const link={href:"https://cafe.daum.net/friends/abc/55",title:"게시글"};
  const mixed=koreaRoute("daum","integrated",query).href;
  assert.equal(simulate("daum","cafe",[link],{url:mixed}).status,"scope-or-query-unverified");
  assert.equal(simulate("daum","cafe",[link],{visibleQuery:"다른 이름"}).status,"scope-or-query-unverified");
  assert.equal(simulate("daum","cafe",[link],{active:"통합"}).status,"scope-or-query-unverified");
  const rec=simulate("daum","cafe",[link,{...link,href:"https://cafe.daum.net/friends"},link],{active:"카페"});
  assert.equal(rec.results.length,1);
  assert.equal(rec.results[0].url,link.href);
});

test("blocked, empty and selector failure stay distinct",()=>{
  assert.equal(simulate("daum","integrated",[],{denied:true}).status,"blocked");
  assert.equal(simulate("daum","integrated",[]).status,"results-unverified");
  assert.equal(simulate("daum","integrated",[],{empty:true}).status,"empty");
  assert.throws(()=>koreaRoute("shopping","other",query));
});

test("shopping keeps product keys and never follows inferred tracking/ad destinations",()=>{
  const item={title:"모델번호 A",href:"https://prod.danawa.com/info/?pcode=1745209893&tracking=private",snippet:"44,500원"};
  const r=simulate("shopping","danawa",[{...item,ad:true},item,item,{...item,href:"https://prod.danawa.com.evil.example/info/?pcode=123"}]);
  assert.deepEqual(r.results,[{rank:1,url:"https://prod.danawa.com/info/?pcode=1745209893",title:item.title,snippet:item.snippet}]);
  const n=simulate("shopping","naver",[{...item,href:"https://smartstore.naver.com/shop/products/123?tracking=1"},
    {...item,href:"https://adcr.naver.com/click/123"},{...item,href:"https://shop.naver.com/"},item]);
  assert.equal(n.results.length,1);
  assert.equal(n.results[0].url,"https://smartstore.naver.com/shop/products/123");
});


test("Daum rejects unobserved, conflicting and unknown tabs/duplicate queries",()=>{
  const card={title:"원문 기사",href:"https://v.daum.net/v/20261219"};
  const base=koreaRoute("daum","web",query);
  const check=(change)=>simulate("daum","web",[card],change);
  assert.equal(check({}).status,"scope-or-query-unverified");
  assert.equal(check({active:["웹문서","통합검색"]}).status,"scope-or-query-unverified");
  assert.equal(check({active:["웹문서"]}).status,"applied");
  base.searchParams.append("q","다른 검색");
  assert.equal(check({url:base.href,active:["웹문서"]}).status,"scope-or-query-unverified");
  base.searchParams.set("w","news");
  assert.equal(simulate("daum","integrated",[card],{url:base.href}).actual_scope,null);
  const integrated=koreaRoute("daum","integrated",query);
  assert.equal(check({url:integrated.href,active:["통합검색"]}).actual_scope,"integrated");
});

test("Daum Cafe deduplicates mobile referral and rejects profiles/roots",()=>{
  const card={title:"원본 게시글",href:"https://m.cafe.daum.net/friends/abc/55?ref=home"};
  const rows=[card,{...card,href:"https://cafe.daum.net/friends/abc/55#comments"},
    {...card,href:"https://cafe.daum.net/profile/abc/55"},{...card,href:"https://cafe.daum.net/friends/abc/list"},
    {...card,href:"https://v.daum.net/v/123"},{...card,href:"https://cafe.daum.net/friends/abc/56",profile:true}];
  assert.deepEqual(simulate("daum","cafe",rows,{active:"카페"}).results.map(x=>x.url),["https://cafe.daum.net/friends/abc/55"]);
});

test("shopping keys are provider-specific: ambiguous ids and cross-host imitations cannot be promoted",()=>{
  const product=(href)=>({title:"상품 결과",href});
  const danawa=simulate("shopping","danawa",[product("https://prod.danawa.com/info/?pcode=111&pcode=222")]);
  assert.equal(danawa.status,"results-unverified");
  const naver=simulate("shopping","naver",[
    "https://search.shopping.naver.com/store/products/222",
    "https://smartstore.naver.com/catalog/333","https://search.shopping.naver.com/catalog/111",
    "https://shopping.naver.com/catalog/111?utm_source=demo","https://m.smartstore.naver.com/store/products/111/?tracking=x",
    "https://smartstore.naver.com/store/products/111"].map(product));
  assert.deepEqual(naver.results.map(x=>x.url),["https://search.shopping.naver.com/catalog/111","https://smartstore.naver.com/store/products/111"]);
});

test("in-page search adapter uses rendered evidence and a single visit; stale/suspended/error pages fail closed",async()=>{
  const {searchKorea}=await import("../scripts/engine_korea.mjs");
  const req={provider:"daum",scope:"web",query,limit:2};
  const url=koreaRoute(req.provider,req.scope,query).href;
  const row={href:"https://example.org/item/1",title:"원문",snippet:""};
  const mock=(change={})=>({goto:async target=>{assert.equal(target,url);return {};},
    waitForFunction:async()=>{},url:async()=>url,
    evaluate:async()=>({url,visibleQuery:query,active:["웹문서"],cards:[row]}),...change});
  assert.equal((await searchKorea(mock(),req)).status,"applied");
  assert.equal((await searchKorea(mock({url:async()=>url+"x"}),req)).status,"stale-dom");
  assert.equal((await searchKorea(mock({goto:async()=>({dialog:true}),dismissDialog:async()=>{throw Error("still open");}}),req)).status,"dialog-unresolved");
});



test("serialized page extraction distinguishes product card, visible gate, empty marker and selector failure",async()=>{
  const vm=await import("node:vm");
  const {searchKorea}=await import("../scripts/engine_korea.mjs");
  const req={provider:"shopping",scope:"danawa",query,limit:5};
  const url=koreaRoute(req.provider,req.scope,query).href;
  const el=(fields={})=>({getClientRects:()=>[{}],closest:()=>null,querySelector:()=>null,...fields});
  const item=el();
  const a=el({href:"https://prod.danawa.com/info/?pcode=111",innerText:"보안문자 책상",
    closest:s=>s.startsWith(".prod_item")||s.startsWith(".product_list")?item:null});
  const simulateDom=async({links=[],marker=[],gate=[],body="",hasInput=true,title="쇼핑 검색"})=>{
    const input=el({value:query});
    const doc={title,body:{innerText:body},querySelectorAll:s=>{
      if(s.startsWith("input[name=q]"))return hasInput?[input]:[];
      if(s.startsWith(".product_list .prod_name"))return links;
      if(s.startsWith(".no_result"))return marker;
      if(s.startsWith("#captcha"))return gate;
      return [];
    }};
    const invoke=(fn,args)=>vm.runInNewContext("("+fn.toString()+")(args)",{
      URL,args,document:doc,location:{href:url},getComputedStyle:()=>({visibility:"visible"})});
    const page={goto:async()=>({}),waitForFunction:async(fn,args)=>invoke(fn,args),evaluate:async(fn,args)=>invoke(fn,args),url:async()=>url};
    return searchKorea(page,req);
  };
  const lead=await simulateDom({links:[a],body:"보안문자 책상 검색 결과"});
  assert.equal(lead.status,"applied");
  assert.equal(lead.results[0].url,"https://prod.danawa.com/info/?pcode=111");
  assert.equal((await simulateDom({body:"추천상품: 검색 결과가 없습니다라는 책"})).status,"results-unverified");
  assert.equal((await simulateDom({marker:[el({innerText:"검색 결과가 없습니다"})]})).status,"empty");
  assert.equal((await simulateDom({gate:[el()],links:[a]})).status,"blocked");
  assert.equal((await simulateDom({hasInput:false,body:"현재 서비스 접속이 불가합니다."})).status,"blocked");
});


function node(fields={}){
  return {getClientRects:()=>[{}],innerText:"",closest:()=>null,querySelector:()=>null,
    querySelectorAll:()=>[],getAttribute:()=>null,...fields};
}
function anchor(href,title,ancestors={}){
  return node({href,innerText:title,closest:s=>s.split(",").map(x=>ancestors[x.trim()]).find(Boolean)??null});
}

async function rendered(provider,scope,{url,docNodes={},title="공개 검색"}){
  const vm=await import("node:vm");
  const {searchKorea}=await import("../scripts/engine_korea.mjs");
  const start=koreaRoute(provider,scope,query).href;
  const doc={title,body:{innerText:""},querySelectorAll:s=>[...new Set(s.split(",")
    .flatMap(x=>docNodes[x.trim()]??[]))]};
  const evaluate=(fn,args)=>vm.runInNewContext("("+fn.toString()+")(args)",{
    URL,args,document:doc,location:{href:url},getComputedStyle:()=>({visibility:"visible"})});
  let visits=0;
  const page={goto:async target=>{visits++;assert.equal(target,start);return {};},url:async()=>url,
    waitForFunction:async(fn,args)=>evaluate(fn,args),evaluate:async(fn,args)=>evaluate(fn,args)};
  const report=await searchKorea(page,{provider,scope,query,limit:5});
  assert.equal(visits,1);
  return report;
}

test("Daum live-shaped fusion filter outranks integrated global tab; ads and wrapping links never enter results",async()=>{
  const docRoot=node(), active=node({innerText:"카페"}), portalTab=node({innerText:"선택된 항목\n통합"});
  const good=anchor("https://cafe.daum.net/friends/abc/55","원글",{".c-item-doc":docRoot});
  const adClasses=[".ad_sch",".c-list-ad",".list_ad",".c-item-ad"];
  const ads=adClasses.map((klass,i)=>anchor("https://cafe.daum.net/friends/abc/"+String(60+i),
    "광고 경로",{[klass]:node(),".c-item-doc":docRoot}));
  const redirect=anchor("https://ader.naver.com/redirect?url=https%3A%2F%2Fcafe.daum.net%2Ffriends%2Fabc%2F64","경유",{".c-item-doc":docRoot});
  const nodes={"#q":[node({value:query})],"#daumGnb li.on a.tab_tit":[portalTab],"#daumGnb .on":[node({innerText:"전체선택됨"})],
    "#daumContent .c-sub-sort .on":[active],".c-item-doc .tit-g a":[good,...ads,redirect]};
  const url=koreaRoute("daum","cafe",query).href;
  const res=await rendered("daum","cafe",{url,docNodes:nodes});
  assert.equal(res.status,"applied");
  assert.deepEqual(res.results.map(r=>r.url),[good.href]);
  assert.equal((await rendered("daum","cafe",{url,docNodes:{...nodes,"#daumContent .c-sub-sort .on":[]}})).status,"scope-or-query-unverified");
  const totals=koreaRoute("daum","integrated",query).href;
  assert.equal((await rendered("daum","integrated",{url:totals,docNodes:nodes})).status,"applied");
  const fallback=await rendered("daum","cafe",{url:totals+"&col=cafe",docNodes:nodes});
  assert.equal(fallback.actual_scope,"integrated");
  assert.equal(fallback.status,"scope-or-query-unverified");
});

test("Daum web scope requires its matching scoped label even if the exact web URL is shown",async()=>{
  const url=koreaRoute("daum","web",query).href;
  const article=anchor("https://example.org/article/42","문서 원문");
  const base={"#q":[node({value:query})],"#daumGnb li.on a.tab_tit":[node({innerText:"통합"})],
    ".c-item-doc a.tit_main":[article]};
  const scoped=text=>({...base,".c-sub-sort .on":[node({innerText:text})]});
  assert.equal((await rendered("daum","web",{url,docNodes:scoped("웹문서 선택됨")})).status,"applied");
  assert.equal((await rendered("daum","web",{url,docNodes:scoped("추천 웹문서 선택됨")})).status,"scope-or-query-unverified");
  assert.equal((await rendered("daum","web",{url,docNodes:base})).status,"scope-or-query-unverified");
  const legacy=new URL(url);legacy.searchParams.set("w","web");legacy.searchParams.delete("col");
  assert.equal((await rendered("daum","web",{url:legacy.href,docNodes:scoped("웹문서")})).status,"applied");
});

test("Danawa root redirect needs visible search-input and product sequence cards, never a bridge URL",async()=>{
  const url=new URL(koreaRoute("shopping","danawa",query));url.pathname="/";
  const rowSelector="#DnwSearchContents li[data-product-seq]",card=node({getAttribute:k=>k==="data-product-seq"?"777":null});
  const direct=anchor("https://prod.danawa.com/info/?pcode=777&query_token=hidden","오픈형 헤드폰 X7",{[rowSelector]:card,"#DnwSearchContents":card,li:card});
  const bridge=anchor("https://search.danawa.com/bridge?to=https%3A%2F%2Fprod.danawa.com%2Finfo%2F%3Fpcode%3D777","판매처 경유",{[rowSelector]:card,"#DnwSearchContents":card,li:card});
  const nodes={"input[id^='search-input-']":[node({value:query})],[rowSelector]:[card],
    [rowSelector+" .prod_name a"]:[direct,bridge],[rowSelector+" a[href*='bridge']"]:[bridge]};
  const result=await rendered("shopping","danawa",{url:url.href,docNodes:nodes});
  assert.equal(result.status,"applied");
  assert.equal(result.candidate_count,1);
  assert.deepEqual(result.results.map(r=>r.url),["https://prod.danawa.com/info/?pcode=777"]);
  const noDirect=await rendered("shopping","danawa",{url:url.href,docNodes:{...nodes,[rowSelector+" .prod_name a"]:[bridge]}});
  assert.equal(noDirect.status,"cards-without-direct-results");
  assert.equal(noDirect.candidate_count,1);
  assert.equal((await rendered("shopping","danawa",{url:url.href,docNodes:{...nodes,"input[id^='search-input-']":[node({value:"다른 검색어"})]}})).status,"scope-or-query-unverified");
  url.pathname="/nope/";
  assert.equal((await rendered("shopping","danawa",{url:url.href,docNodes:nodes})).status,"unexpected-route");
});

test("Naver cards including opaque normal titles and Super Saving ads are not zero results",async()=>{
  const url=koreaRoute("shopping","naver",query).href;
  const ordinary="[class*='product_item__']",saving="[class*=superSavingProduct]";
  const normal=node(), promoted=node({closest:s=>s.split(",").includes(saving)?promoted:null});
  const opaque=anchor("https://cr.shopping.naver.com/adcr?url=https%3A%2F%2Fsearch.shopping.naver.com%2Fcatalog%2F12","일반 제목",{[ordinary]:normal});
  const ad=anchor("https://search.shopping.naver.com/catalog/21","슈퍼적립",{[saving]:promoted});
  const direct=anchor("https://smartstore.naver.com/shop/products/31","공개 상세",{[ordinary]:normal});
  const names="[class*=product_title] a";
  const nodes={"input[name=query]":[node({value:query})],[ordinary]:[normal],[saving.replace("superSavingProduct","'superSavingProduct'")]:[promoted],
    [names]:[opaque,ad],"a[href*='/catalog/']":[ad],".no_result":[node({innerText:"검색 결과가 없습니다"})]};
  const result=await rendered("shopping","naver",{url,docNodes:nodes});
  assert.equal(result.status,"cards-without-direct-results");
  assert.equal(result.candidate_count,1);
  assert.deepEqual(result.results,[]);
  const accepted=await rendered("shopping","naver",{url,docNodes:{...nodes,[names]:[opaque,ad,direct], "a[href*='/products/']":[direct]}});
  assert.equal(accepted.status,"applied");
  assert.equal(accepted.candidate_count,1);
  assert.deepEqual(accepted.results.map(r=>r.url),[direct.href]);
});


test("Danawa title p/anchor accepts only its own sequenced product and rejects price-only labels",async()=>{
  const url=new URL(koreaRoute("shopping","danawa",query));url.pathname="/";
  const rowSelector="#DnwSearchContents li[data-product-seq]", nameSelector=rowSelector+" p a[href*='/info/']";
  const card=node({getAttribute:k=>k==="data-product-seq"?"777":null});
  const to=(code,title,nearest=card)=>anchor("https://prod.danawa.com/info/?pcode="+code,title,
    {[rowSelector]:card,"#DnwSearchContents":card,li:nearest});
  const good=to("777","온이어 헤드폰 모델 A");
  const price=to("777","36,500원");
  const wrong=to("778","다른 카드의 상품명");
  const nested=to("777","가짜 하위 목록 제목",node());
  const nodes={"input[id^='search-input-']":[node({value:query})],[rowSelector]:[card],
    [nameSelector]:[price,wrong,nested,good]};
  const out=await rendered("shopping","danawa",{url:url.href,docNodes:nodes});
  assert.deepEqual(out.results.map(r=>[r.title,r.url]),[[good.innerText,good.href]]);
  const bad=await rendered("shopping","danawa",{url:url.href,docNodes:{...nodes,[nameSelector]:[price,wrong]}});
  assert.equal(bad.status,"cards-without-direct-results");
});
