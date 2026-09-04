"""Deterministic scientific-figure rendering (matplotlib, Agg backend).

This is the ONLY place figures are actually drawn. The agent never writes
or executes plotting code (see docs/phase-3-design.md §3) - it expresses a
structured FigureSpec via the save_figure tool, and this module (code we
wrote, reviewed, and can reason about) renders it from the real uploaded
result data. Style constants here are inspired by (not copied from)
ChenLiu-1996/figures4papers' scientific-figure-making guidance - see
backend/.claude/skills/scientific-figure-making/SKILL.md for the rewritten
design rules and attribution.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402

# --- Style constants (deterministic, not agent-controlled) ---

FONT_FAMILY = ["Arial", "Helvetica", "DejaVu Sans", "sans-serif"]
DPI = 300
FIGSIZE = (8, 5.5)

# Role-based palette: proposed method vs. baselines vs. neutral context.
COLOR_PRIMARY = "#0F4D92"
COLOR_SECONDARY = "#3775BA"
COLOR_BASELINE = "#B64342"
COLOR_NEUTRAL = "#8BA0AF"
PALETTE = [COLOR_PRIMARY, COLOR_BASELINE, COLOR_SECONDARY, "#5FAE5F", "#E9A6A1", COLOR_NEUTRAL]


class FigureRenderError(ValueError):
    pass


@dataclass
class FigureSpec:
    visualization_type: str
    title: str
    x_field: str = ""
    y_field: str = ""
    series_field: str = ""
    dataset_field: str = ""
    x_label: str = ""
    y_label: str = ""


@dataclass
class ValidationOutcome:
    ok: bool
    messages: list[str] = field(default_factory=list)


def validate_figure_spec(spec: FigureSpec, schema_columns: list[str], row_count: int) -> ValidationOutcome:
    """Data validation only (spec §11's "data validation" bucket) - design
    validation is enforced by construction in render_figure(); scientific
    interpretation validity is left to the agent's caption/human review."""
    messages: list[str] = []
    if row_count == 0:
        messages.append("Source result has no rows.")
    for field_name, value in (("x_field", spec.x_field), ("y_field", spec.y_field)):
        if not value:
            messages.append(f"{field_name} is required.")
        elif schema_columns and value not in schema_columns:
            messages.append(f"{field_name}='{value}' is not a column in the source result ({schema_columns}).")
    if spec.series_field and schema_columns and spec.series_field not in schema_columns:
        messages.append(f"series_field='{spec.series_field}' is not a column in the source result.")
    return ValidationOutcome(ok=not messages, messages=messages)


def _apply_publication_style() -> None:
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = FONT_FAMILY
    plt.rcParams["font.size"] = 13
    plt.rcParams["axes.linewidth"] = 1.2
    plt.rcParams["axes.spines.top"] = False
    plt.rcParams["axes.spines.right"] = False
    plt.rcParams["legend.frameon"] = False


def _num(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _group_by_series(rows: list[dict], x_field: str, y_field: str, series_field: str) -> dict[str, list[tuple[str, float]]]:
    groups: dict[str, list[tuple[str, float]]] = {}
    for row in rows:
        y = _num(row.get(y_field))
        if y is None:
            continue
        series = str(row.get(series_field)) if series_field else "series"
        x = str(row.get(x_field, ""))
        groups.setdefault(series, []).append((x, y))
    return groups


def _finalize(fig, ax, spec: FigureSpec) -> None:
    ax.set_title(spec.title, fontsize=14, fontweight="bold", pad=12)
    ax.set_xlabel(spec.x_label or spec.x_field)
    ax.set_ylabel(spec.y_label or spec.y_field)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(loc="best", fontsize=10)
    fig.tight_layout(pad=2)


def _render_grouped_bar(fig, ax, rows, spec: FigureSpec) -> None:
    groups = _group_by_series(rows, spec.x_field, spec.y_field, spec.series_field)
    categories = sorted({x for pairs in groups.values() for x, _ in pairs})
    n_series = max(len(groups), 1)
    width = 0.8 / n_series
    positions = list(range(len(categories)))
    for i, (series_name, pairs) in enumerate(sorted(groups.items())):
        values_by_cat = dict(pairs)
        heights = [values_by_cat.get(c, 0) for c in categories]
        offsets = [p + (i - (n_series - 1) / 2) * width for p in positions]
        ax.bar(offsets, heights, width=width, label=series_name, color=PALETTE[i % len(PALETTE)], edgecolor="black", linewidth=0.6)
    ax.set_xticks(positions)
    ax.set_xticklabels(categories, rotation=15 if any(len(c) > 6 for c in categories) else 0)


def _render_line(fig, ax, rows, spec: FigureSpec) -> None:
    groups = _group_by_series(rows, spec.x_field, spec.y_field, spec.series_field)
    for i, (series_name, pairs) in enumerate(sorted(groups.items())):
        pairs_sorted = sorted(pairs, key=lambda p: _num(p[0]) if _num(p[0]) is not None else p[0])
        xs = [p[0] for p in pairs_sorted]
        ys = [p[1] for p in pairs_sorted]
        ax.plot(xs, ys, marker="o", label=series_name, color=PALETTE[i % len(PALETTE)], linewidth=2)


def _render_scatter(fig, ax, rows, spec: FigureSpec) -> None:
    groups = _group_by_series(rows, spec.x_field, spec.y_field, spec.series_field)
    for i, (series_name, pairs) in enumerate(sorted(groups.items())):
        xs = [_num(p[0]) if _num(p[0]) is not None else p[0] for p in pairs]
        ys = [p[1] for p in pairs]
        ax.scatter(xs, ys, label=series_name, color=PALETTE[i % len(PALETTE)], s=60, edgecolor="black", linewidth=0.5)


def _render_heatmap(fig, ax, rows, spec: FigureSpec) -> None:
    x_vals = sorted({str(r.get(spec.x_field, "")) for r in rows})
    series_vals = sorted({str(r.get(spec.series_field, "")) for r in rows}) if spec.series_field else ["value"]
    grid = [[None] * len(x_vals) for _ in series_vals]
    for r in rows:
        y = _num(r.get(spec.y_field))
        if y is None:
            continue
        xi = x_vals.index(str(r.get(spec.x_field, "")))
        si = series_vals.index(str(r.get(spec.series_field, ""))) if spec.series_field else 0
        grid[si][xi] = y
    import numpy as np

    matrix = np.array([[v if v is not None else float("nan") for v in row] for row in grid])
    im = ax.imshow(matrix, cmap="viridis", aspect="auto")
    ax.set_xticks(range(len(x_vals)))
    ax.set_xticklabels(x_vals, rotation=30, ha="right")
    ax.set_yticks(range(len(series_vals)))
    ax.set_yticklabels(series_vals)
    fig.colorbar(im, ax=ax, label=spec.y_label or spec.y_field)


def _render_box(fig, ax, rows, spec: FigureSpec) -> None:
    categories = sorted({str(r.get(spec.x_field, "")) for r in rows})
    data = []
    for cat in categories:
        values = [_num(r.get(spec.y_field)) for r in rows if str(r.get(spec.x_field, "")) == cat]
        data.append([v for v in values if v is not None])
    ax.boxplot(data, labels=categories, patch_artist=True, boxprops={"facecolor": COLOR_PRIMARY, "alpha": 0.6})


def _render_radar(fig, ax, rows, spec: FigureSpec) -> None:
    import numpy as np

    axes_labels = sorted({str(r.get(spec.x_field, "")) for r in rows})
    groups = _group_by_series(rows, spec.x_field, spec.y_field, spec.series_field)
    angles = np.linspace(0, 2 * np.pi, len(axes_labels), endpoint=False).tolist()
    angles += angles[:1]
    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(axes_labels)
    for i, (series_name, pairs) in enumerate(sorted(groups.items())):
        values_by_axis = dict(pairs)
        values = [values_by_axis.get(a, 0) for a in axes_labels]
        values += values[:1]
        ax.plot(angles, values, label=series_name, color=PALETTE[i % len(PALETTE)], linewidth=2)
        ax.fill(angles, values, color=PALETTE[i % len(PALETTE)], alpha=0.15)


_RENDERERS = {
    "bar_chart": _render_grouped_bar,
    "performance_comparison": _render_grouped_bar,
    "ablation_plot": _render_grouped_bar,
    "line_chart": _render_line,
    "sensitivity_plot": _render_line,
    "scatter_plot": _render_scatter,
    "accuracy_vs_efficiency": _render_scatter,
    "heatmap": _render_heatmap,
    "box_plot": _render_box,
    "radar_plot": _render_radar,
}


def render_figure(spec: FigureSpec, rows: list[dict], png_path: Path, pdf_path: Path) -> None:
    renderer = _RENDERERS.get(spec.visualization_type)
    if renderer is None:
        raise FigureRenderError(f"Unsupported visualization_type '{spec.visualization_type}'")

    _apply_publication_style()
    projection = "polar" if spec.visualization_type == "radar_plot" else None
    fig, ax = plt.subplots(figsize=FIGSIZE, subplot_kw={"projection": projection} if projection else None)
    try:
        renderer(fig, ax, rows, spec)
        if spec.visualization_type != "radar_plot":
            _finalize(fig, ax, spec)
        else:
            ax.set_title(spec.title, fontsize=14, fontweight="bold", pad=20)
            if ax.get_legend_handles_labels()[0]:
                ax.legend(loc="upper right", bbox_to_anchor=(1.3, 1.1), fontsize=9)
            fig.tight_layout(pad=2)

        png_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(png_path, dpi=DPI, bbox_inches="tight")
        fig.savefig(pdf_path, bbox_inches="tight")
    finally:
        plt.close(fig)


_RENDER_FUNCTION_SOURCE = {
    "bar_chart": "grouped_bar", "performance_comparison": "grouped_bar", "ablation_plot": "grouped_bar",
    "line_chart": "line", "sensitivity_plot": "line",
    "scatter_plot": "scatter", "accuracy_vs_efficiency": "scatter",
    "heatmap": "heatmap", "box_plot": "box", "radar_plot": "radar",
}


def render_reproduction_script(spec: FigureSpec, rows: list[dict]) -> str:
    """A deterministically TEMPLATED (never agent-authored, never executed
    by us) standalone script a human can re-run to reproduce the figure -
    the "figure.py" artifact from spec §8. The chart type selects which
    plotting snippet is inlined; the underlying data is embedded verbatim
    so the script is self-contained."""
    kind = _RENDER_FUNCTION_SOURCE.get(spec.visualization_type, "bar_chart")
    data_literal = json.dumps(rows, indent=2)
    snippets = {
        "grouped_bar": (
            "categories = sorted({str(r.get(x_field, '')) for r in rows})\n"
            "series = sorted({str(r.get(series_field, 'series')) for r in rows}) or ['series']\n"
            "width = 0.8 / max(len(series), 1)\n"
            "for i, s in enumerate(series):\n"
            "    heights = [next((float(r[y_field]) for r in rows if str(r.get(x_field,''))==c and str(r.get(series_field,'series'))==s), 0) for c in categories]\n"
            "    offsets = [p + (i - (len(series)-1)/2) * width for p in range(len(categories))]\n"
            "    ax.bar(offsets, heights, width=width, label=s)\n"
            "ax.set_xticks(range(len(categories))); ax.set_xticklabels(categories)\n"
        ),
        "line": (
            "series = sorted({str(r.get(series_field, 'series')) for r in rows}) or ['series']\n"
            "for s in series:\n"
            "    pts = sorted([(r.get(x_field), float(r[y_field])) for r in rows if str(r.get(series_field,'series'))==s])\n"
            "    ax.plot([p[0] for p in pts], [p[1] for p in pts], marker='o', label=s)\n"
        ),
        "scatter": (
            "series = sorted({str(r.get(series_field, 'series')) for r in rows}) or ['series']\n"
            "for s in series:\n"
            "    pts = [(r.get(x_field), float(r[y_field])) for r in rows if str(r.get(series_field,'series'))==s]\n"
            "    ax.scatter([p[0] for p in pts], [p[1] for p in pts], label=s)\n"
        ),
        "heatmap": (
            "import numpy as np\n"
            "x_vals = sorted({str(r.get(x_field, '')) for r in rows})\n"
            "s_vals = sorted({str(r.get(series_field, '')) for r in rows}) or ['value']\n"
            "grid = np.full((len(s_vals), len(x_vals)), np.nan)\n"
            "for r in rows:\n"
            "    grid[s_vals.index(str(r.get(series_field,''))) if series_field else 0][x_vals.index(str(r.get(x_field,'')))] = float(r[y_field])\n"
            "im = ax.imshow(grid, cmap='viridis', aspect='auto')\n"
            "ax.set_xticks(range(len(x_vals))); ax.set_xticklabels(x_vals)\n"
            "ax.set_yticks(range(len(s_vals))); ax.set_yticklabels(s_vals)\n"
            "fig.colorbar(im, ax=ax)\n"
        ),
        "box": (
            "categories = sorted({str(r.get(x_field, '')) for r in rows})\n"
            "data = [[float(r[y_field]) for r in rows if str(r.get(x_field,''))==c] for c in categories]\n"
            "ax.boxplot(data, labels=categories)\n"
        ),
        "radar": (
            "import numpy as np\n"
            "axes_labels = sorted({str(r.get(x_field, '')) for r in rows})\n"
            "series = sorted({str(r.get(series_field, 'series')) for r in rows}) or ['series']\n"
            "angles = np.linspace(0, 2*np.pi, len(axes_labels), endpoint=False).tolist(); angles += angles[:1]\n"
            "ax = plt.subplot(111, projection='polar')\n"
            "for s in series:\n"
            "    vals = [next((float(r[y_field]) for r in rows if str(r.get(x_field,''))==a and str(r.get(series_field,'series'))==s), 0) for a in axes_labels]\n"
            "    vals += vals[:1]\n"
            "    ax.plot(angles, vals, label=s); ax.fill(angles, vals, alpha=0.15)\n"
            "ax.set_xticks(angles[:-1]); ax.set_xticklabels(axes_labels)\n"
        ),
    }
    return f'''"""Reproduction script for figure "{spec.title}".

Auto-generated by AI Research Copilot from the actual uploaded result data
below (embedded verbatim - nothing here was invented). Re-run with
`python figure.py` to regenerate figure.png / figure.pdf locally.
"""
import json
import matplotlib.pyplot as plt

x_field = {spec.x_field!r}
y_field = {spec.y_field!r}
series_field = {spec.series_field!r}

rows = json.loads(\'\'\'{data_literal}\'\'\')

fig, ax = plt.subplots(figsize={FIGSIZE!r})
{snippets[kind]}
ax.set_title({spec.title!r})
ax.set_xlabel({(spec.x_label or spec.x_field)!r})
ax.set_ylabel({(spec.y_label or spec.y_field)!r})
if ax.get_legend_handles_labels()[0]:
    ax.legend()
fig.tight_layout()
fig.savefig("figure.png", dpi=300, bbox_inches="tight")
fig.savefig("figure.pdf", bbox_inches="tight")
'''
