const NAVER_SEARCH = "https://search.naver.com/search.naver";
const DAUM_SEARCH = "https://search.daum.net/search";
const GOOGLE_SEARCH = "https://www.google.com/search";

/** Build one separately inspectable link per public search channel. */
export function buildPortalSearchLinks(query) {
  if (typeof query !== "string" || query.trim() === "") {
    throw new TypeError("query must be a non-empty string");
  }

  const naver = (ssc) => {
    const url = new URL(NAVER_SEARCH);
    url.searchParams.set("query", query);
    if (ssc) url.searchParams.set("ssc", ssc);
    return url.href;
  };
  const daum = (scope) => {
    const url = new URL(DAUM_SEARCH);
    url.searchParams.set("w", "fusion");
    url.searchParams.set("col", scope);
    url.searchParams.set("q", query);
    return url.href;
  };
  const google = new URL(GOOGLE_SEARCH);
  google.searchParams.set("q", query);

  return [
    { portal: "google", channel: "web", query, url: google.href },
    { portal: "naver", channel: "integrated", query, url: naver() },
    { portal: "naver", channel: "blog", query, url: naver("tab.blog.all") },
    { portal: "naver", channel: "cafe", query, url: naver("tab.cafe.all") },
    { portal: "daum", channel: "web", query, url: daum("web") },
    { portal: "daum", channel: "cafe", query, url: daum("cafe") },
  ];
}

/** Return only observed URL scope; legacy/requested filters are not proof. */
export function inferActualScope(portal, finalUrl) {
  const url = new URL(finalUrl);
  if (portal === "google") return "web";
  if (portal === "naver") {
    const ssc = url.searchParams.get("ssc");
    if (ssc === "tab.blog.all") return "blog";
    if (ssc === "tab.cafe.all") return "cafe";
    // Legacy `where` values alone were not enough to verify the selected tab.
    return "integrated";
  }
  if (portal === "daum") {
    if(url.origin!==new URL(DAUM_SEARCH).origin||url.username||url.password||!/^\/search\/?$/.test(url.pathname))return null;
    const modes=url.searchParams.getAll("w"), cols=url.searchParams.getAll("col");
    if(modes.length>1||cols.length>1)return null;
    const [mode]=modes, [col]=cols;
    if(mode==="tot"||(mode===undefined&&col===undefined))return "integrated";
    if(mode==="fusion")return col==="web"||col==="cafe"?col:null;
    if((mode==="web"||mode==="cafe")&&(col===undefined||mode===col))return mode;
    return null;
  }
  throw new RangeError(`unsupported portal: ${portal}`);
}

/** Verify query and selected filter from live UI observations. */
export function verifyAppliedSearch({ expectedQuery, visibleQuery, expectedScope, actualScope }) {
  const normalize = (value) => String(value ?? "").normalize("NFC").trim().replace(/\s+/gu, " ");
  const queryMatches = normalize(expectedQuery) === normalize(visibleQuery);
  const scopeMatches = expectedScope === actualScope;
  return {
    applied: queryMatches && scopeMatches,
    queryMatches,
    scopeMatches,
    status: queryMatches && scopeMatches ? "verified" : "mismatch",
  };
}

/** Produce a stable identity for duplicate detection; retain the read URL separately. */
export function canonicalizeNaverCafePostUrl(input) {
  const url = new URL(input);
  if (!/(^|\.)cafe\.naver\.com$/u.test(url.hostname)) {
    throw new TypeError("expected a Naver Cafe URL");
  }
  const match = url.pathname.match(/^\/(?:f-e\/|ca-fe\/(?:web\/)?)?cafes\/(\d+)\/articles\/(\d+)\/?$/u)
    ?? url.pathname.match(/^\/([^/]+)\/(\d+)\/?$/u);
  if (!match) throw new TypeError("URL does not identify a Cafe article");
  url.search = "";
  url.hash = "";
  return {
    url: url.href,
    cafeId: match[1],
    articleId: match[2],
    identity: `${match[1]}:${match[2]}`,
  };
}

/** Recognize article paths and the desktop PostView route used in search results. */
export function naverBlogPostUrl(url) {
  if (!["https:", "http:"].includes(url.protocol) ||
      !["blog.naver.com", "m.blog.naver.com"].includes(url.hostname)) return null;
  const match = url.pathname.match(/^\/([\w.-]+)\/(\d+)\/?$/u);
  if (match) return `https://blog.naver.com/${match[1]}/${match[2]}`;
  if (!/^\/PostView\.(?:nhn|naver)$/iu.test(url.pathname)) return null;
  const blog = url.searchParams.get("blogId");
  const post = url.searchParams.get("logNo");
  if (!blog || !/^[\w.-]+$/u.test(blog) || !post || !/^\d+$/u.test(post)) return null;
  return `https://blog.naver.com/${blog}/${post}`;
}

/** Parse visible anchors in page order. Use the live DOM for navigation; log only clean links. */
export function naverArticleResults(anchors, channel, limit = 10) {
  if (!["blog", "cafe"].includes(channel)) throw new TypeError("expected blog or cafe");
  const found = new Map();
  for (const anchor of anchors) {
    let url;
    try { url = new URL(anchor.href); } catch { continue; }
    if (url.protocol !== "https:" || ![channel + ".naver.com", "m." + channel + ".naver.com"].includes(url.hostname)) continue;
    const title = String(anchor.text ?? "").replace(/새\s*창\s*열림\s*$/u, "").trim();
    if ((!anchor.isTitle && /^\d[\d,]*$/u.test(title)) || !title || /^(?:\d{4}\.\s*\d{1,2}\.\s*\d{1,2}\.?|\d+\s*(?:분|시간|일|주|개월|년)\s*전)$/u.test(title)) continue;
    let canonical;
    if (channel === "cafe") {
      try { canonical = canonicalizeNaverCafePostUrl(url).url; } catch { continue; }
    } else {
      canonical = naverBlogPostUrl(url);
      if (!canonical) continue;
    }
    if (!found.has(canonical)) found.set(canonical, {rank: found.size + 1, title, url: canonical});
    if (found.size >= limit) break;
  }
  return [...found.values()];
}

/** Match a public article to its live result anchor; use the href only for navigation. */
export function findNaverCafeReadHref(anchors, publicUrl) {
  let target;
  try { target = canonicalizeNaverCafePostUrl(publicUrl).identity; } catch { return null; }
  for (const {href} of anchors) {
    try {
      const url = new URL(href);
      if (url.protocol !== "https:" || url.username || url.password ||
          !["m.cafe.naver.com", "cafe.naver.com"].includes(url.hostname)) continue;
      if (canonicalizeNaverCafePostUrl(url).identity === target) return href;
    } catch { continue; }
  }
  return null;
}

/** Distinguish Naver Cafe's outer shell from its embedded article document. */
export function classifyNaverCafeFrame({ id = "", name = "", src = "", title = "" } = {}) {
  if (id === "cafe_main" || /ArticleRead\.nhn/iu.test(src)) return "article-frame";
  if (/cafe\.naver\.com/iu.test(src) || /네이버 카페/u.test(title) || name === "cafe_main") {
    return "cafe-shell";
  }
  return "other-frame";
}

/** Comment completeness requires an explicit zero or reconciled IDs and pagination. */
export function assessComments({
  access = "readable",
  displayedCount,
  observedIds = [],
  paginationComplete = false,
  explicitZero = false,
} = {}) {
  if (access === "denied") return { status: "blocked", displayedCount, observedCount: observedIds.length };
  if (access === "unread") return { status: "unread", displayedCount, observedCount: observedIds.length };
  if (explicitZero && displayedCount === 0 && observedIds.length === 0) {
    return { status: "none", displayedCount: 0, observedCount: 0 };
  }
  const uniqueCount = new Set(observedIds.map(String)).size;
  const complete = Number.isInteger(displayedCount)
    && (displayedCount > 0 || explicitZero)
    && displayedCount === uniqueCount
    && paginationComplete;
  return {
    status: complete ? "full" : "partial",
    displayedCount,
    observedCount: uniqueCount,
    paginationComplete,
  };
}

/** A generation mismatch preserves a lead without treating it as application evidence. */
export function classifyGenerationRelation(requestedGeneration, candidateGeneration) {
  if (!requestedGeneration || !candidateGeneration) return "generation-unconfirmed";
  return String(requestedGeneration).toLocaleLowerCase("ko")
    === String(candidateGeneration).toLocaleLowerCase("ko")
    ? "generation-match"
    : "related-lead-generation-mismatch";
}

/** Expand one concept family at a time; alternatives are suggestions until observed. */
export function buildKoreanQueryVariants(subject, conceptFamilies) {
  if (typeof subject !== "string" || !subject.trim()) throw new TypeError("subject is required");
  return conceptFamilies.flatMap((family) => family
    .filter((term) => typeof term === "string" && term.trim())
    .map((term) => ({ query: `${subject.trim()} ${term.trim()}`, term, observed: false })));
}
