"""CRIS v3 URL model definition (shared by training and the app)."""
import re

import numpy as np
from scipy import sparse
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import StandardScaler

from .urlnorm import NUMERIC_FEATURES, split_url, url_features

LOG_FEATURES = {
    "url_length",
    "host_length",
    "path_length",
    "query_length",
    "host_digits",
    "path_digits",
    "num_params",
    "path_depth",
    "longest_token",
    "host_hyphens",
    "suspicious_tokens",
}


def _host(x):
    return x["host"]


def _rest_tokens(x):
    return " ".join(t for t in re.split(r"[^a-z0-9]+", x["rest"]) if t)


class URLVectorizer(BaseEstimator, TransformerMixin):
    """Turns records {url, registrable, suffix} into [host char n-grams | path word tokens | scaled lexical features]."""

    def __init__(self, brands=(), host_max=200000, rest_max=100000, use_text=True):
        self.brands = brands
        self.host_max = host_max
        self.rest_max = rest_max
        self.use_text = use_text

    def _records(self, X):
        out = []
        for url, reg, suf in X:
            host, rest, _, _ = split_url(url)
            out.append(
                {"host": host, "rest": rest.lower(), "f": url_features(url, reg, suf, self._brands)}
            )
        return out

    def _num(self, recs):
        M = np.array([[r["f"][k] for k in NUMERIC_FEATURES] for r in recs], dtype=float)
        for j, k in enumerate(NUMERIC_FEATURES):
            if k in LOG_FEATURES:
                M[:, j] = np.log1p(M[:, j])
        return M

    def fit(self, X, y=None):
        self._brands = frozenset(self.brands)
        recs = self._records(X)
        self.scaler_ = StandardScaler().fit(self._num(recs))
        if self.use_text:
            self.host_vec_ = TfidfVectorizer(
                analyzer="char_wb",
                ngram_range=(3, 5),
                min_df=3,
                max_features=self.host_max,
                sublinear_tf=True,
                dtype=np.float32,
            ).fit([r["host"] for r in recs])
            self.rest_vec_ = TfidfVectorizer(
                token_pattern=r"[a-z0-9]{2,}",
                min_df=3,
                max_features=self.rest_max,
                sublinear_tf=True,
                dtype=np.float32,
            ).fit([_rest_tokens(r) for r in recs])
        return self

    def transform(self, X):
        self._brands = frozenset(self.brands)
        recs = self._records(X)
        num = sparse.csr_matrix(self.scaler_.transform(self._num(recs)).astype(np.float32))
        if not self.use_text:
            return num
        return sparse.hstack(
            [
                self.host_vec_.transform([r["host"] for r in recs]),
                self.rest_vec_.transform([_rest_tokens(r) for r in recs]),
                num,
            ]
        ).tocsr()

    def blocks(self):
        """Column ranges of the three blocks: host, rest, numeric."""
        if not self.use_text:
            return {"numeric": (0, len(NUMERIC_FEATURES))}
        a = len(self.host_vec_.vocabulary_)
        b = a + len(self.rest_vec_.vocabulary_)
        return {"host": (0, a), "rest": (a, b), "numeric": (b, b + len(NUMERIC_FEATURES))}
