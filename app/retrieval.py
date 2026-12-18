import json
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def load_history(path: str | Path) -> list[dict]:
    cases = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            cases.append(json.loads(line))
    return cases


class HistoryRetriever:
    """用 TF-IDF 做相似历史检索；MVP 足够，后续可换 BM25/Milvus 混合检索。"""

    def __init__(self, cases: list[dict]):
        self.cases = cases
        self.docs = [self._doc(c) for c in cases]
        self.vectorizer = TfidfVectorizer(
            lowercase=True,
            ngram_range=(1, 2),
            token_pattern=r"[A-Za-z0-9_./:-]+",
        )
        self.matrix = self.vectorizer.fit_transform(self.docs)

    @staticmethod
    def _doc(case: dict) -> str:
        return " ".join(
            str(case.get(k, ""))
            for k in ("error_code", "component", "message", "root_cause", "fix")
        )

    def search(self, query: str, k: int = 3) -> list[dict]:
        q = self.vectorizer.transform([query])
        scores = cosine_similarity(q, self.matrix)[0]
        idx = scores.argsort()[::-1][:k]
        return [{"case": self.cases[i], "score": float(scores[i])} for i in idx]
