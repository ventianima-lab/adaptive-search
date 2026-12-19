import test from "node:test";
import assert from "node:assert/strict";
import {
  assessComments,
  buildKoreanQueryVariants,
  buildPortalSearchLinks,
  canonicalizeNaverCafePostUrl,
  classifyGenerationRelation,
  classifyNaverCafeFrame,
  inferActualScope,
  verifyAppliedSearch,
} from "../scripts/korean_portals.mjs";

test("builds distinct portal and channel links without rewriting the query", () => {
  const query = "디시좀 찾아봐 kt 올갈이";
  const links = buildPortalSearchLinks(query);
  assert.deepEqual(links.map(({ portal, channel }) => `${portal}:${channel}`), [
    "google:web",
    "naver:integrated",
    "naver:blog",
    "naver:cafe",
    "daum:web",
    "daum:cafe",
  ]);
  for (const item of links) {
    const url = new URL(item.url);
    assert.equal(url.searchParams.get(item.portal === "google" ? "q" : item.portal === "daum" ? "q" : "query"), query);
  }
  assert.equal(new URL(links[3].url).searchParams.get("ssc"), "tab.cafe.all");
  for(const [i,scope] of [[4,"web"],[5,"cafe"]]){
    assert.equal(new URL(links[i].url).searchParams.get("w"),"fusion");
    assert.equal(new URL(links[i].url).searchParams.get("col"),scope);
  }
});

test("does not mistake a requested legacy filter for actual Naver scope", () => {
  assert.equal(inferActualScope("naver", "https://search.naver.com/search.naver?where=article&query=KT"), "integrated");
  assert.equal(inferActualScope("naver", "https://search.naver.com/search.naver?where=blog&query=KT"), "integrated");
  assert.equal(inferActualScope("naver", "https://search.naver.com/search.naver?ssc=tab.cafe.all&query=KT"), "cafe");
  assert.equal(inferActualScope("naver", "https://search.naver.com/search.naver?ssc=tab.blog.all&query=KT"), "blog");
  assert.equal(inferActualScope("daum", "https://search.daum.net/search?q=KT&w=tot"), "integrated");
});

test("checks the visible query and actual selected scope independently", () => {
  assert.deepEqual(verifyAppliedSearch({
    expectedQuery: "KT   올갈이",
    visibleQuery: "KT 올갈이",
    expectedScope: "cafe",
    actualScope: "integrated",
  }), { applied: false, queryMatches: true, scopeMatches: false, status: "mismatch" });
});

test("canonicalizes a verified Naver Cafe identity and drops transport tokens", () => {
  assert.deepEqual(canonicalizeNaverCafePostUrl(
    "https://cafe.naver.com/anycallusershow/5178333?art=temporary-token#comment",
  ), {
    url: "https://cafe.naver.com/anycallusershow/5178333",
    cafeId: "anycallusershow",
    articleId: "5178333",
    identity: "anycallusershow:5178333",
  });
  assert.throws(() => canonicalizeNaverCafePostUrl("https://example.com/anycallusershow/5178333"), /Naver Cafe/);
  assert.throws(() => canonicalizeNaverCafePostUrl("https://cafe.naver.com/anycallusershow"), /article/);
});

test("identifies the Naver Cafe article iframe separately from the shell", () => {
  assert.equal(classifyNaverCafeFrame({ id: "cafe_main", src: "https://cafe.naver.com/ArticleRead.nhn" }), "article-frame");
  assert.equal(classifyNaverCafeFrame({ title: "삼성스마트폰 : 네이버 카페" }), "cafe-shell");
  assert.equal(classifyNaverCafeFrame({ id: "other" }), "other-frame");
});

test("reports comments as full only when IDs, displayed count, and pagination reconcile", () => {
  assert.equal(assessComments({ displayedCount: 2, observedIds: ["1", "2"], paginationComplete: true }).status, "full");
  assert.equal(assessComments({ displayedCount: 15, observedIds: ["1", "2"], paginationComplete: true }).status, "partial");
  assert.equal(assessComments({ displayedCount: 0, explicitZero: true }).status, "none");
  assert.equal(assessComments({ displayedCount: 0, paginationComplete: true }).status, "partial");
  assert.equal(assessComments({ access: "denied", displayedCount: 15 }).status, "blocked");
  assert.equal(assessComments({ access: "unread" }).status, "unread");
});

test("keeps generation-mismatched finds as leads, not same-generation proof", () => {
  assert.equal(classifyGenerationRelation("Fold7", "Fold8"), "related-lead-generation-mismatch");
  assert.equal(classifyGenerationRelation("Fold7", "Fold7"), "generation-match");
  assert.equal(classifyGenerationRelation("Fold7", undefined), "generation-unconfirmed");
});

test("expands Korean phrase families one term at a time", () => {
  const variants = buildKoreanQueryVariants("KT", [["올갈이", "전체교체"], ["힌지 찍힘", "외관파손"]]);
  assert.deepEqual(variants.map((item) => item.query), [
    "KT 올갈이", "KT 전체교체", "KT 힌지 찍힘", "KT 외관파손",
  ]);
  assert.ok(variants.every((item) => item.observed === false));
});
