"""Korean candidate reranking with complementary word and character TF-IDF."""
from sklearn.feature_extraction.text import TfidfVectorizer


class KoreanRanker:
    def __init__(self, documents):
        documents = list(documents)
        self.words = TfidfVectorizer(token_pattern=r"(?u)\b\w+\b", sublinear_tf=True)
        minimum = 2 if any(len(doc.strip()) >= 2 for doc in documents) else 1
        self.chars = TfidfVectorizer(analyzer="char", ngram_range=(minimum, 4), sublinear_tf=True)
        self.word_docs = self.words.fit_transform(documents)
        self.char_docs = self.chars.fit_transform(documents)

    def scores(self, queries):
        words = (self.words.transform(queries) @ self.word_docs.T).toarray()
        chars = (self.chars.transform(queries) @ self.char_docs.T).toarray()
        for index, query in enumerate(queries):
            if len(query.strip()) == 1 and not chars[index].any():
                chars[index] = words[index]
        return {"word": words, "char": chars, "combined": 0.35 * words + 0.65 * chars}


if __name__ == "__main__":
    import argparse
    import json
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidates", type=Path, help="JSON array with id and text for each item")
    parser.add_argument("query")
    parser.add_argument("--method", choices=("char", "word", "combined"), default="char")
    args = parser.parse_args()
    rows = json.loads(args.candidates.read_text(encoding="utf-8-sig"))
    if not rows:
        print("[]")
    else:
        try:
            scores = KoreanRanker([r["text"] for r in rows]).scores([args.query])[args.method][0]
        except ValueError as error:
            parser.exit(2, f"cannot index input text: {error}\n")
        sys.stdout.reconfigure(encoding="utf-8")
        ranked = sorted(zip(rows, scores), key=lambda item: -item[1])
        print(json.dumps([{"id": row["id"], "score": float(score)} for row, score in ranked],
                         ensure_ascii=False, indent=2))
