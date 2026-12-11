import datetime as dt
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import rf_maint as R  # noqa: E402

EX = os.path.join(ROOT, "examples")


class T(unittest.TestCase):
    def test_add_months_clamp(self):
        self.assertEqual(R.add_months(dt.date(2026, 8, 31), 6), dt.date(2027, 2, 28))
        self.assertEqual(R.add_months(dt.date(2027, 8, 31), 6), dt.date(2028, 2, 29))
        self.assertEqual(R.add_months(dt.date(2026, 1, 15), 24), dt.date(2028, 1, 15))

    def test_norm_type(self):
        self.assertEqual(R.norm_type("钢筋混凝土防护密闭门"), "door")
        self.assertEqual(R.norm_type("电动脚踏两用风机"), "fan")
        self.assertEqual(R.norm_type("排烟口防爆波活门"), "blast_smoke")
        self.assertEqual(R.norm_type("悬板活门"), "blast")
        self.assertIsNone(R.norm_type("电梯"))

    def test_match_record(self):
        self.assertTrue(R.match_record("铰页闭锁注油", "铰页闭锁注油、铰页闭锁开闭功能检查"))
        self.assertTrue(R.match_record("密闭胶条更换", "全部"))
        self.assertFalse(R.match_record("密闭胶条更换", "密闭胶条检查保养"))

    def test_check_liuan(self):
        rows, warn = R.run_check(R.read_csv(os.path.join(EX, "equipment.csv")),
                                 R.read_csv(os.path.join(EX, "records.csv")), "liuan", dt.date(2026, 12, 12))
        get = {(r["编号"], r["项目"]): r for r in rows}
        # M1 全面维护保养 2025-11-20 + 12 月 = 2026-11-20，到 12-12 逾期 22 天
        r = get[("M1", "全面维护保养")]
        self.assertEqual(r["下次应做"], "2026-11-20")
        self.assertEqual(r["状态"], "逾期")
        self.assertEqual(r["逾期天数"], 22)
        # 胶条更换从没做过，按投用日期 2019-06-01 + 24 月起算，早已逾期
        self.assertEqual(get[("M1", "密闭胶条更换")]["下次应做"], "2021-06-01")
        # M2 全部 2026-03-15：半年项 2026-09-15 逾期，年度项 2027-03-15 正常
        self.assertEqual(get[("M2", "清理闭锁锁盒")]["状态"], "逾期")
        self.assertEqual(get[("M2", "全面维护保养")]["状态"], "正常")
        # W1 观察窗没有记录，2019 投用 → 2021-06-01 逾期
        self.assertEqual(get[("W1", "胶板更换")]["状态"], "逾期")

    def test_check_hangzhou_monthly(self):
        rows, _ = R.run_check(R.read_csv(os.path.join(EX, "equipment.csv")),
                              R.read_csv(os.path.join(EX, "records.csv")), "hangzhou", dt.date(2026, 12, 12))
        get = {(r["编号"], r["项目"]): r for r in rows}
        # 杭州送审稿：铰页闭锁每月功能检查。M1 的记录写的是六安的项目名，对不上，按投用日期起算
        r = get[("M1", "铰页闭锁运行功能检查")]
        self.assertEqual(r["下次应做"], "2019-07-01")
        # M3 记的是“全部” 2026-09-01 → 每月项 2026-10-01 逾期，半年项 2027-03-01 正常
        self.assertEqual(get[("M3", "铰页闭锁运行功能检查")]["下次应做"], "2026-10-01")
        self.assertEqual(get[("M3", "全面维护保养")]["状态"], "正常")

    def test_no_record_no_start(self):
        rows, _ = R.run_check([{"编号": "X", "类型": "密闭门"}], [], "liuan", dt.date(2026, 12, 12))
        self.assertTrue(all(r["状态"] == "无记录" for r in rows))

    def test_budget_note4_example(self):
        # 指标注4：300㎡ 人员掩蔽（型钢封堵）按 ≤500 档 33.21
        b = R.budget(300, "shelter", "steel")
        self.assertEqual(b["civil_rate"], 33.21)
        self.assertEqual(b["civil_tier"], "≤500")

    def test_budget_garage(self):
        b = R.budget(5000, "garage", "door")
        self.assertEqual(b["civil_rate"], 15.57)
        self.assertEqual(b["equip_rate"], 24.49)
        self.assertAlmostEqual(b["total3"], (15.57 + 24.49 + 5.37) * 5000, places=6)
        self.assertAlmostEqual(b["per_m2_year"], (15.57 + 24.49 + 5.37) / 3, places=6)

    def test_budget_simple(self):
        b = R.budget(250, "simple")
        self.assertEqual(b["civil_rate"], 17.67)
        self.assertIsNone(b["equip_rate"])

    def test_every_task_has_positive_months(self):
        for rk, rs in R.RULES.items():
            self.assertEqual(set(rs["tasks"]), set(R.TYPES), rk)
            for t, tasks in rs["tasks"].items():
                for n, m, c in tasks:
                    self.assertGreater(m, 0)
                    self.assertTrue(n and c)

    def test_cli(self):
        py = sys.executable
        s = os.path.join(ROOT, "rf_maint.py")
        for args in (["diff", "--type", "防护密闭门"], ["budget", "--area", "5000", "--seal", "door"], ["law"]):
            p = subprocess.run([py, s] + args, capture_output=True)
            self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        p = subprocess.run([py, s, "check", os.path.join(EX, "equipment.csv"), os.path.join(EX, "records.csv"),
                            "--asof", "2026-12-12"], capture_output=True)
        self.assertEqual(p.returncode, 1)  # 有逾期返回 1


if __name__ == "__main__":
    unittest.main()
