import test from "node:test";
import assert from "node:assert/strict";
import { naverArticleResults } from "../scripts/korean_portals.mjs";

test("does not discard all Naver results when title links announce a new window", () => {
  const href = "https://blog.naver.com/example/123456789";
  const result = naverArticleResults([
    {href, text:"2026.12.01.\n새 창 열림"}, {href, text:"수리 후기\n새 창 열림"},
    {href, text:"다시 나온 본문 요약"}
  ], "blog");
  assert.deepEqual(result, [{rank:1, title:"수리 후기", url:href}]);
});

test("preserves numeric cafe route and strips transport query", () => {
  const href = "https://cafe.naver.com/f-e/cafes/10/articles/1";
  assert.equal(naverArticleResults([{href:href+"?tracking=sample", text:"후기"}], "cafe")[0].url, href);
});

test("a numeric media link cannot claim the title or consume the article budget", () => {
  const post = "https://cafe.naver.com/example/135";
  const other = "https://cafe.naver.com/example/200";
  const anchors = [
    {href:post,text:"2"}, {href:other,text:"17"},
    {href:post,text:"유리에 금이 갔어요"}, {href:post,text:"본문 미리보기"},
    {href:other,text:"두 번째 후기"}
  ];
  assert.deepEqual(naverArticleResults(anchors,"cafe",1), [{rank:1,title:"유리에 금이 갔어요",url:post}]);
  assert.equal(naverArticleResults([{href:post,text:"1984",isTitle:true}],"cafe")[0].title,"1984");
});
import {findNaverCafeReadHref} from "../scripts/korean_portals.mjs";
test("uses the observed Naver Cafe navigation link while preserving a clean article identity",()=>{
  const clean="https://cafe.naver.com/example/17";
  const link=clean+"?art=example";
  assert.equal(findNaverCafeReadHref([{href:clean+"0"},{href:link}],clean),link);
  assert.equal(findNaverCafeReadHref([{href:"https://user@cafe.naver.com/example/17"}],clean),null);
  assert.equal(findNaverCafeReadHref([{href:"https://example.org/example/17"}],clean),null);
});
