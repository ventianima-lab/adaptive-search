import {capture} from "../blind/capture_lib.mjs";
const task=await taskSpace("Firsthand review selection comparison");
const arms = {};
for (const [topic, query, followup] of [
  ["luggage","캐리어 바퀴 부서짐","캐리어 바퀴 파손 교체 후기"],
  ["zipper","가방 지퍼 벌어짐","가방 지퍼 벌어짐 수선 후기"],
]) {
  arms[topic] = [{engine:"Google",query},{engine:"NaverBlog",query:followup},{engine:"NaverCafe",query}];
}
try {
  await capture({budget:{max_results_per_search:10},arms},new URL("./forward.replay.json",import.meta.url),task);
} finally {
  await task.finish({keep:[]});
}
