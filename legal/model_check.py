"""One-off local inference check using the public seed only, never citizen questions."""

import json
from .adviser import model, retrieve


def check():
    cases = [
        ("Що гарантує стаття 57 Конституції України?", "254к/96-вр"),
        ("Про що йдеться у статті 6 Закону про відпустки?", "504/96-вр"),
        (
            "Поясни простими словами, що таке публічна інформація за статтею 1.",
            "2939-17",
        ),
    ]
    accepted = 0
    for question, reg in cases:
        rows = retrieve(question, reg)
        if not rows or rows[0]["reg"] != reg:
            raise RuntimeError("No matching fragment for " + reg)
        diagnostics = {}
        try:
            result = model(question, rows, diagnostics=diagnostics)
        except (ValueError, TypeError, KeyError, AttributeError):
            diagnostics["reason"] = "invalid_output"
            result = None
        if result:
            assert result["quote"] in rows[result["citation"] - 1]["content"]
            accepted += 1
        print(
            json.dumps(
                dict(reg=reg, answer=result or "abstained", **diagnostics),
                ensure_ascii=False,
            ),
            flush=True,
        )
    print(
        f"Validated local model responses: {accepted}/{len(cases)}. Semantic review required."
    )
    if not accepted:
        raise SystemExit("Model failed to return a structurally verifiable example")


if __name__ == "__main__":
    check()
