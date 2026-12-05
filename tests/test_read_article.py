import unittest
from scripts.read_article import extract


class ReadArticleTest(unittest.TestCase):
    def test_only_read_body(self):
        article = '<nav>메뉴</nav><div class="write_div"><p>상품 <b>A</b></p><br/>본문 &amp; 후기' \
                  '<span hidden>광고</span><script>code()</script></div><div>댓글 7</div>'
        result = extract(article)
        self.assertEqual("상품 A\n본문 & 후기", result["text"])
        self.assertEqual("unread", result["comments"])

    def test_shell_identifies_frame_without_using_navigation_text(self):
        for frame in ("mainFrame", "cafe_main"):
            html = f'<nav>게시물 목록</nav><iframe name="{frame}" src="/article"></iframe>'
            result = extract(html)
            self.assertEqual(("unverified", "article-frame", frame, ""),
                             (result["status"], result["method"], result["frame"], result["text"]))

    def test_body_wins_over_frame_hint(self):
        html = '<iframe id="mainFrame" src="/article"></iframe><div class="write_div">본문</div>'
        self.assertEqual("본문", extract(html)["text"])
