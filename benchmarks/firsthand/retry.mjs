import {capture} from "../blind/capture_lib.mjs";
const task=await taskSpace("Firsthand review selection comparison");
// The public Cafe author asked about a backpack's main zipper repeatedly opening.
const arms={zipper:[
  {engine:"Google",query:"백팩 메인지퍼 벌어짐"},
  {engine:"NaverBlog",query:"가방 지퍼가 자꾸 벌어져서 수선"},
  {engine:"NaverCafe",query:"책가방 지퍼 벌어짐"},
]};
try {
  await capture({budget:{max_results_per_search:10},arms},new URL("./zipper-retry.replay.json",import.meta.url),task);
} finally {
  await task.finish({keep:[]});
}
