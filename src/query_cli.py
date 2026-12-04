# -*- coding: utf-8 -*-
"""
全唐诗查询台 · 命令行入口

GUI 是主要交付形态；这个 CLI 用于课堂演示、脚本调用和没有图形环境时应急。
它和 GUI 共用 query_engine.py，不重复实现任何逻辑。

用法示例：
    python query_cli.py stats
    python query_cli.py search 月 --poet 李白 --limit 10
    python query_cli.py search --imagery 月,酒 --season 秋
    python query_cli.py line "山雨欲来风满楼"
    python query_cli.py poet 李白
    python query_cli.py compare 李白 杜甫
    python query_cli.py relations 李白 --with 杜甫
    python query_cli.py feihua 月
    python query_cli.py demo
"""
import argparse
import os
import sys

import query_engine as q


def _utf8_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def hr(char="─", width=64):
    print(char * width)


def head(title, sub=""):
    print()
    hr("━")
    print("  " + title)
    if sub:
        print("  " + sub)
    hr("━")


def show_poem(row, full=True):
    print()
    print("《%s》  %s  ·  %s  ·  %d 字" % (
        row["标题"], row["作者"], row["诗体"], row["字数"]))
    if row.get("意象"):
        print("意象：" + row["意象"])
    if full:
        print()
        print(q.format_poem(row["正文"], width=34))


def cmd_stats(args):
    s = q.corpus_stats()
    head("全唐诗 · 数据概览")
    print("  诗作        %s 首" % format(s["诗作总数"], ","))
    print("  诗人        %s 位（其中有名有姓 %s 位）" % (
        format(s["诗人总数"], ","), format(s["有名有姓的诗人"], ",")))
    print("  佚名诗      %s 首" % format(s["佚名诗"], ","))
    print("  平均字数    %.1f 字" % s["平均字数"])
    print("  体裁        %d 类" % s["体裁数"])
    print()
    print("  存诗量前 10：")
    for i, name in enumerate(q.poet_names(10), 1):
        p = q.poet_profile(name)
        print("   %2d. %-6s %5s 首" % (i, name, format(p["存诗量"], ",")))


def _parse_imagery(text):
    if not text:
        return []
    out = []
    for part in text.replace("，", ",").split(","):
        part = part.strip()
        if part:
            out.append(part)
    return out


def cmd_search(args):
    imagery = _parse_imagery(args.imagery)
    res = q.search_poems(
        keyword=args.keyword or "",
        poet=args.poet or q.ALL,
        imagery=imagery,
        season=args.season or q.ALL,
        genre=args.genre or q.ALL,
        limit=args.limit,
        offset=args.offset,
    )
    head("查诗", res["note"])
    print("  共 %s 首，显示第 %d–%d 条" % (
        format(res["total"], ","), args.offset + 1,
        args.offset + len(res["rows"])))
    for i, row in enumerate(res["rows"], args.offset + 1):
        print("  %3d. 《%s》  %s  [%s]  %d 字" % (
            i, row["标题"], row["作者"], row["诗体"], row["字数"]))
        if args.full:
            print("       " + q.format_poem(row["正文"], width=30).replace("\n", "\n       "))
    if res["total"] > args.offset + len(res["rows"]):
        print()
        print("  还有更多，用 --offset %d 翻页。" % (args.offset + len(res["rows"])))


def cmd_line(args):
    text = " ".join(args.text).strip()
    if not text:
        print("请给一句诗，例如：python query_cli.py line 山雨欲来风满楼")
        return 1
    res = q.find_line(text, limit=args.limit)
    head("查句", res["note"])
    print("  输入：%s" % text)
    if not res["rows"]:
        print("  没有找到。可能这句不在《全唐诗》里，或原文用字与通行本不同。")
        return 0
    for i, row in enumerate(res["rows"], 1):
        print("  %d. %s  ——《%s》%s" % (i, row["诗句"], row["标题"], row["作者"]))
    print()
    print("  第一处全文：")
    show_poem(res["rows"][0])
    return 0


def cmd_poet(args):
    p = q.poet_profile(args.name)
    if not p:
        print("没有找到诗人「%s」。" % args.name)
        return 1
    head("%s · 诗人档案" % p["姓名"], "存诗 %s 首 · 排名第 %d / %s" % (
        format(p["存诗量"], ","), p["排名"], format(p["诗人总数"], ",")))
    print("  平均每首 %.1f 字；体裁：%s" % (
        p["平均字数"], "、".join("%s %d" % (k, v) for k, v in p["体裁"].items())))
    print("  偏爱意象：" + "、".join("%s(%d)" % (k, v) for k, v in p["偏爱意象"]))
    print("  高频字：" + "、".join("%s %d" % (x["字"], x["次数"]) for x in p["特征字"]))
    if p["风格最像"]:
        print("  风格最像：" + "、".join("%s %.2f" % (x["诗人"], x["相似度"])
                                        for x in p["风格最像"]))
    rel = p.get("关系") or {}
    if rel.get("赠出"):
        print("  赠出：" + "、".join("%s×%d" % (x["对象"], x["次数"]) for x in rel["赠出"]))
    if rel.get("收到"):
        print("  收到：" + "、".join("%s×%d" % (x["对象"], x["次数"]) for x in rel["收到"]))
    print()
    print("  读几首：")
    for item in p["代表诗"][:args.limit]:
        print("   《%s》 %s" % (item["标题"], item["作者"]))
    print()
    print("  名句（启发式挑选，不是权威榜单）：")
    for item in p["名句"][:5]:
        print("   %s  ——《%s》" % (item["诗句"], item["标题"]))
    return 0


def cmd_compare(args):
    data = q.compare_poets(args.a, args.b)
    if "error" in data:
        print(data["error"])
        return 1
    a, b = data["a"], data["b"]
    head("比人", "%s vs %s" % (a["姓名"], b["姓名"]))
    print("  字符级 TF-IDF 余弦相似度：%.3f" % data["相似度"])
    print("  " + data["结论"])
    print()
    print("  %-10s %12s %12s" % ("指标", a["姓名"], b["姓名"]))
    print("  %-10s %12s %12s" % ("存诗量", format(a["存诗量"], ","), format(b["存诗量"], ",")))
    print("  %-10s %12s %12s" % ("排名", "#%d" % a["排名"], "#%d" % b["排名"]))
    print("  %-10s %12.1f %12.1f" % ("平均字数", a["平均字数"], b["平均字数"]))
    print("  %-10s %12s %12s" % ("偏爱意象", "、".join(k for k, _ in a["偏爱意象"][:3]),
                                 "、".join(k for k, _ in b["偏爱意象"][:3])))
    print()
    print("  每百首意象频率：")
    for k in q.IMAGERY:
        va = a["意象"][k] / max(a["存诗量"], 1) * 100
        vb = b["意象"][k] / max(b["存诗量"], 1) * 100
        bar_a = "█" * int(va / 2)
        bar_b = "█" * int(vb / 2)
        print("   %s  %-24s %-24s  %5.1f / %5.1f" % (k, bar_a, bar_b, va, vb))
    return 0


def cmd_relations(args):
    if args.with_:
        ab = q.relation_poems(args.a, args.with_)
        ba = q.relation_poems(args.with_, args.a)
        head("关系", "%s 与 %s" % (args.a, args.with_))
        print("  %s → %s：%d 首" % (args.a, args.with_, len(ab)))
        print("  %s → %s：%d 首" % (args.with_, args.a, len(ba)))
        for title, rows in [("%s 写给 %s" % (args.a, args.with_), ab),
                            ("%s 写给 %s" % (args.with_, args.a), ba)]:
            if not rows:
                continue
            print()
            print("  " + title + "：")
            for row in rows:
                print("   《%s》 %s" % (row["标题"], row["作者"]))
        return 0
    res = q.top_relations(args.a, args.limit)
    head("关系", "%s · 识别覆盖率 %.1f%%" % (args.a, res["覆盖率"]))
    print("  %-8s %-8s %4s %4s" % ("发起", "对象", "次数", "方向"))
    for row in res["rows"]:
        print("  %-8s %-8s %4d %4s" % (
            row["发起"], row["对象"], row["次数"], row["方向"]))
    return 0


def cmd_feihua(args):
    try:
        game = q.FeihuaGame(args.keyword)
    except ValueError as exc:
        print(exc)
        return 1
    head("飞花令 · 关键字「%s」" % args.keyword, "共 %s 句可用" % format(len(game.pool), ","))
    print("  练习模式：电脑是陪练，不计分；只记录你能接多少句。")
    print("  你先来。输入含「%s」的一句诗；输入 q 退出。" % args.keyword)
    while True:
        if game.remaining <= 0:
            print("  库里的句子用完了。")
            break
        try:
            text = input("\n  你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if text.lower() in ("q", "quit", "exit", "退出"):
            break
        ok, info = game.player_submit(text)
        if not ok:
            print("  × " + info)
            continue
        print("  ✓ %s ——《%s》%s" % (info["line"], info["title"], info["author"]))
        item = game.computer_move()
        if not item:
            print("  陪练接不上了，你过关。")
            break
        print("  陪练 < %s ——《%s》%s" % (item["line"], item["title"], item["author"]))
        print("  你已接 %d 句" % game.player_score)
    print("\n  本局结束：你共接了 %d 句。" % game.player_score)
    return 0


def cmd_demo(args):
    print("全唐诗查询台 · 功能演示")
    print("=" * 64)
    cmd_stats(args)
    print("\n[1] 组合查诗：李白 + 月")
    res = q.search_poems(keyword="月", poet="李白", limit=5)
    for row in res["rows"]:
        print("   《%s》 %s" % (row["标题"], row["作者"]))
    print("\n[2] 查句：山雨欲来风满楼")
    res = q.find_line("山雨欲来风满楼")
    if res["rows"]:
        r = res["rows"][0]
        print("   %s ——《%s》%s" % (r["诗句"], r["标题"], r["作者"]))
    print("\n[3] 诗人档案：李白")
    p = q.poet_profile("李白")
    print("   存诗 %s 首，排名 #%d；偏爱 %s" % (
        format(p["存诗量"], ","), p["排名"], "、".join(k for k, _ in p["偏爱意象"][:4])))
    print("\n[4] 比人：李白 vs 杜甫")
    c = q.compare_poets("李白", "杜甫")
    print("   相似度 %.3f；%s" % (c["相似度"], c["结论"]))
    print("\n[5] 关系：杜甫 → 李白")
    for row in q.relation_poems("杜甫", "李白"):
        print("   《%s》" % row["标题"])
    print("\n[6] 飞花令：月")
    g = q.FeihuaGame("月")
    ok, info = g.player_submit("举头望山月")
    if ok:
        print("   你：%s ——《%s》" % (info["line"], info["title"]))
    item = g.computer_move()
    if item:
        print("   机：%s ——《%s》" % (item["line"], item["title"]))
    print("\n演示结束。GUI 入口：python query_gui.py")
    return 0


def build_parser():
    p = argparse.ArgumentParser(
        description="全唐诗查询台 · 命令行版（与 GUI 共用同一套查询引擎）")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("stats", help="数据概览")
    s.set_defaults(func=cmd_stats)

    s = sub.add_parser("search", help="组合查诗")
    s.add_argument("keyword", nargs="?", default="", help="正文关键词")
    s.add_argument("--poet", default="", help="诗人姓名")
    s.add_argument("--imagery", default="", help="意象，逗号分隔，如 月,酒")
    s.add_argument("--season", default="", choices=["", "春", "夏", "秋", "冬"])
    s.add_argument("--genre", default="", help="体裁，如 绝句、律诗")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--offset", type=int, default=0)
    s.add_argument("--full", action="store_true", help="显示全文")
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("line", help="给一句诗找出处")
    s.add_argument("text", nargs="+")
    s.add_argument("--limit", type=int, default=10)
    s.set_defaults(func=cmd_line)

    s = sub.add_parser("poet", help="诗人档案")
    s.add_argument("name")
    s.add_argument("--limit", type=int, default=5, help="代表诗数量")
    s.set_defaults(func=cmd_poet)

    s = sub.add_parser("compare", help="两位诗人对比")
    s.add_argument("a")
    s.add_argument("b")
    s.set_defaults(func=cmd_compare)

    s = sub.add_parser("relations", help="赠答关系")
    s.add_argument("a")
    s.add_argument("--with", dest="with_", default="", help="查两人之间的赠答")
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(func=cmd_relations)

    s = sub.add_parser("feihua", help="飞花令陪练")
    s.add_argument("keyword")
    s.set_defaults(func=cmd_feihua)

    s = sub.add_parser("demo", help="一键跑一遍主要功能")
    s.set_defaults(func=cmd_demo)
    return p


def main(argv=None):
    _utf8_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return args.func(args) or 0
    except FileNotFoundError as exc:
        print(exc)
        print("提示：先在 src 目录运行 `python build_cache.py`。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
