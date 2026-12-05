# Blind search benchmark (pilot)

## Case

`inputs.json` is the worker-facing file. It contains one new product-support question about robot-vacuum mop odor. The case is unrelated to the known KT insurance regression. The scored category is consumer products.

`gold.json` is a separate answer key. Do not provide it to a search worker. The question set and search runner do not load it. The current capture was performed by the same researcher who curated and later opened the answer sources, so this completed run is **not a fully blinded human evaluation**. It is a controlled, reproducible retrieval comparison with the key separated for future blinded reruns.

## Arms and budget

Both arms received three searches and at most ten visible organic/title results per search:

- `baseline_fixed`: three prewritten Google queries, fixed before the scored capture.
- `adaptive_skill`: a short Google query, a Google follow-up using wording observed in the first thread's comments, and a Naver Blog tab query.

This compares two query policies using the same installed browser, operator, date, and per-query result cap. It does not isolate the causal effect of the skill from operator decisions or engine mix. Naver's query and Blog tab are now checked against the visible input and actual `ssc` route before results are parsed.

## Re-run

With ego-browser installed and its Node runtime available:

```powershell
ego-browser nodejs -e "import('file:///absolute/path/to/benchmarks/blind/run_capture.mjs')"
node benchmarks/blind/score.mjs benchmarks/blind/capture.replay.json benchmarks/blind/gold.json
```

The runner reads only `inputs.json`, queries live Google and Naver, records at most the configured result cap, preserves document-identifying query parameters and writes `capture.replay.json` beside itself. The scoring script reads a capture and an explicitly supplied key; it does not send the key to either search engine. For a blinded rerun, a separate operator should run the capture before the scorer is given `gold.json`.

## Recorded boundaries

- Search time is browser navigation through the visible query and result DOM checks. It is not end-to-end answer time. Two Google navigations reached the requested page but hit the browser's 15-second load wait; the runner continued only after confirming the committed URL, visible query, selected scope, and result DOM.
- Result rankings are volatile. A preliminary probe and the scored capture differed; only the final `capture.json` is scored.
- The judged pool contains four previously judged public discussions; three occur in the union of the archived scored lists. Recall is relative to this small pooled set, not the whole web.
- Three DC Inside posts displayed comment counts and their rendered comment lists matched those counts. One Clien thread's visible comments were read, but total count and pagination were not verified.
- Four of four original post URLs opened and matched their titles/content. No individual comment permalink was generated or verified.
- The capture stores result titles and normalized public URLs only. It does not store full page text, comments, profiles, account data, or search-session tracking parameters.
- `answer_review_template.json` tracks unsupported claims, correct abstention, false absence claims, comment coverage, and unanswered requirements. Those answer-level measures remain unscored because this pilot compares retrieval lists, not generated final answers.

## Observed retrieval result

The corrected live capture returned 25 rows (23 unique URLs) for the fixed baseline and 26 rows (23 unique URLs) for the adaptive arm. Against the unchanged four-source pooled judged set, baseline recall was 3/4; adaptive recall was 2/4. The first judged discussion appeared after baseline query 2 (cumulative 26.205 s) and adaptive query 1 (15.123 s). These times include browser navigation and DOM verification; they measure a first judged result, not a verified answer. The Naver Blog query was visibly verified and yielded ten deduplicated article links.

This small capture favors the fixed query set on pooled recall and the adaptive sequence on first relevant-link latency. It does not establish general superiority. Answer-level false claims, false absence, abstention, and nonresponse rates are **not scored** because no arm-specific final answers were submitted; the template keeps those fields null rather than implying zero errors.

## Limitations

One case cannot establish general superiority. Google results changed during the same session. The initial Naver parser returned zero because it discarded the title with its trailing accessibility label; the corrected run confirmed the exact query and Blog scope and parsed ten article links. This benchmark supports only a small, date-specific comparison of query policy and retrieved public threads.
