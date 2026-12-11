#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rf-maint-cn：人防工程（小区人防车库等）维护排期、预算估算和第48号令自查。

只用 Python 3.8+ 标准库，读 CSV（UTF-8 / UTF-8-BOM / GBK），不联网。

子命令：
  check   设备清单 + 维护记录 → 每台设备每个维护项目的上次日期、下次应做日期、逾期清单
  diff    同一类设备在三套口径（六安/杭州送审稿/浙江手册）下的频次对照
  budget  按上海市公用人防工程维修养护估算指标（2024）估算三年、每年的维护费
  law     打印《人民防空工程开发利用和维护管理办法》（发改委令第48号）责任人自查清单
"""
import argparse
import csv
import datetime as dt
import io
import sys

VERSION = "0.1.0"

# ---------------------------------------------------------------------------
# 设备类型
# ---------------------------------------------------------------------------
TYPES = {
    "door": "防护密闭门/密闭门/防护门（人防门）",
    "edoor": "电控人防门",
    "blast": "防爆波活门（含悬板活门）",
    "blast_smoke": "排烟口防爆波活门",
    "exhaust": "自动排气活门/超压排气活门",
    "sealvalve": "密闭阀门（手动/电动）",
    "filter": "过滤吸收器",
    "dustfilter": "油网滤尘器",
    "fan": "通风机（战时/平战两用）",
    "window": "密闭观察窗",
    "plug": "封堵板/防护密闭盖板/孔口防堵设施",
    "genset": "柴油发电机组",
    "ground": "接地装置",
    "structure": "工程结构/口部（每个工程或防护单元填一行）",
    "embed": "穿墙预埋管/外露预埋件",
}

ALIASES = {
    "防护密闭门": "door", "密闭门": "door", "防护门": "door", "人防门": "door",
    "钢筋混凝土防护密闭门": "door", "钢结构防护密闭门": "door", "活门槛防护密闭门": "door",
    "电控门": "edoor", "电控人防门": "edoor", "电动防护密闭门": "edoor",
    "防爆波活门": "blast", "悬板活门": "blast", "悬摆式防爆波活门": "blast",
    "排烟口防爆波活门": "blast_smoke", "排烟防爆波活门": "blast_smoke",
    "自动排气活门": "exhaust", "超压排气活门": "exhaust", "排气活门": "exhaust",
    "密闭阀门": "sealvalve", "手动密闭阀门": "sealvalve", "电动密闭阀门": "sealvalve",
    "手电动密闭阀门": "sealvalve", "密闭阀": "sealvalve",
    "过滤吸收器": "filter", "滤毒器": "filter",
    "油网滤尘器": "dustfilter", "滤尘器": "dustfilter",
    "通风机": "fan", "风机": "fan", "战时通风机": "fan", "电动脚踏两用风机": "fan",
    "密闭观察窗": "window", "观察窗": "window",
    "封堵板": "plug", "防护密闭盖板": "plug", "孔口防堵设施": "plug", "挡窗板": "plug",
    "柴油发电机组": "genset", "柴油发电机": "genset", "柴油电站": "genset",
    "接地装置": "ground", "接地": "ground",
    "工程结构": "structure", "结构": "structure", "口部": "structure", "防护单元": "structure",
    "穿墙预埋管": "embed", "预埋件": "embed", "预埋管": "embed",
}

# ---------------------------------------------------------------------------
# 三套口径。每项：(项目名, 间隔月数, 出处)
# ---------------------------------------------------------------------------
_DOOR_LA = [
    ("全面维护保养", 12, "第八条（每年一次）"),
    ("门扇除锈涂漆", 24, "第八条第1项（每两年）"),
    ("清理闭锁锁盒", 6, "第八条第2项（每半年）"),
    ("门槛螺栓孔更换黄油", 12, "第八条第3项（每年更换一次）"),
    ("铰页闭锁注油", 6, "第九条第1项（每年2次）"),
    ("铰页闭锁开闭功能检查", 6, "第九条第4项（每半年开闭1次）"),
    ("密闭胶条检查保养", 12, "第十条第1项（每年1次）"),
    ("密闭胶条更换", 24, "第十条第1项（每2年更换一次）"),
]
_DOOR_HZ = [
    ("全面维护保养", 6, "4.2.1-1（每半年至少一次）"),
    ("重刷防锈漆和面漆", 24, "4.2.1-4（一般每2年）"),
    ("防护密闭性能检测", 24, "4.2.1-6（每2年1次）"),
    ("铰页闭锁注油", 6, "4.2.2-1（每年2次）"),
    ("铰页闭锁运行功能检查", 1, "4.2.2-3（每月至少1次）"),
]
_DOOR_ZJ = [
    ("门扇启闭功能检查", 3, "附表1.1.1/1.1.2（门扇宜每3个月启闭1次）"),
    ("人防门半年巡查维护", 6, "附表2.2.1/2.2.2（周期6月）"),
    ("人防门年度巡查维护", 12, "附表3.1.1/3.1.2（周期1年）"),
    ("密封胶条换新", 60, "附表4.1.2（每5年至少换新1次）"),
]

RULES = {
    "liuan": {
        "name": "六安口径",
        "src": "六安市人防办《六安市人民防空工程维护保养操作指南》（六人防〔2020〕65号附件，参照 RFJ05-2015 编制）",
        "tasks": {
            "door": _DOOR_LA,
            "edoor": _DOOR_LA + [
                ("转动部件加注润滑油", 6, "第十一条第1项（每年2次）"),
                ("电控元器件全面检查", 12, "第十一条第2项（每年1次）"),
                ("限位开关和安全保护装置检查", 6, "第十一条第3项（每年2次）"),
            ],
            "blast": [("防爆波活门检查", 6, "第十二条（每年2次）")],
            "blast_smoke": [("防爆波活门检查", 3, "第十二条（排烟口每季度1次）")],
            "exhaust": [("活门维护保养", 12, "第十六条（每年一次）")],
            "sealvalve": [("阀门维护保养", 12, "第十六条（每年一次）")],
            "filter": [
                ("擦拭除锈补漆", 12, "第十五条第3项（每年）"),
                ("过滤吸收器全面检查", 12, "第十五条第4项（每年1次）"),
            ],
            "dustfilter": [("清洗并重新浸油", 12, "第十五条第1项（每年1次）")],
            "fan": [
                ("除锈涂漆", 12, "第十七条第1项（每年1次）"),
                ("安全检查", 12, "第十七条第2项（每年）"),
                ("上电运行不少于半小时", 12, "第十七条第3项（每年1次）"),
            ],
            "window": [
                ("全面维护保养", 24, "第十三条第1项（每2年一次）"),
                ("胶板更换", 24, "第十三条第3项（每2年更换1次）"),
            ],
            "plug": [("孔口防堵设施检查保养", 12, "第五条（每年1次）")],
            "genset": [("机组检查", 12, "第二十九条（每年1次）")],
            "ground": [("接地电阻测量", 12, "第三十三条第2项（每年1次）")],
            "structure": [
                ("工程结构全面检查", 12, "第七条第1项（每年1次）"),
                ("工程密闭性检查", 12, "第六条第4项（每年1次）"),
                ("出入口外防排水设施检查", 12, "第四条（每年1次）"),
            ],
            "embed": [
                ("穿墙预埋管密闭性检查", 6, "第六条第1项（每半年1次）"),
                ("外露金属预埋件除锈涂漆", 12, "第六条第2项（每年1次）"),
            ],
        },
    },
    "hangzhou": {
        "name": "杭州送审稿口径",
        "src": "《杭州市人民防空工程维护管理规范》（送审稿，DB33XXX—2021，未查到正式发布）",
        "tasks": {
            "door": _DOOR_HZ,
            "edoor": _DOOR_HZ + [("活动零部件维护保养", 6, "4.2.4-3（每年2次）")],
            "blast": [("防爆波活门检修", 6, "4.3.1-1（潮湿季节前、后各1次）")],
            "blast_smoke": [("防爆波活门检修", 3, "4.3.1-1（排烟口每季度1次）")],
            "exhaust": [
                ("完整性检查、擦拭、锈蚀检查", 3, "4.3.2-1/2/3（每季度1次）"),
                ("超压开启检查", 12, "4.3.2-4（每年1次）"),
                ("全面检修", 36, "4.3.2-5（每3年1次）"),
            ],
            "sealvalve": [
                ("擦拭、绝缘和连接检查", 3, "5.4.4-2/3/4（每3个月）"),
                ("完整性检查、注黄油、开关1～2次", 6, "5.4.4-1/5/6（每半年）"),
            ],
            "filter": [("擦拭除锈补漆", 6, "5.6.2-4（每半年）")],
            "dustfilter": [("滤网、外框、阻力测量管检查", 3, "5.6.1-3（每3个月1次）")],
            "fan": [
                ("巡查", 3, "5.2.1（宜每3个月1次）"),
                ("擦拭并运行1小时（战时使用的风机）", 1, "5.2.2（每月1次）"),
                ("安全检查", 6, "5.2.3（每半年1次）"),
                ("进出风口软连接检查", 6, "5.2.4（每半年）"),
            ],
            "window": [],
            "plug": [("按门扇要求全面维护", 6, "4.4.3-1/4.4.4-1（按4.2.1条，每半年）")],
            "genset": [("巡查", 3, "7.2.1-1（每3个月一次）")],
            "ground": [("工程接地电阻测量", 12, "7.5.2-2（每年1次）")],
            "structure": [
                ("白蚁检查", 1, "3.4.2-1（每月）"),
                ("装修全面检查", 12, "3.4.1-1（每年至少1次）"),
                ("口部护坡挡墙防倒塌棚架检查", 12, "3.4.3-1（至少每年1次）"),
            ],
            "embed": [],
        },
    },
    "zhejiang": {
        "name": "浙江手册口径",
        "src": "浙江省人防办《人防工程维护管理手册》（巡查及维护保养记录附表，依据 RFJ05-2015）",
        "tasks": {
            "door": _DOOR_ZJ,
            "edoor": _DOOR_ZJ,
            "blast": [("防爆波活门巡查维护", 12, "附表3.2.1/3.2.2（周期1年）")],
            "blast_smoke": [("防爆波活门巡查维护", 12, "附表3.2.1/3.2.2（周期1年）")],
            "exhaust": [("自动排气活门巡查维护", 12, "附表3.2.1/3.2.2（周期1年）")],
            "sealvalve": [
                ("密闭阀门巡查维护", 3, "附表1.2.1/1.2.2（周期3月）"),
                ("密闭阀门半年维护", 6, "附表2.4.2（周期6月）"),
            ],
            "filter": [
                ("过滤吸收器巡查维护", 3, "附表1.2.1/1.2.2（周期3月）"),
                ("过滤吸收器半年维护", 6, "附表2.3.2（周期6月）"),
            ],
            "dustfilter": [
                ("油网滤尘器巡查维护", 3, "附表1.2.1/1.2.2（周期3月）"),
                ("油网滤尘器半年维护", 6, "附表2.2.2（周期6月）"),
            ],
            "fan": [
                ("通风机巡查维护", 3, "附表1.3.1/1.3.2（周期3月）"),
                ("通风机半年维护", 6, "附表2.5.2（周期6月）"),
                ("风量风压全面检测", 36, "附表4.1.2（每三年1次）"),
            ],
            "window": [("密封胶板换新", 60, "附表4.1.2（每5年至少换新1次）")],
            "plug": [("封堵板巡查维护", 12, "附表3.3.1/3.3.2（周期1年）")],
            "genset": [
                ("柴油发电机组巡查维护", 3, "附表1.5.1/1.5.2（周期3月）"),
                ("柴油发电机组半年维护", 6, "附表2.8.1/2.8.2（周期6月）"),
            ],
            "ground": [
                ("接地装置半年巡查维护", 6, "附表2.9.1/2.9.2（周期6月）"),
                ("接地电阻测量", 36, "附表4.1.2（每3年）"),
            ],
            "structure": [
                ("人防口部巡查维护", 3, "附表1.1.1/1.1.2（周期3月）"),
                ("口部结构、扩散室巡查维护", 6, "附表2.1.1/2.1.2（周期6月）"),
                ("防毒通道和孔口防护设施巡查维护", 12, "附表3.1.1/3.1.2（周期1年）"),
            ],
            "embed": [],
        },
    },
}

NOTES = {
    "window": {"hangzhou": "4.4.1 只写“胶板老化或出现贯穿断面的通缝应更换”，没有固定年限"},
    "embed": {"hangzhou": "未单列固定周期", "zhejiang": "手册附表未单列"},
    "door": {"hangzhou": "胶条 4.2.3 按状态更换（老化、贯穿通孔或局部缺胶2mm以上），没有固定年限；4.2.3-2 平时不宜长期关闭，需关闭的每月轮换关闭一道"},
}

# ---------------------------------------------------------------------------
# 上海市公用人防工程日常维修养护估算指标（2024），单位 元/m2·3年
# 面积档：<=200 <=300 <=400 <=500 <=700 <=1000 <=1400 <=2000 >2000
# None 表示该档没有子目（按注4：依照覆盖其面积的最接近分类档计取）
# ---------------------------------------------------------------------------
TIERS = [200, 300, 400, 500, 700, 1000, 1400, 2000, float("inf")]
CIVIL = {  # 土建结构和孔口防护设施
    ("command", None): [None, None, None, None, 31.37, 27.22, 22.37, 18.91, 16.25],
    ("medical", None): [None, None, None, None, 28.98, 25.2, 20.62, 17.33, 14.81],
    ("shelter", "steel"): [None, None, None, 33.21, 25.35, 22.75, 18.93, 16.21, 14.11],
    ("shelter", "door"): [None, None, None, None, None, 36.52, 28.68, 23.09, 18.79],
    ("garage", "steel"): [None, None, None, 30.07, 23.28, 21.32, 17.95, 15.53, 13.68],
    ("garage", "door"): [None, None, None, None, None, 26.88, 21.89, 18.31, 15.57],
    ("simple", None): [21.57, 17.67, 15.72, 14.55, None, None, None, None, None],
}
EQUIP = {  # 战时及平战结合设备设施
    "command": [None, None, None, None, 40.23, 37.29, 35.23, 33.77, 32.64],
    "medical": [None, None, None, None, 35.71, 33.17, 31.39, 30.13, 29.16],
    "shelter": [None, None, None, 39.48, 36.97, 35.05, 33.71, 32.74, 32.01],
    "garage": [None, None, None, 31.92, 29.47, 27.54, 26.19, 25.23, 24.49],
}
FLOOD = 5.37  # 防台、防汛费 元/m2·3年
LEAK_SEAM, LEAK_POINT, WATERSTOP = 568, 204, 2600  # 元/m、元/个、元/m
USES = {
    "command": "指挥工程", "medical": "医疗救护工程", "shelter": "人员掩蔽工程",
    "garage": "物资库、汽车库等其他配套工程", "simple": "简易工程",
}
SEALS = {"steel": "型钢封堵", "door": "门式封堵"}


def _pick(row, area):
    """按面积取档；该档无子目时取覆盖该面积的最接近档（注4）。"""
    idx = next(i for i, t in enumerate(TIERS) if area <= t)
    if row[idx] is not None:
        return row[idx], idx
    # 向上找最近的有值档（注4 的例子：300㎡ 取 ≤500 档）
    for j in range(idx + 1, len(row)):
        if row[j] is not None:
            return row[j], j
    for j in range(idx - 1, -1, -1):
        if row[j] is not None:
            return row[j], j
    raise ValueError("该类别没有指标")


def _tier_name(i):
    return ">2000" if i == len(TIERS) - 1 else "≤%d" % TIERS[i]


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def read_csv(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "gbk"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise SystemExit("读不出 %s：既不是 UTF-8 也不是 GBK" % path)
    rows = list(csv.DictReader(io.StringIO(text)))
    return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in rows]


def parse_date(s):
    s = (s or "").strip().replace("/", "-").replace(".", "-")
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError("日期看不懂：%r（要 2026-12-01 这种格式）" % s)


def add_months(d, n):
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28,
            31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return dt.date(y, m, min(d.day, last))


def norm_type(s):
    s = (s or "").strip()
    if s in TYPES:
        return s
    if s in ALIASES:
        return ALIASES[s]
    for k in sorted(ALIASES, key=len, reverse=True):
        if k in s:
            return ALIASES[k]
    return None


def freq_text(months):
    return {1: "每月", 3: "每季度", 6: "每半年", 12: "每年"}.get(
        months, "每%d年" % (months // 12) if months % 12 == 0 else "每%d个月" % months)


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------
def match_record(task_name, rec_item):
    """记录里的“项目”能否算作这个维护项目。"""
    if not rec_item:
        return False
    if rec_item in ("全部", "全面", "全部项目", "*"):
        return True
    if rec_item == task_name:
        return True
    parts = [p for p in rec_item.replace("，", "、").replace(",", "、").replace("+", "、").split("、") if p]
    return any(p == task_name or (len(p) >= 2 and p in task_name) for p in parts)


def run_check(equip_rows, rec_rows, rule, asof, soon_days=30):
    rs = RULES[rule]
    recs = {}
    for r in rec_rows:
        code = r.get("编号", "")
        d = parse_date(r.get("日期", ""))
        if not code or not d:
            continue
        recs.setdefault(code, []).append((d, r.get("项目", "")))
    out, warn = [], []
    for e in equip_rows:
        code = e.get("编号", "")
        t = norm_type(e.get("类型", ""))
        if not code:
            continue
        if t is None:
            warn.append("%s：类型“%s”认不出，跳过（可填：%s）" % (code, e.get("类型", ""), "、".join(sorted(set(ALIASES)))))
            continue
        start = parse_date(e.get("投用日期", "")) if e.get("投用日期") else None
        tasks = rs["tasks"].get(t, [])
        if not tasks:
            warn.append("%s（%s）：%s没有固定周期的项目，按状态维护" % (code, TYPES[t], rs["name"]))
        for name, months, clause in tasks:
            done = sorted(d for d, item in recs.get(code, []) if match_record(name, item) and d <= asof)
            last = done[-1] if done else None
            base = last or start
            due = add_months(base, months) if base else None
            if due is None:
                status, days = "无记录", None
            else:
                days = (due - asof).days
                if days < 0:
                    status = "逾期"
                elif days <= soon_days:
                    status = "即将到期"
                else:
                    status = "正常"
            out.append({
                "编号": code, "工程": e.get("工程", ""), "位置": e.get("位置", ""),
                "类型": TYPES[t], "原类型": e.get("类型", ""), "项目": name, "频次": freq_text(months),
                "上次": last.isoformat() if last else "",
                "下次应做": due.isoformat() if due else "",
                "状态": status,
                "逾期天数": (-days if (days is not None and days < 0) else ""),
                "出处": rs["name"] + " " + clause,
            })
    return out, warn


def cmd_check(a):
    asof = parse_date(a.asof) if a.asof else dt.date.today()
    rows, warn = run_check(read_csv(a.equipment), read_csv(a.records) if a.records else [], a.rule, asof, a.soon)
    for w in warn:
        print("提示：" + w, file=sys.stderr)
    cnt = {}
    for r in rows:
        cnt[r["状态"]] = cnt.get(r["状态"], 0) + 1
    print("口径：%s —— %s" % (RULES[a.rule]["name"], RULES[a.rule]["src"]))
    print("核对日：%s；共 %d 个维护项目：逾期 %d、无记录 %d、%d 天内到期 %d、正常 %d" % (
        asof, len(rows), cnt.get("逾期", 0), cnt.get("无记录", 0), a.soon, cnt.get("即将到期", 0), cnt.get("正常", 0)))
    order = {"逾期": 0, "无记录": 1, "即将到期": 2, "正常": 3}
    show = [r for r in rows if a.all or r["状态"] != "正常"]
    show.sort(key=lambda r: (order[r["状态"]], r["下次应做"] or "0000", r["编号"]))
    for r in show:
        extra = ("逾期 %s 天" % r["逾期天数"]) if r["状态"] == "逾期" else r["状态"]
        print("  %-8s %-14s %-22s 上次 %-10s 下次 %-10s %s" % (
            r["编号"], r["原类型"][:10], r["项目"][:20], r["上次"] or "—", r["下次应做"] or "—", extra))
    if cnt.get("逾期", 0) or cnt.get("无记录", 0):
        print("\n注意：第48号令第二十一条第（五）项“未按规定履行人民防空工程维护责任的”，"
              "责令限期改正、警告，可以对单位并处1万～5万元、个人5000元以下罚款。"
              "“无记录”在检查时一般按没做处理，先把台账补齐。")
    if a.out:
        with open(a.out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["编号"])
            w.writeheader()
            w.writerows(rows)
        print("明细已写到 %s" % a.out)
    return 1 if cnt.get("逾期", 0) else 0


# ---------------------------------------------------------------------------
# diff
# ---------------------------------------------------------------------------
def cmd_diff(a):
    types = [norm_type(a.type)] if a.type else list(TYPES)
    if a.type and types[0] is None:
        raise SystemExit("类型认不出：%s" % a.type)
    for t in types:
        print("## %s" % TYPES[t])
        for rk, rs in RULES.items():
            tasks = rs["tasks"].get(t, [])
            s = "；".join("%s %s" % (n, freq_text(m)) for n, m, _ in tasks) or "（无固定周期）"
            note = NOTES.get(t, {}).get(rk)
            print("  %-10s %s%s" % (rs["name"], s, ("  ※" + note) if note else ""))
        # 一年最少要到现场几次（按最短周期）
        mins = {rs["name"]: min((m for _, m, _ in rs["tasks"].get(t, [])), default=None) for rs in RULES.values()}
        print("  最短周期：" + "，".join("%s %s" % (k, freq_text(v) if v else "—") for k, v in mins.items()))
        print()
    print("出处：")
    for rs in RULES.values():
        print("  %s：%s" % (rs["name"], rs["src"]))
    return 0


# ---------------------------------------------------------------------------
# budget
# ---------------------------------------------------------------------------
def budget(area, use, seal=None, seam_m=0.0, points=0, waterstop_m=0.0):
    if use not in USES:
        raise ValueError("use 只能是 " + "/".join(USES))
    key = (use, seal) if use in ("shelter", "garage") else (use, None)
    if key not in CIVIL:
        raise ValueError("%s 要指定封堵方式 --seal steel|door" % USES[use])
    c, ci = _pick(CIVIL[key], area)
    if use == "simple":
        e, ei = None, None
    else:
        e, ei = _pick(EQUIP[use], area)
    civil3 = c * area
    equip3 = (e or 0) * area
    flood3 = FLOOD * area
    extra = seam_m * LEAK_SEAM + points * LEAK_POINT + waterstop_m * WATERSTOP
    total3 = civil3 + equip3 + flood3 + extra
    return {
        "civil_rate": c, "civil_tier": _tier_name(ci),
        "equip_rate": e, "equip_tier": _tier_name(ei) if ei is not None else "",
        "civil3": civil3, "equip3": equip3, "flood3": flood3, "extra": extra,
        "total3": total3, "per_year": total3 / 3, "per_m2_year": total3 / 3 / area,
    }


def cmd_budget(a):
    b = budget(a.area, a.use, a.seal, a.seam, a.points, a.waterstop)
    name = USES[a.use] + ("（%s）" % SEALS[a.seal] if a.seal and a.use in ("shelter", "garage") else "")
    print("上海市公用人防工程日常维修养护估算指标（2024）——%s，建筑面积 %.0f ㎡" % (name, a.area))
    print("  土建结构和孔口防护设施  %6.2f 元/㎡·3年（%s 档）  %10.0f 元" % (b["civil_rate"], b["civil_tier"], b["civil3"]))
    if b["equip_rate"] is not None:
        print("  战时及平战结合设备设施  %6.2f 元/㎡·3年（%s 档）  %10.0f 元" % (b["equip_rate"], b["equip_tier"], b["equip3"]))
    else:
        print("  战时及平战结合设备设施  简易工程未配战时通风不计（配了按对应战时用途计，见指标注1）")
    print("  防台、防汛费            %6.2f 元/㎡·3年            %10.0f 元" % (FLOOD, b["flood3"]))
    if b["extra"]:
        print("  防水堵漏/止水带（缝漏 %s 元/m、点漏 %s 元/个、止水带 %s 元/m）  %10.0f 元" % (LEAK_SEAM, LEAK_POINT, WATERSTOP, b["extra"]))
    print("  三年合计 %.0f 元，折每年 %.0f 元，每年每㎡ %.2f 元" % (b["total3"], b["per_year"], b["per_m2_year"]))
    print("说明：这是上海公用人防工程的估算指标，用来对非公用工程（小区人防车库等）做预算参考；"
          "发电机组、深井泵、变压器等按实际发生额另计。")
    return 0


# ---------------------------------------------------------------------------
# law
# ---------------------------------------------------------------------------
LAW = [
    ("第六条", "责任人是谁", "已办不动产登记的，所有权人是责任人；没登记的按“谁投资、谁受益、谁维护”；都定不了的由县级以上政府确定的管理单位或乡镇政府、街道办当责任人。第十四条：具体工作可以由物业服务单位或其他具备相应能力的单位承担（办法没写委托后责任转移）。"),
    ("第七条", "维护钱谁出", "非公用工程维护管理经费由责任人承担；公用工程收益上缴同级财政、维护经费财政统筹。"),
    ("第九条", "安全生产", "责任人承担安全生产主体责任；开发利用按地下空间有关规定办，接受业态主管部门监管；维护按技术规范进行。"),
    ("第十一条", "不得破坏", "不得破坏防护结构、拆除或损害防护设备设施、妨碍平战转换。查：门扇被拆当车位？门框被挖洞走管？活门被封死？"),
    ("第十二条", "周边作业", "工程周边不得采石、挖沙、取土、修建地面建筑、埋设管线等影响安全使用和防护效能。"),
    ("第十三条", "装修改造", "不得影响防护效能，并依法办规划、建设审批。"),
    ("第十四条", "制度和委托", "建立健全维护管理工作制度、安全生产责任制和安全生产规章制度，落实维护措施；可委托物业或专业单位做具体维护。查：有没有制度、合同、台账。"),
    ("第十五条", "维护内容", "防护结构、防护设备设施、平战转换设施、人防标识标牌等，具体按维护技术规范。"),
    ("第十六条", "坏了要修", "发现质量安全隐患或设备损坏、失效的，责任人应及时修缮或更新。"),
    ("第十七条", "拆除审批", "拆除须经县级以上地方人防主管部门批准。"),
    ("第十八～二十条", "退出", "评估防护效能不达标且修缮不经济的，可以退出，改按普通地下室管理；由县级以上人防主管部门组织有资质机构评估鉴定，公告并更新台账。"),
    ("第二十一条", "罚则", "（一）破坏防护结构；（二）拆除或损害防护设备设施；（三）妨碍平战转换；（四）周边施工影响安全和防护效能；（五）未按规定履行维护责任；（六）未经批准擅自拆除；（七）拒绝、阻碍监督检查；（八）其他。责令限期改正、警告，可以对个人并处5000元以下、对单位并处1万元以上5万元以下罚款。"),
    ("第二十五条", "施行", "2026-11-01 起施行，原《人民防空工程维护管理办法》（〔2001〕国人防办字第210号）同时废止；地方另有规定的从其规定。"),
]


def cmd_law(a):
    print("# 《人民防空工程开发利用和维护管理办法》（国家发展改革委令第48号）责任人自查清单\n")
    print("| 条款 | 要点 | 原文意思 | 自查结果 |")
    print("|---|---|---|---|")
    for c, k, s in LAW:
        print("| %s | %s | %s | □是 □否 □不适用 |" % (c, k, s))
    print("\n本清单按办法原文整理，地方实施细则（第二十四条）出来后以细则为准。")
    return 0


# ---------------------------------------------------------------------------
def main(argv=None):
    p = argparse.ArgumentParser(prog="rf_maint", description="人防工程维护排期、预算和第48号令自查（只用标准库，不联网）")
    p.add_argument("--version", action="version", version=VERSION)
    sp = p.add_subparsers(dest="cmd", required=True)

    c = sp.add_parser("check", help="设备清单+维护记录 → 下次应做日期和逾期清单")
    c.add_argument("equipment", help="设备清单 CSV：编号,工程,类型,位置,投用日期")
    c.add_argument("records", nargs="?", help="维护记录 CSV：编号,项目,日期（项目写“全部”表示当天全做了）")
    c.add_argument("--rule", choices=list(RULES), default="liuan")
    c.add_argument("--asof", help="核对日，默认今天")
    c.add_argument("--soon", type=int, default=30, help="多少天内算即将到期，默认30")
    c.add_argument("--all", action="store_true", help="正常的也列出来")
    c.add_argument("--out", help="明细写成 CSV")
    c.set_defaults(fn=cmd_check)

    d = sp.add_parser("diff", help="三套口径的频次对照")
    d.add_argument("--type", help="只看某一类，如 防护密闭门")
    d.set_defaults(fn=cmd_diff)

    b = sp.add_parser("budget", help="按上海2024估算指标估算维护费")
    b.add_argument("--area", type=float, required=True, help="建筑面积 ㎡")
    b.add_argument("--use", choices=list(USES), default="garage", help="战时用途：" + "，".join("%s=%s" % kv for kv in USES.items()))
    b.add_argument("--seal", choices=list(SEALS), help="封堵方式：steel=型钢封堵，door=门式封堵（人员掩蔽、汽车库要填）")
    b.add_argument("--seam", type=float, default=0, help="缝漏长度 m")
    b.add_argument("--points", type=int, default=0, help="点漏个数")
    b.add_argument("--waterstop", type=float, default=0, help="止水带更换长度 m")
    b.set_defaults(fn=cmd_budget)

    l = sp.add_parser("law", help="第48号令责任人自查清单（Markdown）")
    l.set_defaults(fn=cmd_law)

    a = p.parse_args(argv)
    if a.cmd == "budget" and a.use in ("shelter", "garage") and not a.seal:
        p.error("--use %s 要加 --seal steel 或 --seal door" % a.use)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
