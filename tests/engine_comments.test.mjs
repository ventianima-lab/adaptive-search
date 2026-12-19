import test from "node:test";
import assert from "node:assert/strict";
import {expandComments} from "../scripts/engine_comments.mjs";

const href="https://gall.dcinside.com/mgallery/board/view/?id=galaxy&no=8";
const one={id:"comment_li_1",parent:null,text:"first"};
const two={id:"comment_li_2",parent:one.id,text:"reply"};
const doc=(rows,more=true,count=2)=>({status:"body-read",url:href,body:"verified body",
  comment_rows:rows,comments:rows.map(x=>x.text),comment_count:count,comment_more:more});
function setup(results,{blocked=false,target=true,takeover=false}={}){
  let attempts=0,reads=0;
  const page={url:async()=>href,evaluate:async()=>({url:href,snapshot:"one",blocked,container:true,target}),
    click:async selector=>{assert.match(selector,/^css=\[data-adaptive-comment-read=/);attempts++;
      if(takeover)throw Error("user-control transferred");},waitForFunction:async()=>true};
  return {page,read:async()=>results[reads++],stats:()=>({attempts,reads})};
}

test("merges new IDs, excludes duplicates and retains reply parent",async()=>{
  const s=setup([doc([one,two],false)]);
  const r=await expandComments(s.page,doc([one]),s.read,2);
  assert.equal(r.body,"verified body"); assert.deepEqual(r.comment_rows,[one,two]);
  assert.equal(r.comment_attempts,1);assert.equal(r.comment_pages,2);
  assert.equal(r.comments_status,"visible-count-matched");
});

test("never loops across identical pagination",async()=>{
  const s=setup([doc([one])]);
  const r=await expandComments(s.page,doc([one]),s.read,5);
  assert.equal(r.comment_stop,"unchanged"); assert.deepEqual(s.stats(),{attempts:1,reads:1});
  assert.equal(r.comments_status,"partial");
});

test("different post or board is never merged",async()=>{
  const s=setup([{...doc([two],false),url:href.replace("galaxy","otherboard")}]);
  const r=await expandComments(s.page,doc([one]),s.read,3);
  assert.equal(r.comment_stop,"identity-changed");assert.deepEqual(r.comments,["first"]);
});

test("equal text under different IDs stays aligned and changing cafe frames halt",async()=>{
  const duplicate={...two,text:one.text};
  const s=setup([doc([one,duplicate],false)]);
  const result=await expandComments(s.page,doc([one]),s.read,1);
  assert.deepEqual(result.comments,["first","first"]);
  const cafe="https://cafe.naver.com/slug/45";
  const page={...s.page,url:async()=>cafe};
  const first={...doc([one]),url:cafe,frame_url:"https://cafe.naver.com/ca-fe/cafes/123/articles/45",cafe_id:"456"};
  assert.equal((await expandComments(page,first,s.read,1)).comment_stop,"identity-unverified");
});

test("zero budget, no verified target, blocked and user control do not cause repeated actions",async()=>{
  for(const [opts,budget,want,attempts] of [[{},0,"budget",0],[{target:false},2,"no-verified-control",0],
    [{blocked:true},2,"blocked",0],[{takeover:true},2,"user-control",1]]){
    const s=setup([] ,opts);
    const r=await expandComments(s.page,doc([one]),s.read,budget);
    assert.equal(r.comment_stop,want);assert.deepEqual(s.stats(),{attempts,reads:0});
  }
});

test("conflicting duplicate parent preserves partial status",async()=>{
  const s=setup([doc([{...one,text:"changed"},two],false)]);
  const r=await expandComments(s.page,doc([one]),s.read,1);
  assert.equal(r.comments_status,"partial");
  assert.equal(r.comment_rows[0].text,"first");
});

test("not enough evidence is not labeled an empty comment section",async()=>{
  const s=setup([], {target:false});
  assert.equal((await expandComments(s.page,doc([],false,0),s.read,1)).comments_status,"none");
  assert.equal((await expandComments(s.page,doc([],false,null),s.read,1)).comments_status,"unread");
  await assert.rejects(expandComments(s.page,doc([one]),s.read,6));
});

test("a missing reply parent keeps a numerically matched list partial",async()=>{
  const s=setup([]);
  const result=await expandComments(s.page,doc([two],false,1),s.read,2);
  assert.equal(result.comments_status,"partial");
  assert.equal(result.comment_stop,"parent-unavailable");
  assert.equal(result.missing_comment_parents,1);
  assert.equal(s.stats().attempts,0);
});
