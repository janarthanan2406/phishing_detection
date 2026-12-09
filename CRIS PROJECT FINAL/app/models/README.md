# CRIS v3.1 models

These files are produced by the training and evaluation scripts kept in the separate "ML Details" folder
(`cris_v3/`; see its README for the data, splits, selection rules and results).
The app loads them at start-up through `app/model.py`; the code they need is in `app/cris_ml/`.

| File | Content |
|---|---|
| `url_model_v3.joblib` | URL vectoriser (host character 3-5-grams, path/query words, 24 lexical features) + logistic regression (C = 3) |
| `url_popularity.json` | well-established hosts (Tranco Y8GZG, top 100,000) and domains (Tranco PY35J, top 10,000), minus those that served >= 5 phishing URLs in the training data; plus the excluded popular hosts (used only for explanations) |
| `url_card.json` | decision threshold 0.53 (Suspicious), 0.76 (Dangerous), popularity settings |
| `mail_model_v3.joblib` | word 1-2-gram TF-IDF + hashed character 3-5-gram TF-IDF + logistic regression (C = 64) |
| `mail_card.json` | decision threshold 0.56 |

Decision rule for URLs: score = 0 for well-established sites (unless the URL carries a link to a site that is not
well-established, which is then scored instead); otherwise the model's phishing probability. Safe below 0.53,
Suspicious from 0.53, Dangerous from 0.76. The interface shows the score on the original 0-100 scale
(0-30 Safe, 31-60 Suspicious, 61-100 Dangerous) through a monotone mapping.

All five files are required: the app stops at start-up with a clear message if one is missing.
Python packages: see `app/requirements.txt` (scikit-learn must be 1.7.2 to load the saved models).
