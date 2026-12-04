# -*- coding: utf-8 -*-
"""引擎回归测试：不依赖 tkinter，直接跑查询/对比/关系/飞花令。"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import query_engine as q


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))
    if not cond:
        raise AssertionError(name)


def main():
    df = q.get_df()
    check("数据行数", len(df) == 57598, len(df))
    check("作者数", df["作者"].nunique() == 3640, df["作者"].nunique())

    s = q.corpus_stats()
    check("统计字段", s["诗作总数"] == 57598 and s["有名有姓的诗人"] == 3639)

    r = q.search_poems(keyword="月", limit=10)
    check("查月", r["total"] > 10000 and len(r["rows"]) == 10, r["total"])
    r = q.search_poems(poet="李白", limit=5)
    check("查李白", r["total"] == 1207, r["total"])
    r = q.search_poems(imagery=["月", "酒"], limit=5)
    check("双意象", r["total"] > 0 and all("月" in x["意象"] and "酒" in x["意象"] for x in r["rows"]))
    r = q.search_poems(season="秋", genre="绝句", limit=5)
    check("季节+体裁", r["total"] > 0 and all(x["诗体"] == "绝句" for x in r["rows"]))

    r = q.find_line("春江潮水连海平")
    check("查句-春江", r["total"] >= 1 and r["rows"][0]["作者"] == "张若虚", r["rows"][:1])
    r = q.find_line("山雨欲来风满楼")
    check("查句-咸阳", r["total"] >= 1 and "咸阳城东楼" in r["rows"][0]["标题"])
    r = q.find_line("床前明月光")
    check("查句-通行本差异", r["total"] == 0)
    r = q.find_line("床前看月光")
    check("查句-原文", r["total"] >= 1 and r["rows"][0]["作者"] == "李白")

    p = q.poet_profile("李白")
    check("诗人档案", p and p["存诗量"] == 1207 and p["排名"] == 3 and p["风格最像"])
    check("诗人小传", "李白" in q.profile_markdown(p) and "存诗" in q.profile_markdown(p))

    c = q.compare_poets("李白", "杜甫")
    check("对比", "相似度" in c and 0 < c["相似度"] < 1 and c["共同意象"])
    check("同人对比", "error" in q.compare_poets("李白", "李白"))
    check("查无此人", q.poet_profile("不存在的人") is None)

    rel = q.top_relations("李白", 20)
    check("关系", rel["rows"] and rel["覆盖率"] > 0, rel["覆盖率"])
    ab = q.relation_poems("杜甫", "李白")
    ba = q.relation_poems("李白", "杜甫")
    check("杜甫→李白", len(ab) == 2, len(ab))
    check("李白→杜甫", len(ba) == 0, len(ba))

    g = q.FeihuaGame("月")
    check("飞花令池", len(g.pool) > 10000, len(g.pool))
    ok, info = g.player_submit("举头望山月")
    check("飞花令接句", ok and info["author"] == "李白", info)
    check("飞花令重复", not g.player_submit("举头望山月")[0])
    item = g.computer_move()
    check("机器接句", item and item["norm"] in g.used)

    csv_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_export_test.csv")
    q.export_rows_csv(q.search_poems(keyword="月", limit=3)["rows"], csv_path)
    check("导出CSV", os.path.getsize(csv_path) > 0)
    os.remove(csv_path)
    print("ALL ENGINE TESTS PASSED")


if __name__ == "__main__":
    main()
