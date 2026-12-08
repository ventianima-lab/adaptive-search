# Rice cooker and film development search replay

This offline audit uses the saved `live` rice-cooker case and `additional` film-development case. Each arm attempted two searches and had two distinct page reads. Ranks below are the 1-based positions in the archived result lists after the collector's filtering and deduplication, up to ten per query. Every row passed the collector's visible query and scope checks. A dash means the URL's article identity was absent from that captured list. [Collector](collect.mjs) · [Selection protocol](README.md)

The target IDs below refer to Google-selected pages with a saved `direct` body judgment. They are anchors for tracing these misses. Other returned URLs can contain direct evidence and require their own body judgment. Google selected the first distinct result from each query in order. Adaptive selected the first two distinct articles from its combined reading order. [Historical selection code](select_pages.py)

## Rice cooker (`rice`)

Question `자기 전기밥솥에서 증기가 새어 직접 패킹을 교체한 경험인가`

| ID | Public URL | Saved body judgment |
| --- | --- | --- |
| R1 | <https://blog.naver.com/dlalsk26/223626733298> | `direct`. The author changed the gasket after steam escaped around their Cuckoo cooker and checked that it stopped leaking on the next cook. |
| R2 | <https://m.blog.naver.com/wooden_chair/223046173276> | `direct`. The author replaced the old gasket themselves after steam leaked from their Cuckoo cooker's lid and confirmed the leak stopped. |
| R3 | <https://cooktoollab.co.kr/pressure-rice-cooker-steam-leak/> | `other`. It describes leak causes and inspection criteria and asks readers about their experiences. |
| R4 | <https://m.blog.naver.com/qorudwls77/224369257128> | `other` in the recorded post hoc read. It explains inspection sequence and replacement criteria. |
| R5 | <https://m.blog.naver.com/kimna2007/224435306831> | `other` in the supervisor's December 8, 2026 reread. The cooker failed to discharge steam. Leaks occur in a generic keyword list, and the reported outcome was restored discharge. |

| Arm | Portal / scope | Exact recorded query | Captured results | R1 | R2 | R3 | R4 | R5 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Google | Google / web | `전기밥솥 증기 샘 패킹 교체` | 7 | 1 | – | 2 | – | – |
| Google | Google / web | `전기밥솥 증기 샘 패킹 교체 후기` | 8 | – | 1 | – | – | 2 |
| Adaptive | Google / web | `전기밥솥 증기 샘 패킹 교체` | 7 | 1 | – | 2 | 3 | – |
| Adaptive | Naver / cafe | `전기밥솥 증기 샘 패킹 교체 고무패킹 후기` | 0 | – | – | – | – | – |

Archived Google selected R1 and R2. Archived adaptive selected R1 and R3. The pre-fix checkout (`eed2da7`) replays adaptive as R1 and R4, which also has one saved `direct` and one `other`. The two arms' captures of the literal query differ at rank 3. The combined adaptive pool lacks R2 altogether. The adaptive follow-up switched to the cafe tab and appended `고무패킹` from R1's title along with `후기`. The capture cannot isolate which change caused the discovery miss. The verified cafe query yielded zero captured candidates, leaving open whether the portal showed other material that the collector filtered out. [Results](live.json) · [Selections](live-selections.json) · [Judgments](live-judgments.json) · [Post hoc judgments](posthoc-ranking.json)

## Film development (`film`)

Question `직접 촬영한 필름을 현상소에 맡긴 뒤 스캔 결과물이나 인화물을 받았는가`

| ID | Public URL | Saved body judgment |
| --- | --- | --- |
| F1 | <https://gall.dcinside.com/mgallery/board/view/?id=filmcamera&no=5190> | `direct`. The author took photos at Heukseok-ri Station, sent the film to Photonix, and reported receiving scans by email within an hour. |
| F2 | <https://m.blog.naver.com/24_7rainbow/223017080234> and its desktop alias <https://blog.naver.com/24_7rainbow/223017080234?viewType=pc> | `direct`. The author sent a QuickSnap camera used on a trip to a photo shop by parcel and checked the scans by email. The two routes share one article identity. |
| F3 | <https://blog.naver.com/cameraxphoto/224488862735> | `other`. It explains how to shoot a first roll and have it developed. The archived judgment found no personal account of receiving the results. |
| F4 | <https://blog.naver.com/fouryourseason/223893672694> | `direct` in the supervisor's December 8, 2026 reread. The author shot the film, mailed it to the lab, and received the scans by email. |

| Arm | Portal / scope | Exact recorded query | Captured results | F1 | F2 | F3 | F4 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Google | Google / web | `필름카메라 첫롤 현상 스캔 후기` | 7 | 1 | 3 | – | – |
| Google | Google / web | `필름카메라 첫롤 현상 스캔 경험담` | 8 | 1 | 2 (desktop) | – | – |
| Adaptive | Google / web | `필름카메라 첫롤 현상 스캔 후기` | 7 | 1 | 3 | – | – |
| Adaptive | Naver / blog | `필름카메라 첫롤 현상 스캔 인화 후기` | 10 | – | – | 1 | 3 |

Archived Google selected F1 and F2, skipping the repeated F1 on the second query. Archived adaptive and pre-fix checkout replay selected F1 and F3. The adaptive follow-up switched to the blog tab and added `인화` from the rank-4 Google title. F2 was already available in adaptive's first result list and was fourth in the pre-fix reading order. The earlier priority rules left the compressed action phrase `현상스캔 후기` without an event-review boost and the instructional `현상·스캔하기` title without a guidance demotion. F3 then won by rank across the two lists. [Results](additional.json) · [Selections](additional-selections.json) · [Judgments](additional-judgments.json)

## Replay and body judgments at `42d2dd1`

The planner input was each adaptive arm's first Google capture, its literal query, and the existing case's subject and topic terms. The selection replay used the two recorded adaptive lists and the same distinct-article limit. Body verdicts are joined by case and article identity from the archived judgments and the supervisor's two independent live rereads on December 8, 2026. The implementation replay itself is offline.

| Case | Planner result | Post-fix selection on the original adaptive lists | Saved body judgments |
| --- | --- | --- | --- |
| Rice cooker | `use_broad_google: true`, `advice_dominates`, `전기밥솥 증기 샘 패킹 교체 후기` | R1, R3. R2 remains absent. | `direct`, `other` |
| Film development | `use_broad_google: false`, `rich_firsthand`. Keep the Naver Blog route. | F1, F4. The instruction page F3 leaves the top two. F2 stays fourth in the reading queue despite receiving a task-review cue. | `direct`, `direct`. The second account is F4 from Naver Blog. |

With `required_channel` set to the case's cafe or blog scope, the planner returned `use_broad_google: false`, `query: null`, and `reason: required_channel`. F2's archived judgment is available if F2 is opened, and its presence at Google rank 3 establishes a selection miss in the original adaptive arm.

### Rice cooker route substitution (post hoc)

The planner's proposed follow-up exactly matches the archived second Google query. Reusing that list in place of the empty cafe capture gives two query lists. The final pooled queue retains R1 at the literal seed's rank 1 (`planned_seed`), then selects R2 at the follow-up's rank 1 (`reported_event`). Replaying sequentially with R1's body evidence recorded selects the same pair. The two saved verdicts are `direct` and `direct`, with a first-person gasket replacement after a leak in each.

Before the seed preference was added, merging both lists before either page was opened yielded R2 followed by R5 at Google follow-up rank 2. The supervisor's reread classified R5 as `other`. The route substitution uses a saved list from a different arm and is post hoc.

### Selected page IDs at `42d2dd1`

| Replay | First page | Second page | Body verdicts |
| --- | --- | --- | --- |
| Rice cooker, substituted Google follow-up | R1 `d38c5c38824a80` | R2 `1d4d639faaa3ab` | `direct`, `direct` |
| Film development, original Google and Naver lists | F1 `2c4136979aadc4` | F4 `3d74f4fd8a473c` | `direct`, `direct` |

This film replay uses the independently verified Naver alternative. Google winner F2 has page ID `4f30bcd82b9f50`. The prior rice alternate R5 has page ID `15bec328b96401`. Both replays are post hoc checks on saved results.

## Exact-identity follow-up

The rich-list adjustment uses a Korean first-experience cue from the literal query. It activates when the first Google list has a credible rank-1 eyewitness title and a different topic-matched review or reported event in the first three organic results that shares the cue. `첫롤` in the saved film query and `첫 필름카메라` in F2 share that cue. A matching title earns 0.5 in the reading queue. Explicit guides and listings are ineligible, and matching candidates from later searches can also earn the bonus. Original query strings, route decisions, organic ranks, article identity, and saved body verdicts carry through the replay.

| Replay, two opens | First page | Second page | Saved body judgments |
| --- | --- | --- | --- |
| Rice cooker, substituted archived Google follow-up | R1 `d38c5c38824a80`, seed rank 1 | R2 `1d4d639faaa3ab`, Google follow-up rank 1 | `direct`, `direct` |
| Film development, original Google and Naver lists | F1 `2c4136979aadc4`, seed rank 1 | F2 `4f30bcd82b9f50`, seed rank 3 | `direct`, `direct` |

For film, F2's reading score rose from 1.55 to 2.05, ahead of F4 at 1.95. F4 remains a verified firsthand alternative. The replay input contained the literal queries, captured results, and subject and topic terms. Expected page IDs and saved body judgments were compared after selection. A synthetic follow-up with a matching first-event qualifier and stronger review wording still won, while removing the query qualifier or replacing the compact review with a guide kept the ordinary reading choice. This check uses only the two archived cases and synthetic unit-test inputs.

## Live query plan

In the equal-budget Google-first comparison, send the first page to `python scripts/search_run.py --plan-followup`. Use the returned query for the second Google search when `use_broad_google` is true. Otherwise use the planned Naver tab and query. A user-specified source always controls routing. In open-ended domestic research, also inspect relevant Naver Blog and Cafe results and search inside a named community when appropriate. If scope or access is unverified, record that separately from a verified query with zero eligible captured results.

Open a plausible seed candidate and retain its judgment before spending the next reading slot. Keep actor, action and outcome as body checks. For every search, retain the raw order, the actual route and each opened URL.

- Rice cooker. Use Google `전기밥솥 증기 샘 패킹 교체`, then Google `전기밥솥 증기 샘 패킹 교체 후기`. The archived follow-up yielded R2 at rank 1. If another route is needed, change one vocabulary axis with `밥솥 김이 새요 패킹 교체 후기`; check whose appliance leaked and who replaced the gasket in the body. The last variant is a proposed query.
- Film development. Use Google `필름카메라 첫롤 현상 스캔 후기` and preserve the Naver Blog follow-up `필름카메라 첫롤 현상 스캔 인화 후기`. The replay reads Google ranks 1 and 3. In both bodies confirm who shot the film and who received the scans or prints. If a selected page is inaccessible, the Naver Blog rank-3 candidate is a verified alternate. With additional query budget, Google `필름카메라 첫롤 현상 스캔 경험담` returned F2 at rank 2 in the archive. `필름 스캔본 이메일 받은 후기` is a proposed outcome-focused query.
