# -*- coding: utf-8 -*-
"""
query_engine.py  ——  唐诗查询台的“大脑”

设计原则：
1. 这个文件不 import tkinter，也不 print。所有函数只接收参数、返回 dict/list，
   这样命令行界面和图形界面可以共用同一套逻辑，将来换 Web 也不用重写。
2. 数据只读一次。57,598 首诗读进内存大约 1 秒，之后所有查询都在内存里做。
3. 意象统计用 build_cache.py 生成的 data/poems_full.csv（含「正文繁」和 10 个意象列）。
   如果没有缓存，退回到 data/poems.csv，并现场补 0，保证程序仍能启动。

对外主要函数：
    search_poems(keyword, poet, imagery, season, genre, limit)
    find_line(text, limit)
    poet_profile(name)
    compare_poets(a, b)
    top_relations(name, limit)
    relation_poems(a, b)
    corpus_summary()
    FeihuaGame(keyword)
    export_rows_csv(rows, path)
    profile_markdown(profile)
"""

import functools
import os
import random
import re
from collections import Counter

import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
CACHE_PATH = os.path.join(DATA_DIR, "poems_full.csv")
FALLBACK_PATH = os.path.join(DATA_DIR, "poems.csv")

IMAGERY = ["月", "酒", "山", "水", "云", "风", "花", "秋", "雨", "剑"]
SEASONS = ["春", "夏", "秋", "冬"]
ALL = "全部"

# 统计“特征字”时剔掉的高频虚词/代词。不剔的话，每个人的第一名都是“不”“人”“一”。
STOP_CHARS = set(
    "的了在是我你他她它不和就都而及与为其以于之乎者也把被从对到得地着过很更最"
    "如若因所以此这般那何谁无有可自相见来去上下中前後后时年月日一不二三四五六"
    "七八九十千万里外东西南北人天地心知今朝处行云何如"
)

# 诗句切分：逗号、句号、问号、叹号、分号、冒号、换行都算一句的边界
LINE_SPLIT_RE = re.compile(r"[，。！？；：、\n\r]+")
PUNCT_RE = re.compile(r"[^\u4e00-\u9fff]")


# ---------------------------------------------------------------------------
# 1. 数据加载
# ---------------------------------------------------------------------------
def _read_csv(path):
    df = pd.read_csv(path, encoding="utf-8-sig", dtype={"编号": str})
    df["标题"] = df["标题"].fillna("")
    df["作者"] = df["作者"].fillna("佚名")
    df["正文"] = df["正文"].fillna("")
    df["诗体"] = df["诗体"].fillna("古体/杂言")
    df["字数"] = pd.to_numeric(df["字数"], errors="coerce").fillna(0).astype(int)
    if "是否佚名" in df.columns:
        df["是否佚名"] = df["是否佚名"].astype(bool)
    else:
        df["是否佚名"] = df["作者"].eq("佚名")
    if "正文繁" not in df.columns:
        df["正文繁"] = df["正文"]
    for name in IMAGERY:
        if name not in df.columns:
            df[name] = 0
    for season in SEASONS:
        col = "季_" + season
        if col not in df.columns:
            df[col] = 0
    if "意象总数" not in df.columns:
        df["意象总数"] = df[IMAGERY].sum(axis=1)
    # 查询“查句”时用：去掉标点后的正文，避免用户输入时标点不一致
    df["_norm"] = df["正文"].map(normalize)
    return df


@functools.lru_cache(maxsize=1)
def get_df():
    """只读一次，全进程共用。返回的 DataFrame 不要原地修改。"""
    path = CACHE_PATH if os.path.exists(CACHE_PATH) else FALLBACK_PATH
    if not os.path.exists(path):
        raise FileNotFoundError(
            "找不到 %s。请先在 src 目录运行 `python build_cache.py`。" % path
        )
    return _read_csv(path)


def normalize(text):
    """只保留汉字，用来做“标点无关”的比对。"""
    return PUNCT_RE.sub("", text or "")


@functools.lru_cache(maxsize=1)
def _poet_counts():
    df = get_df()
    counts = df.loc[~df["是否佚名"], "作者"].value_counts()
    counts = counts.drop(labels=["佚名"], errors="ignore")
    return counts


def poet_names(top=None):
    names = _poet_counts().index.tolist()
    return names[:top] if top else names


def genres():
    return sorted(get_df()["诗体"].dropna().unique().tolist())


def corpus_stats():
    df = get_df()
    return {
        "诗作总数": int(len(df)),
        "诗人总数": int(df["作者"].nunique()),
        "有名有姓的诗人": int(_poet_counts().size),
        "佚名诗": int(df["是否佚名"].sum()),
        "平均字数": round(float(df["字数"].mean()), 1),
        "体裁数": int(df["诗体"].nunique()),
    }


# ---------------------------------------------------------------------------
# 2. 查诗
# ---------------------------------------------------------------------------
def _imagery_brief(row):
    """把一首诗的意象压成 “月×2 酒×1” 这样的短串，给表格列用。"""
    parts = []
    for name in IMAGERY:
        n = int(row.get(name, 0) or 0)
        if n:
            parts.append("%s×%d" % (name, n) if n > 1 else name)
    return " ".join(parts) if parts else "—"


def _row_brief(row):
    return {
        "标题": row["标题"],
        "作者": row["作者"],
        "诗体": row["诗体"],
        "字数": int(row["字数"]),
        "正文": row["正文"],
        "编号": row.get("编号", ""),
        "意象": _imagery_brief(row),
        "意象总数": int(row.get("意象总数", 0) or 0),
    }


def search_poems(keyword="", poet="", imagery=(), season="", genre="", limit=200, offset=0):
    """
    组合筛选。所有条件之间是“并且”。

    返回：
        {"total": 命中总数, "rows": [简要信息...], "note": 给界面看的一句提示}
    """
    df = get_df()
    keyword = (keyword or "").strip()
    imagery = [x for x in (imagery or []) if x in IMAGERY]
    cond = pd.Series(True, index=df.index)

    if keyword:
        cond &= df["正文"].str.contains(keyword, regex=False) | df["标题"].str.contains(
            keyword, regex=False
        )
    if poet and poet != ALL:
        cond &= df["作者"].eq(poet)
    if genre and genre != ALL:
        cond &= df["诗体"].eq(genre)
    for name in imagery:
        cond &= df[name] > 0
    if season and season != ALL:
        cond &= df["季_" + season] > 0

    sub = df[cond]
    has_filter = bool(keyword or (poet and poet != ALL) or imagery or
                      (season and season != ALL) or (genre and genre != ALL))

    if not has_filter:
        n = min(60, len(sub))
        sub = sub.sample(n=n, random_state=7)
        note = "未设条件，随机展示 %d 首。试试输入关键词，或勾选一个意象。" % n
    else:
        note = ""
        title_hit = pd.Series(False, index=sub.index)
        if keyword and len(sub) > 1:
            # 标题里含关键词的诗更可能是用户想找的，排前面
            title_hit = sub["标题"].str.contains(keyword, regex=False)
        if imagery:
            # 单个意象出现 12 次的多半是刻意堆砌，封顶到 4，避免一首怪诗霸榜
            score = sum(sub[name].clip(upper=4) for name in imagery)
            sub = sub.assign(_score=score, _title=title_hit.astype(int)).sort_values(
                ["_title", "_score", "字数"], ascending=[False, False, True]
            )
        elif title_hit.any():
            sub = pd.concat([sub[title_hit], sub[~title_hit]])
        if len(sub) > limit:
            note = "共 %d 首，当前显示第 %d–%d 首。" % (
                len(sub), offset + 1, min(offset + limit, len(sub))
            )
        elif len(sub) == 0:
            note = "没有找到。试试减少条件，或换一个关键词。"

    total = len(sub)
    page = sub.iloc[offset:offset + limit]
    return {
        "total": int(total),
        "rows": [_row_brief(r) for _, r in page.iterrows()],
        "note": note,
        "filters": {
            "keyword": keyword, "poet": poet, "imagery": imagery,
            "season": season, "genre": genre,
        },
    }


# ---------------------------------------------------------------------------
# 3. 查句
# ---------------------------------------------------------------------------
def _split_lines(text):
    return [s.strip("“”‘’ ") for s in LINE_SPLIT_RE.split(text or "") if s.strip("“”‘’ ")]


def find_line(text, limit=20):
    """
    给一句诗，找它的出处。

    先在“去掉标点的正文”里做子串匹配，再把命中的诗按句切开，找回原句。
    这样用户输入“山雨欲来风满楼”或“山雨欲來風滿樓”都能命中（繁简由数据本身决定，
    这里不做转换；用户一般输入简体，库里是简体，够用）。
    """
    raw = (text or "").strip()
    norm = normalize(raw)
    if len(norm) < 2:
        return {"total": 0, "rows": [], "note": "至少输入 2 个字，结果才不会太多。"}

    df = get_df()
    mask = df["_norm"].str.contains(norm, regex=False)
    hits = []
    poem_level = False

    for row in df[mask].itertuples(index=False):
        body = getattr(row, "正文")
        found = None
        for seg in _split_lines(body):
            if norm in normalize(seg):
                found = seg
                break
        if found:
            hits.append({
                "诗句": found,
                "标题": getattr(row, "标题"),
                "作者": getattr(row, "作者"),
                "正文": body,
                "编号": getattr(row, "编号", ""),
                "诗体": getattr(row, "诗体", ""),
                "字数": int(getattr(row, "字数", 0)),
            })
        elif len(norm) >= 12:
            # 用户可能整首粘贴进来：整首命中，但切不出单句
            poem_level = True
            hits.append({
                "诗句": raw,
                "标题": getattr(row, "标题"),
                "作者": getattr(row, "作者"),
                "正文": body,
                "编号": getattr(row, "编号", ""),
                "诗体": getattr(row, "诗体", ""),
                "字数": int(getattr(row, "字数", 0)),
            })
        if len(hits) >= limit * 4:
            break

    # 去重（同一首诗可能被多句命中，只留第一句）
    seen = set()
    unique = []
    for h in hits:
        key = (h["标题"], h["作者"], h["诗句"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(h)

    if not unique:
        note = (
            "没有在《全唐诗》里找到这一句。可能是记错了字，或这句不在本书收录范围内。"
            "试试只输入其中最有辨识度的 5–7 个字。"
        )
    elif len(unique) > limit:
        note = "找到 %d 处，显示前 %d 处。" % (len(unique), limit)
    else:
        note = "找到 %d 处出处。" % len(unique)
    if poem_level:
        note += "（输入较长，按整首诗匹配。）"
    return {"total": len(unique), "rows": unique[:limit], "note": note}


# ---------------------------------------------------------------------------
# 4. 诗人档案
# ---------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def _poet_matrix():
    """
    所有“存诗足够多”的诗人的字符级 TF-IDF 矩阵。

    只在第一次做“风格最像”时计算（约 2 秒），之后常驻内存。
    """
    from sklearn.feature_extraction.text import TfidfVectorizer

    df = get_df()
    docs = (
        df.loc[~df["是否佚名"]]
        .groupby("作者")["正文"]
        .apply(lambda s: "".join(s))
    )
    docs = docs[docs.str.len() >= 1200]
    if docs.empty:
        return [], None, []
    # 去掉虚词和高频字，再上 TF-IDF。不去掉的话，每个人都是一堆“不/人/一/山/水”，
    # 余弦相似度会全部挤在 0.98 附近，看不出差别。
    cleaned = [
        "".join(ch for ch in text if ch not in STOP_CHARS and "\u4e00" <= ch <= "\u9fff")
        for text in docs.tolist()
    ]
    vec = TfidfVectorizer(
        analyzer="char", max_features=3000, max_df=0.1, min_df=5, sublinear_tf=True
    )
    matrix = vec.fit_transform(cleaned)
    return docs.index.tolist(), matrix, vec.get_feature_names_out().tolist()


def _char_counter(texts):
    counter = Counter()
    for text in texts:
        counter.update(ch for ch in text if ch not in STOP_CHARS and "\u4e00" <= ch <= "\u9fff")
    return counter


def _style_chars(name, topn=8):
    df = get_df()
    sub = df[df["作者"].eq(name)]
    counter = _char_counter(sub["正文"].tolist())
    return [{"字": ch, "次数": int(n)} for ch, n in counter.most_common(topn)]


def _similar_poets(name, topn=5):
    names, matrix, _ = _poet_matrix()
    if matrix is None or name not in names:
        return []
    idx = names.index(name)
    sims = (matrix @ matrix[idx].T).toarray().ravel()
    order = sims.argsort()[::-1]
    out = []
    for i in order:
        if i == idx:
            continue
        out.append({"诗人": names[i], "相似度": round(float(sims[i]), 3)})
        if len(out) >= topn:
            break
    return out


@functools.lru_cache(maxsize=1)
def _edges():
    import network
    return network.build_edges(get_df())


def poet_relations(name, limit=8):
    """某位诗人的赠出、收到关系，各取前 limit 条。"""
    edges, coverage = _edges()
    out = edges[edges["作者"].eq(name)].sort_values("次数", ascending=False).head(limit)
    inn = edges[edges["目标"].eq(name)].sort_values("次数", ascending=False).head(limit)
    return {
        "赠出": [{"对象": r.目标, "次数": int(r.次数)} for r in out.itertuples(index=False)],
        "收到": [{"对象": r.作者, "次数": int(r.次数)} for r in inn.itertuples(index=False)],
        "覆盖率": float(coverage.get("识别覆盖率%", 0)),
    }


def _representative_poems(sub, imagery, n=5):
    """挑“偏爱意象命中最多”的几首，作为这位诗人的意象代表。"""
    if sub.empty:
        return []
    score = sum(sub[name].clip(upper=8) for name in imagery[:2]) if imagery else sub["意象总数"]
    tmp = sub.assign(_score=score)
    tmp = tmp[(tmp["字数"] >= 20) & (tmp["字数"] <= 120)]
    if tmp.empty:
        tmp = sub.assign(_score=score)
    tmp = tmp.sort_values(["_score", "字数"], ascending=[False, True]).head(n)
    return [_row_brief(r) for _, r in tmp.iterrows()]


def poet_profile(name):
    """一位诗人的完整档案。找不到返回 None。"""
    df = get_df()
    sub = df[df["作者"].eq(name)]
    if sub.empty or name == "佚名":
        return None

    counts = _poet_counts()
    total = int(len(sub))
    rank = int((counts > total).sum() + 1)

    imagery_counts = {k: int(sub[k].sum()) for k in IMAGERY}
    top_imagery = sorted(imagery_counts.items(), key=lambda kv: kv[1], reverse=True)
    top_imagery = [(k, v) for k, v in top_imagery if v > 0][:6]

    season_counts = {s: int(sub["季_" + s].sum()) for s in SEASONS}
    genre_counts = {str(k): int(v) for k, v in sub["诗体"].value_counts().items()}

    profile = {
        "姓名": name,
        "存诗量": total,
        "排名": rank,
        "诗人总数": int(counts.size),
        "平均字数": round(float(sub["字数"].mean()), 1),
        "体裁": genre_counts,
        "意象": imagery_counts,
        "偏爱意象": top_imagery,
        "四季": season_counts,
        "特征字": _style_chars(name, 8),
        "风格最像": _similar_poets(name, 5),
        "关系": poet_relations(name, 8),
        "代表诗": _representative_poems(sub, [k for k, _ in top_imagery], 5),
        "名句": _famous_lines(sub, 6),
    }
    return profile


def _famous_lines(sub, n=5):
    """
    没有人工“名篇”标签，这里用两个很朴素的启发式：
    对仗工整、字数 5/7 的句子更可能是佳句；优先选意象密度高的。
    只作为“读一读”的入口，不宣称是学术意义上的名句。
    """
    scored = []
    for row in sub.itertuples(index=False):
        for seg in _split_lines(getattr(row, "正文")):
            if len(seg) in (5, 7) and seg.count("，") == 0:
                scored.append((int(getattr(row, "意象总数", 0)), seg,
                               getattr(row, "标题"), getattr(row, "作者")))
    scored.sort(key=lambda x: (-x[0], len(x[1])))
    out = []
    seen = set()
    seen_titles = set()
    for _, seg, title, author in scored:
        if seg in seen or title in seen_titles:
            continue
        seen.add(seg)
        seen_titles.add(title)
        out.append({"诗句": seg, "标题": title, "作者": author})
        if len(out) >= n:
            break
    return out


# ---------------------------------------------------------------------------
# 5. 比较两位诗人
# ---------------------------------------------------------------------------
def _jaccard(a, b):
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return round(len(sa & sb) / len(sa | sb), 3)


def compare_poets(a, b):
    if a == b:
        return {"error": "请选择两位不同的诗人。"}
    pa, pb = poet_profile(a), poet_profile(b)
    if pa is None or pb is None:
        return {"error": "至少有一位诗人不在收录范围内。"}

    names, matrix, _ = _poet_matrix()
    sim = 0.0
    if matrix is not None and a in names and b in names:
        ia, ib = names.index(a), names.index(b)
        sim = round(float((matrix[ia] @ matrix[ib].T).toarray().ravel()[0]), 3)

    top_a = [k for k, _ in pa["偏爱意象"][:4]]
    top_b = [k for k, _ in pb["偏爱意象"][:4]]
    chars_a = [x["字"] for x in pa["特征字"][:8]]
    chars_b = [x["字"] for x in pb["特征字"][:8]]

    if sim >= 0.5:
        level = "风格相当接近"
    elif sim >= 0.3:
        level = "风格有一定交集"
    else:
        level = "风格差异明显"

    conclusion = (
        "%s 与 %s 的字符级 TF-IDF 余弦相似度为 %.3f，%s。"
        "%s 偏爱 %s；%s 偏爱 %s。两人前 8 个特征字重合 %d 个（Jaccard %.2f）。"
        % (
            a, b, sim, level,
            a, "、".join(top_a) or "（不明显）",
            b, "、".join(top_b) or "（不明显）",
            len(set(chars_a) & set(chars_b)), _jaccard(chars_a, chars_b),
        )
    )

    return {
        "a": pa, "b": pb,
        "相似度": sim,
        "结论": conclusion,
        "共同意象": [k for k in IMAGERY if k in top_a and k in top_b],
    }


# ---------------------------------------------------------------------------
# 6. 赠答关系
# ---------------------------------------------------------------------------
def top_relations(name=None, limit=15):
    edges, coverage = _edges()
    if name:
        sub = edges[(edges["作者"].eq(name)) | (edges["目标"].eq(name))]
        sub = sub.sort_values("次数", ascending=False).head(limit)
        rows = [
            {"发起": r.作者, "对象": r.目标, "次数": int(r.次数),
             "方向": "赠出" if r.作者 == name else "收到"}
            for r in sub.itertuples(index=False)
        ]
    else:
        sub = edges.head(limit)
        rows = [{"发起": r.作者, "对象": r.目标, "次数": int(r.次数), "方向": ""}
                for r in sub.itertuples(index=False)]
    return {"rows": rows, "覆盖率": float(coverage.get("识别覆盖率%", 0)),
            "识别诗数": int(coverage.get("识别出赠答对象的诗", 0)),
            "关系条数": int(coverage.get("关系条数(去重)", 0))}


def relation_poems(a, b):
    """找出 a 写给 b 的所有诗（按诗题里的赠答对象判断）。"""
    import network

    df = get_df()
    poet_set = network.build_poet_set(df)
    sub = df[df["作者"].eq(a)]
    targets = sub["标题"].map(lambda t: network.extract_target(t, poet_set))
    hit = sub[targets.eq(b)]
    return [_row_brief(r) for _, r in hit.iterrows()]


# ---------------------------------------------------------------------------
# 7. 飞花令
# ---------------------------------------------------------------------------
class FeihuaGame:
    """
    飞花令接龙（教学 / 陪练）。

    规则：给定一个关键字，双方轮流说一句含这个字的诗，不能重复。
    电脑只从《全唐诗》里选，因此它说的每句都有出处；玩家说的句子也必须在库里，
    否则会提示“库里没有这一句”。GUI 把电脑当陪练、不计分，只记录玩家连句数。
    """

    def __init__(self, keyword):
        self.keyword = (keyword or "").strip()
        if not self.keyword:
            raise ValueError("关键字不能为空。")
        self.used = set()
        self.player_score = 0
        self.computer_score = 0
        self.pool = []
        self.by_norm = {}
        self._build_pool()

    def _build_pool(self):
        df = get_df()
        sub = df[df["正文"].str.contains(self.keyword, regex=False)]
        for row in sub.itertuples(index=False):
            for seg in _split_lines(getattr(row, "正文")):
                if self.keyword not in seg:
                    continue
                if not (4 <= len(seg) <= 24):
                    continue
                norm = normalize(seg)
                if not norm or norm in self.by_norm:
                    continue
                item = {
                    "line": seg,
                    "norm": norm,
                    "title": getattr(row, "标题"),
                    "author": getattr(row, "作者"),
                }
                self.by_norm[norm] = item
                self.pool.append(item)
        # 机器优先从“存诗量前 200”的诗人里选，句子更常见，玩起来不至于太偏
        famous = set(_poet_counts().head(200).index)
        self.famous = [x for x in self.pool if x["author"] in famous]

    @property
    def remaining(self):
        return len(self.pool) - len(self.used)

    def player_submit(self, text):
        norm = normalize(text)
        if self.keyword not in norm:
            return False, "这一句里没有「%s」。" % self.keyword
        if norm in self.used:
            return False, "这一句已经说过了，换一句。"
        item = self.by_norm.get(norm)
        if item is None:
            return False, "《全唐诗》里没有收录这一句，或者它不是含「%s」的诗句。" % self.keyword
        self.used.add(norm)
        self.player_score += 1
        return True, item

    def computer_move(self):
        choices = [x for x in self.famous if x["norm"] not in self.used]
        if not choices:
            choices = [x for x in self.pool if x["norm"] not in self.used]
        if not choices:
            return None
        item = random.choice(choices)
        self.used.add(item["norm"])
        self.computer_score += 1
        return item


# ---------------------------------------------------------------------------
# 8. 导出 & 展示辅助
# ---------------------------------------------------------------------------
def format_poem(text, width=28):
    """把一整段诗按句号/问号/叹号拆行，太长的再按字数折行，方便 Text 控件显示。"""
    text = (text or "").strip()
    if not text:
        return ""
    text = re.sub(r"([。！？；])", r"\1\n", text)
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        while len(line) > width:
            out.append(line[:width])
            line = line[width:]
        out.append(line)
    return "\n".join(out)


def export_rows_csv(rows, path):
    if not rows:
        raise ValueError("没有可导出的结果。")
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")
    return path


def profile_markdown(p):
    """把诗人档案导出成一篇可以交作业/发公众号的 Markdown 小传。"""
    if not p:
        raise ValueError("没有档案可导出。")
    lines = [
        "# %s：唐诗里的一个人" % p["姓名"],
        "",
        "> 由「全唐诗查询台」自动生成，数据来自《全唐诗》57,598 首。",
        "",
        "## 一、基本盘",
        "",
        "| 指标 | 数值 |",
        "| --- | --- |",
        "| 存诗量 | %d 首 |" % p["存诗量"],
        "| 存诗量排名 | 第 %d / %d 位 |" % (p["排名"], p["诗人总数"]),
        "| 平均每首字数 | %.1f 字 |" % p["平均字数"],
        "",
        "体裁分布：" + "、".join("%s %d 首" % (k, v) for k, v in p["体裁"].items()),
        "",
        "## 二、他/她偏爱什么",
        "",
        "| 意象 | 出现次数 |",
        "| --- | --- |",
    ]
    for k, v in p["偏爱意象"]:
        lines.append("| %s | %d |" % (k, v))
    lines += [
        "",
        "特征字（去掉高频虚词后）：" + "、".join(
            "%s（%d）" % (x["字"], x["次数"]) for x in p["特征字"]
        ),
        "",
        "## 三、和谁来往",
        "",
    ]
    out_rel = p["关系"]["赠出"]
    in_rel = p["关系"]["收到"]
    lines.append("赠出：" + ("、".join("%s（%d 首）" % (x["对象"], x["次数"]) for x in out_rel) or "无"))
    lines.append("")
    lines.append("收到：" + ("、".join("%s（%d 首）" % (x["对象"], x["次数"]) for x in in_rel) or "无"))
    lines += ["", "## 四、风格最像的诗人", ""]
    for x in p["风格最像"]:
        lines.append("- %s（相似度 %.3f）" % (x["诗人"], x["相似度"]))
    lines += ["", "## 五、读几首", ""]
    for poem in p["代表诗"]:
        lines += ["### %s" % poem["标题"], "", "作者：%s" % poem["作者"], "", format_poem(poem["正文"]), ""]
    return "\n".join(lines)


def corpus_summary():
    """“关于”页用的全局统计。"""
    df = get_df()
    counts = _poet_counts()
    imagery = {k: int(df[k].sum()) for k in IMAGERY}
    seasons = {s: int(df["季_" + s].sum()) for s in SEASONS}
    return {
        "stats": corpus_stats(),
        "top_poets": [{"诗人": k, "存诗": int(v)} for k, v in counts.head(10).items()],
        "意象": imagery,
        "四季": seasons,
        "体裁": {str(k): int(v) for k, v in df["诗体"].value_counts().items()},
    }
