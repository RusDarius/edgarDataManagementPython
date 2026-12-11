"""Hedge sizing: hedge ratios with their error, hedged tails on the store's windows, bootstrap intervals.

Inputs are aligned step returns in percent: one value per pair of consecutive store files, NaN where a series has no step.
Pure numpy, no data reads:

- ``paired_windows``: H-step compounded returns of a line and a proxy, keeping only windows where both have every step.
- ``ols``: slope of line windows on proxy windows, its standard error, R^2 and rho.
- ``shrink``: precision-weighted mix of the OLS slope and a prior; the posterior SE is the ratio's margin of error.
- ``out_of_sample_he``: the slope fit on the first half of the windows, applied to the second half.
- ``hedge_payoff_pct``: what the hedge makes per 100 dollars of notional over a window (a short, or a put).
- ``WindowSet``: the paired windows and their moving-block bootstrap, read at any hedge size (hedged q05 / mean / worst,
  protection with its band) and solved for the smallest coverage that meets a tail target.
- ``adverse_move_pct``: the move against the short that the cash buffer must carry.

Coverage c is the share of the line's exposure offset: notional = c x ratio x line value. Costs enter as a constant per
window (percent of the notional), so they shift every quantile by exactly c x ratio x cost.

No ranking, no composite, no course. In-sample on one store: the bands and the out-of-sample HE are the margin of error.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np


@dataclass(frozen=True)
class Fit:
    beta: float
    se: float
    alpha: float
    r2: float
    rho: float
    n: int


# --- windows -----------------------------------------------------------------------------------------------


def window_starts(line: np.ndarray, proxy: np.ndarray, h: int, *, overlap: bool = True) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(start index, line window, proxy window): H-step compounded returns (percent) of two aligned step series; a window
    is kept only when both have all H steps. ``overlap`` False starts a window every H steps (independent windows)."""
    line = np.asarray(line, dtype=float)
    proxy = np.asarray(proxy, dtype=float)
    n = len(line)
    if n < h or h < 1:
        return np.empty(0, dtype=np.int64), np.empty(0), np.empty(0)
    bad = np.isnan(line) | np.isnan(proxy)
    cs_l = np.concatenate([[0.0], np.cumsum(np.log1p(np.where(bad, 0.0, line) / 100.0))])
    cs_p = np.concatenate([[0.0], np.cumsum(np.log1p(np.where(bad, 0.0, proxy) / 100.0))])
    cs_bad = np.concatenate([[0], np.cumsum(bad)])
    starts = np.arange(0, n - h + 1, 1 if overlap else h)
    starts = starts[(cs_bad[starts + h] - cs_bad[starts]) == 0]
    to_pct = lambda cs: (np.exp(cs[starts + h] - cs[starts]) - 1.0) * 100.0  # noqa: E731
    return starts, to_pct(cs_l), to_pct(cs_p)


def paired_windows(line: np.ndarray, proxy: np.ndarray, h: int, *, overlap: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """H-step compounded returns (percent) of two aligned step series; a window is kept only when both have all H steps.

    ``overlap`` False starts a window every H steps (independent windows for a regression).
    """
    _, wl, wp = window_starts(line, proxy, h, overlap=overlap)
    return wl, wp


def _windows_2d(steps: np.ndarray, h: int) -> np.ndarray:
    """Overlapping H-step compounded returns along the last axis of a complete (no NaN) step matrix."""
    cs = np.concatenate([np.zeros(steps.shape[:-1] + (1,)), np.cumsum(np.log1p(steps / 100.0), axis=-1)], axis=-1)
    return (np.exp(cs[..., h:] - cs[..., :-h]) - 1.0) * 100.0


# --- the ratio ---------------------------------------------------------------------------------------------


def ols(y: Sequence[float], x: Sequence[float]) -> Fit | None:
    """Least-squares slope of y on x with an intercept; None under 3 points or with a flat x."""
    y, x = np.asarray(y, dtype=float), np.asarray(x, dtype=float)
    n = len(x)
    if n < 3:
        return None
    mx, my = x.mean(), y.mean()
    sxx = float(((x - mx) ** 2).sum())
    if sxx <= 0:
        return None
    beta = float(((x - mx) * (y - my)).sum()) / sxx
    alpha = my - beta * mx
    resid = y - alpha - beta * x
    rss = float(resid @ resid)
    syy = float(((y - my) ** 2).sum())
    r2 = 1.0 - rss / syy if syy > 0 else 0.0
    se = math.sqrt(rss / (n - 2) / sxx)
    return Fit(beta=beta, se=se, alpha=float(alpha), r2=r2, rho=math.copysign(math.sqrt(max(r2, 0.0)), beta), n=n)


def shrink(beta: float | None, se: float | None, prior: float, prior_se: float) -> tuple[float, float, float]:
    """(beta_s, se_s, w): the precision-weighted mean of the data slope and the prior, and the data's weight w.

    w = prior_se^2 / (prior_se^2 + se^2); se_s = 1 / sqrt(1 / se^2 + 1 / prior_se^2). No data -> the prior.
    """
    if beta is None or se is None or not math.isfinite(beta) or not math.isfinite(se):
        return prior, prior_se, 0.0
    if se <= 0:
        return beta, 0.0, 1.0
    w = prior_se ** 2 / (prior_se ** 2 + se ** 2)
    return w * beta + (1.0 - w) * prior, 1.0 / math.sqrt(1.0 / se ** 2 + 1.0 / prior_se ** 2), w


def out_of_sample_he(y: np.ndarray, x: np.ndarray) -> dict[str, Any] | None:
    """Hedge effectiveness out of sample: the slope fit on the first half of the windows, applied to the second half.

    he_oos = 1 - var(y2 - b1 x2) / var(y2): the share of the second half's variance the first half's ratio removed.
    It can be negative (the old ratio made it worse). None under 4 windows per half.
    """
    half = len(x) // 2
    if half < 4 or len(x) - half < 4:
        return None
    first = ols(y[:half], x[:half])
    v2 = float(np.var(y[half:]))
    if first is None or v2 <= 0:
        return None
    resid = y[half:] - first.beta * x[half:]
    return {"beta_first": first.beta, "he_oos": 1.0 - float(np.var(resid)) / v2, "n_oos": len(x) - half}


# --- payoffs and tails -------------------------------------------------------------------------------------


def hedge_payoff_pct(proxy_win: np.ndarray, put_otm_pct: float | None = None) -> np.ndarray:
    """Hedge P&L per 100 dollars of notional over each window, before costs.

    A short gains -r. A put struck put_otm_pct under the start and held to the window's end pays max(-otm - r, 0).
    """
    if put_otm_pct is None:
        return -proxy_win
    return np.maximum(-put_otm_pct - proxy_win, 0.0)


def _block_index(m: int, block: int, reps: int, rng: np.random.Generator) -> np.ndarray:
    """Moving-block bootstrap positions: reps rows of m positions built from random blocks of consecutive steps."""
    block = max(1, min(block, m))
    nb = math.ceil(m / block)
    starts = rng.integers(0, m - block + 1, size=(reps, nb))
    return (starts[:, :, None] + np.arange(block)).reshape(reps, -1)[:, :m]


class WindowSet:
    """Paired H-step windows of a line and a proxy, and a moving-block bootstrap of them, read at any hedge size.

    Built once per line x proxy x horizon; ``hedged`` then gives the hedged tail for any k = hedge notional per dollar of
    line, so a size after lot rounding is read exactly. Values are percent of the line value. ``scale`` maps the proxy to
    the traded instrument (instrument window = scale x proxy window: the tracking slope of the ETF on the proxy).
    The bootstrap resamples blocks of max(h, 5) consecutive paired steps (seeded): its ci band is the margin of error.
    """

    def __init__(self, line_steps: np.ndarray, proxy_steps: np.ndarray, h: int, *, q: float = 0.05, reps: int = 400,
                 seed: int = 7, ci: float = 0.9) -> None:
        self.h, self.q, self.ci = h, q, ci
        self.win_l, self.win_p = paired_windows(line_steps, proxy_steps, h)
        self.n_windows = int(len(self.win_l))
        self.n_indep = int(len(paired_windows(line_steps, proxy_steps, h, overlap=False)[0]))
        self._pay: dict[tuple[float | None, float], np.ndarray] = {}
        self._boot_pay: dict[tuple[float | None, float], np.ndarray] = {}
        self._boot: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None
        self._base: dict[str, float] | None = None
        if self.n_windows < 5:
            return
        line_steps, proxy_steps = np.asarray(line_steps, dtype=float), np.asarray(proxy_steps, dtype=float)
        ok = ~(np.isnan(line_steps) | np.isnan(proxy_steps))
        lb, pb = line_steps[ok], proxy_steps[ok]
        if reps and len(lb) > h + 5:
            idx = _block_index(len(lb), max(h, 5), reps, np.random.default_rng(seed))
            bl, bp = _windows_2d(lb[idx], h), _windows_2d(pb[idx], h)
            self._boot = (bl, bp, np.quantile(bl, q, axis=1))

    @property
    def ok(self) -> bool:
        return self.n_windows >= 5

    def unhedged(self) -> dict[str, float]:
        """The line's own window tail: q05, mean, worst, and the proxy's q99 rise (the move against a short)."""
        if self._base is None:
            self._base = {"q05": float(np.quantile(self.win_l, self.q)), "mean": float(self.win_l.mean()),
                          "worst": float(self.win_l.min()), "q99_up_proxy": float(np.quantile(self.win_p, 0.99))}
        return self._base

    def _payoff(self, otm: float | None, scale: float = 1.0, boot: bool = False) -> np.ndarray:
        cache, src = (self._boot_pay, self._boot[1]) if boot else (self._pay, self.win_p)
        if (otm, scale) not in cache:
            cache[(otm, scale)] = hedge_payoff_pct(scale * src, otm)
        return cache[(otm, scale)]

    def hedged(self, k: float, *, cost_pct: float = 0.0, put_otm_pct: float | None = None,
               scale: float = 1.0) -> dict[str, float | None]:
        """Hedged tail at k dollars of instrument notional per dollar of line, after costs (cost_pct of the notional).

        protect = hedged q05 - unhedged q05 (+ = loss reduced); drag = hedged mean - unhedged mean (the average give-up when
        negative); ``*_lo`` / ``*_hi`` are the bootstrap ci band.
        """
        base = self.unhedged()
        hedged = self.win_l + k * (self._payoff(put_otm_pct, scale) - cost_pct)
        out: dict[str, float | None] = {"q05_hedged": float(np.quantile(hedged, self.q)), "mean_hedged": float(hedged.mean()),
                                        "worst_hedged": float(hedged.min())}
        out["protect"] = out["q05_hedged"] - base["q05"]
        out["drag"] = out["mean_hedged"] - base["mean"]
        out.update(dict.fromkeys(("q05_hedged_lo", "q05_hedged_hi", "protect_lo", "protect_hi")))
        if self._boot is not None:
            bl, _, bq_u = self._boot
            bq_h = np.quantile(bl + k * (self._payoff(put_otm_pct, scale, boot=True) - cost_pct), self.q, axis=1)
            lo, hi = (1.0 - self.ci) / 2.0, 1.0 - (1.0 - self.ci) / 2.0
            out.update({"q05_hedged_lo": float(np.quantile(bq_h, lo)), "q05_hedged_hi": float(np.quantile(bq_h, hi)),
                        "protect_lo": float(np.quantile(bq_h - bq_u, lo)), "protect_hi": float(np.quantile(bq_h - bq_u, hi))})
        return out

    def solve_coverage(self, ratio: float, target_pct: float, *, cost_pct: float = 0.0, put_otm_pct: float | None = None,
                       scale: float = 1.0, step: float = 0.05, c_max: float = 1.0) -> float | None:
        """Smallest coverage c on a grid (notional = c x ratio x line, ratio in instrument terms) whose hedged q05 after
        costs is at or above ``target_pct`` of the line. 0.0 when the unhedged tail already meets it; None when even c_max
        does not (or there are no windows).
        """
        if not self.ok:
            return None
        pay = self._payoff(put_otm_pct, scale) - cost_pct
        for c in np.arange(0.0, c_max + 1e-9, step):
            if float(np.quantile(self.win_l + c * ratio * pay, self.q)) >= target_pct:
                return round(float(c), 4)
        return None


def adverse_move_pct(q99_up_pct: float | None, daily_sd_pct: float | None, h: int, *, z: float, tail_mult: float,
                     stop_pct: float | None = None, gap_q99_pct: float | None = None) -> float:
    """The move against the short (the instrument rising) that the cash buffer carries, in percent.

    Without a stop: the larger of the store's q99 H-window rise and z x tail_mult x daily sd x sqrt(H). With a stop the
    loss is capped at the stop distance plus a q99 gap through it, unless the q99 rise is smaller than that.
    """
    normal = z * tail_mult * daily_sd_pct * math.sqrt(h) if daily_sd_pct else 0.0
    move = max(q99_up_pct or 0.0, normal)
    if stop_pct is not None:
        move = min(move, stop_pct + (gap_q99_pct or 0.0))
    return move


# --- walk-forward check ------------------------------------------------------------------------------------


def walk_forward(line: np.ndarray, proxy: np.ndarray, months: Sequence[str], h: int, *, min_windows: int = 8,
                 q: float = 0.05) -> dict[str, Any]:
    """Monthly walk-forward of a cross-hedge on independent H-step windows: for each month, the ratio fitted (OLS) on the
    windows that started before it is applied to that month's windows.

    ``months`` labels each step (``YYYY-MM``). Returns ``rows`` (per month: windows, the prior ratio, ``he_month`` = 1 -
    sum(hedged^2) / sum(line^2), breaches of the prior q05) and the pooled read over every out-of-sample window:
    ``he_wf`` (the same uncentred ratio: the share of the line's squared window moves the hedge removed, the hedged
    loss rather than its variance; can be negative), ``breach_pct`` (the share of hedged windows below the q05 of the
    hedged windows known before: about 5 when the tail estimate is calibrated) and ``n_wf``. Empty when too short."""
    starts, wl, wp = window_starts(line, proxy, h, overlap=False)
    if len(starts) < min_windows + 2:
        return {}
    label = np.asarray(months, dtype=object)[starts]
    rows: list[dict[str, Any]] = []
    res_all: list[np.ndarray] = []
    line_all: list[np.ndarray] = []
    breaches = 0
    for month in sorted(set(label.tolist())):
        before, now = label < month, label == month
        if before.sum() < min_windows or not now.any():
            continue
        fit = ols(wl[before], wp[before])
        if fit is None:
            continue
        threshold = float(np.quantile(wl[before] - fit.beta * wp[before], q))
        res = wl[now] - fit.beta * wp[now]
        ss_line = float((wl[now] ** 2).sum())
        n_breach = int((res < threshold).sum())
        breaches += n_breach
        res_all.append(res)
        line_all.append(wl[now])
        rows.append({"month": month, "wf_windows": int(now.sum()), "beta_prior": round(fit.beta, 3),
                     "he_month": round(1.0 - float((res ** 2).sum()) / ss_line, 3) if ss_line > 0 else None,
                     "q05_prior_pct": round(threshold, 2), "worst_line_pct": round(float(wl[now].min()), 2),
                     "worst_hedged_pct": round(float(res.min()), 2), "breaches": n_breach})
    if not rows:
        return {}
    res_cat, line_cat = np.concatenate(res_all), np.concatenate(line_all)
    ss = float((line_cat ** 2).sum())
    return {"rows": rows, "n_wf": int(len(res_cat)),
            "he_wf": round(1.0 - float((res_cat ** 2).sum()) / ss, 3) if ss > 0 else None,
            "breach_pct": round(breaches / len(res_cat) * 100.0, 1)}

