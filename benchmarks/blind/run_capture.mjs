import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  buildPortalSearchLinks,
  inferActualScope,
  naverArticleResults,
  verifyAppliedSearch,
} from "../../scripts/korean_portals.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const input = JSON.parse(await fs.readFile(path.join(here, "inputs.json"), "utf8"));
const task = await taskSpace(`Adaptive search benchmark ${new Date().toISOString()}`);
const page = (await task.pages())[0] ?? await task.newPage();
const output = [];

function canonical(raw) {
  try {
    const url = new URL(raw);
    if (/(^|\.)dcinside\.com$/u.test(url.hostname)) {
      const mobile = url.pathname.match(/^\/board\/([^/]+)\/(\d+)\/?$/u);
      const gallery = mobile?.[1] ?? url.searchParams.get("id");
      const post = mobile?.[2] ?? url.searchParams.get("no");
      if (gallery && post) {
        return `https://gall.dcinside.com/mgallery/board/view/?id=${encodeURIComponent(gallery)}&no=${encodeURIComponent(post)}`;
      }
    }
    url.search = "";
    url.hash = "";
    return url.href.replace(/\/$/u, "");
  } catch {
    return raw;
  }
}

try {
  for (const [arm, queries] of Object.entries(input.arms)) {
    for (let i = 0; i < queries.length; i++) {
      const item = queries[i];
      const portal = item.engine === "Google" ? "google" : "naver";
      const channel = item.engine === "Google" ? "web" : "blog";
      const searchLink = buildPortalSearchLinks(item.query)
        .find((link) => link.portal === portal && link.channel === channel);
      if (!searchLink) throw new Error(`No search link for ${portal}/${channel}`);

      const start = Date.now();
      let navigationTimeoutAfterCommit = false;
      try {
        await page.goto(searchLink.url);
      } catch (error) {
        const currentUrl = new URL(await page.url());
        const visibleRouteQuery = currentUrl.searchParams.get(item.engine === "Google" ? "q" : "query");
        const normalizedRouteQuery = String(visibleRouteQuery ?? "").normalize("NFC").trim().replace(/\s+/gu, " ");
        const normalizedExpectedQuery = item.query.normalize("NFC").trim().replace(/\s+/gu, " ");
        const committedScope = inferActualScope(portal, currentUrl.href);
        if (normalizedRouteQuery !== normalizedExpectedQuery || committedScope !== channel) throw error;
        navigationTimeoutAfterCommit = true;
      }
      let state;
      for (let attempt = 0; attempt < 32; attempt++) {
        state = await page.evaluate((engine) => {
          const input = engine === "Google"
            ? document.querySelector('textarea[name="q"], input[name="q"]')
            : document.querySelector('input[placeholder="검색어를 입력해 주세요."], input[name="query"]');
          const anchors = engine === "Google"
            ? []
            : [...document.querySelectorAll("a[href*='blog.naver.com']")]
                .map((a) => ({ href: a.href, text: a.innerText || a.textContent || "" }));
          return {
            visibleQuery: input?.value ?? "",
            googleHeadings: engine === "Google" ? document.querySelectorAll("h3").length : 0,
            naverAnchors: anchors,
          };
        }, item.engine);
        const visibleScope = inferActualScope(portal, await page.url());
        const verified = verifyAppliedSearch({
          expectedQuery: item.query,
          visibleQuery: state.visibleQuery,
          expectedScope: channel,
          actualScope: visibleScope,
        });
        const hasVisibleCandidates = item.engine === "Google"
          ? state.googleHeadings > 0
          : state.naverAnchors.length > 0;
        if (verified.applied && hasVisibleCandidates) break;
        await page.waitForTimeout(250);
      }

      const actualScope = inferActualScope(portal, await page.url());
      const appliedSearch = verifyAppliedSearch({
        expectedQuery: item.query,
        visibleQuery: state?.visibleQuery,
        expectedScope: channel,
        actualScope,
      });
      let results = [];
      let domCandidateCount = 0;
      if (appliedSearch.applied) {
        if (item.engine === "Google") {
          const anchors = await page.evaluate(() => [...document.querySelectorAll("h3")].map((h) => {
            const a = h.closest("a") || h.parentElement?.closest("a");
            return { title: (h.innerText || "").trim(), href: a?.href || "" };
          }).filter((a) => a.href));
          domCandidateCount = anchors.length;
          results = anchors.slice(0, input.budget.max_results_per_search)
            .map((a) => ({ title: a.title, url: canonical(a.href) }));
        } else {
          domCandidateCount = state.naverAnchors.length;
          results = naverArticleResults(state.naverAnchors, "blog", input.budget.max_results_per_search)
            .map((row) => ({ title: row.title, url: canonical(row.url) }));
        }
      }
      output.push({
        arm,
        query_index: i + 1,
        engine: item.engine,
        query: item.query,
        elapsed_ms: Date.now() - start,
        actual_scope: actualScope,
        navigation_timeout_after_commit: navigationTimeoutAfterCommit,
        applied_search: appliedSearch,
        dom_candidate_count: domCandidateCount,
        result_status: !appliedSearch.applied
          ? "query_or_scope_mismatch"
          : results.length ? "parsed" : "dom_zero_parsed_search_status_unknown",
        results,
      });
    }
  }

  const result = {
    captured_at: new Date().toISOString(),
    capture_method: "ego-browser live Google/Naver result pages; verified visible query and scope; capped title links; tracking parameters removed",
    results: output,
  };
  await fs.writeFile(path.join(here, "capture.json"), JSON.stringify(result, null, 2), "utf8");
  console.log(JSON.stringify(output.map((row) => ({
    arm: row.arm,
    query_index: row.query_index,
    engine: row.engine,
    query: row.query,
    actual_scope: row.actual_scope,
    applied_search: row.applied_search,
    dom_candidate_count: row.dom_candidate_count,
    result_status: row.result_status,
    elapsed_ms: row.elapsed_ms,
    results: row.results.map((item, index) => ({ rank: index + 1, title: item.title, url: item.url })),
  }))));
} finally {
  await task.finish({ keep: [] });
}
