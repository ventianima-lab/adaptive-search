import fs from "node:fs/promises";
import {createHash} from "node:crypto";
const work=new URL("../../runs/blind-portals/",import.meta.url);

export async function prepareBlindPacket(name, separateAccess) {
  const file = suffix => new URL(name + "-" + suffix + ".json", work);
  const read = async suffix => JSON.parse(await fs.readFile(file(suffix), "utf8"));
  const [opens, observations, manifest] = await Promise.all(["opens", "packet", "selections"].map(read));
  if (opens.length !== observations.length) throw new Error("Incomplete read packet");
  const bodies = new Map();
  for (const [index, article] of opens.entries()) {
    const observation = observations[index];
    if (observation.id !== article.id) throw new Error("Mismatched article observation");
    const {question, body} = observation;
    let id = article.id;
    if (separateAccess && !body.trim()) {
      id = createHash("sha256").update(id + "|unread").digest("hex").slice(0, 14);
      const selected = manifest[article.case][article.arm];
      const slot = selected.indexOf(article.id);
      if (slot < 0) throw new Error("Observation missing from selections");
      selected[slot] = id;
    }
    if (!bodies.has(id) || bodies.get(id).body.length < body.length) bodies.set(id, {id, question, body});
  }
  const packet = [...bodies.values()].sort((a, b) => a.id.localeCompare(b.id));
  await fs.writeFile(file("blind"), JSON.stringify(packet, null, 2));
  await fs.writeFile(file("selections"), JSON.stringify(manifest, null, 2) + "\n");
}
export async function readPages(task,name,exclude=[],readLinks=new Map()){
  const p=task.page("p1");
  const opens=JSON.parse(await fs.readFile(new URL(name+"-opens.json",work),"utf8"));
  const out=[],known=new Set();
  for(const previous of exclude){
    const packet=JSON.parse(await fs.readFile(new URL(previous+"-packet.json",work),"utf8"));
    for(const row of packet) known.add(row.id);
  }
  for(const {id,url:canonical,question,arm,case:topic} of opens){
    const url=readLinks.get([topic,arm,canonical].join("|"))||canonical;
    if(known.has(id))continue;
    let observation={body:"",title:""};
    try{
      const u=new URL(url);
      try {await p.goto(url);}catch(e){
        const current=new URL(await p.url());
        if(current.origin!==u.origin||current.pathname!==u.pathname||current.search!==u.search)throw e;
      }
      const kind=/^(m\.)?(blog|cafe)\.naver\.com$/.exec(u.hostname)?.[2]||"web";
      await p.waitForFunction(kind=>{
        const frame=document.querySelector("#cafe_main,#mainFrame");
        const d=frame?.contentDocument||document;
        return kind==="web"?d.body?.innerText?.trim().length>180:!!d.querySelector(".se-main-container,.ContentRenderer,.se_component_wrap,.ArticleError");
      },kind,{timeout:4500}).catch(()=>{});
      observation=await p.evaluate(kind=>{
        const frame=document.querySelector("#cafe_main,#mainFrame");
        const d=frame?.contentDocument||document;
        const article=kind==="web"?
          d.querySelector(".write_div,.post_article,.tt_article_useless_p_margin,.entry-content,[slot='text-body'],article,main,[role=main]"):
          d.querySelector(".se-main-container,.ContentRenderer,.se_component_wrap");
        const el=article||(kind==="web"?d.body:null);
        if(!el)return {title:"",body:""};
        const clone=el.cloneNode(true);
        for(const n of clone.querySelectorAll("header,footer,aside,nav,script,style,.CommentBox,.comment_box,#comments,.replies,shreddit-comment-tree"))n.remove();
        const plain=clone.innerText||clone.textContent||"";
        return {body:plain.replace(/https?:\/\/[^\s<>]+/g,"[링크]").replace(/\s+/g," ").trim(),title:d.title||document.title};
      },kind);
    }catch{}
    const text=observation.body;
    out.push({id,question,title:observation.title,body:text.length>6500?text.slice(0,3750)+" […] "+text.slice(-2750):text});
    await fs.writeFile(new URL(name+"-packet.json",work),JSON.stringify(out,null,2));
  }
  console.log(name,out.length,"masked pages");
}
