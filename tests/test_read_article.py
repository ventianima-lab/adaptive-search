import unittest
from scripts.read_article import extract


class ReadArticleTest(unittest.TestCase):
    def test_only_read_body(self):
        article = '<nav>메뉴</nav><div class="write_div"><p>상품 <b>A</b></p><br/>본문 &amp; 후기' \
                  '<span hidden>광고</span><script>code()</script></div><div>댓글 7</div>'
        result = extract(article)
        self.assertEqual("상품 A\n본문 & 후기", result["text"])
        self.assertEqual("unread", result["comments"])
