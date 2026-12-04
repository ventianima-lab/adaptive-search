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
