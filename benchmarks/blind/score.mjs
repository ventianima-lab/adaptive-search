import fs from "node:fs/promises";

import { articleKey } from "./article_url.mjs";

const [capturePath, goldPath] = process.argv.slice(2);
if (!capturePath || !goldPath) {
  console.error("Usage: node score.mjs <capture.json> <gold.json>");
  process.exit(2);
}
const capture = JSON.parse(await fs.readFile(capturePath, "utf8"));
const gold = JSON.parse(await fs.readFile(goldPath, "utf8"));
const targets = new Map(gold.sources.map(source => [articleKey(source.url), source]));
if (targets.has(null) || targets.size !== gold.sources.length) throw new Error("Invalid or duplicate gold URL");
const arms = [...new Set(capture.results.map((row) => row.arm))];
const report = { case_id: gold.case_id, pool_size: gold.sources.length, arms: {} };

for (const arm of arms) {
  const rows = capture.results.filter((row) => row.arm === arm);
  const found = new Map();
  let cumulativeMs = 0;
  let firstRelevant = null;
  const uniqueResults = new Set();
  for (const row of rows) {
    cumulativeMs += row.elapsed_ms ?? 0;
    for (let i = 0; i < row.results.length; i++) {
      const result = row.results[i];
      const key = articleKey(result.url);
      if (!key) continue;
      uniqueResults.add(result.url);
      const target = targets.get(key);
      if (target && !found.has(target.id)) {
        found.set(target.id, { query_index: row.query_index, rank: result.rank ?? i + 1, elapsed_ms_cumulative: cumulativeMs });
        if (!firstRelevant) firstRelevant = { source_id: target.id, query_index: row.query_index, rank: result.rank ?? i + 1, elapsed_ms_cumulative: cumulativeMs };
      }
    }
  }
  report.arms[arm] = {
    searches_executed: rows.length,
    rows_returned: rows.reduce((sum, row) => sum + row.results.length, 0),
    unique_result_urls: uniqueResults.size,
    judged_sources_found: found.size,
    judged_source_pool: gold.sources.length,
    pooled_recall_at_return_cap: `${found.size}/${gold.sources.length}`,
    first_judged_source: firstRelevant,
    found_sources: Object.fromEntries(found)
  };
}
console.log(JSON.stringify(report, null, 2));
