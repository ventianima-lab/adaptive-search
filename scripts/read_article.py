"""Extract submitted HTML. Does not fetch URLs, execute JavaScript or identify commenters."""
import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

BODY_CLASSES = {"write_div", "se-main-container", "ContentRenderer"}
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
HIDDEN = {"script", "style", "noscript", "template"}


class ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.pieces = []
        self.article_frame = None

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        classes = (attr.get("class") or "").split()
        active = bool(BODY_CLASSES.intersection(classes)) or (self.stack and self.stack[-1][1])
        hidden = ("hidden" in attr or tag in HIDDEN or attr.get("aria-hidden") == "true"
                  or (self.stack and self.stack[-1][2]))
        if tag == "iframe" and not hidden and attr.get("src"):
            for identifier in ("mainFrame", "cafe_main"):
                if identifier in (attr.get("id"), attr.get("name")):
                    self.article_frame = identifier
        if active and not hidden:
            if tag in {"br", "p", "div", "li", "tr"}:
                self.pieces.append("\n")
        if tag not in VOID:
            self.stack.append((tag, bool(active), bool(hidden)))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for pos in range(len(self.stack)-1, -1, -1):
            if self.stack[pos][0] == tag:
                del self.stack[pos:]
                break

    def handle_data(self, data):
        if self.stack and self.stack[-1][1] and not self.stack[-1][2]:
            self.pieces.append(data)


def extract(html):
    parser = ArticleParser()
    parser.feed(html)
    parser.close()
    lines = (re.sub(r"\s+", " ", line).strip() for line in "".join(parser.pieces).splitlines())
    text = "\n".join(line for line in lines if line)
    method = "site-body"
    if not text and parser.article_frame:
        return dict(status="unverified", method="article-frame", frame=parser.article_frame,
                    text="", comments="unread")
    if not text:
        try:
            import trafilatura
        except ImportError:
            return dict(status="unverified", method="site-body", text="", comments="unread")
        text = trafilatura.extract(html, include_comments=False) or ""
        method = "trafilatura"
    return dict(status="extracted" if text else "unverified", method=method, text=text, comments="unread")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("html", type=Path)
    ap.add_argument("--encoding", default="utf-8-sig")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(extract(args.html.read_text(encoding=args.encoding)), ensure_ascii=False))
