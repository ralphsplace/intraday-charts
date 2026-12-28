"""Profit pockets: the room price has to run between four moving averages, and beyond them.

One job: prices and averages in, pockets out (no drawing, no settings). Every pocket runs from a start line to a
target line, so its direction is simply which is on top: up when the target is above the start, down when below.

    fast   average 1 -> average 2 (10 -> 21 EMA)    once price has entered it; light while price is still inside
    mid    average 2 -> average 3 (21 EMA -> 50 SMA)  until price has crossed `done_pct` of it
    long   the nearest of averages 1-3 -> average 4 (200 SMA), when it's beyond all three; the same limit
    air    open air: price beyond all four, from the outermost average to `air_mult` x ATR past it

The rules were worked out from Ralph's thinkorswim and TradingView charts (MSFT and CSCO, Dec 28 2026), checked
against the daily prices; there is no published definition.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

UNITS = ["Dollars", "Percent of price", "ATRs"]


def _pocket(close, start, target, shown, light=False) -> pd.DataFrame:
    out = pd.DataFrame({"start": start, "target": target})
    out["shown"] = shown & start.notna() & target.notna() & close.notna()
    out["light"] = light
    return out


def progress(close: pd.Series, start: pd.Series, target: pd.Series) -> pd.Series:
    """How far price has come from start to target: 0 at the start, 1 at the target, negative before the start."""
    return (close - start) / (target - start).replace(0, np.nan)


def pockets(close: pd.Series, averages: list[pd.Series], atr: pd.Series, done_pct: float = 55, air_mult: float = 2,
            smallest: tuple[float, float, float] = (0, 0, 0), unit: str = "Dollars") -> dict[str, pd.DataFrame]:
    """The four pockets on every bar: start, target, shown and light. Uses each bar's own values only.
    smallest: hide fast, mid and long pockets narrower than this, in `unit`."""
    a1, a2, a3, a4 = averages
    one = {"Dollars": 1.0, "Percent of price": close / 100, "ATRs": atr}[unit]

    def wide(start, target, least):
        return (target - start).abs() >= least * one if least else True

    three = pd.concat([a1, a2, a3], axis=1)
    lo, hi = three.min(axis=1, skipna=False), three.max(axis=1, skipna=False)
    near = lo.where(a4 < lo, hi.where(a4 > hi))                     # NaN while average 4 is among the other three
    done = done_pct / 100
    fast = progress(close, a1, a2)
    out = {"long": _pocket(close, near, a4, (progress(close, near, a4) < done) & wide(near, a4, smallest[2])),
           "mid": _pocket(close, a2, a3, (progress(close, a2, a3) < done) & wide(a2, a3, smallest[1])),
           "fast": _pocket(close, a1, a2, (fast > 0) & wide(a1, a2, smallest[0]), fast < 1)}
    four = pd.concat([lo, hi, a4], axis=1)
    top, bottom = four.max(axis=1, skipna=False), four.min(axis=1, skipna=False)
    above, below = close > top, close < bottom
    edge = top.where(above, bottom.where(below))
    out["air"] = _pocket(close, edge, edge + air_mult * atr * np.where(above, 1, -1), above | below, True)
    return out


def current(found: dict[str, pd.DataFrame], price: float) -> dict | None:
    """The pocket the last bar's price is in, the roomiest first: {kind, up, size}, or None."""
    inside = []
    for kind, f in found.items():
        r = f.iloc[-1]
        if r["shown"] and (kind == "air" or min(r["start"], r["target"]) <= price <= max(r["start"], r["target"])):
            inside.append({"kind": kind, "up": bool(r["target"] > r["start"]), "size": float(abs(r["target"] - r["start"]))})
    return max(inside, key=lambda x: (x["kind"] == "air", x["size"]), default=None)


def runs(f: pd.DataFrame, light: bool) -> list[tuple[int, int]]:
    """Stretches to shade, as (first, last) row numbers. Each bar shades the step that leads into it, so a pocket
    one bar long is still visible; a step whose earlier end has no value is left out."""
    want = (f["shown"] & (f["light"] == light)).to_numpy(dtype=bool)
    known = (f["start"].notna() & f["target"].notna()).to_numpy(dtype=bool)
    out: list[tuple[int, int]] = []
    for i in range(1, len(f)):
        if want[i] and known[i - 1]:
            if out and out[-1][1] == i - 1:
                out[-1] = (out[-1][0], i)
            else:
                out.append((i - 1, i))
    return out
