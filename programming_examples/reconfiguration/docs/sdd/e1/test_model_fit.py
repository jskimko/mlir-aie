import unittest, random
import model_fit as mf

class Fit(unittest.TestCase):
    def pts(self):
        r = random.Random(1)
        out = []
        for i in range(30):
            c = {"awaits_crit": r.randint(1, 130), "epochs": r.randint(1, 4), "transfers": r.randint(0, 300),
                 "total_words": r.randint(1000, 60000), "lane_words": r.randint(500, 50000), "resets": r.randint(0, 1)}
            R = 2.0 * c["awaits_crit"] + 28.0 * c["resets"] + 0.0012 * max(0, c["lane_words"] - 4000)
            out.append({"label": f"p{i}", "counts": c, "R": R, "lo": R - 1, "hi": R + 1})
        return out

    def test_recovers_terms(self):
        f = mf.fit(self.pts())
        self.assertEqual(set(f["terms"]), {"awaits_crit", "resets", "lane_hinge"})
        self.assertAlmostEqual(f["beta"]["awaits_crit"], 2.0, places=2)
        self.assertLess(f["loo_median_err"], 0.01)
        self.assertGreater(f["kendall_tau"], 0.99)

    def test_knee_recovers_k(self):
        pts = [{"label": f"k{w}", "counts": {"lane_words": w}, "R": 10.0 + 0.0015 * max(0, w - 3000), "lo": 0, "hi": 0}
               for w in range(500, 20000, 500)]
        k = mf.knee(pts)
        self.assertAlmostEqual(k["K"], 3000, delta=500)
        self.assertLessEqual(k["K_lo"], k["K"])
        self.assertGreaterEqual(k["K_hi"], k["K"])

    def test_kendall_tau(self):
        self.assertAlmostEqual(mf.kendall_tau([1, 2, 3], [1, 2, 3]), 1.0)
        self.assertAlmostEqual(mf.kendall_tau([1, 2, 3], [3, 2, 1]), -1.0)

    def test_predict_ranks(self):
        f = mf.fit(self.pts())
        arms = {"a": [{"awaits_crit": 100, "epochs": 1, "transfers": 0, "total_words": 1, "lane_words": 1, "resets": 1}],
                "b": [{"awaits_crit": 2, "epochs": 1, "transfers": 0, "total_words": 1, "lane_words": 1, "resets": 0}]}
        p = mf.predict(f, arms)
        self.assertEqual(p["ranking"], ["b", "a"])

if __name__ == "__main__":
    unittest.main()
