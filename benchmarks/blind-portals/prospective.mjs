import {createHash} from "node:crypto";
import fs from "node:fs/promises";
import {articleKey, publicResultUrl} from "../blind/article_url.mjs";

export const POLICY_VERSION = "prospective-followup-cli-v1";
export const hash = bytes => createHash("sha256").update(bytes).digest("hex");
export const parseJson = bytes => JSON.parse(bytes.toString("utf8").replace(/^\uFEFF/, ""));
export const writeJson = (file, value) => fs.writeFile(file, JSON.stringify(value, null, 2) + "\n");

const nonempty = value => typeof value === "string" && value.trim() !== "";

export function validateCases(cases) {
  if (!Array.isArray(cases) || !cases.length) throw new Error("Expected prospective cases");
  const ids = new Set();
  for (const c of cases) {
    if (!/^[\w-]+$/.test(c.id ?? "") || ids.has(c.id) ||
        !["query", "question"].every(field => nonempty(c[field])) ||
        !["subject", "terms", "pivots"].every(field => Array.isArray(c[field]) && c[field].every(nonempty)) ||
        !["blog", "cafe"].includes(c.channel)) {
      throw new Error("Invalid prospective case");
    }
    ids.add(c.id);
    if (c.googleSecondQuery !== undefined && !nonempty(c.googleSecondQuery)) {
      throw new Error("Invalid googleSecondQuery for " + c.id);
    }
  }
}

export function secondSearch(topic, arm, first, legacyQuery, planner) {
  if (arm === "google") {
    return {portal: "google", channel: "web", query: topic.googleSecondQuery ?? topic.query + " 후기", decision: "baseline"};
  }
  if (arm === "naver") {
    return {portal: "naver", channel: "integrated", query: topic.query + " 후기", decision: "baseline"};
  }
  let decision = "legacy-pivot";
  if (planner && first.verified) {
    try {
      if (planner({query: topic.query, results: first.results, topic_terms: topic.terms, subject_terms: topic.subject})) {
        const original = topic.query.trimEnd();
        const base = original.replace(/후기$/u, "").trimEnd();
        return {portal: "google", channel: "web",
          query: [base, base === original ? "후기" : "경험담"].filter(Boolean).join(" "), decision: "production-broad-google"};
      }
      decision = "production-naver-pivot";
    } catch {
      decision = "planner-error-naver-fallback";
    }
  } else if (planner) {
    decision = "unverified-first-search-naver-fallback";
  }
  return {portal: "naver", channel: topic.channel, query: legacyQuery(topic, arm, first.results), decision};
}

export const isGoogle = url => /^(?:www\.)?google\.(?:com|co\.kr)$/.test(url.hostname);

export function isSearchRoute(portal, href) {
  const url = new URL(href);
  if (url.protocol !== "https:" || url.username || url.password || url.port) return false;
  if (portal === "google") {
    return isGoogle(url) && url.pathname === "/search" &&
      !["tbm", "udm"].some(key => url.searchParams.getAll(key).some(Boolean));
  }
  return ["search.naver.com", "m.search.naver.com"].includes(url.hostname) && url.pathname === "/search.naver";
}

export function resultDestination(href) {
  let url;
  try { url = new URL(href); } catch { return null; }
  if (isGoogle(url)) {
    if (url.pathname !== "/url") return null;
    return url.searchParams.get("q") ?? url.searchParams.get("url");
  }
  return href;
}

export function publicArticleUrl(href) {
  const clean = publicResultUrl(href);
  if (!clean) return null;
  const url = new URL(clean);
  if (isGoogle(url) && ["/search", "/url", "/sorry", "/sorry/"].includes(url.pathname)) return null;
  for (const key of [...url.searchParams.keys()]) {
    if (/^(?:ref|referrer|referral|ved|usg|ei|rvid|recId|seedMediaId|kinsrch_src|targetKeyword)$/i.test(key)) {
      url.searchParams.delete(key);
    }
  }
  return url.href;
}

export function cafeIdentity(href) {
  const url = new URL(href);
  if (!/^(m\.)?cafe\.naver\.com$/.test(url.hostname)) return null;
  const match = url.pathname.match(/^\/(?:ca-fe\/web\/|f-e\/)?cafes\/(\d+)\/articles\/(\d+)\/?$/)
    ?? url.pathname.match(/^\/([\w-]+)\/(\d+)\/?$/);
  if (match) return match.slice(1);
  if (!/^\/(?:ArticleRead\.nhn|ArticleRead\.naver)$/.test(url.pathname)) return null;
  const cafe = url.searchParams.get("clubid"), id = url.searchParams.get("articleid");
  return /^\d+$/.test(cafe ?? "") && /^\d+$/.test(id ?? "") ? [cafe, id] : null;
}

export function prospectiveKey(href) {
  const clean = publicArticleUrl(href);
  if (!clean) return null;
  const cafe = cafeIdentity(clean);
  return cafe ? "naver-cafe:" + cafe.join(":") : articleKey(clean);
}

export function referralKey(topic, arm, step, url) {
  return JSON.stringify([topic, arm, step, url]);
}
