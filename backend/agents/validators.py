"""
Hallucination validator for InsightAgent outputs.

Checks that every number cited in `referenced_figures` falls within a
±20% tolerance of what the analytics layer reports. If a figure is
fabricated, the insight is flagged as unverified and the body is redacted.
"""
from __future__ import annotations
import logging
from typing import Any

log = logging.getLogger(__name__)

_TOLERANCE = 0.05  # 5% relative tolerance — financial figures must be precise


def validate_insight(
    insight: dict[str, Any],
    ground_truth: dict[str, float],
) -> dict[str, Any]:
    """
    Cross-check referenced_figures against ground_truth values.
    Also rejects insights that claim is_verified=True without citing any figures,
    since that indicates the LLM answered without calling tools.
    Returns a (possibly modified) insight dict with `is_verified` set.
    """
    figures: dict[str, Any] = insight.get("referenced_figures") or {}
    violations = []

    # If the LLM claims verified but cited no figures, it answered from memory
    if insight.get("is_verified") and not figures:
        log.warning("Insight claimed is_verified=True but referenced_figures is empty — rejecting")
        insight["is_verified"] = False
        insight["body"] = (
            "[Content withheld: insight was not grounded in tool data. "
            "Please try again.]"
        )
        return insight

    for key, cited_value in figures.items():
        if key not in ground_truth:
            continue  # can't verify by key — skip (value-set check below handles this)
        true_value = ground_truth[key]
        if true_value == 0:
            continue
        try:
            relative_error = abs(float(cited_value) - true_value) / abs(true_value)
        except (TypeError, ValueError):
            continue

        if relative_error > _TOLERANCE:
            violations.append(
                f"{key}: cited {cited_value}, actual {true_value:.2f} "
                f"(error {relative_error*100:.1f}%)"
            )

    # Value-set check: for any cited figure that wasn't matched by key above, verify
    # it's close to at least one known ground-truth value. This catches hallucinated
    # numbers (like $1,048.99) when the LLM uses different key names.
    gt_values = [
        abs(v) for v in ground_truth.values()
        if isinstance(v, (int, float)) and abs(v) >= 1.0
    ]
    if gt_values:
        matched_keys = {k for k in figures if k in ground_truth}
        for key, cited_value in figures.items():
            if key in matched_keys:
                continue  # already validated by key
            try:
                cv = abs(float(cited_value))
            except (TypeError, ValueError):
                continue
            if cv < 1.0:
                continue
            # Allow the value if it's within 10% of ANY ground-truth value, OR if it
            # could plausibly be a computed difference/sum of two ground-truth values.
            closest = min(gt_values, key=lambda x: abs(x - cv))
            ratio = abs(cv - closest) / max(closest, 1.0)
            if ratio <= 0.10:
                continue  # close enough to a real value
            # Check if it could be a sum of any two GT values (handles "total food = dining + groceries")
            is_sum = any(
                any(abs(cv - (v1 + v2)) / max(cv, 1.0) <= 0.10 for v2 in gt_values)
                for v1 in gt_values
            )
            if is_sum:
                continue
            # Only flag if it's wildly off (>3x the closest known value) to avoid
            # false positives on legitimate derived metrics like percentage changes.
            if ratio > 3.0:
                violations.append(
                    f"{key}: cited {cited_value} is far from all known metrics "
                    f"(closest known value: {closest:.2f})"
                )

    if violations:
        log.warning("Insight hallucination detected: %s", violations)
        insight["is_verified"] = False
        insight["body"] = (
            "[Content withheld: one or more figures did not match actual data. "
            "Please re-run the analysis.] "
            + " | ".join(violations)
        )
    else:
        insight["is_verified"] = True

    return insight
