"""Render the saved evidence. No model fitting, predictions, or raw data access."""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager as fm
from matplotlib import pyplot as plt
import numpy as np

INK, MUTED, GRID = "#132F46", "#56697A", "#DCE4E9"
TEAL, ORANGE, BLUE = "#057773", "#BC531B", "#3C66A8"
BASELINE = "#718296"


def configure():
    candidates = ("Hiragino Sans GB", "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC",
                  "Source Han Sans CN", "WenQuanYi Zen Hei", "STHeiti", "SimHei")
    names = {x.name for x in fm.fontManager.ttflist}
    found = next((x for x in candidates if x in names), None)
    if not found:
        raise RuntimeError("Install a CJK font such as Noto Sans CJK SC to render the plots.")
    plt.rcParams.update({"font.family": [found, "DejaVu Sans"], "font.size": 11,
                         "text.color": INK, "axes.labelcolor": INK, "axes.unicode_minus": False,
                         "xtick.color": MUTED, "ytick.color": MUTED, "xtick.major.size": 0,
                         "ytick.major.size": 0, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.spines.left": False,
                         "axes.edgecolor": GRID, "axes.axisbelow": True,
                         "grid.color": GRID, "grid.linewidth": 0.8})


def read(out, key):
    with (out/(key+".csv")).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def title(fig, header, sub):
    fig.text(.064, .915, header, weight="bold", fontsize=20)
    fig.text(.064, .852, sub, fontsize=11.5, color=MUTED)


def save(fig, out, name, note):
    fig.text(.064, .038, note, fontsize=10, color=MUTED)
    fig.savefig(out/(name+".png"), dpi=180, facecolor="white")
    plt.close(fig)


def hourly(out):
    data = read(out, "dev_hourly")
    gaps = read(out, "dev_gaps")
    fig, (a, b) = plt.subplots(2, 1, figsize=(11, 6.3), sharex=True,
                                gridspec_kw={"height_ratios": [3.2, 1]})
    fig.subplots_adjust(left=.1, right=.96, bottom=.145, top=.79, hspace=.25)
    title(fig, "工作日租车量在早晚出现两个高峰", "2011 年 1 月至 2012 年 9 月  /  按小时分组的系统平均租用次数")
    for ax in (a,b):
        ax.set_xlim(-.5, 23.5)
        ax.grid(axis="y")
        for mid in (8, 17):
            ax.axvspan(mid-1.5, mid+1.5, fc="#E8F3F2", zorder=-2)
    for v, label, color in [("1", "工作日", TEAL), ("0", "非工作日", ORANGE)]:
        y = [float(r["mean"]) for r in data if r["workingday"] == v]
        a.plot(range(24), y, label=label, color=color, lw=2.6, marker="o", ms=4.3)
        for k in ((8, 17) if v=="1" else (13,)):
            a.text(k, y[k]+23, f"{y[k]:.0f}", ha="center", color=color, weight="bold")
    a.set_ylim(0, 610)
    a.set_ylabel("租用次数")
    a.legend(frameon=False, loc="upper left", ncol=1)
    b.bar(range(24), [sum(int(r["hour"])==h for r in gaps) for h in range(24)],
          color=BASELINE, width=.66)
    b.set_xticks(range(24), [f"{h:02d}" for h in range(24)])
    b.set_ylabel("缺失天数")
    save(fig, out, "hourly", f"横轴为当地小时起点。浅绿区为预测时段。开发期共有 {len(gaps)} 个小时键未出现，均值仅用各小时已记录的日期。")


def tuning(out):
    frozen = json.loads((out/"frozen.json").read_text())
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), sharey="row")
    fig.subplots_adjust(left=.11, right=.957, bottom=.15, top=.735, hspace=.36, wspace=.1)
    title(fig, "早晚时段都选中了正则强度为 10 的岭回归",
          "2012 年前三季度滚动验证  /  每个时段 274 个验证日  /  平均绝对误差越低越好")
    for row, (w, label) in enumerate([("AM", "早间"), ("PM", "晚间")]):
        scores = frozen["selection"][w]["pooled_mae"]
        for j, (m, model_name, color) in enumerate([("ridge", "岭回归", TEAL),
                                                    ("forest", "随机森林", BLUE)]):
            a = axes[row, j]
            if not row:
                a.set_title(model_name, fontsize=13.5, weight="bold", pad=12)
            if not j:
                a.set_ylabel(label+" MAE（次）")
            a.grid(axis="y")
            a.axhline(scores["week"], color=BASELINE, ls="--", lw=1.3)
            values = np.array([scores[f"{m}_{i}"] for i in range(1,7)])
            pos = values.argmin()
            a.scatter(range(6), values, s=46, color=color, zorder=3)
            a.scatter(pos, values[pos], s=164, facecolors="none", edgecolors=color, lw=1.5)
            a.set_xticks(range(6), (["1000","100","10","1","0.1","0.01"] if not j else
                                    ["3 / 8","3 / 2","6 / 8","6 / 2","不限 / 8","不限 / 2"]))
            a.set_xlim(-.5,5.5)
            a.margins(y=.16)
    save(fig, out, "tuning", "虚线为上周同期，圆圈为各模型最优设置。左列横轴为正则强度，右列横轴为最大深度 / 叶节点最少样本数。")


def scores(out):
    data = read(out, "metrics")
    scores = {(r["window"], r["scope"],r["method"]):r for r in data}
    fig, (a, b) = plt.subplots(1, 2, figsize=(11.6, 5.8))
    fig.subplots_adjust(left=.12, right=.96, bottom=.195, top=.71, wspace=.4)
    title(fig, "第四季度，岭回归的晚间误差降幅更大",
          "2012 年 10–12 月  /  每个时段只比较三种方法均可评分的日期  /  单位为每个三小时时段的租用次数")
    a.set_title("平均绝对误差（越小越好）", fontsize=13, weight="bold", pad=14)
    b.set_title("岭回归相对上周同期减少的误差", fontsize=13, weight="bold", pad=14)
    for ax in (a,b):
        ax.grid(axis="x")
        ax.set_ylim(-.6, 6.6)
        ax.axhline(3, color=GRID, lw=.9)
    labels, months = [], []
    for i, w in enumerate(["AM","PM"]):
        y = 6-i*4
        for j, (name, label, color) in enumerate([("week", "上周同期", BASELINE),
                                                  ("ridge", "岭回归", TEAL),
                                                  ("forest", "随机森林", BLUE)]):
            value = float(scores[w,"common",name]["mae"])
            a.barh(y-j, value, height=.62, color=color)
            a.text(value+6, y-j, f"{value:.1f}", va="center", fontsize=11)
            labels.append(label)
        for j, month in enumerate([10,11,12]):
            r = scores[w,f"month_{month}","ridge"]
            value = -float(r["delta_mae"])
            b.barh(y-j, value, height=.62, color=TEAL)
            b.text(value+4, y-j, f"{value:.1f}", va="center", fontsize=11)
            months.append(f"{month}月（{r['n']}天）")
    a.set_yticks([6,5,4,2,1,0], labels)
    b.set_yticks([6,5,4,2,1,0], months)
    a.set_xlim(0, 465)
    b.set_xlim(0, 275)
    fig.text(.017,.585,"早间", color=INK, weight="bold", fontsize=12)
    fig.text(.017,.302,"晚间", color=INK, weight="bold", fontsize=12)
    save(fig, out, "holdout", "早间 81 天，晚间 86 天。右图按各月共同日期计算，两种方法的平均绝对误差相减，正数表示岭回归误差更低。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    folder = parser.parse_args().out
    configure()
    hourly(folder)
    tuning(folder)
    scores(folder)
