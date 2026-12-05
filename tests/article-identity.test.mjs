import test from "node:test";
import assert from "node:assert/strict";
import { articleKey, publicResultUrl } from "../benchmarks/blind/article_url.mjs";
import { naverArticleResults } from "../scripts/korean_portals.mjs";

test("matches the exact board and post across mobile and desktop routes", () => {
  const key = articleKey("https://m.dcinside.com/board/galaxy/123");
  assert.equal(key, articleKey("https://gall.dcinside.com/mgallery/board/view/?no=123&id=galaxy"));
  assert.notEqual(key, articleKey("https://gall.dcinside.com/mgallery/board/view/?id=galaxy&no=1234"));
  assert.notEqual(key, articleKey("https://example.org/path?id=galaxy&no=123"));
});

test("retains query-based document IDs and excludes sensitive links", () => {
  const url = "https://www.youtube.com/watch?v=abc";
  assert.equal(publicResultUrl(url + "&utm_campaign=x"), url);
  assert.notEqual(articleKey(url), articleKey(url.replace("abc", "def")));
  assert.equal(publicResultUrl(url + "&access_token=sample"), null);
});

test("recognizes PostView and deduplicates it against a mobile article", () => {
  const legacy = "https://blog.naver.com/PostView.naver?blogId=writer&logNo=123";
  const mobile = "https://m.blog.naver.com/writer/123";
  assert.equal(articleKey(legacy), articleKey(mobile));
  assert.deepEqual(naverArticleResults([{href:legacy,text:"후기"},{href:mobile,text:"후기"}],"blog"),
    [{rank:1,title:"후기",url:"https://blog.naver.com/writer/123"}]);
});
