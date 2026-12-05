import {capture} from "../blind/capture_lib.mjs";
const task = await taskSpace("Firsthand review selection comparison");
console.log("space",task.spaceId);
const arms = {};
for (const [name, query, alternate] of [
  ["keyboard","기계식 키보드 채터링","키보드 중복입력 수리 후기"],
  ["boots","등산화 밑창 떨어짐","등산화 밑창 수선 후기"],
  ["washer","세탁기 탈수 소음","세탁기 탈수 소음 수리 후기"],
]) {
  arms[name] = [{engine:"Google",query},{engine:"NaverBlog",query:alternate},{engine:"NaverCafe",query}];
}
try {
  await capture({budget:{max_results_per_search:10},arms},new URL("./capture.replay.json",import.meta.url),task);
} finally {
  await task.finish({keep:[]});
}
