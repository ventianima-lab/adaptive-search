// Run in ego-browser's nodejs runtime. Only the query list enters the search process.
import {readFile, writeFile} from "node:fs/promises";
import {buildPortalSearchLinks, naverArticleResults} from "../../scripts/korean_portals.mjs";
const searches = JSON.parse(await readFile(new URL("./queries.json", import.meta.url), "utf8"));
const task = await taskSpace("한국어 검색 블라인드 재현");
const page = task.page("p1");
const results = [];
try {
  for (const [i, {provider, query}] of searches.entries()) {
    const url = buildPortalSearchLinks(query).find(x => provider === "google"
      ? x.portal === "google" : x.portal === "naver" && x.channel === provider).url;
    const before = Date.now();
    await page.goto(url);
    if (provider === "google") await page.waitForSelector("a h3", {timeout:8000}).catch(()=>{});
    else await page.waitForFunction(domain=>[...document.links].some(a=>a.href.includes(domain)
      && a.innerText.length > 3), provider + ".naver.com", {timeout:8000}).catch(()=>{});
    const observed = await page.evaluate(()=>document.querySelector("textarea[name=q],input[name=q],input[name=query]")?.value);
    if (observed !== query) throw new Error("query was not applied");
    let rows;
    if (provider === "google") {
      const urls = await page.evaluate(()=>Array.from(document.querySelectorAll("a h3")).filter(h=>
        !h.closest("#tads,#tadsb,[data-text-ad]")).map(h=>h.closest("a").href).slice(0,10));
      rows = urls.map((link, n)=>{
        const u = new URL(link);
        const q = new URLSearchParams();
        for (const name of ["id","no","articleid","clubid"]) if(u.searchParams.has(name)) q.set(name,u.searchParams.get(name));
        u.search=q.toString(); u.hash="";
        return {rank:n+1,url:u.href};
      });
    } else {
      const anchors = await page.evaluate(()=>Array.from(document.links,a=>({href:a.href,text:a.innerText})));
      rows = naverArticleResults(anchors,provider).map(({rank,url})=>({rank,url}));
    }
    results.push({arm:"blinded_queries",query_index:i+1,engine:provider,query,
      elapsed_ms:Date.now()-before,results:rows});
  }
  await writeFile(new URL("./capture.json",import.meta.url),JSON.stringify({results},null,2)+"\n");
} finally { console.log(await task.finish({keep:[]})); }
