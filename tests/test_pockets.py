"""Profit pockets: the rules bar by bar on hand-made averages, and the study on intraday, daily-on-intraday and 1d
charts. The expected states for CSCO and MSFT are read off Ralph's charts of 2026-12-28."""
import numpy as np
import pandas as pd
import pytest

from app import engine, periods, store
from app import indicators as ind
from app import pockets as pk

DAY = "2026-10-16"


def state(close, a1, a2, a3, a4, atr=4.0, **kw):
    """One bar's shown pockets: {kind: (direction, light)}."""
    s = lambda v: pd.Series([float(v)])  # noqa: E731
    found = pk.pockets(s(close), [s(a1), s(a2), s(a3), s(a4)], s(atr), **kw)
    return {k: ("up" if f["target"].iloc[0] > f["start"].iloc[0] else "down", bool(f["light"].iloc[0]))
            for k, f in found.items() if f["shown"].iloc[0]}


@pytest.mark.parametrize("name,bar,want", [
    # date, (close, 10 EMA, 21 EMA, 50 SMA, 200 SMA), what the chart shows
    ("MSFT 12-28 in the pocket up", (465.17, 456.38, 462.09, 493.7, 449.22),
     {"mid": ("up", False), "long": ("down", False), "fast": ("up", False)}),
    ("CSCO 12-28 open air up", (132.29, 127.31, 120.16, 108.11, 106.46),
     {"mid": ("down", False), "long": ("down", False), "air": ("up", True)}),
    ("CSCO 09-28 below, room both ways", (106.74, 107.9, 109.14, 112.34, 97.12), {"mid": ("up", False), "long": ("down", False)}),
    ("CSCO 10-01 inside 10/21", (108.76, 107.9, 108.81, 112.11, 97.55),
     {"mid": ("up", False), "long": ("down", False), "fast": ("up", True)}),
    ("CSCO 10-30 54% of the way: still there", (104.51, 108.43, 109.38, 110.0, 101.18),
     {"mid": ("up", False), "long": ("down", False)}),
    ("CSCO 11-02 95%: used up", (101.61, 107.19, 108.67, 109.81, 101.31), {"mid": ("up", False)}),
    ("MSFT 12-07 61%: used up", (458.57, 476.05, 491.46, 515.59, 447.43), {"mid": ("up", False)}),
    ("CSCO 11-09 open air down", (98.65, 101.56, 104.86, 108.59, 101.93), {"mid": ("up", False), "air": ("down", True)}),
])
def test_states_match_the_reference_charts(name, bar, want):
    got = state(*bar)
    assert got == want, name


def test_everything_mirrors_upside_down():
    rng = np.random.default_rng(1)
    flip = {"up": "down", "down": "up"}
    for _ in range(300):
        v = rng.uniform(90, 110, 5)
        assert {k: (flip[d], lt) for k, (d, lt) in state(*v).items()} == state(*(200 - v))


def test_sizes_match_the_reference_labels():
    s = lambda v: pd.Series([float(v)])  # noqa: E731
    msft = pk.pockets(s(465.17), [s(456.38), s(462.09), s(493.7), s(449.22)], s(13.0))
    now = pk.current(msft, 465.17)
    assert now["kind"] == "mid" and now["up"] and now["size"] == pytest.approx(31.62, abs=0.02)       # "Pocket UP $31.62"
    csco = pk.pockets(s(132.29), [s(127.31), s(120.16), s(108.11), s(106.46)], s(4.22))
    assert pk.current(csco, 132.29) == {"kind": "air", "up": True, "size": pytest.approx(8.44)}       # "Open Air UP $8.44"


def test_smallest_pocket_in_each_unit():
    bar = (100, 101, 103, 107, 91)                        # mid is $4 wide = 4% = 2 ATRs
    for unit, just_under, over in (("Dollars", 4, 4.1), ("Percent of price", 4, 4.1), ("ATRs", 2, 2.1)):
        assert "mid" in state(*bar, atr=2.0, smallest=(0, just_under, 0), unit=unit), unit
        assert "mid" not in state(*bar, atr=2.0, smallest=(0, over, 0), unit=unit), unit


def test_a_missing_average_only_drops_the_pockets_that_need_it():
    got = state(110, 101, 103, 107, np.nan)
    assert "air" not in got and "long" not in got and "fast" in got           # no open air without the 200
    assert pk.current(pk.pockets(pd.Series([1.0]), [pd.Series([np.nan])] * 4, pd.Series([1.0])), 1.0) is None


def test_runs_shade_the_step_into_each_bar():
    f = pd.DataFrame({"start": [1.0] * 6, "target": [2.0, 2, 2, np.nan, 2, 2],
                      "shown": [True, False, True, False, True, True], "light": False})
    assert pk.runs(f, False) == [(1, 2), (4, 5)] and pk.runs(f, True) == []


def test_flat_prices_give_no_pocket():
    assert state(100, 100, 100, 100, 100) == {}


# ---------------------------------------------------------------- the study
def run(cursor=900, tf=3, days=1, **params):
    v = engine.build_view("QQQ-DEMO", DAY, tf=tf, cursor=cursor, days=days,
                          studies=[{"uid": "p", "type": "profit_pockets", "params": params}])
    assert v["studies"]["p"]["ok"], v["studies"]["p"]
    return v, v["studies"]["p"]


def test_intraday_pockets_run_along_the_averages(demo):
    v, r = run()
    assert [x["title"] for x in r["lines"]] == ["10 EMA", "21 EMA", "50 SMA", "200 SMA"]
    assert all(len(x["data"]) == len(v["bars"]) for x in r["lines"])               # warmed up from the first bar
    ma = [{pt["time"]: pt["value"] for pt in x["data"]} for x in r["lines"]]
    solid = [c for c in r["clouds"] if c["up"] == "rgba(33,153,69,0.45)"]
    light = [c for c in r["clouds"] if c["up"] == "rgba(122,202,140,0.45)"]
    assert solid and light and len(solid) + len(light) == len(r["clouds"])
    for c in solid:                                                                 # both edges are drawn averages
        for pt in c["points"]:
            lines = [m[pt["time"]] for m in ma]
            assert min(abs(pt["a"] - x) for x in lines) < 1e-3 and min(abs(pt["b"] - x) for x in lines) < 1e-3
    assert r["labels"][0]["text"].split(" $")[0] in ("Pocket UP", "Pocket DOWN", "Open air UP", "Open air DOWN", "No pocket")
    assert r["labels"][1]["text"].startswith("10 EMA: ")
    assert "markers" not in r


def test_intraday_pockets_never_change_once_drawn(demo):
    """No look-ahead: shading and averages up to 11:00 are the same whether the replay stands at 11:00 or 15:00."""
    def upto(r, end):
        steps = {(c["up"], p0["time"], p1["time"], p1["a"], p1["b"]) for c in r["clouds"]
                 for p0, p1 in zip(c["points"], c["points"][1:], strict=False) if p1["time"] <= end}
        return steps, [[pt for pt in x["data"] if pt["time"] <= end] for x in r["lines"]]
    early_view, early = run(cursor=660)
    end = early_view["bars"][-1]["time"]
    assert upto(early, end) == upto(run(cursor=900)[1], end)


def test_daily_pockets_on_an_intraday_chart_match_the_1d_chart(demo):
    v, r = run(timeframe="Daily", days=2)
    p = periods.build_view("QQQ-DEMO", DAY, "1d", cursor=900,
                           studies=[{"uid": "p", "type": "profit_pockets", "params": {}}])["studies"]["p"]
    have = {x["title"]: x["data"][-1]["value"] for x in p["lines"] if x["data"]}
    assert {x["label"]: x["price"] for x in r["levels"]} == {f"D {k}": pytest.approx(val, abs=0.006) for k, val in have.items()}
    assert r["labels"][0] == p["labels"][0] and r["labels"][1]["text"].startswith("D 10 EMA: ")
    assert r["label"] == "Profit Pockets (10/21/50/200, daily)" and "lines" not in r
    assert {c["up"] for c in r["clouds"]} <= {"rgba(33,153,69,0.12)", "rgba(122,202,140,0.12)"}      # faint
    for c in r["clouds"]:                                                          # flat, across every bar shown
        assert len(c["points"]) == len(v["bars"]) and len({(pt["a"], pt["b"]) for pt in c["points"]}) == 1


def test_daily_pockets_follow_todays_price_from_the_open(demo):
    pre, morning = run(cursor=560, timeframe="Daily")[1], run(cursor=600, timeframe="Daily")[1]
    d = engine.prior_context("QQQ-DEMO", DAY)
    assert pre["levels"][0]["price"] == pytest.approx(float(ind.ema(d["close"].astype(float), 10).iloc[-1]), abs=0.006)
    assert morning["levels"][0]["price"] != pre["levels"][0]["price"]


def test_labels_setting_and_too_little_history(tmp_path, monkeypatch, demo):
    assert "labels" not in run(labels="Off")[1] and len(run(labels="Pocket only")[1]["labels"]) == 1
    src = engine.DayContext("QQQ-DEMO", DAY).cut
    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    store.write_day("QQQ-DEMO", DAY, src)
    r = run(timeframe="Daily")[1]
    assert not r.get("clouds") and "D 200 SMA" in r["note"]


def test_the_averages_can_be_used_in_signal_rules():
    from app.studies import base
    spec = base.REGISTRY["profit_pockets"]
    assert [o["id"] for o in base.rule_outputs(spec)] == ["ma1", "ma2", "ma3", "ma4"]
    assert "done" not in spec["rule_settings"] and "len4" in spec["rule_settings"]
