#!/usr/bin/env python3
"""从随附源码和冻结结果生成可检索 A4 中文报告。程序不会加载或重训任何模型。

在 macOS 上使用 Python 3.12 和 requirements-report.txt 中的包，需系统的华文黑体、宋体、Menlo 和 Arial 字体。
运行 python build_report.py 可重现当前本地版。
署名版可传入 --name 和 --student-id，仓库实际发布之后才传入 --github。
参数详见 python build_report.py --help。新文件写入 output/regenerated，保留随附 PDF。
"""
import argparse
import csv
import hashlib
import json
import math
import re
import statistics as stats
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

BASE = Path(__file__).resolve().parent
OUT = BASE / "output" / "regenerated"
TITLE = "共享单车次日早晚租用量预测"
INK, SUB, GRAY = "#132E42", "#355166", "#516878"
TEAL, CORAL, MID, BLUE = "#007267", "#AC4A21", "#6A8191", "#33628B"
PALE, WASH, LINE, WHITE = "#EBF5F2", "#F3F6F8", "#D6E0E4", "#FFFFFF"
WIDTH, HEIGHT = A4
X, RIGHT = 49, WIDTH-49
SPAN = RIGHT-X


def read_csv(name):
    with (BASE/"results"/(name+".csv")).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def evidence():
    root = BASE / "results"
    hold = json.loads((root/"holdout.json").read_text())
    cfg = json.loads((root/"frozen.json").read_text())
    for folder, digests in ((root, hold['artifacts']), (root, cfg['evidence']),
                            (BASE, cfg['code'])):
        for fn, expected in digests.items():
            if hashlib.sha256((folder/fn).read_bytes()).hexdigest() != expected:
                raise ValueError(f"Evidence changed: {fn}")
    # Static narrative is tied to the reviewed run, not an arbitrary future selection.
    if hold["artifacts"]["frozen.json"] != "c4c02bb3c8b6d3931882cd4d181749c5c378a30200d813c802be37ade2e66be9":
        raise ValueError("This report requires the verified 2026-12-17 run.")
    return cfg, hold


def fonts():
    sysdir = Path("/System/Library/Fonts")
    for name, file, index in [("Sans", "STHeiti Light.ttc", 1), ("Heavy", "STHeiti Medium.ttc", 1),
                              ("Serif", "Supplemental/Songti.ttc", 6),
                              ("Code", "Menlo.ttc", 0), ("LatinB", "Supplemental/Arial Bold.ttf", 0)]:
        fm.registerFont(TTFont(name, str(sysdir/file), subfontIndex=index))


def sw(s, font, size):
    return fm.stringWidth(str(s), font, size)


def text(x, y, s, f="Sans", z=11, color=INK, anchor="left", cap=None):
    s = str(s)
    width = sw(s, f, z)
    if cap is not None and width > cap+.3:
        raise ValueError((page, s, round(width,1), cap))
    if anchor == "right":
        x -= width
    if anchor == "center":
        x -= width/2
    if x < 24 or x+width > WIDTH-24 or y < 16 or y > HEIGHT-16:
        raise ValueError(("overflow", page, x, y, s))
    absent = [ch for ch in s if ord(ch) not in fm.getFont(f).face.charWidths]
    if absent:
        raise ValueError(("missing glyph", f, absent))
    c.setFont(f, z)
    c.setFillColor(HexColor(color))
    c.drawString(x, HEIGHT-y, s)


def rect(x, top, w, h, color):
    c.setFillColor(HexColor(color))
    c.rect(x, HEIGHT-top-h, w, h, stroke=0, fill=1)


def line(x1, y1, x2, y2, color=LINE, weight=.65):
    c.setLineWidth(weight)
    c.setStrokeColor(HexColor(color))
    c.line(x1, HEIGHT-y1, x2, HEIGHT-y2)


def wrap(s, font, size, width):
    units = re.findall(r"[A-Za-z0-9_%+./:=#@-]+|.", s)
    lines, buf = [], ""
    for t in units:
        if sw(buf+t, font, size) > width:
            if t in "，。；、！？）》】」”％：":
                if len(buf)>1:
                    t, buf = buf[-1]+t, buf[:-1]
            if buf.endswith(("（", "“", "《")):
                t, buf = buf[-1]+t, buf[:-1]
            lines.append(buf.rstrip())
            buf = ""
        buf = (buf+t).lstrip()
    if buf:
        lines.append(buf)
    return lines


def para(y, s, size=11.5, leading=19.2, width=SPAN, color=INK, font="Serif", x=X):
    for ln in wrap(s,font,size,width):
        text(x, y, ln, font, size, color, cap=width)
        y += leading
    return y


def h(y, s):
    rect(X, y-11, 2.8, 13, TEAL)
    text(X+10, y, s, "Heavy", 13.8, INK, cap=SPAN-10)
    return y+24


def link(y, label, url, x=X, z=10):
    width = sw(label, "Sans", z)
    text(x,y,label,"Sans",z,TEAL,cap=RIGHT-x)
    line(x,y+2,x+width,y+2,TEAL,.4)
    c.linkURL(url, (x, HEIGHT-y-3, x+width, HEIGHT-y+z), relative=0)
    return y+21


def begin(num, section, title):
    global page
    page = num
    c.bookmarkPage(f"p{page}")
    c.addOutlineEntry(section, f"p{page}")
    text(X,37,"2026 秋   /   基于 Python 的问题解析","Heavy",9.2,INK)
    text(RIGHT,37,section,"Sans",9.2,TEAL,"right")
    line(X,49,RIGHT,49,TEAL,1.05)
    if title:
        text(X,91,title,"Heavy",20,INK,cap=SPAN)
    return 123


def end(y, note):
    if y > 781:
        raise ValueError(f"Page {page}, body reaches {y:.1f}")
    line(X,788,RIGHT,788)
    text(X,806,note,"Sans",8.1,GRAY,cap=SPAN-52)
    text(RIGHT,806,f"{page:02d} / 10","LatinB",9,INK,"right")
    print(f"Page {page:02d} ends {y:.0f}")
    c.showPage()


def table(y, titles, rows, proportions, right=(), highlight=(), ht=25, z=10.1, strong=()):
    widths = [SPAN*v/sum(proportions) for v in proportions]
    for i, row in enumerate([titles]+rows):
        fill = INK if i == 0 else (PALE if i in highlight else (WASH if i%2==0 else WHITE))
        rect(X,y,SPAN,ht,fill)
        x = X
        if len(row) != len(widths):
            raise ValueError(row)
        for j, (s, width) in enumerate(zip(row, widths)):
            font = "Heavy" if i == 0 or i in highlight or j in strong else "Sans"
            color = WHITE if not i else (TEAL if i in highlight or j in strong else INK)
            align = "right" if j in right else "left"
            tsize = z if i else min(z,10)
            text(x+(width-8 if j in right else 8),y+ht/2+tsize*.36,s,font,tsize,color,
                 align,cap=width-15.5)
            x += width
        y += ht
    line(X,y,RIGHT,y)
    return y+22


def code(y, file, first, last, size=8.9, leading=12.2):
    source = (BASE/file).read_text().splitlines()[first-1:last]
    size = min(size, min((SPAN-42)/sw(line, "Code", 1) for line in source if line))
    rect(X,y,SPAN,28+leading*len(source),WASH)
    text(X+10,y+14,f"{file}    /    L{first} - L{last}","Code",8.25,TEAL)
    for i, snippet in enumerate(source):
        yy = y+29+i*leading
        text(X+25,yy,first+i,"Code",7.6,MID,"right")
        if snippet:
            text(X+35,yy,snippet,"Code",size,INK,cap=SPAN-41)
    return y+28+leading*len(source)+23


def note(y, s):
    return para(y,s,9.6,15.3,color=GRAY,font="Sans")


def label(y,s):
    text(X,y,s,"Heavy",10.7,TEAL,cap=SPAN)
    return y+12


def number(w, scope, model, col="mae"):
    return float(scores[w, scope, model][col])


def fmt(n):
    return f"{n:.2f}"


def cover():
    begin(1,"研究问题与摘要","")
    text(X,98,TITLE,"Heavy",28.8,INK)
    text(X,128,"用前一晚已知的信息预测，能比沿用上周同期更准吗？","Sans",15.7,TEAL)
    meta = "2026 年秋季学期    /    期末大作业"
    if args.name:
        meta += "       "+args.name
    if args.student_id:
        meta += "       "+args.student_id
    text(X,159,meta,"Sans",10.8,GRAY,cap=SPAN)
    line(X,177,RIGHT,177)
    y = h(218,"研究问题")
    y = para(y,"共享单车运营人员在前一晚安排值班时，已知道明天是星期几，也能查到过去几周的租用量。一个简单的选择是直接套用上周同一天的数据。如果把昨天和近四周的记录合起来，能否减少对明天早晚租用量的误判？")
    y = h(y+22,"摘要")
    y = para(y,"本文利用华盛顿特区 Capital Bikeshare 系统 2011 至 2012 年的逐小时记录 [1]，模拟每天 20:00 分别预测次日早间与晚间的三小时租用总量。岭回归和随机森林各比较六组参数，按时间滚动验证。两个时段都选中岭回归，再以 2012 年第四季度检验。")
    y = label(y+27,"图 1    第四季度同一批日期上的平均绝对误差（次）")
    for i,(w,n) in enumerate([("AM","早间"),("PM","晚间")]):
        top=y+i*88
        text(X,top+30,n,"Heavy",12)
        text(X,top+48,f'{int(number(w,"common","week","n"))} 天',"Sans",9.8,GRAY)
        for j,(k,desc,col) in enumerate([("week","上周同期",MID),("ridge","岭回归",TEAL)]):
            v = number(w,"common",k)
            x0 = X+117
            yy = top+10+j*25
            text(X+49,yy+10,desc,"Sans",10.3)
            rect(x0,yy,236*v/400,12,col)
            text(x0+236*v/400+6,yy+10.5,fmt(v),"LatinB",10.4,col)
        change = -number(w,"common","ridge","delta_mae")/number(w,"common","week")
        text(RIGHT,top+38,f"-{change:.1%}","LatinB",17,TEAL,"right")
        line(X,top+68,RIGHT,top+68)
    y += 193
    y = para(y,"岭回归在早间和晚间分别少错 64.66 次和 134.35 次。历史不齐时，改用上周同期或训练期中位数，整体优势仍然存在。不过，早间绝对误差的中位数几乎没变，平均改善并不等于每天都更准。")
    y = note(y+23,"关键词    共享单车    /    时间序列预测    /    岭回归    /    随机森林    /    滚动验证")
    end(y,"数据来自 UCI Bike Sharing [1]。误差以各时段全系统租用次数计。")


def hourly_chart(y):
    a,b = X+35,RIGHT-5
    cx = lambda k: a+(b-a)*(k+.5)/24
    cy = lambda v: y+146-v*.244
    for k in (8,17):
        rect(cx(k-1.5),y+2,cx(k+1.5)-cx(k-1.5),144,PALE)
    for v in (0,200,400):
        line(a,cy(v),b,cy(v))
        text(a-6,cy(v)+3,v,"Sans",8.6,GRAY,"right")
    for n, lab, col, peaks in [(1,"工作日",TEAL,[8,17]),(0,"非工作日",CORAL,[13])]:
        series = [float(r["mean"]) for r in hourly if r["workingday"] == str(n)]
        for k in range(23):
            line(cx(k),cy(series[k]),cx(k+1),cy(series[k+1]),col,1.7)
        for k in peaks:
            c.setFillColor(HexColor(col))
            c.circle(cx(k),HEIGHT-cy(series[k]),2.7,fill=1,stroke=0)
            text(cx(k),cy(series[k])-7,f"{series[k]:.0f}","LatinB",9.6,col,"center")
        yy=y+13+(1-n)*17
        line(a+3,yy,a+15,yy,col,1.8)
        text(a+21,yy+3,lab,"Sans",8.7,col)
    for k in list(range(0,24,2))+[23]:
        text(cx(k),cy(0)+13,f"{k:02d}","Sans",8.5,GRAY,"center")
    return y+181


def data_page():
    y=begin(2,"数据与探索","从小时记录提取早晚时段")
    y=para(y,"UCI 的 Bike Sharing 数据集由 Fanaee-T 整理，记录了 2011 年 1 月 1 日至 2012 年 12 月 31 日的租车情况 [1, 2]。本文采用压缩包中的 hour.csv。每行给出系统在某天某一小时内的租用次数，不能据此定位单个站点或还原个人出行。")
    y=link(y+2,"https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset",UCI)
    y=table(y,["字段","字段含义","分析用途"],[
        ["dteday、hr","本地日期、小时起点","组成唯一时间键"],
        ["cnt","系统租用总次数","求和生成时段标签及历史输入"],
        ["casual、registered","两类用户的租用次数","检查总数，禁止当期输入"],
        ["workingday","工作日标记","描述曲线与事后分组"],
        ["temp、weathersit 等","实际天气记录","预报时无法得知次日实况，排除"]],[31,29,40],ht=23.7,z=9.9)
    y=para(y,"逐行核实得到 17,379 条记录、17 个字段，与压缩包说明一致。仓库网页标出 17,389 条，以下使用实表计数。731 天按每天 24 个整点展开应有 17,544 个位置。尽管没有空单元格或重复时间键，仍有 165 个日期小时组合未出现，缺口成因无法从表中确认。")
    y=label(y+10,"图 2    开发期按小时起点分组的平均租用次数")
    y=hourly_chart(y)
    y=note(y,"横轴为当地时间。浅绿区分别覆盖 07、08、09 时和 16、17、18 时。均值只使用对应小时有记录的日期。")
    y=para(y+11,"2011 年初至 2012 年 9 月，工作日 08 时和 17 时的小时均值约为 458 和 512 次。非工作日则在 13 时达到约 364 次。两个固定窗口保留了工作日早晚高峰，也允许在相同钟点比较非工作日表现。")
    end(y,"来源    hour.csv、day.csv 与 Readme.txt [1]，图 2 来自 dev_hourly.csv。")


def cleaning():
    y=begin(3,"数据清洗与程序实现","缺一个小时，不能当作零次租用")
    y=para(y,"按原表的行号向前移动 168 行，遇到缺失记录时就可能偏离上周的同一钟点。程序用两层字典保存日期和小时。读入时检查整数范围、重复键、工作日标记和两类用户计数的加总关系，一旦出现冲突，抛出带有定位信息的异常。")
    y=code(y,"bike_data.py",66,92,8.85,11.8)
    y=h(y,"缺失处理与交叉核验")
    y=para(y,"当三个指定小时均有记录时，total 返回其租用总量，即使结果为 0 也保留。缺任一小时则返回 None，以免把观测缺口误判成低需求。731 天中，早间有 727 个完整标签，晚间有 728 个。")
    y=para(y+8,"全表未发现 cnt 与 casual 加 registered 不符的记录。将已有小时计数按天汇总，也与 day.csv 的每日总量一致。两表能相互印证计数口径，却不能证明每个缺失小时都没有人租车。")
    y=code(y,"bike_data.py",29,33,8.4,11.4)
    end(y,"下载失败时，程序保留原始异常并提示重试或使用本地 ZIP。代码摘自 bike_data.py。")


def feature_page():
    y=begin(4,"信息时点与预测流程","把可用信息限制在前一晚 20:00")
    y=para(y,"令 D 为目标日。早间标签为当地时间 07:00 至 10:00 前的租用次数之和，晚间为 16:00 至 19:00 前的总量。回测假设每小时结束 30 分钟后汇总可用，因此 D 前一日晚间的完整计数最早在 19:30 可得。原始数据没有证明现实中的发布延迟能满足这一条件。")
    y=h(y+11,"按日历回取五个历史值")
    y=para(y,"对两个时段分别构造样本。输入包括 D 的星期几和月份，以及 1、7、14、21、28 天前同一时段的总量。程序逐个检查历史记录的最早可用时刻，禁止使用目标日的实测天气和任何租用字段。")
    y=code(y,"bike_data.py",94,103,8.75,12.4)
    y=h(y,"先记录预测，再读取当天观测")
    y=code(y,"run.py",212,224,8.62,12)
    y=para(y,"同一日期调用 forecast 两次。早晚预测都写入文件后才读入当天观测，供次日更新输入。参数始终固定。按日期与时段配对评分，目标缺失的预测也予以保留。")
    end(y,"代码节选    bike_data.py 与 run.py。LAGS 为五个历史间隔，DAY 表示一日。")


def methods():
    y=begin(5,"方法与验证","让三种方法面对相同的预测日期")
    y=table(y,["方法","怎样预测","优势与代价"],[
        ["上周同期","直接沿用七天前的同一时段","简单透明，容易受某一天的异常影响"],
        ["岭回归","用带平方惩罚的线性模型组合输入","能缓和相关输入造成的系数波动"],
        ["随机森林","对多棵回归树的输出取均值","可学到非线性关系，难外推新高值"]],[17,41,42],ht=27,z=9.5)
    y=para(y,"对每个训练折单独拟合星期与月份的独热编码。岭回归对五个历史计数做折内标准化，让惩罚强度不受输入量纲支配。树按阈值分裂，保留原计数。两种模型使用相同的输入和日期，预测值最低截到零，评分前不取整。")
    y=code(y,"run.py",65,73,8.45,12.4)
    y=h(y,"扩展训练窗口，保留最后一季")
    y=table(y,["轮次","训练截止日","训练天数（早 / 晚）","下一评估期","评分日（早 / 晚）"],[
        ["验证 1","2011-12-31","330 / 327","2012 年 1–3 月","91 / 91"],
        ["验证 2","2012-03-31","421 / 418","2012 年 4–6 月","91 / 91"],
        ["验证 3","2012-06-30","512 / 509","2012 年 7–9 月","92 / 92"],
        ["留出测试","2012-09-30","604 / 601","2012 年 10–12 月","81 / 86"]],[15,19,23,23,20],right=(2,4),ht=24.5,z=9.7)
    y=para(y,"训练期从 2011 年 1 月 1 日起算，要求目标和五个历史值都完整。每次只用过去拟合，再在下一季度逐日验证。若随机打乱日期，较晚的数据可能进入预测早期日期的训练样本，无法对应真实使用顺序。")
    y=para(y+7,"主指标为平均绝对误差（MAE），即逐日取预测与观测差的绝对值再平均。另报均方根误差（RMSE），即误差平方均值的平方根，它对大误差更敏感。两者均以次为单位，越小越好。")
    end(y,"来源    run.py 第 65 至 73 行、folds.csv 和 holdout.json。各时段分别建模。")


def tuning_page():
    y=begin(6,"滚动验证与超参数选择","早晚两个时段都选中了岭回归")
    y=para(y,"每种算法各评估六组参数。对每一组汇集三折中 274 个验证日的绝对误差，每天权重相同。岭回归调整正则强度，随机森林交叉改变最大树深和叶节点最少样本数。每个森林使用 300 棵树，随机种子为 42。")
    y=label(y+10,"表 1    全部候选配置的合并验证 MAE（次）")
    gridrows=[]
    for i in range(1,7):
        rk, fk = f"ridge_{i}", f"forest_{i}"
        f=cfg["grid"][fk]
        def val(w,k):
            return fmt(cfg["selection"][w]["pooled_mae"][k])
        gridrows.append([str(cfg["grid"][rk]["alpha"]),val("AM",rk),val("PM",rk),
                         f'{f["max_depth"] or "不限"} / {f["min_samples_leaf"]}',val("AM",fk),val("PM",fk)])
    y=table(y,["岭回归强度","早间","晚间","最大深度 / 最少样本","早间","晚间"],gridrows,
            [18,14,14,26,14,14],right=(1,2,4,5),ht=26.5,z=10)
    y=para(y,"强度为 10 的岭回归早间和晚间分别为 158.44 次、293.18 次。随机森林的最优设置均为不限深度、叶节点至少 2 个样本。其早间误差为 221.87 次，比上周同期的 167.54 次还高。")
    y=label(y+11,"表 2    选定配置在各折的 MAE（次）")
    rows=[]
    for w, word in [("AM","早间"),("PM","晚间")]:
        for q in [1,2,3]:
            get=lambda key: fmt(float(folds[w,q,key]["mae"]))
            rows.append([word,f"2012 Q{q}",get("week"),get("ridge_3"),get("forest_6")])
    y=table(y,["时段","验证季度","上周同期","岭回归","随机森林"],rows,
            [15,21,21,21,22],right=(2,3,4),strong=(3,),ht=25,z=9.9)
    y=para(y,"早间随机森林在第二季度的 MAE 达到 311.73 次，值得进一步检查。验证期没有单独挑出表现最好的季度。按合并 MAE 做出选择后，程序冻结参数、代码和验证结果的校验值，用整个开发期各重训一次，再进入第四季度。")
    end(y,"来源    frozen.json、folds.csv、validation.csv。测试结果不参与参数选择。")


def results_page():
    y=begin(7,"留出季度比较","平均误差的下降在晚间更明显")
    y=para(y,"主比较只纳入三种方法都能预测且目标完整的日期。早间有 81 天，晚间有 86 天。历史信息缺失的日期另在第 9 页分析。")
    y=label(y+11,"表 3    2012 年第四季度的预测误差（次）")
    rows=[]
    for w,word in [("AM","早间"),("PM","晚间")]:
        for m,desc in [("week","上周同期"),("ridge","岭回归"),("forest","随机森林")]:
            get=lambda col:number(w,"common",m,col)
            rows.append([word,desc,int(get("n")),fmt(get("mae")),fmt(get("rmse")),
                         "基准" if m=="week" else fmt(get("delta_mae"))])
    y=table(y,["时段","方法","天数","MAE","RMSE","MAE 差值"],rows,[13,22,11,17,17,20],
            right=(2,3,4,5),highlight=(2,5),ht=24)
    y=note(y,"差值为当前方法减去上周同期的 MAE。负值表示误差降低。所有差值与百分比均按未四舍五入的数值计算。")
    y=h(y+12,"逐月核对")
    y=label(y,"图 3    岭回归比上周同期少错多少次")
    for j,(w,word) in enumerate([("AM","早间"),("PM","晚间")]):
        x0=X+j*257
        text(x0,y+13,word,"Heavy",11)
        for m in (10,11,12):
            sub=f"month_{m}"
            diff=-number(w,sub,"ridge","delta_mae")
            n=int(number(w,sub,"ridge","n"))
            top=y+24+(m-10)*23
            text(x0,top+10,f"{m} 月（{n} 天）","Sans",9.3,SUB)
            length=diff*128/225
            rect(x0+76,top,length,11,TEAL if not j else BLUE)
            text(x0+81+length,top+9.3,f"{diff:.1f}","LatinB",9.4,INK)
    y+=111
    y=para(y,"三个自然月里，岭回归在早晚两个时段的月均绝对误差均低于上周同期。11 月下降最多，但该月早间仅有 22 个可比日，晚间有 26 个。比较这些月的改善幅度时需要同时看样本覆盖。")
    y=para(y+9,"随机森林的早间表现与验证期不同，留出季 MAE 比基线低 63.35 次，与岭回归仅差 1.31 次。按月看，10 月和 11 月随机森林的早间 MAE 还更低。单个季度不足以支持岭回归在所有时期都优于随机森林的结论。")
    y=para(y+9,"例如，10 月 1 日早间实际租用 1,607 次，上周同期是 1,608 次。岭回归预测约 1,178 次，随机森林预测约 1,406 次。当天直接沿用上周几乎完全准确，合并多天记录反而加大了误差。")
    end(y,"来源    metrics.csv 的 common 和 month 分组。图 3 的差值方向与表 3 相反，正数表示改善。")


def analysis_page():
    y=begin(8,"误差诊断与模型解释","平均改善掩盖了哪些失误？")
    y=para(y,"平均绝对误差对大偏差的反应比中位数更强。为检查改善是否普遍存在，本文在冻结预测后补充比较逐日胜出次数、绝对误差中位数和第 90 百分位数。以下诊断不参与调参。")
    y=label(y+10,"表 4    同日样本中绝对误差的分布（次）")
    entries=[]
    for w,word in [("AM","早间"),("PM","晚间")]:
        sample = [r for r in pairs if r["window"]==w and r["common"]=="1"]
        def errors(k):
            return [abs(float(r[k])-float(r["target"])) for r in sample]
        weekly=errors("week")
        for k,method in [("week","上周同期"),("ridge","岭回归")]:
            vals=errors(k)
            closer=sum(a<b for a,b in zip(vals,weekly))
            entries.append([word,method,fmt(stats.median(vals)),fmt(sorted(vals)[math.ceil(.9*len(vals))-1]),
                            "基准" if k=="week" else f"{closer} / {len(vals)}"])
    y=table(y,["时段","方法","中位数","第 90 百分位","更准天数 / 总天数"],entries,
            [14,21,18,21,26],right=(2,3,4),ht=23.6)
    y=note(y,"百分位按升序取第 0.9 × 样本数向上取整的位置。“更准”指当日绝对误差严格低于上周同期。")
    y=para(y+9,"早间中位数没有下降，但第 90 百分位从 977 次降至约 430 次。平均改善与较大误差的收窄相符。晚间中位数也从 311 次降至约 198 次。若更关注减少偶发大偏差，早间的改善仍有意义。若只关心典型日期，晚间的改善更清楚。")
    y=label(y+11,"表 5    按工作日标记事后分组的 MAE（次）")
    data=[]
    for w,word in [("AM","早间"),("PM","晚间")]:
        for flag,lab in [(1,"工作日"),(0,"非工作日")]:
            scope=f"workingday_{flag}"
            data.append([word,lab,int(number(w,scope,"week","n")),
                         *[fmt(number(w,scope,k)) for k in ("week","ridge","forest")]])
    y=table(y,["时段","日期类型","天数","上周同期","岭回归","随机森林"],data,
            [12,21,10,19,19,19],right=(2,3,4,5),ht=22)
    y=para(y,"按日期类型看，岭回归在四个分组的 MAE 均小于上周同期。随机森林在工作日早间比岭回归少错 15.73 次，在非工作日早间却多错 31.87 次。早间总平均值接近，掩盖了这两个方向相反的差异。")
    y=h(y+9,"为什么随机森林在验证期失分")
    v=[r for r in valrows if r["window"]=="AM" and r["fold"]=="2"]
    err=lambda k:[float(r[k])-float(r["target"]) for r in v]
    y=para(y,f"验证期的第二季度共有 91 天。早间随机森林有 {sum(e<0 for e in err('forest_6'))} 天低估，预测减观测的平均值为 {stats.mean(err('forest_6')):.2f} 次，岭回归则为 {stats.mean(err('ridge_3')):.2f} 次。树模型对叶内历史样本求均值，面对整体水平上移时可能低估，岭回归可沿历史量的线性关系外推。这是可能的解释，季节变化等因素尚未单独识别。")
    end(y,"来源    validation.csv、paired.csv 和 metrics.csv。工作日信息仅用于描述和事后核对。")


def fallback_page():
    y=begin(9,"缺失记录与适用边界","历史不完整时如何继续预测")
    y=para(y,"前一晚只能检查历史是否齐全。当天的标签能否完整记录，要等第二天才知道。因此，先区分模型能够发出预测的日期和事后可以评分的日期，再比较两条能够持续给出数值的策略。")
    y=label(y+11,"表 6    从预测日期到实际评分日期")
    y=table(y,["时段","日历天数","可运行模型","目标完整","两者都完整","仅目标完整"],[
        ["早间",92,82,90,81,9],["晚间",92,87,91,86,5]],
        [12,16,19,16,19,18],right=(1,2,3,4,5),ht=25,z=9.7)
    y=h(y+14,"三个日期展示缺口如何传递")
    y=para(y,"10 月 29 日早间，系统已发出预测，但当天标签不全，不能评分。10 月 31 日早间的前一天又缺历史，程序改用上周同期的 1,700 次，实际是 1,255 次。11 月 5 日早间恰好缺一周前的数据，继续退到开发期所有完整周一早间的中位数 857 次，当天实际为 1,366 次。")
    y=h(y+25,"把所有标签完整的日期都算进去")
    y=para(y,"模型策略优先使用验证选中的岭回归，历史不全时采用上周同期，上周也缺失则采用开发期同星期、同时段的中位数。对照策略直接沿用上周同期，缺失时使用相同中位数。两条策略均在 92 天内每日输出预测。")
    y=label(y+10,"表 7    加入回退策略后的 MAE（次）")
    rows=[]
    for w,word in [("AM","早间"),("PM","晚间")]:
        a=hold["coverage"][w]
        cnt=a["policy_source"]["scored"]
        rows.append([word,a["observed"],f'{cnt["model"]} / {cnt["week"]} / {cnt["median"]}',
                     fmt(number(w,"all_observed","naive")),fmt(number(w,"all_observed","policy")),
                     fmt(-number(w,"all_observed","policy","delta_mae"))])
    y=table(y,["时段","天数","三种来源的天数","对照策略","模型策略","减少量"],rows,
            [12,11,26,18,18,15],right=(1,2,3,4,5),strong=(4,),ht=25.5,z=9.8)
    y=note(y,"三种来源从左到右为岭回归、上周同期、开发期中位数。对照策略早间有 88 天、晚间有 90 天使用上周同期，其余各 2 天和 1 天使用中位数。表内只统计目标完整的日期。")
    y=para(y+10,"新增的可评分日期上，两种策略的预测完全一样。把这些日期计入后，平均改善被摊薄，但早晚仍分别少错 58.20 次和 126.97 次。回退规则解决的是能否持续给出预测，不能把这部分改善归因于回退本身。")
    end(y,"来源    issued.csv 记录发出时的信息，paired.csv 关联观测值，holdout.json 提供覆盖计数。")


def final_page():
    y=begin(10,"结论、复现与出处","结论与可复现性")
    y=para(y,"在本次留出季度，用日历和近一个月的少量历史记录做岭回归，比仅看上周同期降低了早晚两个时段的平均误差。若只选一个方法做下一轮验证，岭回归值得优先考虑。它只需估计一组线性系数，晚间误差较低，早间表现也与随机森林接近。")
    y=para(y+7,"一个城市的单季回测不足以证明长期效果。数据反映实际租用量，不能推断未满足的需求或单站缺车数。实际应用前，应先确认发布延迟，用新季度检验误差，并结合值班成本作出决策。")
    y=h(y+20,"代码与复现")
    if args.github:
        y=link(y,"GitHub    "+args.github,args.github,z=9.7)
    else:
        y=para(y,"GitHub 项目尚未公开。复现说明见本地项目根目录的 README.md。",10.6,18,font="Sans",color=TEAL)
    y=para(y,"环境为 Python 3.12.16、NumPy 2.2.6、SciPy 1.18.1、scikit-learn 1.7.2。数据按 SHA-256 校验，完整版本与算法参数见 results/frozen.json。进入项目目录后，可用以下命令复现，输出另存到全新目录。",10.8,17.5)
    commands=["python -m pip install -r requirements.txt","python -m unittest -v",
              "python run.py tune --out reproduction","python run.py holdout --out reproduction",
              "python verify.py reproduction","python check_ridge.py reproduction","python plot.py reproduction"]
    rect(X,y,SPAN,106,WASH)
    for i,s in enumerate(commands):
        text(X+13,y+15+i*13,s,"Code",9.3)
    y+=126
    y=para(y,"若仅复核已有证据，执行 python verify.py results 即可。九项测试覆盖重复键、缺失、时点、训练折隔离与回退等。运行时矩阵乘法出现数值告警，用另一条计算路径重建岭回归闭式解，逐一复核 3,288 个验证预测和 169 个已发出的预测，最大差异小于 0.000000000006 次。",10.7,17.4)
    y=h(y+20,"来源与说明")
    y=para(y,"[1] Fanaee-T, H. (2013). Bike Sharing [Dataset]. UCI Machine Learning Repository. 依据 CC BY 4.0 使用。本文按时间聚合原始记录并派生特征和误差指标。",10.1,15.8,font="Sans")
    link(y,"https://doi.org/10.24432/C5W894",DOI,z=9.1)
    link(y,"CC BY 4.0 协议",LICENSE,x=X+230,z=9.1)
    y=para(y+21,"[2] Fanaee-T, H. & Gama, J. (2014). Event labeling combining ensemble detectors and background knowledge. Progress in Artificial Intelligence, 2, 113–127.",10.1,15.6,font="Sans")
    y=link(y,"https://doi.org/10.1007/s13748-013-0040-3",PAPER,z=9.1)
    y=note(y+2,"研究过程中使用 Codex 协助方案设计、代码实现、运行核验和报告整理。上述结果来自可追溯的本地计算。")
    end(y,"来源    软件版本见 requirements.txt，独立数值检查见 results/ridge_check.txt。")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="")
    parser.add_argument("--student-id", default="")
    parser.add_argument("--github", default="", help="Published repository in https://github.com/OWNER/REPO form")
    args=parser.parse_args()
    if args.github and not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/?",args.github):
        parser.error("Supply a repository URL or omit --github.")
    if any("/" in k or "\\" in k for k in [args.name,args.student_id]):
        parser.error("Name and student ID must not contain path separators.")
    UCI="https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset"
    DOI="https://doi.org/10.24432/C5W894"
    PAPER="https://doi.org/10.1007/s13748-013-0040-3"
    LICENSE="https://creativecommons.org/licenses/by/4.0/"
    cfg,hold=evidence()
    hourly=read_csv("dev_hourly")
    pairs=read_csv("paired")
    valrows=read_csv("validation")
    scores={(r["window"],r["scope"],r["method"]):r for r in read_csv("metrics")}
    folds={(r["window"],int(r["fold"]),r["candidate"]):r for r in read_csv("folds")}
    fonts()
    OUT.mkdir(parents=True, exist_ok=True)
    filename=(f"{args.name}+{args.student_id}+期末大作业.pdf" if args.name and args.student_id
              else "共享单车次日预测_期末大作业.pdf")
    c=Canvas(str(OUT/filename),pagesize=A4,pageCompression=1,invariant=1)
    c.setTitle(TITLE)
    c.setAuthor(args.name)
    c.setSubject("2026 秋《基于 Python 的问题解析》期末大作业")
    for build in (cover,data_page,cleaning,feature_page,methods,tuning_page,results_page,
                  analysis_page,fallback_page,final_page):
        build()
    c.save()
    print(OUT/filename)
