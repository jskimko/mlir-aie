import unittest, random
import numpy as np
import model_fit as mf


class Fit(unittest.TestCase):
    def pts(self):
        r = random.Random(1)
        out = []
        for i in range(30):
            c = {
                "awaits_crit": r.randint(1, 130),
                "epochs": r.randint(1, 4),
                "transfers": r.randint(0, 300),
                "total_words": r.randint(1000, 60000),
                "lane_words": r.randint(500, 50000),
                "resets": r.randint(0, 1),
            }
            R = (
                2.0 * c["awaits_crit"]
                + 28.0 * c["resets"]
                + 0.0012 * max(0, c["lane_words"] - 4000)
            )
            out.append(
                {"label": f"p{i}", "counts": c, "R": R, "lo": R - 1, "hi": R + 1}
            )
        return out

    _fit = None

    def fitted(self):
        if Fit._fit is None:
            Fit._fit = mf.fit(self.pts())
        return Fit._fit

    def test_recovers_terms(self):
        f = self.fitted()
        self.assertEqual(set(f["terms"]), {"awaits_crit", "resets", "lane_hinge"})
        self.assertAlmostEqual(f["beta"]["awaits_crit"], 2.0, places=2)
        self.assertLess(f["loo_median_err"], 0.01)
        self.assertGreater(f["kendall_tau"], 0.99)

    def test_knee_recovers_k(self):
        pts = [
            {
                "label": f"k{w}",
                "counts": {"lane_words": w},
                "R": 10.0 + 0.0015 * max(0, w - 3000),
                "lo": 0,
                "hi": 0,
            }
            for w in range(500, 20000, 500)
        ]
        k = mf.knee(pts)
        self.assertAlmostEqual(k["K"], 3000, delta=500)
        self.assertLessEqual(k["K_lo"], k["K"])
        self.assertGreaterEqual(k["K_hi"], k["K"])

    def test_zero_beta_term_not_necessary(self):
        r = random.Random(2)
        cs = [
            {"awaits_crit": r.randint(1, 130), "epochs": r.randint(1, 4)}
            for _ in range(20)
        ]
        y = np.array([2.0 * c["awaits_crit"] for c in cs])
        terms = ["awaits_crit", "epochs"]
        K, b = mf.fit_terms(cs, y, terms)
        self.assertAlmostEqual(b[1], 0.0, places=9)
        loo = mf.loo_pred(cs, y, terms)
        nec = mf.term_necessity(cs, y, terms, loo, np.full(20, 0.5))
        self.assertTrue(nec["awaits_crit"])
        self.assertFalse(nec["epochs"])

    def test_nnls_optimum(self):
        X = np.array([[1.0, 1.0], [1.0, 2.0], [1.0, 3.0]])
        b = mf.nnls(
            X, np.array([3.0, 2.0, 1.0])
        )  # unconstrained has a negative slope-free fit; nonneg optimum
        self.assertTrue((b >= 0).all())
        self.assertAlmostEqual(b[0], 2.0, places=6)
        self.assertAlmostEqual(b[1], 0.0, places=6)

    def test_predict_missing_term_raises(self):
        f = self.fitted()
        with self.assertRaises(ValueError):
            mf.predict(f, {"a": [{"epochs": 1}]})

    def test_grid_edge_flag(self):
        pts = [
            {
                "label": f"k{w}",
                "counts": {"lane_words": w},
                "R": 0.002 * w,
                "lo": 0,
                "hi": 0,
            }
            for w in range(500, 20000, 500)
        ]
        self.assertTrue(mf.knee(pts)["at_grid_edge"])

    def test_kendall_tau(self):
        self.assertAlmostEqual(mf.kendall_tau([1, 2, 3], [1, 2, 3]), 1.0)
        self.assertAlmostEqual(mf.kendall_tau([1, 2, 3], [3, 2, 1]), -1.0)

    def test_predict_ranks(self):
        f = self.fitted()
        arms = {
            "a": [
                {
                    "awaits_crit": 100,
                    "epochs": 1,
                    "transfers": 0,
                    "total_words": 1,
                    "lane_words": 1,
                    "resets": 1,
                }
            ],
            "b": [
                {
                    "awaits_crit": 2,
                    "epochs": 1,
                    "transfers": 0,
                    "total_words": 1,
                    "lane_words": 1,
                    "resets": 0,
                }
            ],
        }
        p = mf.predict(f, arms)
        self.assertEqual(p["ranking"], ["b", "a"])


# ---- predict-profiled (revision 4): profiled constants, never fitted ----
K0 = {
    "floor": 50.0,
    "rtt": 6.0,
    "lane_rate": 0.01,
    "K": 1000.0,
    "issue": 2.0,
    "bd": 0.5,
}


def row(
    entry="config_2",
    crit=4,
    lane=3000,
    lanes=8,
    bd=100,
    ep=((1, 8, 700), (1, 8, 1500), (2, 1, 3), (1, 8, 800)),
):
    """An arm_counts --json entry row: per epoch (crit awaits, lanes streaming, busiest words)."""
    return {
        "kind": "entry",
        "entry": entry,
        "crit_awaits": crit,
        "max_lane_words": lane,
        "bd_writes": bd,
        "lanes": {str(c): {"ctrl_awaits": 1, "ctrl_words": 10} for c in range(lanes)},
        "epoch_crit_awaits": [e[0] for e in ep],
        "epoch_lanes": [e[1] for e in ep],
        "busiest_words": [e[2] for e in ep],
    }


class Profiled(unittest.TestCase):
    def test_additive(self):
        x = mf.profile_x(row())
        # floor + rtt*awaits_crit + lane_rate*max(0, lane-K) + issue*cols + bd*bd_writes
        self.assertAlmostEqual(
            mf.FORMS["additive"](K0, x), 50 + 6 * 4 + 0.01 * 2000 + 2 * 8 + 0.5 * 100
        )
        x = mf.profile_x(row(lane=900))
        self.assertAlmostEqual(mf.FORMS["additive"](K0, x), 50 + 24 + 0 + 16 + 50)

    def test_epoch_issue(self):
        x = mf.profile_x(row())
        # per epoch a*rtt + max((n-1)*issue, lane_rate*w): 6+max(14,7) + 6+max(14,15) + 12+max(0,.03) + 6+max(14,8)
        want = 50 + 0.5 * 100 + (6 + 14) + (6 + 15) + (12 + 0.03) + (6 + 14)
        self.assertAlmostEqual(
            mf.FORMS["epoch_issue"](dict(K0, issue_epoch=2.0), x), want
        )
        # issue_epoch is the per-column per-epoch issue the epoch form reads, never the per-entry issue
        k = dict(K0, issue=2.0, issue_epoch=1.0)
        want = 50 + 50 + (6 + 7) + (6 + 15) + (12 + 0.03) + (6 + 8)
        self.assertAlmostEqual(mf.FORMS["epoch_issue"](k, x), want)

    def test_drop_zeroes_one_term(self):
        x = mf.profile_x(row())
        full = mf.FORMS["additive"](K0, x)
        self.assertAlmostEqual(
            mf.FORMS["additive"](mf.dropped(K0, "rtt"), x), full - 24
        )
        self.assertAlmostEqual(mf.FORMS["additive"](mf.dropped(K0, "bd"), x), full - 50)
        self.assertEqual(mf.dropped(K0, "lane")["lane_rate"], 0.0)
        self.assertEqual(
            mf.dropped(dict(K0, issue_epoch=1.0), "issue")["issue_epoch"], 0.0
        )

    def test_epoch_form_refuses_without_issue_epoch(self):
        with self.assertRaisesRegex(ValueError, "issue_epoch"):
            mf.FORMS["epoch_issue"](K0, mf.profile_x(row()))
        # evaluate reports the form as not evaluated instead of failing every form
        r = mf.evaluate(K0, self.arms(), forms=["additive", "epoch_issue"])
        self.assertIn("issue_epoch", r["epoch_issue"]["error"])
        self.assertIn("median_err", r["additive"])

    def test_delivery_names(self):
        self.assertEqual(mf.delivery({}), "off")
        self.assertEqual(mf.delivery({"CTRL_MCAST": "column"}), "column")
        self.assertEqual(
            mf.delivery({"CTRL_MCAST": "span", "SPAN_GROUPS": "0-3/4-7"}), "span w=4"
        )
        self.assertEqual(
            mf.delivery(
                {"CTRL_MCAST": "span", "SPAN_GROUPS": "0-1/2-3", "PROBE_S2": "1"}
            ),
            "span w=2 +S2",
        )
        self.assertEqual(mf.delivery({"CTRL_MCAST": "span"}), "span w=all")

    def test_non_cpr_arm_is_never_a_candidate(self):
        arms = self.arms()
        x = mf.profile_x(
            row(crit=1, lanes=1, bd=1)
        )  # predicted (and measured) far below every CPR arm
        arms.append(
            {
                "label": "p1_p",
                "point": "p1",
                "geom": "default",
                "x": x,
                "meas": 1.0,
                "candidate": False,
            }
        )
        r = mf.evaluate(K0, arms, forms=["additive"])["additive"]["selection"][
            "per_point"
        ]["p1"]
        self.assertNotIn("p1_p", (r["pick"], r["best"]))
        self.assertNotIn("p1_p", [l for _d, l in r["candidates"]])

    def test_missing_epoch_counts_raise(self):
        r = row()
        del r["epoch_lanes"]
        with self.assertRaises(ValueError):
            mf.FORMS["epoch_issue"](K0, mf.profile_x(r))

    def arms(self, form="additive"):
        # two points, three deliveries each; measured = the additive form exactly (+ a column-fast twist at p2)
        out = []
        for pt, lane in (("p1", 3000), ("p2", 5000)):
            for mode, crit, lanes, bd in (
                ("off", 4, 8, 100),
                ("column", 3, 8, 90),
                ("span", 4, 4, 80),
            ):
                x = mf.profile_x(row(crit=crit, lane=lane, lanes=lanes, bd=bd))
                out.append(
                    {
                        "label": f"{pt}_{mode}",
                        "point": pt,
                        "geom": "default",
                        "x": x,
                        "meas": mf.FORMS[form](K0, x),
                    }
                )
        return out

    def test_evaluate_exact_form(self):
        r = mf.evaluate(K0, self.arms(), forms=["additive"])["additive"]
        self.assertAlmostEqual(r["median_err"], 0.0)
        self.assertAlmostEqual(r["worst_err"], 0.0)
        self.assertGreater(r["drop"]["rtt"]["median_err"], 0)
        self.assertEqual(r["selection"]["accuracy"], 1.0)
        self.assertEqual(r["selection"]["regret_max_us"], 0.0)
        self.assertEqual(r["selection"]["points"], 2)

    def test_regret_is_measured_loss_of_the_pick(self):
        arms = self.arms()
        # the model ranks p1: span 142 < column 149 < off 160; make column measured fastest by 30 us
        for a in arms:
            if a["label"] == "p1_column":
                a["meas"] -= 30.0
        r = mf.evaluate(K0, arms, forms=["additive"])["additive"]["selection"]
        p1 = r["per_point"]["p1"]
        self.assertEqual((p1["pick"], p1["best"]), ("p1_span", "p1_column"))
        self.assertAlmostEqual(p1["regret_us"], 142.0 - 119.0)
        self.assertEqual(r["accuracy"], 0.5)
        self.assertAlmostEqual(r["regret_max_us"], 23.0)

    def test_registry_is_pluggable(self):
        mf.FORMS["flat"] = lambda k, x: k["floor"]
        try:
            r = mf.evaluate(K0, self.arms(), forms=["flat"])
            self.assertIn("flat", r)
            self.assertGreater(r["flat"]["median_err"], 0)
        finally:
            del mf.FORMS["flat"]

    def test_floor_per_geometry(self):
        k = mf.load_constants(
            {
                "floor": {
                    "18:R4C8": {"value": 40.0, "ci": [39, 41]},
                    "18:default": 55.0,
                    "17:R4C8": 70.0,
                    "default": 99.0,
                },
                "rtt": {"value": 6.0},
                "lane_rate": 0.01,
                "K": 1000,
                "issue": 2.0,
                "bd": 0.5,
            }
        )
        self.assertEqual(mf.consts_for(k, "18:R4C8")["floor"], 40.0)
        self.assertEqual(
            mf.consts_for(k, "18:R2C8")["floor"], 55.0
        )  # its own rung's default
        self.assertEqual(mf.consts_for(k, "17:R4C8")["floor"], 70.0)
        self.assertEqual(
            mf.consts_for(k, "default")["floor"], 99.0
        )  # counts-only mode (no rung)
        with self.assertRaisesRegex(ValueError, "no floor for geometry 17:R4C2"):
            mf.consts_for(
                k, "17:R4C2"
            )  # never rung 18's default, never the plain default

    def test_rung17_geometry_is_the_spec_key(self):
        _l, _b, _p, geom, _v = mf.parse_arm_line(
            "17 c6_mm_w2@e1_c6_mm_w2 COND=gap60 COLS=8 NUM=1 METHOD=ctrlpkt PARALLEL_SHIMS=1 MERGE_ENABLE=1 "
            "CTRL_MCAST=span SPAN_GROUPS=0-1/2-3/4-5/6-7 PROBE_S2=0 WARMUP=20 ITERS=30"
        )
        self.assertEqual(geom, "17:R4C8")
        # the registered spec: every floor label's own arms line gives its key, and c6_mm_* resolves to mm8_fl
        import json, os

        here = os.path.dirname(os.path.abspath(__file__))
        spec = json.load(open(os.path.join(here, "c0_profile_spec.json")))
        lines = {
            mf.parse_arm_line(l)[0]: mf.parse_arm_line(l)
            for l in open(os.path.join(here, "c0_arms.txt"))
            if l.strip() and not l.startswith("#")
        }
        for g, lab in spec["floor"].items():
            if not g.endswith("default"):
                self.assertEqual(lines[lab][3], g, lab)
        k = {"floor": {g: float(i) for i, g in enumerate(spec["floor"])}}
        self.assertEqual(mf.consts_for(k, geom)["floor"], k["floor"]["17:R4C8"])

    def test_issue_x_is_the_cols_knob(self):
        import json, os, tempfile

        d = tempfile.mkdtemp()
        json.dump(
            {"rows": [row(entry="config_2", lanes=8)]},
            open(os.path.join(d, "b1.json"), "w"),
        )
        af = os.path.join(d, "arms.txt")
        line = "18 c1@b1 COND=gap60 COLS=1 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1"
        open(af, "w").write(line + "\n")
        arms, _s, _n = mf.load_arms([d], [af], {})
        self.assertEqual(
            mf.profile_x(row(lanes=8))["cols"], 8
        )  # lanes carrying control: every shim
        self.assertEqual(
            arms[0]["xs"][0]["cols"], 1
        )  # the prediction's x: the COLS knob
        # the profiling side: the spec's issue points carry each arm's COLS knob, the same x
        here = os.path.dirname(os.path.abspath(__file__))
        spec = json.load(open(os.path.join(here, "c0_profile_spec.json")))
        lines = {
            mf.parse_arm_line(l)[0]: mf.parse_arm_line(l)[4]
            for l in open(os.path.join(here, "c0_arms.txt"))
            if l.strip() and not l.startswith("#")
        }
        for lab, _fl, cols, _bd in spec["issue"]["points"]:
            self.assertEqual(cols, mf.arm_cols(lines[lab]), lab)
        self.assertIn(1, [p[2] for p in spec["issue"]["points"]])

    def test_aa_is_never_a_candidate_and_picks_compare_deliveries(self):
        arms = self.arms()
        p1_off = next(a for a in arms if a["label"] == "p1_off")
        # an A/A copy of p1_off measured fastest: not a candidate, so column/span/off are compared by delivery
        arms.append(
            dict(
                p1_off,
                label="aa_p1",
                meas=1.0,
                candidate=not mf.is_aa("aa_p1"),
                delivery="off",
            )
        )
        r = mf.evaluate(K0, arms, forms=["additive"])["additive"]["selection"][
            "per_point"
        ]["p1"]
        self.assertNotIn("aa_p1", [l for _d, l in r["candidates"]])
        self.assertEqual(r["pick_delivery"], r["best_delivery"])
        # two candidates with one delivery at a point are an error, not a label comparison
        arms.append(
            dict(p1_off, label="p1_off2", delivery=p1_off.get("delivery", "p1_off"))
        )
        for a in arms:
            a.setdefault("delivery", a["label"].split("_")[1])
        arms[-1]["delivery"] = "off"
        self.assertIn(
            "one delivery",
            mf.evaluate(K0, arms, forms=["additive"])["additive"]["error"],
        )

    def test_held_out_headline_excludes_overlap(self):
        arms = self.arms()
        for a in arms:
            if a["label"] == "p2_span":
                a["meas"] *= 2  # a profiled configuration, badly predicted
                a["held_out"] = False
        r = mf.evaluate(K0, arms, forms=["additive"])["additive"]
        self.assertAlmostEqual(r["held_out"]["median_err"], 0.0)
        self.assertAlmostEqual(r["held_out"]["worst_err"], 0.0)
        self.assertEqual(r["held_out"]["n"], 5)
        self.assertAlmostEqual(r["all"]["worst_err"], 0.5)
        self.assertEqual(r["all"]["n"], 6)
        self.assertEqual(
            r["selection_held_out"]["points"], 2
        )  # p2 keeps two held-out candidates
        self.assertEqual(
            len(r["selection_held_out"]["per_point"]["p2"]["candidates"]), 2
        )
        import os, tempfile

        f = os.path.join(tempfile.mkdtemp(), "ov.txt")
        open(f, "w").write("# header\np2_span\tC6\tmf1_C8_P0\tknee\n")
        self.assertEqual(mf.read_overlap([f]), {"p2_span"})

    def test_judged_floors(self):
        specs = [
            mf.parse_arm_line(l)
            for l in (
                "18 a@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1",
                "18 a_fl@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1 DATA=1 DATA_ENTRY=1",
                "18 c@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1 CTRL_MCAST=column",
                "18 d@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=1",
                "18 e@b COLS=8 ROWS=2 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1",
                "18 a_nop@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1 DATA=1 EMPTY_ENTRY=1",
            )
        ]
        lv = {"a_fl": (40.0, 39, 41), "a_nop": (30.0, 29, 31)}
        jf = mf.judged_floors(specs, lv)
        self.assertEqual(
            (jf["a"], jf["c"], jf["d"]), ((40.0, "a_fl"),) * 3
        )  # one floor of the geometry serves all
        self.assertIsInstance(
            jf["e"], ValueError
        )  # none of that geometry: never another geometry's floor
        self.assertIn("no run-only floor of geometry 18:R2C8", str(jf["e"]))

    def test_judged_floor_tie_goes_to_the_cpr_floor(self):
        specs = [
            mf.parse_arm_line(l)
            for l in (
                "18 pw2@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=1 PROBE_WAVES=2",
                "18 p_fl@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=1 DATA=1 DATA_ENTRY=1",
                "18 pcs_fl@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=1 PROBE_COLSEQ=1 DATA=1 DATA_ENTRY=1",
                "18 pcolg1_fl@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=1 CTRL_MCAST=column MERGE_ENABLE=1 DATA=1 DATA_ENTRY=1",
                "18 pg1_fl@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1 DATA=1 DATA_ENTRY=1",
                "18 w32@b COLS=8 ROWS=4 METHOD=write32",
                "18 w32_fl@b COLS=8 ROWS=4 METHOD=write32 DATA=1 DATA_ENTRY=1",
                "18 sser@b COLS=8 ROWS=4 METHOD=ctrlpkt PARALLEL=0 SORT=on",
            )
        ]
        lv = {
            l: (float(i), 0, 0)
            for i, l in enumerate(("p_fl", "pcs_fl", "pcolg1_fl", "pg1_fl", "w32_fl"))
        }
        jf = mf.judged_floors(specs, lv)
        # p_fl and pcs_fl tie (all four knobs match): the CPR floor, delivery off before column
        self.assertEqual(jf["pw2"], (3.0, "pg1_fl"))
        self.assertEqual(jf["w32"], (4.0, "w32_fl"))  # its own
        # sser: METHOD matches every ctrlpkt floor, PARALLEL=0 none, so p_fl/pcs_fl tie again with 3 -> CPR floor
        self.assertEqual(jf["sser"], (3.0, "pg1_fl"))
        # a tie with no CPR floor in the geometry is an error
        specs2 = [s for s in specs if s[0] not in ("pg1_fl", "pcolg1_fl")]
        self.assertIsInstance(mf.judged_floors(specs2, lv)["pw2"], ValueError)

    def test_arms_line_point_and_geom(self):
        lab, bd, pt, geom, v = mf.parse_arm_line(
            "18 sw2_R4_P0@e1_sw2 COND=gap60 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1 "
            "CTRL_MCAST=span SPAN_GROUPS=0-1/2-3/4-5/6-7 PROBE_S2=1 MERGE_ENABLE=1 WARMUP=20 ITERS=30"
        )
        self.assertEqual((lab, bd, geom), ("sw2_R4_P0", "e1_sw2", "18:R4C8"))
        lab2, _bd, pt2, _g, _v = mf.parse_arm_line(
            "18 off_R4_P0@e1_off COND=gap60 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1 WARMUP=20 ITERS=30"
        )
        self.assertEqual(pt, pt2)  # deliveries of one point share it
        _l, _b, pt4, _g, _v = mf.parse_arm_line(
            "18 hb2_off@e1_off COND=gap60+hb2+pin0,16 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1 WARMUP=20 ITERS=30"
        )
        self.assertNotEqual(
            pt, pt4
        )  # another host condition (C7 load level) is another point
        _l, _b, pt3, _g, _v = mf.parse_arm_line(
            "18 off_R4_P16@e1_o COLS=8 ROWS=4 NUM=8 PAD=16 METHOD=ctrlpkt"
        )
        self.assertNotEqual(pt, pt3)

    def test_single_sequence_fixture_is_timed(self):
        # rung 17 (NUM=1): arm_counts names its one timed entry "sequence", not config_<i>
        rows = [row(entry="init", crit=0) | {"kind": "init"}, row(entry="sequence")]
        got, fell_back = mf.timed_rows({"rows": rows})
        self.assertEqual([r["entry"] for r in got], ["sequence"])
        self.assertTrue(fell_back)
        self.assertEqual(
            mf.timed_rows({"rows": [row(entry="init") | {"kind": "init"}]}), ([], True)
        )

    def test_cli_end_to_end(self):
        import contextlib, io, json, os, tempfile

        d = tempfile.mkdtemp()
        cdir = os.path.join(d, "counts")
        os.mkdir(cdir)
        json.dump(
            {k: {"value": v, "ci": [v, v]} for k, v in K0.items()},
            open(os.path.join(d, "k.json"), "w"),
        )
        arms = []
        lv = ["# t: per-level median of per-invocation medians (configs 2..NUM), us"]
        for mode, crit, lanes in (("off", 4, 8), ("col", 3, 8)):
            rows = [row(entry="init", crit=0) | {"kind": "init"}] + [
                row(entry=f"config_{i}", crit=crit, lanes=lanes) for i in (1, 2, 3)
            ]
            json.dump({"rows": rows}, open(os.path.join(cdir, f"b_{mode}.json"), "w"))
            extra = " CTRL_MCAST=column" if mode == "col" else ""
            arms.append(
                f"18 {mode}@b_{mode} COLS=8 ROWS=4 NUM=3 PAD=0 METHOD=ctrlpkt PARALLEL=1{extra} MERGE_ENABLE=1"
            )
            y = mf.FORMS["additive"](K0, mf.profile_x(row(crit=crit, lanes=lanes)))
            lv.append(f"{mode:28s} n= 40 median {y:9.2f} [{y - 1:.2f},{y + 1:.2f}]")
        arms.append(
            "18 off_fl@b_off COLS=8 ROWS=4 NUM=3 PAD=0 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1 DATA=1 DATA_ENTRY=1"
        )
        lv.append(
            f"{'off_fl':28s} n= 40 median {K0['floor']:9.2f} [{K0['floor'] - 1:.2f},{K0['floor'] + 1:.2f}]"
        )
        # a non-merged arm at the same point (predicted, not a candidate), counted on config_1 only
        json.dump(
            {"rows": [row(entry="config_1")]}, open(os.path.join(cdir, "b_p.json"), "w")
        )
        arms.append("18 p@b_p COLS=8 ROWS=4 NUM=3 PAD=0 METHOD=ctrlpkt PARALLEL=1")
        open(os.path.join(d, "arms.txt"), "w").write("\n".join(arms) + "\n")
        open(os.path.join(d, "lv.txt"), "w").write("\n".join(lv) + "\n")
        out = os.path.join(d, "pred.txt")
        with contextlib.redirect_stdout(io.StringIO()):
            mf.main(
                [
                    "predict-profiled",
                    os.path.join(d, "k.json"),
                    cdir,
                    "--arms",
                    os.path.join(d, "arms.txt"),
                    "--levels",
                    os.path.join(d, "lv.txt"),
                    "--out",
                    out,
                ]
            )
        t = open(out).read()
        self.assertIn("## form additive", t)
        self.assertIn("## form epoch_issue", t)
        self.assertNotIn("pick p ", t)
        self.assertRegex(t, r"median \|err\| 0\.00%")
        self.assertIn("selection: 1/1 points", t)
        self.assertIn("off_fl", t)  # listed as a floor arm, not predicted
        self.assertIn("not evaluated: epoch_issue needs the constant issue_epoch", t)
        self.assertIn(
            "candidates: off=off, column=col; not candidates (not CPR, or A/A): p", t
        )
        self.assertIn("# note p: no config_<i> with i >= 2: timed on config_1", t)
        # without levels: predictions and model picks only (the predictions-first record)
        with contextlib.redirect_stdout(io.StringIO()):
            mf.main(
                [
                    "predict-profiled",
                    os.path.join(d, "k.json"),
                    cdir,
                    "--arms",
                    os.path.join(d, "arms.txt"),
                    "--out",
                    out,
                ]
            )
        t = open(out).read()
        self.assertIn("pick", t)
        self.assertIn("above_floor_us", t)
        self.assertIn("provisional", t)
        self.assertNotIn("median |err|", t)


if __name__ == "__main__":
    unittest.main()
