"""Analysis: variationist statistics and charts on a stored token table; every function returns display items."""

import base64
import io
import math

import matplotlib
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from scipy.stats import chi2, chi2_contingency

ANY = "__any__"
TABLE_ROWS = 500
SKIP = {"sentence", "text", "file", "sentence_id", "slot_at"}
PALETTE = [
    "#4C72B0",
    "#DD8452",
    "#55A868",
    "#C44E52",
    "#8172B2",
    "#937860",
    "#DA8BC3",
    "#8C8C8C",
    "#CCB974",
    "#64B5CD",
]
MARKERS = ["o", "s", "^", "p", "D"]
LINESTYLES = ["solid", "dashed", "dotted", "dashdot"]
GRID = {"color": "gray", "linewidth": 0.4, "linestyle": "--"}
STYLE = {
    "font.family": "serif",
    "font.size": 13,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.linewidth": 0.8,
    "axes.axisbelow": True,
    "axes.labelsize": 14,
    "axes.labelpad": 8,
    "axes.titlesize": 14,
    "axes.titlepad": 12,
    "xtick.labelsize": 12,
    "ytick.labelsize": 12,
    "xtick.major.size": 3,
    "ytick.major.size": 3,
    "xtick.major.width": 0.8,
    "ytick.major.width": 0.8,
    "legend.fontsize": 12,
    "legend.frameon": False,
}
# Process-wide: rc_context per request would race between concurrent analysis threads.
matplotlib.rcParams.update(STYLE)


class AnalysisError(ValueError):
    pass


# ---- display items ----


def fmt_p(v):
    """fmt_p prints a p-value as APA style text; tiny values become "< .0001" instead of 0."""
    if v is None or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return "< .0001" if v < 0.0001 else f"{v:.4f}".lstrip("0")


def table(df, title="", index=True):
    df = df.copy()
    for c in df.columns:
        if str(c) == "p":
            df[c] = (
                df[c]
                .map(lambda v: fmt_p(v) if isinstance(v, (int, float)) else v)
                .astype(object)
            )
    if index:
        df = df.reset_index()
    df.columns = [
        " / ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in df.columns
    ]
    head = df.head(TABLE_ROWS)
    data = head.astype(object).where(head.notna(), None).values.tolist()
    data = [
        [
            round(x, 4)
            if isinstance(x, float) and math.isfinite(x)
            else (None if isinstance(x, float) else x)
            for x in r
        ]
        for r in data
    ]
    return {
        "type": "table",
        "title": title,
        "columns": list(head.columns),
        "data": data,
        "shape": list(df.shape),
    }


def text(s, title=""):
    return {"type": "text", "title": title, "text": s}


def image(fig, title=""):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    return {
        "type": "image",
        "title": title,
        "png": base64.b64encode(buf.getvalue()).decode(),
    }


def new_fig(w=8, h=4.5):
    fig = Figure(figsize=(w, h), layout="constrained")
    return fig, fig.add_subplot()


def pct_label(v):
    return f"{v:.1f}%" if np.isfinite(v) else ""


# ---- shared preparation ----


def factors(slots, zero="zero"):
    """factors lists usable grouping columns with their number of values and whether they are numeric."""
    out = []
    for c in slots.columns:
        if c in SKIP or c == "variant":
            continue
        s = slots[c]
        n = int(s.nunique(dropna=True))
        numeric = bool(pd.api.types.is_numeric_dtype(s)) and n > 1
        if n >= 1:
            out.append(
                {
                    "name": c,
                    "levels": n,
                    "numeric": numeric,
                    "values": [str(v) for v in s.dropna().value_counts().index[:50]]
                    if n <= 50
                    else [],
                }
            )
    return out


def prepare(slots, p):
    """prepare applies derived columns and filters, and adds the 0/1 applied column for the chosen outcome."""
    df = slots.copy()
    zero = p.get("zero") or "zero"
    for d in p.get("derive") or []:
        col, name = d.get("column"), d.get("name") or f"{d.get('column')}_group"
        if col not in df.columns:
            raise AnalysisError(f"no column {col!r}")
        if d.get("type") == "bin":
            edges = sorted(float(x) for x in d.get("edges") or [])
            if len(edges) < 2:
                raise AnalysisError("bins need at least two cut points")
            labels = [f"{edges[i]:g}-{edges[i + 1]:g}" for i in range(len(edges) - 1)]
            df[name] = pd.cut(
                pd.to_numeric(df[col], errors="coerce"),
                edges,
                labels=labels,
                include_lowest=True,
            ).astype(str)
        elif d.get("type") == "recode":
            m = {str(k): v for k, v in (d.get("map") or {}).items()}
            df[name] = df[col].astype(str).map(lambda v: m.get(v, v))
    for col, values in (p.get("filters") or {}).items():
        if values:
            if col not in df.columns:
                raise AnalysisError(f"no column {col!r}")
            df = df[df[col].astype(str).isin([str(v) for v in values])]
    target = p.get("outcome") or ANY
    if target == ANY:
        df["applied"] = (df["variant"] != zero).astype(int)
    else:
        column = p.get("outcome_column") or "variant"
        if column not in {"variant", "variant_group"}:
            raise AnalysisError("choose a variant or variant group as the outcome")
        need(df, [column])
        applied = df[column].eq(target)
        if column == "variant_group":
            applied &= df["variant"].ne(zero)
        df["applied"] = applied.astype(int)
        if p.get("denominator") == "target_zero":
            df = df[applied | df["variant"].eq(zero)]
    if df.empty:
        raise AnalysisError("no tokens left after filters")
    return df


def outcome_name(p):
    t = p.get("outcome") or ANY
    return "any variant" if t == ANY else repr(t)


def need(df, cols):
    cols = [c for c in cols if c]
    for c in cols:
        if c not in df.columns:
            raise AnalysisError(f"no column {c!r}")
    return cols


def keys(df, cols):
    for c in cols:
        df[c] = df[c].astype(str)
    return df


def bar_chart(ax, frame, ylabel):
    multi = frame.ndim > 1 and frame.shape[1] > 1
    frame.plot.bar(
        ax=ax,
        rot=0,
        color=PALETTE[: max(1, frame.shape[1] if frame.ndim > 1 else 1)],
        width=0.8,
        edgecolor="white",
        linewidth=0.5,
        legend=multi,
    )
    if not multi or frame.shape[0] * frame.shape[1] <= 16:
        for bars in ax.containers:
            ax.bar_label(
                bars,
                labels=[pct_label(b.get_height()) for b in bars],
                padding=2,
                fontsize=11,
            )
    if multi:
        ax.legend(title=frame.columns.name, loc="upper left", bbox_to_anchor=(1.01, 1))
    ax.margins(y=0.12)
    ax.yaxis.grid(True, **GRID)
    ax.set_ylabel(ylabel)
    ax.set_xlabel(frame.index.name or "")
    labels = ax.get_xticklabels()
    if any(len(label.get_text()) > 8 for label in labels) or len(frame) > 6:
        for label in labels:
            label.set_rotation(30)
            label.set_ha("right")


# ---- analyses ----


def summary(slots, p):
    df = prepare(slots, p)
    zero = p.get("zero") or "zero"
    counts = df["variant"].value_counts().rename_axis("variant").to_frame("slots")
    counts["share %"] = (100 * counts["slots"] / counts["slots"].sum()).round(1)
    applied = df[df["variant"] != zero]
    msg = (
        f"{len(df)} tokens in {df['doc'].nunique()} documents. {int(df['applied'].sum())} with {outcome_name(p)} "
        f"({100 * df['applied'].mean():.1f}%). {applied['variant'].nunique()} distinct variants."
    )
    cols = pd.DataFrame(factors(df.drop(columns=["applied"]), zero))[
        ["name", "levels", "numeric"]
    ].set_index("name")
    return [text(msg), table(counts, "Variants"), table(cols, "Columns (factors)")]


def rates(slots, p):
    df = prepare(slots, p)
    by = need(df, p.get("by") or [])
    if not by:
        raise AnalysisError("choose at least one factor")
    df = keys(df, by)
    g = df.groupby(by)["applied"].agg(slots="size", applied="sum")
    g["rate %"] = (100 * g["applied"] / g["slots"]).round(1)
    g["per 1,000"] = (1000 * g["applied"] / g["slots"]).round(1)
    fig, ax = new_fig()
    chart = g["rate %"].unstack(by[1]) if len(by) > 1 else g["rate %"]
    bar_chart(ax, chart, f"% of tokens with {outcome_name(p)}")
    ax.set_title(f"Rate of {outcome_name(p)} by {' and '.join(by)}")
    return [table(g, f"Rate of {outcome_name(p)} by {', '.join(by)}"), image(fig)]


def top_variants(df, zero, top):
    vc = df.loc[df["variant"] != zero, "variant"].value_counts()
    keep = list(vc.index[:top])
    return keep, df["variant"].where(
        df["variant"].isin(keep) | (df["variant"] == zero), "Other"
    )


def variants(slots, p):
    zero = p.get("zero") or "zero"
    df = prepare(slots, {**p, "outcome": ANY})
    by = need(df, [p.get("by")] if p.get("by") else [])
    speaker = p.get("speaker") or "doc"
    need(df, [speaker])
    top = int(p.get("top") or 7)
    column = p.get("form_column") or "variant"
    if column not in {"variant", "variant_group"}:
        raise AnalysisError("choose variants or variant groups for the legend")
    need(df, [column])
    applied = keys(df.loc[df["variant"].ne(zero) & df[column].notna()].copy(), by)
    if applied.empty:
        raise AnalysisError("no tokens with an overt variant")
    keep = applied[column].value_counts().head(top).index.tolist()
    forms = applied[column].where(applied[column].isin(keep), "Other")
    unit = "document" if p.get("unit") == "document" else "speaker"
    overall = (
        applied.groupby(column)
        .agg(tokens=(column, "size"), **{f"{unit}s": (speaker, "nunique")})
        .sort_values("tokens", ascending=False)
    )
    overall["share %"] = (100 * overall["tokens"] / overall["tokens"].sum()).round(1)
    overall["per 1,000 tokens"] = (1000 * overall["tokens"] / len(df)).round(1)
    overall[f"top {unit} share %"] = applied.groupby(column)[speaker].agg(
        lambda s: round(100 * s.value_counts().iloc[0] / len(s), 1)
    )
    order = keep + (
        ["Other"] if "Other" not in keep and forms.eq("Other").any() else []
    )
    items = [
        table(
            overall,
            f"Variants: tokens, {unit}s using each, share of all variant tokens",
        )
    ]
    if by:
        share = (
            pd.crosstab(applied[by[0]], forms, normalize="index").reindex(
                columns=order, fill_value=0
            )
            * 100
        )
        share["n"] = applied.groupby(by[0]).size()
        items.append(table(share.round(1), f"Share of each variant (%) by {by[0]}"))
        plot = share.drop(columns="n")
    else:
        plot = (
            (forms.value_counts(normalize=True).reindex(order) * 100).to_frame("all").T
        )
    fig, ax = new_fig(8, 1.6 + 0.55 * len(plot))
    left = np.zeros(len(plot))
    for i, col in enumerate(plot.columns):
        vals = plot[col].fillna(0).to_numpy()
        bars = ax.barh(
            [str(x) for x in plot.index],
            vals,
            left=left,
            height=0.65,
            color=PALETTE[i % len(PALETTE)],
            edgecolor="white",
            linewidth=0.5,
            label=str(col),
        )
        # Narrow segments cannot fit their label.
        ax.bar_label(
            bars,
            labels=[f"{v:.0f}%" if v >= 6 else "" for v in vals],
            label_type="center",
            color="white",
            fontsize=11,
        )
        left += vals
    ax.set_xlim(0, 100)
    ax.xaxis.grid(True, **GRID)
    ax.set_xlabel("% of variant tokens")
    ax.set_ylabel(by[0] if by else "")
    fig.legend(
        *ax.get_legend_handles_labels(),
        loc="outside lower center",
        ncol=min(4, len(plot.columns)),
    )
    label = "variant groups" if column == "variant_group" else "variants"
    ax.set_title(f"Distribution of {label}" + (f" by {by[0]}" if by else ""))
    items.append(image(fig))
    return items


def cramers_v(chi, n, shape):
    k = min(shape) - 1
    return math.sqrt(chi / (n * k)) if n and k > 0 else float("nan")


def chisq(slots, p):
    df = prepare(slots, p)
    cols = need(df, p.get("factors") or [])
    if not cols:
        raise AnalysisError("choose at least one factor")
    whole = p.get("table") == "variants"
    zero = p.get("zero") or "zero"
    rows, items = [], []
    for c in cols:
        d = keys(df.copy(), [c])
        if whole:
            d = d[d["variant"] != zero]
            ct = pd.crosstab(d[c], d["variant"])
        else:
            ct = pd.crosstab(d[c], d["applied"]).rename(columns={0: "no", 1: "yes"})
        ct = ct.loc[ct.sum(axis=1) > 0, ct.sum(axis=0) > 0]
        if ct.shape[0] < 2 or ct.shape[1] < 2:
            rows.append(
                {
                    "factor": c,
                    "chi2": None,
                    "df": None,
                    "p": None,
                    "Cramér's V": None,
                    "n": int(ct.values.sum()),
                    "note": "one level only",
                }
            )
            continue
        stat, pv, dof, exp = chi2_contingency(ct)
        rows.append(
            {
                "factor": c,
                "chi2": round(stat, 2),
                "df": int(dof),
                "p": pv,
                "Cramér's V": round(cramers_v(stat, ct.values.sum(), ct.shape), 3),
                "n": int(ct.values.sum()),
                "note": "expected count < 5 in some cells" if (exp < 5).any() else "",
            }
        )
        items.append(table(ct, f"{c}: counts"))
    what = (
        "variant choice (overt tokens only)" if whole else f"{outcome_name(p)} yes/no"
    )
    return [
        table(pd.DataFrame(rows), f"Pearson chi-square tests of {what}", index=False)
    ] + items


MIN_GROUPS = 20


def logit(slots, p):
    import statsmodels.api as sm

    df = prepare(slots, p)
    cols = need(df, p.get("factors") or [])
    if not cols:
        raise AnalysisError("choose at least one factor")
    if df["applied"].nunique() < 2:
        raise AnalysisError("outcome has one value only; nothing to model")
    df = keys(df.dropna(subset=cols).copy(), cols)
    refs = {c: df[c].value_counts().index[0] for c in cols}
    parts = [
        pd.get_dummies(df[c], prefix=c, prefix_sep=": ").drop(columns=f"{c}: {refs[c]}")
        for c in cols
    ]
    X = pd.concat(parts, axis=1).astype(float)
    X = X.loc[:, X.std() > 0]
    X, dropped = independent(sm.add_constant(X, has_constant="add"))
    y = df["applied"].astype(float)
    cluster = p.get("cluster") or ""
    groups = None
    if cluster:
        need(df, [cluster])
        groups = pd.factorize(df[cluster].astype(str))[0]
        if len(set(groups)) < 2:
            raise AnalysisError(f"{cluster} has one value only; cannot group by it")
    few = None
    # grouped (cluster-robust) errors break down with few groups: covariance rank <= groups - 1
    if groups is not None and len(set(groups)) < max(MIN_GROUPS, 2 * X.shape[1]):
        few, groups = len(set(groups)), None

    def fit(x):
        kw = (
            {"cov_type": "cluster", "cov_kwds": {"groups": groups}}
            if groups is not None
            else {}
        )
        try:
            return sm.Logit(y, x).fit(disp=False, maxiter=200, **kw)
        except Exception:
            return sm.Logit(y, x).fit_regularized(disp=False, alpha=1e-6)

    try:
        m = fit(X)
    except Exception as exc:
        raise AnalysisError(
            f"model could not be fitted ({type(exc).__name__}); try fewer factors or merge rare levels"
        ) from exc
    ci = m.conf_int()
    coef = pd.DataFrame(
        {
            "estimate (log-odds)": m.params,
            "odds ratio": np.exp(m.params),
            "SE": m.bse,
            "z": m.tvalues,
            "p": m.pvalues,
            "OR 2.5%": np.exp(ci[0]),
            "OR 97.5%": np.exp(ci[1]),
        }
    ).rename_axis("term")
    lr = []
    for c in cols:
        drop = [k for k in X.columns if k.startswith(f"{c}: ")]
        if not drop:
            continue
        if groups is not None:
            # with grouped errors the likelihood-ratio test is not valid; Wald test uses the robust covariance
            R = np.array([[1.0 if k == d else 0.0 for k in X.columns] for d in drop])
            w = m.wald_test(R, scalar=True)
            stat, pv = float(w.statistic), float(w.pvalue)
        else:
            stat = 2 * (m.llf - fit(X.drop(columns=drop)).llf)
            pv = chi2.sf(stat, len(drop))
        lr.append(
            {
                "factor": c,
                "reference level": refs[c],
                "chi2": round(stat, 2),
                "df": len(drop),
                "p": pv,
            }
        )
    test = (
        f"Wald test, errors grouped by {cluster}"
        if groups is not None
        else "likelihood-ratio test, factor dropped"
    )
    fitinfo = (
        f"Logistic regression of {outcome_name(p)} on {', '.join(cols)}. n = {int(m.nobs)}, log-likelihood {m.llf:.1f}, "
        f"AIC {m.aic:.1f}, McFadden pseudo R² {m.prsquared:.3f}. Odds ratio > 1 favors the outcome against the reference level."
    )
    notes = [
        "Chi-square tests one factor at a time; regression tests each factor with the others held constant, so their p-values can differ."
    ]
    if few:
        notes.append(
            f"Grouping errors by {cluster} needs at least {max(MIN_GROUPS, 2 * X.shape[1])} groups for {X.shape[1]} estimates; "
            f"only {few} here, so it was not used. Tests below treat each token as independent, so p-values of speaker factors "
            "(gender, age) come out too small. Check them with the dot plot or add more speakers."
        )
    elif groups is None:
        notes.append(
            "Each token counts as independent. Speaker factors (gender, age) are shared by all tokens of a speaker, so their p-values "
            'come out too small; set "Speaker column" (document id or speaker) for honest p-values.'
        )
    else:
        notes.append(
            f"Standard errors allow tokens of the same {cluster} to be alike ({len(set(groups))} groups)."
        )
    if dropped:
        notes.append(
            f"Left out (duplicates other columns, so no separate estimate): {', '.join(dropped)}."
        )
    return [
        text(fitinfo + "\n\n" + "\n".join(notes)),
        table(pd.DataFrame(lr), f"Factor significance ({test})", index=False),
        table(coef.round(4), "Coefficients"),
    ]


def independent(X):
    """independent drops columns that are linear combinations of earlier ones (collinear factors); returns (X, dropped)."""
    keep, dropped = [], []
    for c in X.columns:
        trial = X[keep + [c]].to_numpy()
        if np.linalg.matrix_rank(trial) == len(keep) + 1:
            keep.append(c)
        else:
            dropped.append(c)
    return X[keep], dropped


def speakers(slots, p):
    df = prepare(slots, p)
    speaker = p.get("speaker") or "doc"
    by = need(df, [speaker] + ([p.get("by")] if p.get("by") else []))[1:]
    df = keys(df, [speaker] + by)
    minimum = int(p.get("min_slots") or 10)
    g = (
        df.groupby([speaker] + by)["applied"]
        .agg(slots="size", applied="sum")
        .reset_index()
    )
    g["rate %"] = (100 * g["applied"] / g["slots"]).round(1)
    dropped = int((g["slots"] < minimum).sum())
    g = g[g["slots"] >= minimum].sort_values("rate %", ascending=False)
    if g.empty:
        raise AnalysisError(f"no speaker has {minimum} tokens; lower the minimum")
    fig, ax = new_fig()
    groups = sorted(g[by[0]].unique()) if by else ["all"]
    rng = np.random.default_rng(0)
    for i, lev in enumerate(groups):
        r = g[g[by[0]] == lev] if by else g
        ax.scatter(
            i + rng.uniform(-0.15, 0.15, len(r)),
            r["rate %"],
            s=25 + 120 * r["slots"] / g["slots"].max(),
            alpha=0.8,
            color=PALETTE[i % len(PALETTE)],
            edgecolor="white",
            linewidth=0.6,
            zorder=3,
        )
        ax.hlines(r["rate %"].mean(), i - 0.3, i + 0.3, color="#333", lw=1.8, zorder=4)
    ax.set_xticks(
        range(len(groups)),
        groups,
        rotation=30 if len(groups) > 6 else 0,
        ha="right" if len(groups) > 6 else "center",
    )
    ax.yaxis.grid(True, **GRID)
    ax.set_ylabel(f"% of speaker's tokens with {outcome_name(p)}")
    ax.set_xlabel(by[0] if by else "")
    ax.set_title("Speaker rates (dot size = tokens; line = group mean of speakers)")
    out = [
        text(
            f"{len(g)} speakers with at least {minimum} tokens; {dropped} with fewer left out."
        )
    ]
    if by:
        means = (
            g.groupby(by[0])["rate %"]
            .agg(speakers="size", mean="mean", sd="std", min="min", max="max")
            .round(1)
        )
        out.append(table(means, f"Speaker rates by {by[0]} (each speaker counts once)"))
    return out + [image(fig), table(g, "Speakers", index=False)]


def trend(slots, p):
    df = prepare(slots, p)
    x = (need(df, [p.get("x")]) or [None])[0]
    if not x:
        raise AnalysisError("choose a numeric column (for example birth year or age)")
    df[x] = pd.to_numeric(df[x], errors="coerce")
    df = df.dropna(subset=[x])
    if df.empty:
        raise AnalysisError(f"{x} has no numbers")
    width = float(p.get("width") or 10)
    df["bin"] = (np.floor(df[x] / width) * width).astype(int)
    by = need(df, [p.get("by")] if p.get("by") else [])
    df = keys(df, by)
    g = df.groupby(["bin"] + by)["applied"].agg(slots="size", applied="sum")
    g["rate %"] = (100 * g["applied"] / g["slots"]).round(1)
    g = g.rename_axis([f"{x} (from)"] + by)
    fig, ax = new_fig()
    lines = g["rate %"].unstack(by[0]) if by else g["rate %"].to_frame("all")
    for i, col in enumerate(lines.columns):
        s = lines[col].dropna()
        ax.plot(
            s.index,
            s.values,
            marker=MARKERS[i % len(MARKERS)],
            linestyle=LINESTYLES[i % len(LINESTYLES)],
            color=PALETTE[i % len(PALETTE)],
            lw=1.8,
            ms=7,
            mec="white",
            mew=0.8,
            label=str(col),
        )
    if by:
        ax.legend(title=by[0], loc="upper left", bbox_to_anchor=(1.01, 1))
    ax.yaxis.grid(True, **GRID)
    ax.set_xlabel(f"{x} ({width:g}-unit bins)")
    ax.set_ylabel(f"% with {outcome_name(p)}")
    ax.set_title(f"Rate of {outcome_name(p)} over {x}")
    return [table(g, f"Rate by {x}" + (f" and {by[0]}" if by else "")), image(fig)]


def collocates(slots, p):
    zero = p.get("zero") or "zero"
    df = prepare(slots, p)
    col = p.get("column") or ("lemma" if "lemma" in df else "slot")
    need(df, [col])
    top = int(p.get("top") or 10)
    minimum = int(p.get("min_slots") or 5)
    df = keys(df, [col])
    keep, _ = top_variants(df, zero, int(p.get("variants") or 6))
    rows = []
    for v in keep:
        d = df[df["variant"] == v]
        vc = d[col].value_counts().head(top)
        rows += [
            {
                "variant": v,
                col: k,
                "tokens": int(n),
                "share of variant %": round(100 * n / len(d), 1),
            }
            for k, n in vc.items()
        ]
    g = df.groupby(col)["applied"].agg(slots="size", applied="sum")
    g["rate %"] = (100 * g["applied"] / g["slots"]).round(1)
    frequent = g[g["slots"] >= minimum].sort_values(
        ["rate %", "slots"], ascending=False
    )
    items = [
        table(pd.DataFrame(rows), f"Top {col} per variant", index=False),
        table(frequent, f"{col} values with at least {minimum} tokens, by rate"),
    ]
    many = g[g["rate %"] > 0].sort_values("slots", ascending=False).head(15).iloc[::-1]
    if many.empty:
        return items + [text("No values have a rate above 0%.")]
    fig, ax = new_fig(8, 1.5 + 0.38 * len(many))
    bars = ax.barh(
        [str(i) or "(blank)" for i in many.index],
        many["rate %"],
        height=0.7,
        color=PALETTE[0],
        edgecolor="white",
        linewidth=0.5,
    )
    ax.bar_label(
        bars,
        labels=[f"{r:.1f}%  (n={n})" for r, n in zip(many["rate %"], many["slots"])],
        padding=3,
        fontsize=11,
    )
    ax.margins(x=0.22)
    ax.xaxis.grid(True, **GRID)
    ax.set_xlabel(f"% with {outcome_name(p)}")
    ax.set_ylabel(col)
    ax.set_title(f"Most frequent {col} values and their rate")
    return items + [image(fig)]


def ca(slots, p):
    zero = p.get("zero") or "zero"
    df = prepare(slots, {**p, "outcome": ANY})
    by = need(df, p.get("by") or [])
    if not by:
        raise AnalysisError("choose one or two factors for the rows")
    df = keys(df[df["variant"] != zero].copy(), by)
    _, df["form"] = top_variants(df, zero, int(p.get("top") or 8))
    df["group"] = df[by].agg(" · ".join, axis=1)
    ct = pd.crosstab(df["group"], df["form"])
    ct = ct.loc[ct.sum(axis=1) > 0, ct.sum(axis=0) > 0]
    if min(ct.shape) < 3:
        raise AnalysisError(
            "correspondence analysis needs at least 3 groups and 3 variants"
        )
    N = ct.to_numpy(float)
    P = N / N.sum()
    r, c = P.sum(1), P.sum(0)
    S = (P - np.outer(r, c)) / np.sqrt(np.outer(r, c))
    U, sv, Vt = np.linalg.svd(S, full_matrices=False)
    inertia = sv**2
    rowc = (U * sv) / np.sqrt(r)[:, None]
    colc = (Vt.T * sv) / np.sqrt(c)[:, None]
    stat, pv, dof, _ = chi2_contingency(ct)
    dims = pd.DataFrame(
        {"inertia": inertia, "% explained": 100 * inertia / inertia.sum()},
        index=[f"Dim {i + 1}" for i in range(len(sv))],
    ).round(3)
    fig, ax = new_fig(8, 6.5)
    ax.axhline(0, **GRID)
    ax.axvline(0, **GRID)
    ax.scatter(
        rowc[:, 0],
        rowc[:, 1],
        s=55,
        color=PALETTE[0],
        marker="o",
        edgecolor="white",
        linewidth=0.6,
        zorder=3,
        label="groups",
    )
    ax.scatter(
        colc[:, 0],
        colc[:, 1],
        s=70,
        color=PALETTE[1],
        marker="^",
        edgecolor="white",
        linewidth=0.6,
        zorder=3,
        label="variants",
    )
    ax.legend(loc="best")
    pts = [(x, y, n, 0) for (x, y), n in zip(rowc[:, :2], ct.index)] + [
        (x, y, n, 1) for (x, y), n in zip(colc[:, :2], ct.columns)
    ]
    gap = 0.02 * np.ptp([x for x, _, _, _ in pts])
    for (x, y, name, kind), (lx, ly) in zip(
        pts, spread_labels([(x, y) for x, y, _, _ in pts])
    ):
        # Leader line leaves the label's left edge so it never crosses the text.
        ax.annotate(
            name,
            (x, y),
            xytext=(lx + gap, ly),
            ha="left",
            va="center",
            fontsize=11 + kind,
            color=PALETTE[kind],
            weight="bold" if kind else "normal",
            arrowprops={
                "arrowstyle": "-",
                "color": "#999",
                "lw": 0.5,
                "relpos": (0, 0.5),
                "shrinkB": 4,
            }
            if ly != y
            else None,
        )
    ax.margins(x=0.15)
    ax.set_xlabel(f"Dim 1 ({dims.iloc[0, 1]:.1f}%)")
    ax.set_ylabel(f"Dim 2 ({dims.iloc[1, 1]:.1f}%)")
    ax.set_title("Correspondence analysis: groups (circles) and variants (triangles)")
    coords = pd.concat(
        [
            pd.DataFrame(
                rowc[:, :2], index=ct.index, columns=["Dim 1", "Dim 2"]
            ).assign(kind="group"),
            pd.DataFrame(
                colc[:, :2], index=ct.columns, columns=["Dim 1", "Dim 2"]
            ).assign(kind="variant"),
        ]
    ).round(3)
    return [
        text(
            f"Chi-square of groups × variants: {stat:.2f}, df {dof}, p {fmt_p(pv)}. Total inertia {inertia.sum():.3f}."
        ),
        image(fig),
        table(dims, "Dimensions"),
        table(ct, "Counts (variant tokens)"),
        table(coords.rename_axis("label"), "Coordinates"),
    ]


def spread_labels(points, iters=200):
    """spread_labels nudges label positions apart so text does not overlap; returns new positions in data units."""
    pts = np.array(points, float)
    if len(pts) < 2:
        return [tuple(p) for p in pts]
    span = np.ptp(pts, axis=0)
    span[span == 0] = 1
    pos = (pts - pts.min(0)) / span
    home = pos.copy()
    w, h = 0.22, 0.06
    for _ in range(iters):
        moved = False
        for i in range(len(pos)):
            for j in range(i + 1, len(pos)):
                dx, dy = pos[j] - pos[i]
                if abs(dx) < w and abs(dy) < h:
                    push = (h - abs(dy)) / 2 + 0.002
                    sign = 1 if dy >= 0 else -1
                    pos[i, 1] -= sign * push
                    pos[j, 1] += sign * push
                    moved = True
        pos += 0.05 * (home - pos) * (not moved)
        if not moved:
            break
    out = pos * span + pts.min(0)
    return [(float(a), float(b)) for a, b in out]


KINDS = {
    "summary": summary,
    "rates": rates,
    "variants": variants,
    "chisq": chisq,
    "logit": logit,
    "speakers": speakers,
    "trend": trend,
    "collocates": collocates,
    "ca": ca,
}


def run(kind, slots, params):
    """run computes one analysis; unknown kinds raise KeyError."""
    return KINDS[kind](slots, params or {})
