"""Lead-lag diagnostics: cross-correlation, ISI, Granger causality, VAR and impulse responses.

Sign convention (the paper's text and figures disagree, so it is fixed here):

    xcorr[k] = corr( r_ALT[t], r_LEADER[t + k] )        k = -5 .. +5

A *negative* ``k`` pairs the alt's return with the leader's return ``|k|`` minutes
*earlier*, i.e. the leader leads. This matches the paper's Figures 3 and 4 ("negative
lags indicate BTC leading ALTs"). The Immediate Sensitivity Indicator (Eq. 1) is then

    ISI = xcorr[0] - mean(xcorr[-1], ..., xcorr[-5])

High ISI: the alt reacts within the same minute. Low or negative ISI: it reacts late.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from scipy import stats

from ._jit import njit
from .data_loader import Panel
from .preprocessing import autocorr1, log_returns, roll_half_spread


# --------------------------------------------------------------------------- cross-correlation
def cross_correlation(r_alt: np.ndarray, r_leader: np.ndarray, max_lag: int = 5) -> dict[int, float]:
    """``{k: corr(r_alt[t], r_leader[t+k])}`` for ``k`` in ``[-max_lag, max_lag]``."""
    r_alt = np.asarray(r_alt, dtype=np.float64)
    r_leader = np.asarray(r_leader, dtype=np.float64)
    n = len(r_alt)
    out: dict[int, float] = {}
    for k in range(-max_lag, max_lag + 1):
        if k >= 0:
            a, b = r_alt[: n - k], r_leader[k:]
        else:
            a, b = r_alt[-k:], r_leader[: n + k]
        ok = np.isfinite(a) & np.isfinite(b)
        if ok.sum() < 3 or a[ok].std() == 0 or b[ok].std() == 0:
            out[k] = 0.0
        else:
            out[k] = float(np.corrcoef(a[ok], b[ok])[0, 1])
    return out


def immediate_sensitivity(xcorr: dict[int, float], lags: int = 5) -> float:
    """ISI (Eq. 1): same-minute correlation minus the mean correlation at leader-leading lags."""
    return float(xcorr[0] - np.mean([xcorr[-i] for i in range(1, lags + 1)]))


def reaction_kind(xcorr: dict[int, float], floor: float = 0.02) -> str:
    """How an alt reacts to the leader, read off its cross-correlations.

    ``lagged``     still correlated one minute later: above ``floor`` and at least 70% of the same-minute value
    ``immediate``  clearly correlated in the same minute, with almost nothing left one minute later
    ``mixed``      anything else

    ``floor`` is the smallest correlation worth believing; raise it for short samples.
    """
    same, later = xcorr[0], xcorr[-1]
    if later > floor and later >= 0.7 * same:
        return "lagged"
    if same > 0.3 and later < 0.25 * same:
        return "immediate"
    return "mixed"


# --------------------------------------------------------------------------- Granger causality
def _ols_ssr(design: np.ndarray, target: np.ndarray) -> float:
    beta, *_ = np.linalg.lstsq(design, target, rcond=None)
    resid = target - design @ beta
    return float(resid @ resid)


def granger_test(y: np.ndarray, x: np.ndarray, lags: int = 1) -> dict[str, float]:
    """F-test of "x does not Granger-cause y" (SSR-based, identical to statsmodels' ``ssr_ftest``)."""
    y = np.asarray(y, dtype=np.float64)
    x = np.asarray(x, dtype=np.float64)
    ok = np.isfinite(y) & np.isfinite(x)
    y, x = y[ok], x[ok]
    n = len(y) - lags
    if n <= 2 * lags + 1:
        return {"f": float("nan"), "p": float("nan"), "df_num": lags, "df_den": 0, "n": int(max(n, 0))}
    target = y[lags:]
    y_lags = np.column_stack([y[lags - j: len(y) - j] for j in range(1, lags + 1)])
    x_lags = np.column_stack([x[lags - j: len(x) - j] for j in range(1, lags + 1)])
    const = np.ones((n, 1))
    ssr_r = _ols_ssr(np.hstack([const, y_lags]), target)
    ssr_u = _ols_ssr(np.hstack([const, y_lags, x_lags]), target)
    df_den = n - (2 * lags + 1)
    f_stat = ((ssr_r - ssr_u) / lags) / (ssr_u / df_den) if ssr_u > 0 else float("inf")
    return {"f": float(f_stat), "p": float(stats.f.sf(f_stat, lags, df_den)),
            "df_num": int(lags), "df_den": int(df_den), "n": int(n)}


# --------------------------------------------------------------------------- VAR / IRF
def fit_var(data: np.ndarray, lags: int = 3) -> dict[str, Any]:
    """OLS estimate of ``y_t = c + A_1 y_{t-1} + ... + A_p y_{t-p} + u_t`` (Eq. 2)."""
    data = np.asarray(data, dtype=np.float64)
    data = data[np.isfinite(data).all(axis=1)]
    n_obs, n_var = data.shape
    rows = n_obs - lags
    if rows <= n_var * lags + 1:
        raise ValueError("not enough observations to fit the VAR")
    design = np.hstack([np.ones((rows, 1))] + [data[lags - j: n_obs - j] for j in range(1, lags + 1)])
    target = data[lags:]
    beta, *_ = np.linalg.lstsq(design, target, rcond=None)
    resid = target - design @ beta
    sigma_u = resid.T @ resid / (rows - design.shape[1])
    coefs = np.stack([beta[1 + j * n_var: 1 + (j + 1) * n_var].T for j in range(lags)])
    return {"intercept": beta[0], "coefs": coefs, "resid": resid, "sigma_u": sigma_u,
            "lags": lags, "nobs": rows, "data": data}


def orth_irf(coefs: np.ndarray, sigma_u: np.ndarray, horizon: int = 10) -> np.ndarray:
    """Orthogonalised impulse responses, shape ``(horizon+1, n, n)``.

    ``out[h, i, j]`` is the response of variable ``i`` after ``h`` periods to a
    one-standard-deviation shock in variable ``j`` (Cholesky ordering = column order).
    """
    lags, n_var, _ = coefs.shape
    psi = np.zeros((horizon + 1, n_var, n_var))
    psi[0] = np.eye(n_var)
    for h in range(1, horizon + 1):
        for j in range(1, min(h, lags) + 1):
            psi[h] += psi[h - j] @ coefs[j - 1]
    chol = np.linalg.cholesky(sigma_u)
    return psi @ chol


@njit
def _simulate_var(intercept, coefs, shocks, init):  # pragma: no cover - compiled
    lags = coefs.shape[0]
    n_var = coefs.shape[1]
    n_obs = shocks.shape[0] + lags
    out = np.empty((n_obs, n_var))
    out[:lags] = init
    for t in range(lags, n_obs):
        for i in range(n_var):
            acc = intercept[i] + shocks[t - lags, i]
            for j in range(lags):
                for k in range(n_var):
                    acc += coefs[j, i, k] * out[t - j - 1, k]
            out[t, i] = acc
    return out


def irf_bootstrap(var: dict[str, Any], horizon: int = 10, n_boot: int = 100, seed: int = 42,
                  shock: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """95% residual-bootstrap bands for the responses to a shock in variable ``shock``.

    Returns ``(lower, upper)``, each of shape ``(horizon+1, n)``.
    """
    rng = np.random.default_rng(seed)
    resid = var["resid"] - var["resid"].mean(axis=0)
    lags = var["lags"]
    init = np.ascontiguousarray(var["data"][:lags])
    coefs = np.ascontiguousarray(var["coefs"])
    intercept = np.ascontiguousarray(var["intercept"])
    draws = np.empty((n_boot, horizon + 1, resid.shape[1]))
    for b in range(n_boot):
        shocks = np.ascontiguousarray(resid[rng.integers(0, len(resid), size=len(resid))])
        sample = _simulate_var(intercept, coefs, shocks, init)
        try:
            refit = fit_var(sample, lags)
            draws[b] = orth_irf(refit["coefs"], refit["sigma_u"], horizon)[:, :, shock]
        except (ValueError, np.linalg.LinAlgError):
            draws[b] = np.nan
    return np.nanpercentile(draws, 2.5, axis=0), np.nanpercentile(draws, 97.5, axis=0)


# --------------------------------------------------------------------------- liquidity test (H2)
def liquidity_test(isi_values: list[float], trade_counts: list[float]) -> dict[str, Any]:
    """One-sided test of a positive correlation between log trade count and ISI (Section 3.3)."""
    isi = np.asarray(isi_values, dtype=np.float64)
    trades = np.asarray(trade_counts, dtype=np.float64)
    ok = np.isfinite(isi) & (trades > 0)
    n = int(ok.sum())
    if n < 4:
        return {"n": n, "r": None, "t": None, "p": None, "ci_low": None, "df": max(n - 2, 0),
                "note": "at least 4 coins are needed"}
    r = float(np.corrcoef(np.log(trades[ok]), isi[ok])[0, 1])
    df = n - 2
    t_stat = r * np.sqrt(df / max(1e-12, 1 - r * r))
    p = float(stats.t.sf(t_stat, df))
    ci_low = float(np.tanh(np.arctanh(np.clip(r, -0.999999, 0.999999)) - 1.6448536269514722 / np.sqrt(n - 3)))
    return {"n": n, "r": r, "t": float(t_stat), "p": p, "ci_low": ci_low, "df": df, "note": ""}


# --------------------------------------------------------------------------- full analysis
def analyze(
    panel: Panel,
    leader: str = "BTC",
    symbols: list[str] | None = None,
    *,
    max_lag: int = 5,
    granger_lags: int = 1,
    var_lags: int = 3,
    irf_horizon: int = 10,
    n_boot: int = 100,
    with_var: bool = True,
    seed: int = 42,
) -> dict[str, Any]:
    """Run every lead-lag diagnostic of the paper on an aligned panel."""
    symbols = [s for s in (symbols or panel.symbols) if s != leader and panel.has(s)]
    r_leader = log_returns(panel.get("close", leader))
    lags = list(range(-max_lag, max_lag + 1))
    out: dict[str, Any] = {
        "leader": leader, "symbols": symbols, "lags": lags, "bars": panel.n_bars,
        "xcorr": {}, "isi": {}, "peak_lag": {}, "granger": {}, "autocorr1": {},
        "roll_half_spread_bps": {}, "trades": {}, "zero_trade_pct": {}, "findings": [],
    }

    for sym in symbols:
        r_alt = log_returns(panel.get("close", sym))
        xc = cross_correlation(r_alt, r_leader, max_lag)
        out["xcorr"][sym] = [xc[k] for k in lags]
        out["isi"][sym] = immediate_sensitivity(xc, max_lag)
        out["peak_lag"][sym] = int(max(lags, key=lambda k: xc[k]))
        out["granger"][sym] = {
            "leader_to_alt": granger_test(r_alt, r_leader, granger_lags),
            "alt_to_leader": granger_test(r_leader, r_alt, granger_lags),
        }
        out["autocorr1"][sym] = autocorr1(r_alt)
        out["roll_half_spread_bps"][sym] = roll_half_spread(r_alt) * 1e4
        quality = panel.quality.get("symbols", {}).get(sym, {})
        trades = np.nan_to_num(panel.get("trades", sym))
        out["trades"][sym] = int(trades.sum())
        out["zero_trade_pct"][sym] = quality.get("zero_trade_pct", float((trades == 0).mean() * 100))

        lagged = float(np.mean([xc[-i] for i in range(1, max_lag + 1)]))
        g = out["granger"][sym]["leader_to_alt"]
        kind = reaction_kind(xc)
        if kind == "lagged" and xc[-1] >= xc[0]:
            text = (f"{sym} follows {leader} with a delay: correlation {xc[-1]:.3f} one minute later "
                    f"vs {xc[0]:.3f} in the same minute")
        elif kind == "lagged":
            text = (f"{sym} keeps reacting to {leader} a minute later: correlation {xc[0]:.3f} in the same "
                    f"minute and still {xc[-1]:.3f} one minute later")
        elif kind == "immediate":
            text = (f"{sym} moves with {leader} in the same minute (correlation {xc[0]:.3f}); "
                    f"almost nothing is left one minute later ({xc[-1]:.3f})")
        else:
            text = f"{sym}: same-minute correlation {xc[0]:.3f}, one minute later {xc[-1]:.3f}"
        out["findings"].append({
            "symbol": sym, "kind": kind, "description": text, "isi": out["isi"][sym],
            "lag0": xc[0], "lag1": xc[-1], "lagged_mean": lagged, "granger_f": g["f"], "granger_p": g["p"],
        })

    out["liquidity_test"] = liquidity_test(
        [out["isi"][s] for s in symbols], [out["trades"][s] for s in symbols])

    if with_var and len(symbols) >= 1:
        order = [leader] + symbols
        returns = np.column_stack([log_returns(panel.get("close", s)) for s in order])
        try:
            var = fit_var(returns, var_lags)
            irf = orth_irf(var["coefs"], var["sigma_u"], irf_horizon)
            lower, upper = (irf_bootstrap(var, irf_horizon, n_boot, seed) if n_boot > 0
                            else (irf[:, :, 0], irf[:, :, 0]))
            std = np.sqrt(np.diag(var["sigma_u"]))
            out["var"] = {
                "order": order, "lags": var_lags, "nobs": var["nobs"],
                "coef_lag1": var["coefs"][0],
                "resid_corr": var["sigma_u"] / np.outer(std, std),
            }
            out["irf"] = {
                "shock": leader, "horizon": list(range(irf_horizon + 1)), "n_boot": n_boot,
                "response": {s: irf[:, i, 0] for i, s in enumerate(order)},
                "lower": {s: lower[:, i] for i, s in enumerate(order)},
                "upper": {s: upper[:, i] for i, s in enumerate(order)},
            }
        except (ValueError, np.linalg.LinAlgError) as exc:
            out["var_error"] = str(exc)
    return out
