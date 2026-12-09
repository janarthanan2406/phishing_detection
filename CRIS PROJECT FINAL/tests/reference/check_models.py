"""Check that this installation gives the same verdicts as the reference run of the CRIS v3.1 models.

Run from the project folder (the one that contains 'app'):

    python tests/reference/check_models.py

It prints the verdict for the 26 sample URLs and 13 sample messages in test_items.json and compares
them with expected_results.json, which was recorded when the models were built. The last line
should read "Verdicts identical to the reference run: 39/39".
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def load_reference():
    with open(os.path.join(HERE, "test_items.json"), encoding="utf-8") as f:
        items = json.load(f)
    with open(os.path.join(HERE, "expected_results.json"), encoding="utf-8") as f:
        expected = json.load(f)
    return items, expected


def run(verbose: bool = True) -> tuple[int, int]:
    """Return (identical verdicts, total) for the reference items."""
    from app.model import MODEL_SOURCE, predict_mail, predict_url

    items, expected = load_reference()
    results: list[list] = []
    if verbose:
        print("Model source:", MODEL_SOURCE)
    for u in items["urls"]:
        r = predict_url(u)
        results.append([r["status"], r["risk_score"]])
        if verbose:
            print(f"{r['status']:10s} {r['risk_score']:3d}  {u[:100]}")
    for m in items["messages"]:
        r = predict_mail(m)
        results.append([r["prediction"], r["spam_probability"]])
        if verbose:
            print(f"{r['prediction']:16s} {r['spam_probability']:5.1f}%  {m[:90]}")
    reference = expected["urls"] + expected["messages"]
    same = sum(a[0] == b[0] for a, b in zip(results, reference))
    return same, len(reference)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    same, total = run()
    print(f"\nVerdicts identical to the reference run: {same}/{total}")
    sys.exit(0 if same == total else 1)
