"""python3 -m unittest discover tests"""
import json
import math
import os
import random
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app
import desk
import model
import sources as S
import validation as V

SENT = '''<tr> <td rowspan="2">EURUSD</td> <td>Short</td> <td class="ltr-important">23%</td> <td class="ltr-important">3300.89 lots</td>
<td class="ltr-important">7745</td> </tr> <tr> <td>Long</td> <td class="ltr-important">77%</td> <td class="ltr-important">11016.15 lots</td>
<td class="ltr-important">21851</td> </tr>'''
RATE = '''<tr data-country="%s"> <td> <i class="x"></i> <a href="u">%s</a> </td> <td>RBA</td> <td> <a href="https://www.myfxbook.com/forex-economic-calendar/x-y/cash-rate">Reserve Bank</a> </td>
<td class="green" > 4.85%% </td> <td>4.60%%</td> <td > <span dir="ltr">25bp</span> </td> <td data-custom-date="2026-12-08 00:00:00.0">Dec 08, 2026</td>
<td data-custom-date="2027-02-09 03:30:00.0" >42 days</td> </tr>'''
CAL = '''<table><tr id="calRow1" data-row-id="1" class="economicCalendarRow" role="button"><td class="calendarToggleCell"> <input type="hidden" value="1">
<div data-calendardatetd="2027-01-05 15:00:00.0"> Jan 05, 16:00 </div> </td><td><span>7 days</span></td><td><i title="United States"></i></td><td> USD </td>
<td><a href="https://www.myfxbook.com/forex-economic-calendar/united-states/ism-manufacturing-pmi">ISM Manufacturing PMI</a> <span>(Dec)</span></td><td><div class="impact_high"> High </div></td><td><span> 55.4 </span></td><td> 55.5 </td><td> </td><td></td></tr></table>'''
HIST = '''<table id="eventHistoryTable"><tr><th></th><th>Date</th><th>Time</th><th>Previous</th><th>Consensus</th><th>Actual</th></tr>
<tr><td></td><td>Next Release Jan 08, 2027</td><td>14:30</td><td>—</td><td>25K</td><td>—</td></tr>
<tr><td></td><td>Dec 04, 2026</td><td>14:30</td><td>144K</td><td>90K</td><td>-6K</td></tr></table><table><tr><td>Dec 05, 2026</td></tr></table>'''


class Parsers(unittest.TestCase):
    def test_num(self):
        for a, b in (("3.7%", 3.7), ("-6K", -6000), ("—", None), ("", None), ("-$149.7B", -149.7e9), ("1,234.5", 1234.5), ("0%", 0)):
            self.assertEqual(S.num(a), b)

    def test_sentiment(self):
        h = "".join(SENT.replace("EURUSD", p) for p in ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "EURTRY"))
        r = S.parse_sentiment(h)
        self.assertEqual(len(r), 5)
        self.assertEqual((r["EURUSD"]["short"], r["EURUSD"]["long"], r["EURUSD"]["pos"]), (23, 77, 29596))
        self.assertRaises(S.SourceError, S.parse_sentiment, "<html>Access denied</html>")

    def test_rates(self):
        r = S.parse_rates("".join(RATE % (c, c) for c in S.COUNTRY))
        self.assertEqual(r["AUD"], {"bank": "RBA", "rate": 4.85, "prev": 4.6, "last": "2026-12-08", "next": "2027-02-09",
                                    "next_t": "2027-02-09T03:30:00", "slug": "cash-rate"})

    def test_calendar(self):
        e = S.parse_calendar(CAL)[0]
        self.assertEqual((e["t"], e["ccy"], e["event"], e["impact"], e["prev"], e["cons"], e["act"]),
                         ("2027-01-05T15:00:00Z", "USD", "ISM Manufacturing PMI (Dec)", "High", "55.4", "55.5", ""))

    def test_history(self):
        self.assertEqual(S.parse_history(HIST), [["2026-12-04", 144000, 90000, -6000]])

    def test_releases(self):
        r = S.parse_releases(HIST)
        self.assertEqual(r[0], ["2027-01-08", "14:30", "—", "25K", "—"])
        self.assertEqual(r[1][4], "-6K")
        self.assertEqual(S.parse_calendar(CAL)[0]["path"], "united-states/ism-manufacturing-pmi")

    def test_ff(self):
        e = S.parse_ff([{"title": "HPI", "country": "USD", "date": "2026-12-29T09:00:00-05:00", "impact": "Low"}])
        self.assertEqual(e[0]["t"], "2026-12-29T14:00:00Z")

    def test_oecd_freshest(self):
        def js(end, tid, freq, v):
            d = [("REF_AREA", {"id": "EA"}), ("FREQ", {"id": freq}), ("TIME_PERIOD", {"id": tid, "end": end})]
            return {"data": {"dataSets": [{"observations": {"0:0:0": [v]}}],
                             "structure": {"dimensions": {"observation": [{"id": a, "values": [b]} for a, b in d]}}}}
        p = [S.parse_oecd(js("2025-12-31T23:59:59", "2025-12", "M", 1.9)), S.parse_oecd(js("2026-11-30T23:59:59", "2026-11", "M", 3.7))]
        r = S.pick_freshest(p, date(2026, 12, 29), 200)
        self.assertEqual((r["EUR"]["v"], r["EUR"]["period"]), (3.7, "2026-11"))
        self.assertEqual(S.pick_freshest(p[:1], date(2026, 12, 29), 200), {})


def panel(seed=1, n=500, step=7, end=date(2026, 12, 21)):
    rng, out = random.Random(seed), {}
    for c, (_, s) in S.FX.items():
        x, h = {"JPY": 5.0}.get(c, 0.1), []
        for i in range(n):
            x += rng.gauss(0, .01)
            h.append(((end - timedelta(days=step * (n - 1 - i))).isoformat(), math.exp(x)))
        out[c] = h
    return out


class Model(unittest.TestCase):
    def test_orientation(self):
        """Une hausse d'USD/JPY doit affaiblir le JPY."""
        h = {c: [("2026-01-01", 1.0), ("2026-01-02", 1.1 if c == "JPY" else 1.0)] for c in S.FX}
        _, lv = model.aligned(h)
        self.assertLess(lv["JPY"][1], lv["JPY"][0])
        self.assertAlmostEqual(sum(model.basket(lv)[c][1] for c in S.CCY), 0)

    def test_surprise_sign(self):
        """Un chômage plus haut que prévu est négatif pour la devise."""
        rows = [["2026-12-04", 4.1, 4.1, 4.3]] + [[f"2026-{m:02d}-04", 4, 4, 4.1] for m in (6, 7, 8)]
        r, _ = model.surprise_scores([{"ccy": "USD", "label": "c", "sign": -1, "rows": rows}], date(2026, 12, 10))
        self.assertLess(r["USD"], 0)

    def test_missing_pillar(self):
        z = {"monetaire": {c: 1.0 for c in S.CCY}}
        r = model.combine(z, model.DEFAULT_WEIGHTS)["USD"]
        self.assertAlmostEqual(r["C"], 1.0)
        self.assertIsNone(r["T"])

    def test_build_prices_only(self):
        q = {c: {"last": h[-1][1], "chg": 0.1, "hist": h} for c, h in panel(step=1, n=260).items()}
        b = model.build({"prices": {"q": q}}, model.DEFAULT_WEIGHTS, date(2026, 12, 21))
        self.assertEqual(len(b["pairs"]), 28)
        eu = next(p for p in b["pairs"] if p["pair"] == "EURUSD")
        self.assertAlmostEqual(eu["px"], q["EUR"]["last"])
        self.assertAlmostEqual(eu["chg"], 0.1, 6)
        uj = next(p for p in b["pairs"] if p["pair"] == "USDJPY")
        self.assertAlmostEqual(uj["px"], q["JPY"]["last"])
        self.assertAlmostEqual(uj["chg"], 0.1, 6)

    def test_index_direction(self):
        """Taux et VIX en hausse : défavorable. Taux et VIX en baisse : favorable."""
        d0 = date(2026, 1, 1)
        rng = random.Random(3)
        n = [rng.gauss(0, .01) for _ in range(260)]
        for sign in (1, -1):
            up = [((d0 + timedelta(days=i)).isoformat(), 20 + sign * i * .02 + n[i]) for i in range(260)]
            sp = [(d, 6000 + 5 * math.sin(i)) for i, (d, _) in enumerate(up)]
            q = {"S&P 500": {"last": sp[-1][1], "chg": 0, "hist": sp}, "VIX": {"last": up[-1][1], "chg": 0, "hist": up}}
            r = model.build_indices({"prices": {"q": q}, "fred": {"us": {"US 2 ans": up}}}, date(2026, 9, 18))
            self.assertEqual([x["pair"] for x in r], ["S&P 500"])
            self.assertLess(r[0]["score"] * sign, -2.5)

    def test_cot_indices_apart(self):
        """Les indices ne doivent pas entrer dans le z-score des devises."""
        rows = [[(date(2024, 1, 2) + timedelta(days=7 * i)).isoformat(), 100 + i % 5, 100, 1000] for i in range(100)]
        z, info = model.raw_cot({**{c: rows for c in S.CCY}, "S&P 500": rows}, "2026-12-28")
        self.assertNotIn("S&P 500", z)
        self.assertEqual(set(info), set(S.CCY))

    def test_horizons(self):
        h = model.horizons({"surprises": 2.0, "cot": -1.0}, model.DEFAULT_WEIGHTS, model.HORIZON, 2)
        self.assertGreater(h["CT"]["score"], 2.5)
        self.assertLess(h["MT"]["score"], -2.5)
        self.assertIsNone(h["LT"])


class Desk(unittest.TestCase):
    NOW = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)

    def data(self):
        nfp = {"ccy": "USD", "id": "non-farm-payrolls", "label": "NFP", "sign": 1, "rel": S.parse_releases(HIST),
               "rows": [[f"2026-{m:02d}-04", 0, 100e3, 100e3 + (20e3 if m % 2 else -20e3)] for m in range(12, 4, -1)]}
        une = {"ccy": "USD", "id": "unemployment-rate", "label": "Chômage", "sign": -1, "rows": [],
               "rel": [["2027-01-08", "14:30", "—", "4.1%", "—"], ["2026-12-04", "14:30", "4.1%", "4.1%", "4%"]]}
        return {"surprises": {"ind": [nfp, une]}, "calendar": {"events": S.parse_calendar(CAL)},
                "rates": S.parse_rates("".join(RATE % (c, c) for c in S.COUNTRY))}

    def test_announcements(self):
        a = desk.announcements(self.data(), self.NOW)
        e = next(x for x in a if x["fam"] == "emploi")
        # 14:30 affiché avec un décalage de +1 h = 13:30 UTC (8 h 30 à New York)
        self.assertEqual((e["t"], e["exact"], e["title"]), ("2027-01-08T13:30:00Z", True, "Emploi aux États-Unis"))
        self.assertEqual([g["slug"] for g in e["figs"]], ["non-farm-payrolls", "unemployment-rate"])
        g = e["figs"][0]
        self.assertEqual((g["prev"], g["cons"], g["act"], g["unit"], g["gap"]), (-6, 25, None, "K", 20))
        b = next(x for x in a if x["ccy"] == "AUD" and x["fam"] == "banque" and x["t"] > "2027")
        self.assertEqual((b["t"], b["title"]), ("2027-02-09T03:30:00Z", "Décision de la RBA"))
        self.assertTrue(any(x["fam"] == "activite" for x in a))
        self.assertEqual(len({x["id"] for x in a}), len(a))

    def test_forex_factory(self):
        ff = lambda n, c, d, i, f="", p="": {"title": n, "country": c, "date": d, "impact": i, "forecast": f, "previous": p}
        d = self.data()
        m = lambda t, c, p, n, i, pr, co, ac: {"t": t, "ccy": c, "path": p, "country": "", "event": n, "impact": i, "prev": pr, "cons": co, "act": ac}
        d["calendar"]["events"] += [m("2026-12-31T13:30:00Z", "USD", "united-states/initial-jobless-claims", "Initial Jobless Claims (Dec/26)", "High", "181K", "188K", "190K"),
                                    m("2026-12-30T09:00:00Z", "EUR", "spain/inflation-rate-yoy", "Inflation Rate YoY (Dec)", "Medium", "4.1%", "3.7%", "3.5%")]
        d["ff"] = {"events": S.parse_ff([
            ff("Bank Holiday", "GBP", "2026-12-28T03:00:00-05:00", "Holiday"), ff("Spanish Flash CPI y/y", "EUR", "2026-12-30T04:00:00-05:00", "Low", "3.7%", "4.1%"),
            ff("FOMC Meeting Minutes", "USD", "2026-12-30T14:00:00-05:00", "High"), ff("Manufacturing PMI", "CNY", "2026-12-30T20:30:00-05:00", "Low", "49.4", "49.4"),
            ff("Unemployment Claims", "USD", "2026-12-31T08:30:00-05:00", "Low", "188K", "181K"), ff("President Trump Speaks", "USD", "2026-12-28T09:30:00-05:00", "Medium")])}
        a, cal = desk.build(d, self.NOW)
        by = {e["event"]: e for e in cal["events"]}
        self.assertEqual((by["Unemployment Claims"]["act"], by["Spanish Flash CPI y/y"]["act"]), ("190K", "3.5%"))
        self.assertNotIn("Initial Jobless Claims (Dec/26)", by)
        self.assertIsNone(by["Bank Holiday"]["id"])
        self.assertIsNone(by["Manufacturing PMI"]["id"])
        A = {x["id"]: x for x in a}
        self.assertEqual(A[by["FOMC Meeting Minutes"]["id"]]["title"], "Minutes de la Fed")
        self.assertEqual(by["Unemployment Claims"]["id"], "USD|united-states|initial-jobless-claims|2026-12-31")
        self.assertEqual(A[by["Unemployment Claims"]["id"]]["imp"], "Medium")
        self.assertEqual(A[by["President Trump Speaks"]["id"]]["imp"], "Medium")
        self.assertIn("ISM Manufacturing PMI (Dec)", " ".join(by))  # semaine suivante : Myfxbook

    def test_ff_bank_day(self):
        rows = [("Federal Funds Rate", "High", "4.25%", "4.25%"), ("FOMC Statement", "High", "", ""), ("FOMC Press Conference", "High", "", "")]
        d = {"rates": {"USD": {"slug": "fed-interest-rate-decision", "rate": 4.25, "prev": 4.25}}, "ff": {"events": S.parse_ff(
            [{"title": n, "country": "USD", "date": "2027-01-27T14:00:00-05:00", "impact": i, "forecast": f, "previous": p} for n, i, f, p in rows])}}
        a, cal = desk.build(d, self.NOW)
        self.assertEqual(len(a), 1)
        self.assertEqual((a[0]["title"], a[0]["figs"][0]["cons"]), ("Décision de la Fed", 4.25))
        self.assertEqual({e["id"] for e in cal["events"]}, {a[0]["id"]})

    def test_no_time_without_calibration(self):
        d = self.data()
        d["surprises"]["ind"] = [{"ccy": "NZD", "id": "business-nz-pmi", "label": "PMI", "sign": 1, "rows": [],
                                  "rel": [["2027-01-15", "22:30", "—", "", "—"]]}]
        e = next(x for x in desk.announcements(d, self.NOW) if x["ccy"] == "NZD" and x["fam"] == "activite")
        self.assertFalse(e["exact"])

    def test_notes(self):
        with tempfile.TemporaryDirectory() as t:
            st = app.Store(os.path.join(t, "x.db"))
            n = desk.Notes(st)
            n.put("thesis", "t1", {"asset": "EUR/USD"})
            self.assertRaises(ValueError, n.put, "autre", "t1", {})
            n.backup(t)
            dump = json.load(open(next(os.path.join(t, x) for x in os.listdir(t) if x.startswith("carnet-"))))
            n.delete("thesis", "t1")
            self.assertEqual(n.all()["thesis"], {})
            self.assertEqual(n.load(dump), 1)
            self.assertEqual(n.all()["thesis"]["t1"]["asset"], "EUR/USD")
            st.db.close()


class Valid(unittest.TestCase):
    def test_spearman(self):
        self.assertAlmostEqual(V.spearman([1, 2, 3], [10, 20, 30]), 1)
        self.assertAlmostEqual(V.spearman([1, 2, 3], [3, 2, 1]), -1)

    def test_no_lookahead(self):
        self.assertEqual(V.audit(panel(), None, None), 0)

    def test_random_has_no_edge(self):
        """Marches aléatoires : le combiné ne doit pas trouver d'edge en moyenne."""
        t = [next(x["t"] for x in V.run(panel(s), None, None, draws=20)["rows"] if x["id"] == "ridge") for s in range(12)]
        self.assertLess(abs(sum(t) / len(t)), 0.9)

    def test_solve(self):
        x = V.solve([[2, 1], [1, 3]], [3, 5])
        self.assertAlmostEqual(x[0], .8)
        self.assertAlmostEqual(x[1], 1.4)



class Terminal(unittest.TestCase):
    FUT = {"2027-01": 95.84, "2027-02": 95.66, "2027-03": 95.59, "2027-04": 95.50, "2027-05": 95.42}

    def test_pricing_fed(self):
        import terminal
        p = terminal.pricing({"px": self.FUT}, date(2026, 12, 31))
        self.assertEqual([x["d"] for x in p], ["2027-01-27", "2027-03-17", "2027-04-28"])
        self.assertEqual(p[0]["prob"], {"0": 17.3, "25": 82.7})
        for x in p:
            self.assertAlmostEqual(sum(x["prob"].values()), 100, delta=0.3)
        # la moyenne du mois doit redonner le prix du contrat
        self.assertAlmostEqual((p[1]["before"] * 17 + p[1]["after"] * 14) / 31, 100 - 95.59, places=2)
        self.assertNotIn("2027-10-27", terminal.FOMC)
        self.assertIsNone(terminal.pricing({"px": {}}, date(2026, 12, 31)))

    def univ(self):
        import feeds
        d = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(300)]
        q = {c: {"h": [[x, (1.1 if s > 0 else 1.5) * (1 + 0.0004 * i * (1 if c == "EUR" else 0) + 0.003 * ((i * 7 + len(c)) % 5 - 2))] for i, x in enumerate(d)]}
             for c, (_, s) in feeds.MAJ.items()}
        for v in q.values():
            v["last"] = v["h"][-1][1]
        return {"univ": {"q": q}}

    def test_force_et_croisements(self):
        import terminal
        d = self.univ()
        f = terminal.fx(d)
        r = {x["c"]: x["ch"] for x in f["rows"]}
        self.assertAlmostEqual(sum(x["1A"] for x in r.values()), 0, places=1)  # une force est relative : la somme est nulle
        S = terminal.series(d)
        ds, p = S["EURUSD"]
        i = 0 if len(ds) < 366 else None
        self.assertAlmostEqual((r["EUR"]["1A"] - r["USD"]["1A"]) * 7 / 8 / 100, math.log(p[-1] / p[i]), places=4)
        self.assertEqual(len([k for k in S if len(k) == 6]), 28)

    def test_terminal_partiel(self):
        import terminal
        for d in ({}, self.univ()):
            json.dumps(terminal.build(d, None, date(2026, 12, 31)), allow_nan=False)

    def test_liens(self):
        import terminal
        rnd = random.Random(4)
        ds = [(date(2026, 1, 1) + timedelta(i)).isoformat() for i in range(120)]
        y, spx, dxy = [4.0], [100.0], [100.0]
        for _ in ds[1:]:
            e = rnd.gauss(0, 1)
            y.append(y[-1] + e * .03); dxy.append(dxy[-1] * math.exp(e * .003)); spx.append(spx[-1] * math.exp(rnd.gauss(0, .01)))
        r = terminal.links_to_drivers({"US10Y": (ds, y), "DXY": (ds, dxy), "SPX": (ds, spx)})
        self.assertGreater(r["DXY"]["US10Y"], .95)
        self.assertNotIn("DXY", r["DXY"])
        self.assertEqual(terminal.links_to_drivers({}), {})

    def test_fed_shift(self):
        import terminal
        f = {"px": {f"2027-0{i}": 96.0 for i in range(1, 7)}, "px5": {f"2027-0{i}": 96.1 for i in range(1, 7)}}
        self.assertAlmostEqual(terminal.fed_shift(f, date(2026, 12, 31)), 10.0)
        self.assertIsNone(terminal.fed_shift({}, date(2026, 12, 31)))
        self.assertIsNone(terminal.fed_shift(None, date(2026, 12, 31)))

    def test_rss(self):
        import feeds
        x = '<rss><channel><item><title><![CDATA[Fed holds, gold jumps]]></title><link>https://a.b/c</link><pubDate>Thu, 31 Dec 2026 06:20:09 GMT</pubDate></item><item><title>x</title><link>javascript:alert(1)</link><pubDate>Thu, 31 Dec 2026 06:20:09 GMT</pubDate></item></channel></rss>'
        self.assertEqual(feeds._mend("the dollarâ€™s future"), "the dollar’s future")
        self.assertEqual(feeds._mend("Société â la carte"), "Société â la carte")
        r = feeds.parse_rss(x, "T")
        self.assertEqual([(i["title"], i["tags"]) for i in r], [("Fed holds, gold jumps", ["USD", "XAU"])])
        self.assertRaises(S.SourceError, feeds.parse_rss, '<!DOCTYPE a [<!ENTITY b "c">]><rss/>', "T")

    def test_presse(self):
        import press
        for t, s, d, w in [
            ("Euro falls as US Dollar extends rally", "EUR", -1, ["la hausse du dollar"]),
            ("Oil rallies on escalating Hormuz incidents", "WTI", 1, ["les tensions au Moyen-Orient"]),
            ("Gold gains but hawkish Fed limits upside", "XAU", 1, []),  # la Fed joue contre : ce n'est pas la raison
            ("Euro rises as Japanese Yen weakens despite intervention fears", "EUR", 1, ["la faiblesse du yen"]),
            ("Canadian Dollar strengthens as oil prices rebound", "CAD", 1, ["la hausse du pétrole"]),
            ("Gold slips on Fed hike bets", "XAU", -1, ["une Fed attendue plus dure"]),
            ("Treasuries rally as inflation cools", "US10Y", -1, ["l'inflation"]),
            ("Indian Rupee weakens further as oil prices bounce back", None, 0, []),
            ("U.S. Stocks Extend Losses as Fed hike bets grow", "SPX", -1, ["une Fed attendue plus dure"]),
            ("Gold pares losses", "XAU", 1, []),
            ("How to pay for college", None, 0, []),
        ]:
            r = press.read(t)
            self.assertEqual((r["s"], r["d"], r["why"]), (s, d, w), t)
        self.assertEqual(press.read("Silver edges up", "Silver rose on Thursday after Iran closed the strait.")["why"], ["les tensions au Moyen-Orient"])

    def test_reports(self):
        import reports
        ok = {"semaine": "2026-S53", "titre": "t", "chapo": ["a [1]"], "chiffres": [{"v": "1", "t": "x"}], "retenir": [{"t": "a", "x": "b"}], "recap": [{"t": "a", "p": ["b"]}],
              "contexte": [{"t": "a", "p": ["b"]}], "actifs": [{"k": "USD", "biais": "bull", "p": ["x"]}], "watch": [{"k": "USDCHF", "biais": "bull", "p": ["x"]}],
              "agenda": [{"d": "2027-01-05", "x": "y"}], "pourquoi": {"USD": "z"}, "sources": [{"n": "A", "t": "b", "url": "https://a.b"}]}
        self.assertEqual(reports.problems(ok), [])
        self.assertIn("renvoi [2] sans source", reports.problems({**ok, "chapo": ["a [2]"]}))
        self.assertTrue(reports.problems({**ok, "watch": [{"k": "USDCHF", "biais": "achat", "p": []}]}))
        self.assertTrue(reports.problems([]))
        self.assertNotIn("url", reports.clean({"url": "javascript:alert(1)"}))
        with open(os.path.join(os.path.dirname(reports.__file__), "reports", "taux.json"), encoding="utf-8") as f:
            r = reports.rates(json.load(f))
        self.assertEqual(sorted(r), sorted(reports.CCY))
        self.assertIsNone(reports.rates({"taux": {"USD": {"rate": 1, "prev": 1}}}))

    def test_controle_bce(self):
        import sources
        import terminal
        x = "<Cube time='2026-12-31'>" + "".join(f"<Cube currency='{c}' rate='{v}'/>" for c, v in dict(USD=1.05, JPY=170, GBP=.83, CHF=.92, AUD=1.63, NZD=1.97, CAD=1.52, SEK=11).items())
        e = sources.parse_ecb(x)
        self.assertEqual((e["d"], len(e["q"])), ("2026-12-31", 7))
        q = {}
        for c, (_, s) in terminal.MAJ.items():
            u = 1.05 if c == "EUR" else 1.05 / e["q"][c]  # valeur en dollars
            q[c] = {"h": [["2026-12-31", u if s > 0 else 1 / u]]}
        r = terminal.control({"ecb": e, "univ": {"q": q}})
        self.assertEqual((len(r["rows"]), r["bad"]), (7, []))
        q["GBP"]["h"][0][1] *= 1.03
        q["US10Y"], q["SPX"] = {"h": [["2026-12-30", 4.5]]}, {"h": [["2026-12-30", 7000]]}
        r = terminal.control({"ecb": e, "univ": {"q": q}, "ctl": {"q": {"US10Y": [["2026-12-30", 4.52]], "SPX": [["2026-12-30", 6800]], "WTI": [["2026-12-30", 80]]}}})
        self.assertEqual(r["bad"], ["EURGBP", "SPX"])
        self.assertAlmostEqual(next(x["gap"] for x in r["rows"] if x["k"] == "US10Y"), -2)
        self.assertIsNone(terminal.control({}))

    def test_ton(self):
        import press
        for t, w in [("U.S. jobless claims rose last week", [["USD", "eco", -1]]), ("Canada retail sales beat forecasts", [["CAD", "eco", 1]]),
                     ("Dovish RBA weighs on Aussie", [["AUD", "pol", -1]]), ("Fed rate cut bets fade", [["USD", "pol", 1]]), ("Fed hike bets fade", [["USD", "pol", -1]]),
                     ("South Korea's exports hit record", []), ("Euro falls sharply", [])]:
            self.assertEqual(press.macro(t), w, t)
        it = [{"t": 1e9 - i * 3600, "src": "A", "title": f"Hawkish Fed {i}", "mac": [["USD", "pol", 1]]} for i in range(6)]
        r = press.tone(it + it, 1e9)
        self.assertEqual((r["USD"]["n"], r["USD"]["pol"]), (6, [6, 0]))
        self.assertTrue(60 < r["USD"]["score"] < 100)
        self.assertEqual(press.tone(it, 1e9 + 30 * 86400), {})

    def test_ai(self):
        import ai
        self.assertEqual(ai.parse('bla {x} ```json\n{"a": {"url": "javascript:x", "b": "c"}}\n```'), {"a": {"b": "c"}})
        with self.assertRaises(ai.AIError):
            ai.parse("rien")
        with self.assertRaises(ai.AIError):
            ai.ask({}, "these", {})
        self.assertIsNone(ai.status({"ai_mode": "api"})["mode"])
        self.assertNotIn("cle-secrete", json.dumps(ai.status({"ai_mode": "api", "anthropic_api_key": "cle-secrete"})))
        self.assertLess(len(ai.prompt("these", {"x": "a" * 99999})), 30000)

    def test_notes_de_version(self):
        import updater
        n = updater.release()["notes"]  # les versions déjà installées attendent une liste de phrases
        self.assertTrue(isinstance(n, list) and n and all(isinstance(x, str) for x in n))

    def test_presse_archive(self):
        import feeds
        now = 1.8e9
        old = {"items": [{"t": now - 5 * 86400, "src": "FXStreet", "title": "Gold falls as Dollar rises", "link": "https://a.b", "tags": ["XAU"]},
                         {"t": now - 40 * 86400, "src": "FXStreet", "title": "Vieux", "link": "https://a.b", "tags": []}]}
        g = feeds.get
        feeds.get = lambda *a: "<rss><item><title>Oil&amp;#39;s rise</title><link>https://x.y</link><pubDate>Fri, 15 Jan 2027 07:00:00 GMT</pubDate></item></rss>"
        try:
            r = feeds.fetch_news(old, now)["items"]
        finally:
            feeds.get = g
        self.assertEqual([i["title"] for i in r], ["Oil's rise", "Gold falls as Dollar rises"])
        self.assertEqual(r[1]["why"], ["la hausse du dollar"])

    def test_symbol(self):
        import feeds
        self.assertEqual(feeds.symbol("EURGBP"), "EURGBP=X")
        self.assertIsNone(feeds.symbol("../x"))
        self.assertIsNone(feeds.symbol("EUREUR"))

class TestLong(unittest.TestCase):
    def test_repli_quotidien(self):
        import feeds
        import terminal
        from datetime import date, timedelta
        vrai = feeds.daily

        def faux(sym, rng="2y", interval="1d"):
            if interval == "1wk" or sym == "CC=F":
                raise S.SourceError("Yahoo : historique trop court")
            return {"h": [[str(date(2026, 1, 1) + timedelta(days=i)), 100.0 + i] for i in range(60)]}
        feeds.daily = faux
        try:
            r = feeds.fetch_long({"q": {"CC": [["2020-01-03", 1.0]], "ZZZ": []}})
        finally:
            feeds.daily = vrai
        self.assertEqual(len(r["q"]["XAU"]), 10)  # le dimanche 1er mars ouvre la semaine suivante
        self.assertEqual(r["q"]["CC"], [["2020-01-03", 1.0]])
        self.assertNotIn("ZZZ", r["q"])
        self.assertEqual(r["q"]["XAU"][0][0], "2026-01-02")
        # une devise lue au quotidien, les autres à la semaine : les paires gardent des dates communes
        feeds.daily = lambda sym, rng="2y", i="1d": faux(sym, rng, "1d") if i == "1d" else (_ for _ in ()).throw(S.SourceError("x")) if sym == "EURUSD=X" else {
            "h": [[str(date(2025, 12, 28) + timedelta(days=7 * n)), 1.1] for n in range(9)]}
        try:
            L = terminal.long_series({"long": feeds.fetch_long()})
        finally:
            feeds.daily = vrai
        self.assertEqual(len(L["EURUSD"]), 9)
        self.assertEqual(terminal.seasons({"X": [], "Y": [["2020-04-20", -37.0]]}, date(2027, 1, 2)), {})
        self.assertEqual(r["warn"], ["CC : Yahoo : historique trop court"])


if __name__ == "__main__":
    unittest.main()
