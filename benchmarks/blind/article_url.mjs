import { naverBlogPostUrl } from "../../scripts/korean_portals.mjs";

/** Retain document selectors in exported result URLs. Drop tracking and private links. */
export function publicResultUrl(raw) {
  let url;
  try { url = new URL(raw); } catch { return null; }
  if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) return null;
  const names = [...url.searchParams.keys()];
  if (names.some(name => /token|signature|session|credential|password|api[_-]?key|^auth$|^sid$/i.test(name))) return null;
  for (const name of names) {
    const naverSearchMetadata = /(?:^|\.)kin\.naver\.com$/.test(url.hostname) &&
      ["qnaDetailTrackingCode", "qb", "enc"].includes(name);
    if (naverSearchMetadata || /^utm_|^(?:fbclid|gclid|ref_src|srsltid|trackingCode)$/i.test(name)) {
      url.searchParams.delete(name);
    }
  }
  url.hash = "";
  return url.href;
}

/** Compare known page aliases without changing the actual link saved for readers. */
export function articleKey(raw) {
  const clean = publicResultUrl(raw);
  if (!clean) return null;
  const url = new URL(clean);
  if (url.hostname === "m.dcinside.com") {
    const match = url.pathname.match(/^\/board\/([\w-]+)\/(\d+)\/?$/);
    if (match) return `dc:${match[1]}:${match[2]}`;
  }
  if (url.hostname === "gall.dcinside.com" && /^\/(?:m(?:ini|gallery)\/)?board\/view\/?$/.test(url.pathname)) {
    const board = url.searchParams.get("id"), post = url.searchParams.get("no");
    if (board && /^[\w-]+$/.test(board) && post && /^\d+$/.test(post)) return `dc:${board}:${post}`;
  }
  return naverBlogPostUrl(url) ?? clean;
}
