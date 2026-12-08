import fs from "node:fs/promises";
import {createHash} from "node:crypto";
import {cafeIdentity, parseJson, prospectiveKey, referralKey, writeJson} from "./prospective.mjs";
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

function renderedArticle({kind, ready = false}) {
  const chrome = "header,footer,aside,nav,script,style,template,noscript,[hidden],[aria-hidden=true],"
    + ".CommentBox,.comment_box,#comments,.replies,shreddit-comment-tree,[class*='advertisement']";
  const error = ".ArticleError,.error_content,.error_page,.error-page,#challenge-running,#captcha,"
    + "form[action*='/login'],iframe[src*='recaptcha']";
  const isVisible = el => el?.getClientRects().length &&
    el.ownerDocument.defaultView.getComputedStyle(el).visibility === "visible" &&
    !el.closest("[hidden],[aria-hidden=true]");
  const frame = kind === "web" ? null : document.querySelector("#cafe_main,#mainFrame");
  const selectors = kind === "web" ?
    ".write_div,.post_article,.tt_article_useless_p_margin,.entry-content,.post-content,"
    + "[slot='text-body'],[itemprop~='articleBody'],article" :
    ".se-main-container,.ContentRenderer,.se_component_wrap";
  const blockedText = /^(?:접근 권한이 없|권한이 없는|게시글을 볼 수 없|삭제되었거나|삭제된 게시|존재하지 않는 게시|로그인이 필요|비공개 게시|비공개 글|카페 멤버만|Access denied|Forbidden|Not found|Page not found|This page isn't available|Verify (?:that )?you are human|Just a moment)/iu;
  const blocked = doc => [...doc.querySelectorAll(error)].some(isVisible) || blockedText.test(doc.title.trim()) ||
    [...doc.querySelectorAll("h1,h2,[role=alert]")].some(el => isVisible(el) && blockedText.test(el.innerText.trim()));
  const href = location.href;
  for (const doc of [document, isVisible(frame) ? frame.contentDocument : null].filter(Boolean)) {
    if (blocked(doc)) return ready || {href, status: "access-or-error-page"};
    for (const content of doc.querySelectorAll(selectors)) {
      if (!isVisible(content) || content.closest(chrome) || !content.innerText.trim() ||
          (content.tagName === "ARTICLE" && !content.matches("[itemprop~='articleBody']") &&
            ![...content.querySelectorAll("p")].some(p => isVisible(p) && p.innerText.trim() && !p.closest(chrome)))) continue;
      const walker = doc.createTreeWalker(content, NodeFilter.SHOW_TEXT);
      const range = doc.createRange(), text = [];
      while (walker.nextNode()) {
        const node = walker.currentNode;
        if (!node.data.trim() || node.parentElement.closest(chrome) || !isVisible(node.parentElement)) continue;
        range.selectNodeContents(node);
        if ([...range.getClientRects()].some(rect => rect.width && rect.height)) text.push(node.data.trim());
      }
      const body = text.join(" ").replace(/\s+/g, " ").trim();
      if (!body) continue;
      if (blockedText.test(body)) return ready || {href, status: "access-or-error-page"};
      return ready || {href, frameHref: doc === document ? null : doc.location.href, status: "body-read", body};
    }
  }
  return ready ? false : {href, status: "body-unverified"};
}

function identityMatches(canonical, observed) {
  const wanted = prospectiveKey(canonical), actual = prospectiveKey(observed);
  if (!wanted || !actual) return false;
  return wanted === actual || wanted.replace(/^http:/, "https:") === actual.replace(/^http:/, "https:");
}

function frameMatches(canonical, frameHref, kind) {
  if (!frameHref) return true;
  if (identityMatches(canonical, frameHref)) return true;
  if (kind !== "cafe") return false;
  const outer = cafeIdentity(canonical), inner = cafeIdentity(frameHref);
  return !!(outer && inner && !/^\d+$/.test(outer[0]) && /^\d+$/.test(inner[0]) && outer[1] === inner[1]);
}

async function observeProspective(page, canonical, href) {
  if (!href) return {status: "referral-unavailable"};
  const kind = /^(?:m\.)?(cafe|blog)\.naver\.com$/.exec(new URL(canonical).hostname)?.[1] ?? "web";
  try {
    await page.goto(href);
  } catch {
    return {status: "navigation-error"};
  }
  try {
    await page.waitForFunction(renderedArticle, {kind, ready: true}, {timeout: 5000}).catch(() => {});
    const article = await page.evaluate(renderedArticle, {kind});
    if (article.href !== await page.url()) return {status: "stale-dom"};
    if (article.status === "access-or-error-page") return {status: article.status};
    if (!identityMatches(canonical, article.href) || !frameMatches(canonical, article.frameHref, kind)) {
      return {status: "identity-unverified"};
    }
    if (article.status !== "body-read") return {status: article.status};
    const body = article.body.replace(/(?:https?:\/\/|www\.)[^\s<>]+/giu, "[링크]");
    return {status: "body-read", body: body.length > 6500 ? body.slice(0, 3750) + " […] " + body.slice(-2750) : body};
  } catch {
    return {status: "render-error"};
  }
}

export async function readProspectivePages(task, directory, readLinks) {
  const opens = parseJson(await fs.readFile(new URL("prospective-opens.json", directory)));
  const page = opens.length ? task.page("p1") : null;
  const packet = [], audit = [];
  for (const {id, question, url, arm, case: topic, step, slot} of opens) {
    const observation = await observeProspective(page, url, readLinks.get(referralKey(topic, arm, step, url)));
    packet.push({id, question, body: observation.body ?? ""});
    audit.push({id, case: topic, arm, slot, status: observation.status});
  }
  await writeJson(new URL("prospective-blind.json", directory), packet.sort((a, b) => a.id.localeCompare(b.id)));
  await writeJson(new URL("prospective-read-audit.json", directory), audit);
}
