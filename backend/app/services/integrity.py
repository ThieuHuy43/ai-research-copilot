"""Claim provenance quality + overstatement detection (spec §5/§10/§11 of
docs/phase-4-design.md). Both are mechanical checks - the agent's
Integrity skill judges whether evidence *actually supports* a claim
(genuine judgment), while this module only checks whether cited refs
*exist* and whether the wording *reads* as absolute - neither requires
trusting the agent's self-report.
"""

import re
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Table

# Keyword patterns that read as absolute/overstated regardless of context -
# conservative on purpose (spec §11: never weaken a claim automatically,
# only flag it for a human to look at).
_OVERSTATEMENT_PATTERNS = [
    r"\buniversally\b",
    r"\balways outperforms?\b",
    r"\bin all cases\b",
    r"\bguarantees?\b",
    r"\bproves? that\b",
    r"\bcompletely superior\b",
    r"\bperfect(ly)?\b",
    r"\bnever fails?\b",
    r"\bunder all conditions\b",
    r"\bwithout exception\b",
    r"\binherently (better|superior)\b",
    r"\boutperforms all\b",
    r"\bbeats every\b",
    r"\bsuperior to all\b",
]
_OVERSTATEMENT_RE = re.compile("|".join(_OVERSTATEMENT_PATTERNS), re.IGNORECASE)

_ALL_BASELINES_RE = re.compile(r"\boutperforms all\b|\bbeats every\b|\bsuperior to all\b", re.IGNORECASE)
_METHOD_COLUMN_HINTS = ("method", "model", "approach", "variant")
# Heuristic for "which table row is the claimed/proposed method" - this
# app's own fixtures and generated tables consistently label it this way
# (e.g. synthetic_demo_results.csv's "Ours" vs "Baseline"). If no row
# matches, the check can't tell who the claim is about and does nothing
# rather than guessing.
_OUR_METHOD_HINTS = ("our", "ours", "proposed")


async def _evidence_ref_resolves(db: AsyncSession, project_id: uuid.UUID, evidence_type: str, ref: str) -> bool:
    """Existence check only - does this ref point at a real row? No
    judgment about whether it's good evidence, just whether it's real."""
    from app.services.experiments import get_experiment_by_ref
    from app.services.figures import get_figure_by_ref
    from app.services.hypotheses import get_hypothesis_by_ref
    from app.services.tables import get_table_by_ref

    resolvers = {
        "experiment": get_experiment_by_ref,
        "hypothesis": get_hypothesis_by_ref,
        "figure": get_figure_by_ref,
        "table": get_table_by_ref,
    }
    resolver = resolvers.get(evidence_type)
    if resolver is None:
        return False
    return await resolver(db, project_id, ref) is not None


async def compute_provenance_quality(db: AsyncSession, project_id: uuid.UUID, evidence: list[dict]) -> str:
    if not evidence:
        return "insufficient_provenance"
    resolved = 0
    for item in evidence:
        if not isinstance(item, dict):
            continue
        if await _evidence_ref_resolves(db, project_id, item.get("type", ""), item.get("ref", "")):
            resolved += 1
    if resolved == 0:
        return "unverified"
    if resolved == len(evidence):
        return "verified"
    return "partially_verified"


def detect_keyword_overstatement(text: str) -> str | None:
    match = _OVERSTATEMENT_RE.search(text)
    if match:
        return f"Contains absolute language ('{match.group(0)}') that scientific evidence rarely fully supports."
    return None


def _find_our_method_label(methods: list[str]) -> str | None:
    for m in methods:
        if any(hint in m.lower() for hint in _OUR_METHOD_HINTS):
            return m
    return None


async def detect_table_overstatement(db: AsyncSession, project_id: uuid.UUID, claim_text: str, evidence: list[dict]) -> str | None:
    """spec §18's own example: a claim saying "outperforms all baselines"
    is checked against the actual rows of any cited table - specifically,
    whether the claimed/proposed method's row-group value is actually the
    highest wherever it's compared against another method. Only acts when
    the table has an identifiable "our method" row (see _OUR_METHOD_HINTS);
    otherwise it can't tell who the claim is about and does nothing rather
    than guess."""
    if not _ALL_BASELINES_RE.search(claim_text):
        return None
    table_refs = [item.get("ref") for item in evidence if isinstance(item, dict) and item.get("type") == "table"]
    if not table_refs:
        return None

    from app.services.tables import get_table_by_ref

    for ref in table_refs:
        table = await get_table_by_ref(db, project_id, ref)
        if table is None or not table.rows:
            continue
        method_col = next((c for c in table.columns if any(h in c.lower() for h in _METHOD_COLUMN_HINTS)), None)
        if method_col is None:
            continue
        methods = sorted({str(r.get(method_col, "")) for r in table.rows})
        our_label = _find_our_method_label(methods)
        if our_label is None or len(methods) < 2:
            continue

        numeric_cols = [c for c in table.columns if c != method_col]

        for numeric_col in numeric_cols:
            group_cols = [c for c in table.columns if c not in (method_col, numeric_col)]
            groups: dict[tuple, dict[str, float]] = {}
            for row in table.rows:
                try:
                    value = float(row.get(numeric_col))
                except (TypeError, ValueError):
                    continue
                key = tuple(str(row.get(c, "")) for c in group_cols)
                groups.setdefault(key, {})[str(row.get(method_col, ""))] = value

            for key, values_by_method in groups.items():
                if our_label not in values_by_method or len(values_by_method) < 2:
                    continue
                our_value = values_by_method[our_label]
                for method, value in values_by_method.items():
                    if method == our_label:
                        continue
                    if value > our_value:
                        condition = ", ".join(f"{c}={v}" for c, v in zip(group_cols, key, strict=False)) or "the tested condition"
                        return (
                            f"Claims 'outperforms all baselines', but {ref}'s column '{numeric_col}' shows "
                            f"'{method}'={value} exceeds '{our_label}'={our_value} for {condition}."
                        )
    return None


async def check_claim_overstatement(db: AsyncSession, project_id: uuid.UUID, text: str, evidence: list[dict]) -> tuple[bool, str]:
    keyword_note = detect_keyword_overstatement(text)
    table_note = await detect_table_overstatement(db, project_id, text, evidence)
    notes = [n for n in (keyword_note, table_note) if n]
    return (bool(notes), " ".join(notes))


__all__ = [
    "compute_provenance_quality",
    "detect_keyword_overstatement",
    "detect_table_overstatement",
    "check_claim_overstatement",
]
