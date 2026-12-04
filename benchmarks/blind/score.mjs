import fs from "node:fs/promises";

const [capturePath, goldPath] = process.argv.slice(2);
if (!capturePath || !goldPath) {
  console.error("Usage: node score.mjs <capture.json> <gold.json>");
  process.exit(2);
}
const capture = JSON.parse(await fs.readFile(capturePath, "utf8"));
const gold = JSON.parse(await fs.readFile(goldPath, "utf8"));
const arms = [...new Set(capture.results.map((row) => row.arm))];
const report = { case_id: gold.case_id, pool_size: gold.sources.length, arms: {} };

for (const arm of arms) {
  const rows = capture.results.filter((row) => row.arm === arm);
  const found = new Map();
  let cumulativeMs = 0;
  let firstRelevant = null;
  let uniqueResults = new Set();
  for (const row of rows) {
    cumulativeMs += row.elapsed_ms ?? 0;
    for (let i = 0; i < row.results.length; i++) {
      const result = row.results[i];
      uniqueResults.add(result.url);
      const target = gold.sources.find((source) => result.url.includes(source.match));
      if (target && !found.has(target.id)) {
        found.set(target.id, { query_index: row.query_index, rank: i + 1, elapsed_ms_cumulative: cumulativeMs });
        if (!firstRelevant) firstRelevant = { source_id: target.id, query_index: row.query_index, rank: i + 1, elapsed_ms_cumulative: cumulativeMs };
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
