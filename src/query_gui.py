# -*- coding: utf-8 -*-
"""
query_gui.py  ——  全唐诗查询台（图形界面）

只用标准库 tkinter，不额外装 PyQt / 不联网。
界面分七页：查诗、查句、查人、比人、关系、飞花令、关于。

运行：
    python query_gui.py
"""

import math
import os
import random
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import query_engine as q

# ---------------------------------------------------------------------------
# 配色 / 字体：宣纸、墨、朱砂、金
# ---------------------------------------------------------------------------
BG = "#f3efe6"
CARD = "#fffdf7"
PAPER = "#fbf6ea"
INK = "#26221c"
MUTED = "#7a7063"
BORDER = "#e2d8c6"
ACCENT = "#a33a2a"
ACCENT_DARK = "#82291d"
GOLD = "#b08a3e"
GREEN = "#3f6b4f"
SIDEBAR = "#24211d"
SIDEBAR_HOVER = "#302b25"
SIDEBAR_ACTIVE = "#3a332b"

FEIHUA_LIMIT = 60  # 飞花令每回合秒数

FONT_UI = "Microsoft YaHei UI"
FONT_KAI = "KaiTi"
F_TITLE = (FONT_KAI, 24, "bold")
F_H1 = (FONT_UI, 15, "bold")
F_H2 = (FONT_UI, 11, "bold")
F_BODY = (FONT_UI, 10)
F_SMALL = (FONT_UI, 9)
F_TINY = (FONT_UI, 8)
F_POEM = (FONT_KAI, 16)
F_NUM = (FONT_UI, 20, "bold")

PAGE_META = {
    "search": ("查诗", "按关键词、诗人、意象、季节、体裁组合筛选"),
    "line": ("查句", "记得一句，忘了出处？让全唐诗替你找"),
    "profile": ("查人", "一位诗人的存诗、意象、用字与诗友圈"),
    "compare": ("比人", "两位诗人并排看，风格差在哪里"),
    "relations": ("关系", "从诗题里抽出“赠、寄、送、酬”的对象"),
    "feihua": ("飞花令", "电脑当陪练，看你能接多少句"),
    "about": ("关于", "数据、方法与项目结构"),
}


def fmt_int(n):
    return "{:,}".format(int(n))


def draw_hbars(canvas, items, color=ACCENT, max_value=None, label_w=54):
    """在 Canvas 上画横向条形图。items = [(标签, 数值), ...]"""
    canvas.delete("all")
    w = max(canvas.winfo_width(), 240)
    h = max(canvas.winfo_height(), 120)
    n = max(len(items), 1)
    top, bottom = 8, 8
    row_h = (h - top - bottom) / n
    maxv = max_value or max([v for _, v in items] or [1]) or 1
    for i, (name, val) in enumerate(items):
        cy = top + row_h * (i + 0.5)
        canvas.create_text(4, cy, text=name, anchor="w",
                           font=(FONT_UI, 9), fill=INK)
        x0, x1 = label_w, w - 42
        canvas.create_rectangle(x0, cy - 6, x1, cy + 6, fill="#efe6d5", outline="")
        bw = (x1 - x0) * float(val) / maxv
        if bw > 0:
            canvas.create_rectangle(x0, cy - 6, x0 + bw, cy + 6, fill=color, outline="")
        canvas.create_text(w - 6, cy, text=fmt_int(val) if float(val).is_integer() else "%.1f" % val,
                           anchor="e", font=(FONT_UI, 8), fill=MUTED)


def draw_grouped_bars(canvas, labels, a_vals, b_vals, a_name, b_name):
    """两位诗人、十个意象的分组横条。数值已经归一化成“每百首次数”。"""
    canvas.delete("all")
    w = max(canvas.winfo_width(), 360)
    h = max(canvas.winfo_height(), 220)
    top, bottom, left, right = 30, 10, 44, 46
    n = max(len(labels), 1)
    row_h = (h - top - bottom) / n
    maxv = max(a_vals + b_vals + [1])
    # 图例
    canvas.create_rectangle(w - 150, 8, w - 138, 18, fill=ACCENT, outline="")
    canvas.create_text(w - 132, 13, text=a_name, anchor="w", font=(FONT_UI, 8), fill=INK)
    canvas.create_rectangle(w - 70, 8, w - 58, 18, fill=GOLD, outline="")
    canvas.create_text(w - 52, 13, text=b_name, anchor="w", font=(FONT_UI, 8), fill=INK)
    for i, lab in enumerate(labels):
        cy = top + row_h * (i + 0.5)
        canvas.create_text(4, cy, text=lab, anchor="w", font=(FONT_UI, 9), fill=INK)
        x0, x1 = left, w - right
        canvas.create_rectangle(x0, cy - 8, x1, cy + 8, fill="#f6efe1", outline="")
        for val, color, dy in ((a_vals[i], ACCENT, -4), (b_vals[i], GOLD, 2)):
            bw = (x1 - x0) * float(val) / maxv
            if bw > 0:
                canvas.create_rectangle(x0, cy + dy, x0 + bw, cy + dy + 5, fill=color, outline="")
        canvas.create_text(w - 4, cy, text="%.1f / %.1f" % (a_vals[i], b_vals[i]),
                           anchor="e", font=(FONT_UI, 7), fill=MUTED)


# ---------------------------------------------------------------------------
# 诗词详情弹窗
# ---------------------------------------------------------------------------
class PoemDialog(tk.Toplevel):
    def __init__(self, master, row, on_poet=None):
        super().__init__(master)
        self.row = row
        self.on_poet = on_poet
        self.title(row.get("标题", "诗词详情"))
        self.configure(bg=PAPER)
        self.geometry("760x640")
        self.minsize(560, 460)
        self.transient(master)
        self.grab_set()

        header = tk.Frame(self, bg=PAPER)
        header.pack(fill="x", padx=28, pady=(22, 6))
        tk.Label(header, text=row.get("标题", ""), font=(FONT_KAI, 22, "bold"),
                 bg=PAPER, fg=INK, wraplength=600, justify="left", anchor="w").pack(
            side="left", fill="x", expand=True)
        seal = tk.Canvas(header, width=44, height=44, bg=PAPER, highlightthickness=0)
        seal.pack(side="right", anchor="n")
        seal.create_rectangle(2, 2, 42, 42, fill=ACCENT, outline="")
        seal.create_text(22, 22, text="唐", fill="#fff6e6", font=(FONT_KAI, 18, "bold"))

        meta = "  ·  ".join(x for x in [
            row.get("作者", ""), row.get("诗体", ""),
            "%d 字" % int(row.get("字数", 0)) if row.get("字数") else "",
            row.get("编号", ""),
        ] if x)
        tk.Label(self, text=meta, font=F_SMALL, bg=PAPER, fg=MUTED, anchor="w").pack(
            fill="x", padx=30)
        if row.get("意象"):
            tk.Label(self, text="意象：" + row["意象"], font=F_SMALL, bg=PAPER, fg=GOLD,
                     anchor="w").pack(fill="x", padx=30, pady=(2, 0))

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x", padx=28, pady=10)

        body = tk.Frame(self, bg=PAPER)
        body.pack(fill="both", expand=True, padx=24)
        text = tk.Text(body, bg=PAPER, fg=INK, relief="flat", bd=0,
                       font=F_POEM, wrap="char", padx=6, pady=4,
                       spacing1=5, spacing3=5, insertwidth=0)
        vs = ttk.Scrollbar(body, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=vs.set)
        text.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        text.insert("1.0", q.format_poem(row.get("正文", ""), width=26))
        text.configure(state="disabled")

        footer = tk.Frame(self, bg=PAPER)
        footer.pack(fill="x", padx=28, pady=14)
        self._btn(footer, "复制全文", self._copy, accent=False).pack(side="left")
        if on_poet:
            self._btn(footer, "看这位诗人", self._goto_poet, accent=True).pack(side="left", padx=8)
        self._btn(footer, "关闭", self.destroy, accent=False).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())
        self._center(master)

    def _btn(self, parent, text, command, accent=False):
        bg = ACCENT if accent else "#efe4d1"
        fg = "#fff8ee" if accent else INK
        active = ACCENT_DARK if accent else "#e3d5bd"
        return tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                         activebackground=active, activeforeground=fg, relief="flat",
                         bd=0, padx=16, pady=6, cursor="hand2",
                         font=(FONT_UI, 9, "bold"))

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append("%s\n%s\n\n%s" % (
            self.row.get("标题", ""), self.row.get("作者", ""), self.row.get("正文", "")))
        self.master.set_status("已复制到剪贴板", "ok")

    def _goto_poet(self):
        name = self.row.get("作者", "")
        self.destroy()
        if self.on_poet and name:
            self.on_poet(name)

    def _center(self, master):
        self.update_idletasks()
        w, h = 760, 640
        x = master.winfo_rootx() + (master.winfo_width() - w) // 2
        y = master.winfo_rooty() + (master.winfo_height() - h) // 3
        self.geometry("%dx%d+%d+%d" % (w, h, max(x, 0), max(y, 0)))


# ---------------------------------------------------------------------------
# 主窗口
# ---------------------------------------------------------------------------
class QueryApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("全唐诗查询台 · 57,598 首")
        self.configure(bg=BG)
        self.geometry("1240x800")
        self.minsize(1080, 680)
        self.ready = False
        self.all_poets = []
        self.current_page = "search"
        self.search_rows = []
        self.search_total = 0
        self.search_offset = 0
        self.search_filters = {}
        self.line_rows = []
        self.current_profile = None
        self.compare_done = False
        self.compare_data = None
        self.rel_loaded = False
        self.game = None
        self.game_over = True
        self._warmup_msg = None
        self.feihua_turn = "player"
        self.feihua_seconds = FEIHUA_LIMIT
        self.feihua_best = 0
        self.timer_id = None
        self.famous_lines = [
            "山雨欲来风满楼", "春江潮水连海平", "海上生明月", "大漠孤烟直",
            "无边落木萧萧下", "同是天涯沦落人", "安能摧眉折腰事权贵",
            "黄河远上白云间", "举头望山月", "停车坐爱枫林晚",
        ]

        self._build_styles()
        self._build_layout()
        self._build_pages()
        self.show_page("search")
        self.bind("<Control-Key-1>", lambda e: self.show_page("search"))
        self.bind("<Control-Key-2>", lambda e: self.show_page("line"))
        self.bind("<Control-Key-3>", lambda e: self.show_page("profile"))
        self.bind("<Control-Key-4>", lambda e: self.show_page("compare"))
        self.bind("<Control-Key-5>", lambda e: self.show_page("relations"))
        self.bind("<Control-Key-6>", lambda e: self.show_page("feihua"))
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(80, self._load_data)

    # ------------------------------------------------------------------
    # 样式与整体布局
    # ------------------------------------------------------------------
    def _build_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TCombobox", fieldbackground="#fffdf8", background="#fffdf8",
                        foreground=INK, bordercolor=BORDER, lightcolor=BORDER,
                        darkcolor=BORDER, padding=4)
        style.map("TCombobox",
                  fieldbackground=[("readonly", "#fffdf8"), ("focus", "#fffdf8")],
                  selectbackground=[("readonly", "#fffdf8")],
                  selectforeground=[("readonly", INK)])
        style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=INK,
                        rowheight=30, font=F_BODY, borderwidth=0)
        style.configure("Treeview.Heading", background="#efe6d6", foreground="#5d5345",
                        font=(FONT_UI, 9, "bold"), relief="flat", padding=(6, 8))
        style.map("Treeview.Heading", background=[("active", "#e7dbc6")])
        style.map("Treeview", background=[("selected", "#ecd9bd")],
                  foreground=[("selected", INK)])
        style.configure("Vertical.TScrollbar", background="#d9cfbd", troughcolor=BG,
                        bordercolor=BG, arrowcolor=MUTED, relief="flat")
        style.configure("Horizontal.TScrollbar", background="#d9cfbd", troughcolor=BG,
                        bordercolor=BG, arrowcolor=MUTED, relief="flat")

    def _build_layout(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self.sidebar = tk.Frame(self, bg=SIDEBAR, width=214)
        self.sidebar.grid(row=0, column=0, sticky="ns")
        self.sidebar.grid_propagate(False)
        self._build_sidebar()

        self.main = tk.Frame(self, bg=BG)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_rowconfigure(1, weight=1)
        self.main.grid_columnconfigure(0, weight=1)

        self.header = tk.Frame(self.main, bg=BG)
        self.header.grid(row=0, column=0, sticky="ew", padx=28, pady=(20, 8))
        self.header.grid_columnconfigure(0, weight=1)
        left = tk.Frame(self.header, bg=BG)
        left.grid(row=0, column=0, sticky="w")
        tk.Frame(left, bg=ACCENT, width=4, height=46).pack(side="left", padx=(0, 12))
        titles = tk.Frame(left, bg=BG)
        titles.pack(side="left")
        self.page_title = tk.Label(titles, text="查诗", font=F_TITLE, bg=BG, fg=INK, anchor="w")
        self.page_title.pack(anchor="w")
        self.page_sub = tk.Label(titles, text="", font=F_SMALL, bg=BG, fg=MUTED, anchor="w")
        self.page_sub.pack(anchor="w")
        self.header_right = tk.Label(self.header, text="唐 · 618—907", font=(FONT_KAI, 12),
                                     bg=BG, fg=GOLD)
        self.header_right.grid(row=0, column=1, sticky="e")

        self.page_container = tk.Frame(self.main, bg=BG)
        self.page_container.grid(row=1, column=0, sticky="nsew")
        self.page_container.grid_rowconfigure(0, weight=1)
        self.page_container.grid_columnconfigure(0, weight=1)

        status = tk.Frame(self.main, bg="#e9e0d0", height=30)
        status.grid(row=2, column=0, sticky="ew")
        status.grid_propagate(False)
        self.status_var = tk.StringVar(value="正在启动…")
        self.status_label = tk.Label(status, textvariable=self.status_var, font=F_SMALL,
                                     bg="#e9e0d0", fg=MUTED, anchor="w")
        self.status_label.pack(side="left", padx=28)
        tk.Label(status, text="双击表格行看全文  ·  Ctrl+1~6 切页", font=F_TINY,
                 bg="#e9e0d0", fg="#948875").pack(side="right", padx=24)

    def _build_sidebar(self):
        brand = tk.Frame(self.sidebar, bg=SIDEBAR)
        brand.pack(fill="x", padx=24, pady=(30, 4))
        tk.Label(brand, text="全 唐 诗", font=(FONT_KAI, 25, "bold"), bg=SIDEBAR,
                 fg="#f4ebda", anchor="w").pack(anchor="w")
        tk.Label(brand, text="查 询 台", font=(FONT_UI, 9), bg=SIDEBAR,
                 fg="#b8ab95", anchor="w").pack(anchor="w", pady=(2, 0))
        tk.Frame(self.sidebar, bg="#4a4137", height=1).pack(fill="x", padx=24, pady=(16, 12))
        self.corpus_label = tk.Label(self.sidebar, text="载入中…", font=F_TINY, bg=SIDEBAR,
                                     fg="#8f8577", anchor="w", justify="left")
        self.corpus_label.pack(fill="x", padx=24, pady=(0, 14))

        self.nav = {}
        items = [
            ("search", "查诗", "筛选 57,598 首"),
            ("line", "查句", "一句找回全诗"),
            ("profile", "查人", "诗人档案"),
            ("compare", "比人", "两位诗人对照"),
            ("relations", "关系", "赠答网络"),
            ("feihua", "飞花令", "记忆陪练"),
        ]
        for key, label, desc in items:
            frame = tk.Frame(self.sidebar, bg=SIDEBAR, cursor="hand2")
            frame.pack(fill="x", padx=10, pady=1)
            bar = tk.Frame(frame, bg=SIDEBAR, width=3)
            bar.pack(side="left", fill="y")
            inner = tk.Frame(frame, bg=SIDEBAR)
            inner.pack(side="left", fill="x", expand=True, padx=(12, 0), pady=7)
            lab = tk.Label(inner, text=label, font=(FONT_UI, 11), bg=SIDEBAR,
                           fg="#d9d0c1", anchor="w")
            lab.pack(fill="x")
            sub = tk.Label(inner, text=desc, font=F_TINY, bg=SIDEBAR,
                           fg="#8f8577", anchor="w")
            sub.pack(fill="x")
            for widget in (frame, inner, lab, sub):
                widget.bind("<Button-1>", lambda e, k=key: self.show_page(k))
                widget.bind("<Enter>", lambda e, k=key: self._paint_nav(k, hover=True))
                widget.bind("<Leave>", lambda e, k=key: self._paint_nav(k, hover=False))
            self.nav[key] = {"frame": frame, "bar": bar, "inner": inner,
                             "label": lab, "sub": sub}

        bottom = tk.Frame(self.sidebar, bg=SIDEBAR)
        bottom.pack(side="bottom", fill="x", padx=24, pady=18)
        about = tk.Label(bottom, text="关于这个查询台  →", font=F_TINY, bg=SIDEBAR,
                         fg="#b8ab95", anchor="w", cursor="hand2")
        about.pack(anchor="w")
        about.bind("<Button-1>", lambda e: self.show_page("about"))
        tk.Label(bottom, text="数据：全唐诗 · 本地离线", font=F_TINY, bg=SIDEBAR,
                 fg="#6f6659", anchor="w").pack(anchor="w", pady=(8, 0))
        tk.Label(bottom, text="v1.0  ·  Python / tkinter", font=F_TINY, bg=SIDEBAR,
                 fg="#6f6659", anchor="w").pack(anchor="w")

    def _paint_nav(self, key, hover=False):
        item = self.nav.get(key)
        if not item:
            return
        active = (key == self.current_page)
        if active:
            bg, fg, subfg = SIDEBAR_ACTIVE, "#fff8ea", "#cdbb9d"
        elif hover:
            bg, fg, subfg = SIDEBAR_HOVER, "#fff8ea", "#a99c88"
        else:
            bg, fg, subfg = SIDEBAR, "#d9d0c1", "#8f8577"
        item["frame"].configure(bg=bg)
        item["inner"].configure(bg=bg)
        item["label"].configure(bg=bg, fg=fg)
        item["sub"].configure(bg=bg, fg=subfg)
        item["bar"].configure(bg=ACCENT if active else bg)

    def show_page(self, key):
        if key not in self.pages:
            return
        self.current_page = key
        self.pages[key].tkraise()
        title, sub = PAGE_META[key]
        self.page_title.configure(text=title)
        self.page_sub.configure(text=sub)
        for k in self.nav:
            self._paint_nav(k)
        if key == "profile" and self.ready and self.current_profile is None:
            self.after(20, self._load_profile)
        elif key == "compare" and self.ready and not self.compare_done:
            self.after(20, self._do_compare)
        elif key == "relations" and self.ready and not self.rel_loaded:
            self.after(20, self._load_relations)
        elif key == "about" and self.ready and not getattr(self, "about_filled", False):
            self.after(20, self._fill_about)

    # ------------------------------------------------------------------
    # 小部件工具箱
    # ------------------------------------------------------------------
    def _card(self, parent):
        return tk.Frame(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1, bd=0)

    def _btn(self, parent, text, command, kind="ghost", width=None):
        if kind == "accent":
            bg, fg, active = ACCENT, "#fff8ee", ACCENT_DARK
        elif kind == "dark":
            bg, fg, active = SIDEBAR, "#f4ebda", SIDEBAR_HOVER
        else:
            bg, fg, active = "#efe4d1", INK, "#e2d4bb"
        b = tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                      activebackground=active, activeforeground=fg, relief="flat",
                      bd=0, padx=15, pady=6, cursor="hand2",
                      font=(FONT_UI, 9, "bold"), width=width)
        b.bind("<Enter>", lambda e: b.configure(bg=active))
        b.bind("<Leave>", lambda e: b.configure(bg=bg))
        return b

    def _entry(self, parent, textvariable=None, width=24, font=F_BODY):
        return tk.Entry(parent, textvariable=textvariable, width=width, font=font,
                        bg="#fffdf8", fg=INK, relief="flat", bd=0,
                        highlightthickness=1, highlightbackground=BORDER,
                        highlightcolor=ACCENT, insertbackground=ACCENT)

    def _label(self, parent, text, font=F_SMALL, fg=MUTED, bg=CARD, **kw):
        return tk.Label(parent, text=text, font=font, fg=fg, bg=bg, **kw)

    def _tree(self, parent, columns, widths, anchors=None, height=10):
        frame = tk.Frame(parent, bg=CARD)
        tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings",
                            height=height, selectmode="browse")
        for i, (key, title) in enumerate(columns):
            tree.heading(key, text=title)
            tree.column(key, width=widths[i], anchor=(anchors[i] if anchors else "w"),
                        stretch=(i == 0))
        vs = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vs.set)
        tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        tree.tag_configure("odd", background="#fbf7ee")
        tree.tag_configure("even", background=CARD)
        return frame, tree

    # ------------------------------------------------------------------
    # 七个页面
    # ------------------------------------------------------------------
    def _build_pages(self):
        self.pages = {}
        for key, builder in [
            ("search", self._page_search),
            ("line", self._page_line),
            ("profile", self._page_profile),
            ("compare", self._page_compare),
            ("relations", self._page_relations),
            ("feihua", self._page_feihua),
            ("about", self._page_about),
        ]:
            page = tk.Frame(self.page_container, bg=BG)
            page.grid(row=0, column=0, sticky="nsew")
            builder(page)
            self.pages[key] = page

    # ------------------------------ 查诗 ------------------------------
    def _page_search(self, page):
        page.grid_rowconfigure(1, weight=1)
        page.grid_columnconfigure(0, weight=1)

        filt = self._card(page)
        filt.grid(row=0, column=0, sticky="ew", padx=28, pady=(2, 12))
        inner = tk.Frame(filt, bg=CARD)
        inner.pack(fill="x", padx=16, pady=12)

        row1 = tk.Frame(inner, bg=CARD)
        row1.pack(fill="x")
        self._label(row1, "关键词", font=(FONT_UI, 9, "bold"), fg=INK).pack(side="left")
        self.search_kw = tk.StringVar()
        e = self._entry(row1, self.search_kw, width=22)
        e.pack(side="left", padx=(6, 16), ipady=4)
        e.bind("<Return>", lambda ev: self._run_search())
        self.search_entry = e

        self._label(row1, "诗人", font=(FONT_UI, 9, "bold"), fg=INK).pack(side="left")
        self.search_poet = tk.StringVar(value=q.ALL)
        cb = ttk.Combobox(row1, textvariable=self.search_poet, width=12, state="normal",
                          font=F_BODY)
        cb.pack(side="left", padx=(6, 16))
        self.search_poet_cb = cb

        self._label(row1, "体裁", font=(FONT_UI, 9, "bold"), fg=INK).pack(side="left")
        self.search_genre = tk.StringVar(value=q.ALL)
        gb = ttk.Combobox(row1, textvariable=self.search_genre, width=9, state="readonly",
                          font=F_BODY)
        gb.pack(side="left", padx=(6, 16))
        self.search_genre_cb = gb

        self._label(row1, "季节", font=(FONT_UI, 9, "bold"), fg=INK).pack(side="left")
        self.search_season = tk.StringVar(value=q.ALL)
        sb = ttk.Combobox(row1, textvariable=self.search_season, width=6, state="readonly",
                          font=F_BODY, values=[q.ALL] + q.SEASONS)
        sb.pack(side="left", padx=(6, 16))

        self._btn(row1, "查询", self._run_search, "accent").pack(side="right", padx=(8, 0))
        self._btn(row1, "重置", self._reset_search).pack(side="right")
        self._btn(row1, "导出结果", self._export_search).pack(side="right", padx=(0, 8))

        row2 = tk.Frame(inner, bg=CARD)
        row2.pack(fill="x", pady=(10, 0))
        self._label(row2, "意象", font=(FONT_UI, 9, "bold"), fg=INK).pack(side="left")
        self.search_imagery = {}
        for name in q.IMAGERY:
            var = tk.BooleanVar()
            self.search_imagery[name] = var
            tk.Checkbutton(row2, text=name, variable=var, font=F_SMALL, bg=CARD,
                           fg=INK, activebackground=CARD, selectcolor="#fffdf8",
                           cursor="hand2", bd=0).pack(side="left", padx=(5, 0))
        self._label(row2, "（可多选，结果是“同时含有”）", font=F_TINY, fg="#a09480").pack(
            side="left", padx=(10, 0))

        res = self._card(page)
        res.grid(row=1, column=0, sticky="nsew", padx=28, pady=(0, 16))
        res.grid_rowconfigure(1, weight=1)
        res.grid_columnconfigure(0, weight=1)

        head = tk.Frame(res, bg=CARD)
        head.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 6))
        head.grid_columnconfigure(1, weight=1)
        self.search_count = tk.Label(head, text="共 0 首", font=F_H1, bg=CARD, fg=INK)
        self.search_count.grid(row=0, column=0, sticky="w")
        self.search_note = tk.Label(head, text="", font=F_TINY, bg=CARD, fg=MUTED, anchor="e")
        self.search_note.grid(row=0, column=1, sticky="e")

        tree_frame, self.search_tree = self._tree(
            res,
            [("标题", "标题"), ("作者", "作者"), ("体裁", "体裁"),
             ("字数", "字数"), ("意象", "意象")],
            [330, 110, 70, 55, 240],
            ["w", "w", "center", "center", "w"],
            height=12,
        )
        tree_frame.grid(row=1, column=0, sticky="nsew", padx=16)
        self.search_tree.bind("<Double-1>", lambda e: self._open_search_poem())
        self.search_tree.bind("<Return>", lambda e: self._open_search_poem())

        pager = tk.Frame(res, bg=CARD)
        pager.grid(row=2, column=0, sticky="ew", padx=16, pady=8)
        self.search_page_label = tk.Label(pager, text="", font=F_TINY, bg=CARD, fg=MUTED)
        self.search_page_label.pack(side="left")
        self.search_next_btn = self._btn(pager, "下一页 →", lambda: self._search_page_move(1))
        self.search_next_btn.pack(side="right")
        self.search_prev_btn = self._btn(pager, "← 上一页", lambda: self._search_page_move(-1))
        self.search_prev_btn.pack(side="right", padx=(0, 8))

    def _has_search_filters(self):
        f = self.search_filters
        return bool(f["keyword"] or f["poet"] != q.ALL or f["imagery"]
                    or f["season"] != q.ALL or f["genre"] != q.ALL)

    def _show_search_placeholder(self, note="输入关键词，或选择诗人、意象、季节、体裁，再点“查询”。"):
        self.search_filters = {}
        self.search_rows = []
        self.search_total = 0
        tree = self.search_tree
        tree.delete(*tree.get_children())
        self.search_count.configure(text="尚未查询")
        self.search_note.configure(text=note)
        self.search_page_label.configure(text="")
        self.search_prev_btn.configure(state="disabled")
        self.search_next_btn.configure(state="disabled")
        self.set_status("就绪 · 输入条件后开始查询", "info")

    def _run_search(self):
        if not self.ready:
            self.set_status("数据还在载入，稍等一下…", "warn")
            return
        self.search_filters = {
            "keyword": self.search_kw.get().strip(),
            "poet": self.search_poet.get().strip() or q.ALL,
            "imagery": [k for k, v in self.search_imagery.items() if v.get()],
            "season": self.search_season.get(),
            "genre": self.search_genre.get(),
        }
        if not self._has_search_filters():
            self._show_search_placeholder("还没有查询。先输入关键词，或勾选至少一个条件。")
            return
        self.search_offset = 0
        self._load_search_page()

    def _load_search_page(self):
        self.set_status("正在查询…")
        self.update_idletasks()
        try:
            res = q.search_poems(limit=100, offset=self.search_offset, **self.search_filters)
        except Exception as exc:
            self.set_status("查询出错：%s" % exc, "error")
            return
        self.search_rows = res["rows"]
        self.search_total = res["total"]
        tree = self.search_tree
        tree.delete(*tree.get_children())
        for i, row in enumerate(self.search_rows):
            tree.insert("", "end", iid=str(i), tags=("odd" if i % 2 else "even",),
                        values=(row["标题"], row["作者"], row["诗体"],
                                row["字数"], row["意象"]))
        self.search_count.configure(text="共 %s 首" % fmt_int(self.search_total))
        self.search_note.configure(text=res["note"])
        pages = max(1, math.ceil(self.search_total / 100))
        cur = self.search_offset // 100 + 1
        self.search_page_label.configure(
            text="第 %d / %d 页  ·  每页 100 条  ·  双击看全文" % (cur, pages))
        self.search_prev_btn.configure(state="normal" if cur > 1 else "disabled")
        self.search_next_btn.configure(state="normal" if cur < pages else "disabled")
        self.set_status("查询完成，共 %s 首" % fmt_int(self.search_total), "ok")

    def _search_page_move(self, delta):
        if not self.ready or not self.search_filters:
            return
        new_offset = self.search_offset + delta * 100
        if new_offset < 0 or new_offset >= self.search_total:
            return
        self.search_offset = new_offset
        self._load_search_page()

    def _reset_search(self):
        self.search_kw.set("")
        self.search_poet.set(q.ALL)
        self.search_genre.set(q.ALL)
        self.search_season.set(q.ALL)
        for v in self.search_imagery.values():
            v.set(False)
        self._show_search_placeholder()

    def _open_search_poem(self):
        sel = self.search_tree.selection()
        if not sel:
            return
        row = self.search_rows[int(sel[0])]
        PoemDialog(self, row, on_poet=self._open_poet_from_dialog)

    def _export_search(self):
        if not self.search_rows:
            messagebox.showinfo("导出", "当前没有结果可导出。")
            return
        path = filedialog.asksaveasfilename(
            title="导出查询结果", defaultextension=".csv",
            filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")],
            initialfile="唐诗查询结果.csv")
        if not path:
            return
        try:
            q.export_rows_csv(self.search_rows, path)
            self.set_status("已导出：%s" % os.path.basename(path), "ok")
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc))

    # ------------------------------ 查句 ------------------------------
    def _page_line(self, page):
        page.grid_rowconfigure(1, weight=1)
        page.grid_columnconfigure(0, weight=1)

        top = self._card(page)
        top.grid(row=0, column=0, sticky="ew", padx=28, pady=(2, 12))
        inner = tk.Frame(top, bg=CARD)
        inner.pack(fill="x", padx=16, pady=12)
        self._label(inner, "输入一句诗", font=(FONT_UI, 9, "bold"), fg=INK).pack(anchor="w")
        row = tk.Frame(inner, bg=CARD)
        row.pack(fill="x", pady=(6, 0))
        self.line_var = tk.StringVar()
        e = self._entry(row, self.line_var, width=42, font=(FONT_KAI, 15))
        e.pack(side="left", ipady=6)
        e.bind("<Return>", lambda ev: self._find_line())
        self.line_entry = e
        self._btn(row, "查找出处", self._find_line, "accent").pack(side="left", padx=8)
        self._btn(row, "随机", self._lucky_line).pack(side="left")
        self.line_note = tk.Label(inner, text="支持只输入半句；标点、空格会自动忽略。",
                                  font=F_TINY, bg=CARD, fg=MUTED, anchor="w")
        self.line_note.pack(fill="x", pady=(6, 0))

        examples = tk.Frame(inner, bg=CARD)
        examples.pack(fill="x", pady=(6, 0))
        self._label(examples, "试试：", font=F_TINY, fg="#a09480").pack(side="left")
        for text in ["山雨欲来风满楼", "春江潮水连海平", "大漠孤烟直", "无边落木萧萧下"]:
            lab = tk.Label(examples, text=text, font=F_TINY, fg=ACCENT, bg=CARD,
                           cursor="hand2")
            lab.pack(side="left", padx=(8, 0))
            lab.bind("<Button-1>", lambda e, t=text: self._set_line_example(t))

        body = tk.Frame(page, bg=BG)
        body.grid(row=1, column=0, sticky="nsew", padx=28, pady=(0, 16))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=3, uniform="body")
        body.grid_columnconfigure(1, weight=2, uniform="body")

        left = self._card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)
        lh = tk.Frame(left, bg=CARD)
        lh.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        self.line_count = tk.Label(lh, text="出处", font=F_H1, bg=CARD, fg=INK)
        self.line_count.pack(side="left")
        tf, self.line_tree = self._tree(
            left, [("诗句", "匹配到的诗句"), ("出处", "出处"), ("作者", "作者")],
            [230, 150, 80], ["w", "w", "w"], height=12)
        tf.grid(row=1, column=0, sticky="nsew", padx=14)
        self.line_tree.bind("<<TreeviewSelect>>", lambda e: self._show_line_detail())
        self.line_tree.bind("<Double-1>", lambda e: self._open_line_poem())

        right = self._card(body)
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        rh = tk.Frame(right, bg=CARD)
        rh.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 4))
        tk.Label(rh, text="全诗", font=F_H1, bg=CARD, fg=INK).pack(side="left")
        self.line_meta = tk.Label(rh, text="", font=F_TINY, bg=CARD, fg=MUTED)
        self.line_meta.pack(side="right")
        self.line_text = tk.Text(right, bg=PAPER, fg=INK, relief="flat", bd=0,
                                 font=(FONT_KAI, 13), wrap="char", padx=14, pady=12,
                                 spacing1=4, spacing3=4, insertwidth=0, width=1, height=1)
        vs = ttk.Scrollbar(right, orient="vertical", command=self.line_text.yview)
        self.line_text.configure(yscrollcommand=vs.set)
        self.line_text.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        vs.grid(row=1, column=1, sticky="ns", pady=(0, 14))
        self.line_text.tag_configure("title", font=(FONT_KAI, 17, "bold"), foreground=INK)
        self.line_text.tag_configure("meta", font=F_TINY, foreground=MUTED)
        self.line_text.tag_configure("hit", background="#f2dfbd")
        self.line_text.insert("1.0", "在左边选一处出处，这里会显示全诗。")
        self.line_text.configure(state="disabled")

    def _set_line_example(self, text):
        self.line_var.set(text)
        self._find_line()

    def _lucky_line(self):
        self.line_var.set(random.choice(self.famous_lines))
        self._find_line()

    def _find_line(self):
        if not self.ready:
            self.set_status("数据还在载入，稍等一下…", "warn")
            return
        text = self.line_var.get().strip()
        if not text:
            return
        self.set_status("正在找…")
        self.update_idletasks()
        res = q.find_line(text, limit=30)
        self.line_rows = res["rows"]
        tree = self.line_tree
        tree.delete(*tree.get_children())
        for i, row in enumerate(self.line_rows):
            tree.insert("", "end", iid=str(i), tags=("odd" if i % 2 else "even",),
                        values=(row["诗句"], row["标题"], row["作者"]))
        self.line_count.configure(text="找到 %d 处" % res["total"])
        self.line_note.configure(text=res["note"])
        if self.line_rows:
            tree.selection_set("0")
            tree.focus("0")
            self._show_line_detail()
            self.set_status("找到 %d 处出处" % res["total"], "ok")
        else:
            self._clear_line_detail("没有找到。换几个字试试？")
            self.set_status("没有找到这一句", "warn")

    def _show_line_detail(self):
        sel = self.line_tree.selection()
        if not sel:
            return
        row = self.line_rows[int(sel[0])]
        text = self.line_text
        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("end", row["标题"] + "\n", "title")
        text.insert("end", "%s  ·  %s  ·  %d 字\n\n" % (
            row["作者"], row["诗体"], row["字数"]), "meta")
        body_start = text.index("end-1c")
        body = q.format_poem(row["正文"], width=24)
        text.insert("end", body, "body")
        # 高亮匹配句
        hit = row["诗句"]
        idx = text.search(hit, body_start, stopindex="end")
        if idx:
            text.tag_add("hit", idx, "%s+%dc" % (idx, len(hit)))
        text.configure(state="disabled")
        self.line_meta.configure(text="%s · %s" % (row["作者"], row["诗体"]))

    def _clear_line_detail(self, msg):
        self.line_text.configure(state="normal")
        self.line_text.delete("1.0", "end")
        self.line_text.insert("1.0", msg)
        self.line_text.configure(state="disabled")
        self.line_meta.configure(text="")

    def _open_line_poem(self):
        sel = self.line_tree.selection()
        if not sel:
            return
        row = self.line_rows[int(sel[0])]
        PoemDialog(self, row, on_poet=self._open_poet_from_dialog)

    # ------------------------------ 查人 ------------------------------
    def _page_profile(self, page):
        page.grid_rowconfigure(3, weight=1)
        page.grid_columnconfigure(0, weight=1)

        top = self._card(page)
        top.grid(row=0, column=0, sticky="ew", padx=28, pady=(2, 10))
        inner = tk.Frame(top, bg=CARD)
        inner.pack(fill="x", padx=16, pady=10)
        self._label(inner, "诗人", font=(FONT_UI, 9, "bold"), fg=INK).pack(side="left")
        self.profile_name = tk.StringVar(value="李白")
        cb = ttk.Combobox(inner, textvariable=self.profile_name, width=14,
                          state="normal", font=F_BODY)
        cb.pack(side="left", padx=(6, 10))
        cb.bind("<Return>", lambda e: self._load_profile())
        self.profile_cb = cb
        self._btn(inner, "查看档案", self._load_profile, "accent").pack(side="left")
        self._btn(inner, "随机一位", self._random_poet).pack(side="left", padx=8)
        self._btn(inner, "导出小传", self._export_profile).pack(side="left")
        self._label(inner, "可直接输入姓名，如：王维、李商隐、薛涛", font=F_TINY,
                    fg="#a09480").pack(side="left", padx=12)

        head = tk.Frame(page, bg=BG)
        head.grid(row=1, column=0, sticky="ew", padx=28, pady=(0, 8))
        head.grid_columnconfigure(0, weight=1)
        self.profile_intro = tk.Label(head, text="选择一位诗人，看看他/她的唐诗面孔。",
                                      font=(FONT_KAI, 17, "bold"), bg=BG, fg=INK, anchor="w")
        self.profile_intro.grid(row=0, column=0, sticky="w")
        self.profile_sub = tk.Label(head, text="", font=F_TINY, bg=BG, fg=MUTED, anchor="w")
        self.profile_sub.grid(row=1, column=0, sticky="w", pady=(2, 0))

        stats = tk.Frame(page, bg=BG)
        stats.grid(row=2, column=0, sticky="e", padx=28, pady=(0, 8))
        self.profile_stats = {}
        for i, (key, label) in enumerate([
            ("count", "存诗"), ("rank", "排名"), ("avg", "平均字数"),
            ("out", "赠出关系"), ("in", "收到关系"),
        ]):
            f = tk.Frame(stats, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
            f.grid(row=0, column=i, padx=(0 if i == 0 else 6, 0), sticky="nsew")
            v = tk.Label(f, text="—", font=(FONT_UI, 15, "bold"), bg=CARD, fg=ACCENT)
            v.pack(padx=14, pady=(5, 0))
            tk.Label(f, text=label, font=F_TINY, bg=CARD, fg=MUTED).pack(padx=14, pady=(0, 5))
            self.profile_stats[key] = v

        body = tk.Frame(page, bg=BG)
        body.grid(row=3, column=0, sticky="nsew", padx=28, pady=(0, 10))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=3, uniform="body")
        body.grid_columnconfigure(1, weight=2, uniform="body")

        left = tk.Frame(body, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.grid_rowconfigure(0, weight=1)
        left.grid_columnconfigure(0, weight=1)
        lc = self._card(left)
        lc.grid(row=0, column=0, sticky="nsew")
        lc.grid_rowconfigure(2, weight=1)
        lc.grid_columnconfigure(0, weight=1)
        lh = tk.Frame(lc, bg=CARD)
        lh.grid(row=0, column=0, sticky="ew", padx=14, pady=(8, 0))
        tk.Label(lh, text="意象指纹", font=F_H2, bg=CARD, fg=INK).pack(side="left")
        tk.Label(lh, text="出现次数", font=F_TINY, bg=CARD, fg=MUTED).pack(side="right")
        self.profile_canvas = tk.Canvas(lc, bg=CARD, highlightthickness=0, height=170)
        self.profile_canvas.grid(row=2, column=0, sticky="nsew", padx=10, pady=(0, 4))
        self.profile_canvas.bind("<Configure>", lambda e: self._draw_profile_bars())
        self.profile_imagery_items = []
        chars = tk.Frame(lc, bg=CARD)
        chars.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 10))
        tk.Label(chars, text="特征字", font=F_TINY, bg=CARD, fg=MUTED).pack(side="left")
        self.profile_chars = tk.Frame(chars, bg=CARD)
        self.profile_chars.pack(side="left", padx=(8, 0))

        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_rowconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)

        rc = self._card(right)
        rc.grid(row=0, column=0, sticky="nsew", pady=(0, 6))
        tk.Label(rc, text="风格最像", font=F_H2, bg=CARD, fg=INK).pack(
            anchor="w", padx=14, pady=(8, 2))
        self.profile_similar = tk.Frame(rc, bg=CARD)
        self.profile_similar.pack(fill="both", expand=True, padx=14, pady=(0, 8))

        rl = self._card(right)
        rl.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        tk.Label(rl, text="诗友圈", font=F_H2, bg=CARD, fg=INK).pack(
            anchor="w", padx=14, pady=(8, 0))
        self.profile_relations = tk.Frame(rl, bg=CARD)
        self.profile_relations.pack(fill="both", expand=True, padx=14, pady=(2, 8))

        reps = self._card(page)
        reps.grid(row=4, column=0, sticky="ew", padx=28, pady=(0, 14))
        rh = tk.Frame(reps, bg=CARD)
        rh.pack(fill="x", padx=14, pady=(7, 0))
        tk.Label(rh, text="读几首", font=F_H2, bg=CARD, fg=INK).pack(side="left")
        tk.Label(rh, text="按偏爱意象挑的，不是权威“代表作”", font=F_TINY,
                 bg=CARD, fg=MUTED).pack(side="left", padx=10)
        self.profile_reps = tk.Frame(reps, bg=CARD)
        self.profile_reps.pack(fill="x", padx=10, pady=(2, 8))

    def _load_profile(self):
        if not self.ready:
            self.set_status("数据还在载入，稍等一下…", "warn")
            return
        name = (self.profile_name.get() or "").strip()
        if not name:
            return
        self.set_status("正在生成 %s 的档案…" % name)
        self.update_idletasks()
        try:
            p = q.poet_profile(name)
        except Exception as exc:
            self.set_status("生成档案失败：%s" % exc, "error")
            return
        if not p:
            self.profile_intro.configure(text="没有找到“%s”" % name)
            self.profile_sub.configure(text="换一个名字试试；也可以点“随机一位”。")
            self._clear_profile_body()
            self.set_status("没有这位诗人", "warn")
            return
        self.current_profile = p
        self.profile_name.set(name)
        self.profile_intro.configure(text=p["姓名"])
        self.profile_sub.configure(
            text="存诗 %s 首  ·  排名第 %d / %s 位  ·  平均 %.1f 字  ·  数据来自《全唐诗》"
                 % (fmt_int(p["存诗量"]), p["排名"], fmt_int(p["诗人总数"]), p["平均字数"]))
        self.profile_stats["count"].configure(text=fmt_int(p["存诗量"]))
        self.profile_stats["rank"].configure(text="#%d" % p["排名"])
        self.profile_stats["avg"].configure(text="%.0f" % p["平均字数"])
        self.profile_stats["out"].configure(text=str(len(p["关系"]["赠出"])))
        self.profile_stats["in"].configure(text=str(len(p["关系"]["收到"])))

        self.profile_imagery_items = [(k, v) for k, v in p["偏爱意象"]]
        self._draw_profile_bars()
        for w in self.profile_chars.winfo_children():
            w.destroy()
        for item in p["特征字"][:6]:
            tk.Label(self.profile_chars, text="%s %d" % (item["字"], item["次数"]),
                     font=(FONT_UI, 8), bg="#f3e8d4", fg=INK, padx=6, pady=1).pack(
                side="left", padx=(0, 4))
        self._fill_similar(p["风格最像"])
        self._fill_relations(p["关系"])
        self._fill_reps(p["代表诗"])
        self.set_status("已生成 %s 的档案" % name, "ok")

    def _draw_profile_bars(self):
        if not self.profile_imagery_items:
            return
        draw_hbars(self.profile_canvas, self.profile_imagery_items, color=ACCENT)

    def _clear_profile_body(self):
        self.profile_imagery_items = []
        self.profile_canvas.delete("all")
        for frame in (self.profile_chars, self.profile_similar,
                      self.profile_relations, self.profile_reps):
            for w in frame.winfo_children():
                w.destroy()

    def _fill_similar(self, items):
        for w in self.profile_similar.winfo_children():
            w.destroy()
        if not items:
            tk.Label(self.profile_similar, text="存诗太少，暂不参与风格比较。",
                     font=F_TINY, bg=CARD, fg=MUTED).pack(anchor="w")
            return
        for i, item in enumerate(items):
            row = tk.Frame(self.profile_similar, bg=CARD)
            row.pack(fill="x", pady=2)
            tk.Label(row, text="%d" % (i + 1), font=F_TINY, bg=CARD, fg="#a09480",
                     width=2, anchor="w").pack(side="left")
            tk.Label(row, text=item["诗人"], font=F_SMALL, bg=CARD, fg=INK,
                     width=7, anchor="w").pack(side="left")
            bar = "▰" * max(1, int(round(item["相似度"] * 14)))
            tk.Label(row, text=bar, font=(FONT_UI, 7), bg=CARD, fg=GOLD).pack(side="left")
            tk.Label(row, text="%.2f" % item["相似度"], font=F_TINY, bg=CARD,
                     fg=MUTED).pack(side="right")

    def _fill_relations(self, rel):
        for w in self.profile_relations.winfo_children():
            w.destroy()
        cols = tk.Frame(self.profile_relations, bg=CARD)
        cols.pack(fill="both", expand=True)
        for i, (title, key, color) in enumerate([
            ("赠出", "赠出", ACCENT), ("收到", "收到", GREEN),
        ]):
            f = tk.Frame(cols, bg=CARD)
            f.grid(row=0, column=i, sticky="nsew", padx=(0, 10) if i == 0 else (10, 0))
            cols.grid_columnconfigure(i, weight=1)
            tk.Label(f, text=title, font=F_TINY, bg=CARD, fg=color).pack(anchor="w")
            items = rel[key][:4]
            if not items:
                tk.Label(f, text="—", font=F_TINY, bg=CARD, fg=MUTED).pack(anchor="w")
            for item in items:
                tk.Label(f, text="%s  ×%d" % (item["对象"], item["次数"]),
                         font=(FONT_UI, 8), bg=CARD, fg=INK).pack(anchor="w", pady=1)

    def _fill_reps(self, reps):
        for w in self.profile_reps.winfo_children():
            w.destroy()
        if not reps:
            tk.Label(self.profile_reps, text="暂无。", font=F_TINY,
                     bg=CARD, fg=MUTED).pack(anchor="w")
            return
        for i, row in enumerate(reps):
            b = tk.Button(self.profile_reps, text="《%s》  %s" % (row["标题"], row["作者"]),
                          font=(FONT_KAI, 11), bg=CARD, fg=INK, activebackground="#f3e8d4",
                          relief="flat", bd=0, anchor="w", cursor="hand2", padx=6, pady=3,
                          command=lambda r=row: PoemDialog(self, r, self._open_poet_from_dialog))
            b.pack(fill="x", side="left", expand=True)

    def _random_poet(self):
        names = q.poet_names(300)
        if names:
            self.profile_name.set(random.choice(names))
            self._load_profile()

    def _export_profile(self):
        if not self.current_profile:
            messagebox.showinfo("导出", "先查一位诗人。")
            return
        path = filedialog.asksaveasfilename(
            title="导出诗人小传", defaultextension=".md",
            filetypes=[("Markdown 文件", "*.md"), ("所有文件", "*.*")],
            initialfile="%s-小传.md" % self.current_profile["姓名"])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(q.profile_markdown(self.current_profile))
            self.set_status("已导出：%s" % os.path.basename(path), "ok")
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc))

    def _open_poet_from_dialog(self, name):
        self.profile_name.set(name)
        self.show_page("profile")
        self._load_profile()

    # ------------------------------ 比人 ------------------------------
    def _page_compare(self, page):
        page.grid_rowconfigure(2, weight=1)
        page.grid_columnconfigure(0, weight=1)

        top = self._card(page)
        top.grid(row=0, column=0, sticky="ew", padx=28, pady=(2, 10))
        inner = tk.Frame(top, bg=CARD)
        inner.pack(fill="x", padx=16, pady=10)
        self.compare_a = tk.StringVar(value="李白")
        self.compare_b = tk.StringVar(value="杜甫")
        for var, label in [(self.compare_a, "甲"), (self.compare_b, "乙")]:
            self._label(inner, label, font=(FONT_UI, 9, "bold"), fg=INK).pack(side="left")
            cb = ttk.Combobox(inner, textvariable=var, width=12, state="normal", font=F_BODY)
            cb.pack(side="left", padx=(6, 8))
            self._bind_poet_combo(cb, var, self._do_compare)
            if label == "甲":
                self.compare_a_cb = cb
            else:
                self.compare_b_cb = cb
        self._btn(inner, "⇄", self._swap_compare, width=3).pack(side="left", padx=(0, 8))
        self._btn(inner, "开始对比", self._do_compare, "accent").pack(side="left")
        self._label(inner, "可直接输入姓名 · 相似度是字符级 TF-IDF",
                    font=F_TINY, fg="#a09480").pack(side="left", padx=12)

        summary = self._card(page)
        summary.grid(row=1, column=0, sticky="ew", padx=28, pady=(0, 8))
        sin = tk.Frame(summary, bg=CARD)
        sin.pack(fill="x", padx=16, pady=10)
        self.compare_sim = tk.Label(sin, text="—", font=(FONT_UI, 28, "bold"),
                                    bg=CARD, fg=ACCENT, width=5)
        self.compare_sim.pack(side="left")
        self.compare_conclusion = tk.Label(
            sin, text="选两位诗人，看看他们的意象、用字和风格差在哪里。",
            font=F_BODY, bg=CARD, fg=INK, justify="left", anchor="w", wraplength=520)
        self.compare_conclusion.pack(side="left", fill="x", expand=True, padx=(8, 0))

        body = tk.Frame(page, bg=BG)
        body.grid(row=2, column=0, sticky="nsew", padx=28, pady=(0, 14))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=2, uniform="body")
        body.grid_columnconfigure(1, weight=3, uniform="body")

        left = self._card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        tk.Label(left, text="硬指标", font=F_H2, bg=CARD, fg=INK).pack(
            anchor="w", padx=14, pady=(8, 2))
        self.compare_metrics = tk.Frame(left, bg=CARD)
        self.compare_metrics.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self.compare_quotes = tk.Frame(left, bg=CARD)
        self.compare_quotes.pack(fill="x", side="bottom", padx=14, pady=(0, 10))

        right = self._card(body)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        rh = tk.Frame(right, bg=CARD)
        rh.pack(fill="x", padx=14, pady=(8, 0))
        tk.Label(rh, text="意象对照", font=F_H2, bg=CARD, fg=INK).pack(side="left")
        tk.Label(rh, text="每百首出现次数", font=F_TINY, bg=CARD, fg=MUTED).pack(side="right")
        self.compare_canvas = tk.Canvas(right, bg=CARD, highlightthickness=0, height=280)
        self.compare_canvas.pack(fill="both", expand=True, padx=10, pady=(4, 10))
        self.compare_canvas.bind("<Configure>", lambda e: self._draw_compare_chart())

    def _swap_compare(self):
        a, b = self.compare_a.get(), self.compare_b.get()
        self.compare_a.set(b)
        self.compare_b.set(a)
        self._do_compare()

    def _do_compare(self):
        if not self.ready:
            self.set_status("数据还在载入，稍等一下…", "warn")
            return
        a = (self.compare_a.get() or "").strip()
        b = (self.compare_b.get() or "").strip()
        if not a or not b:
            self.set_status("两位诗人都要填。", "warn")
            return
        self.set_status("正在对比 %s 与 %s…（首次要算风格向量）" % (a, b))
        self.update_idletasks()
        try:
            data = q.compare_poets(a, b)
        except Exception as exc:
            self.set_status("对比失败：%s" % exc, "error")
            return
        if "error" in data:
            self.compare_sim.configure(text="—")
            self.compare_conclusion.configure(text=data["error"])
            self._clear_compare_body()
            self.set_status(data["error"], "warn")
            return
        self.compare_data = data
        self.compare_done = True
        self.compare_sim.configure(text="%.2f" % data["相似度"])
        self.compare_conclusion.configure(text=data["结论"])
        self._fill_compare_metrics(data)
        self._draw_compare_chart()
        self.set_status("对比完成：%s vs %s" % (a, b), "ok")

    def _clear_compare_body(self):
        for w in self.compare_metrics.winfo_children():
            w.destroy()
        for w in self.compare_quotes.winfo_children():
            w.destroy()
        self.compare_canvas.delete("all")
        self.compare_data = None

    def _fill_compare_metrics(self, data):
        for w in self.compare_metrics.winfo_children():
            w.destroy()
        a, b = data["a"], data["b"]
        rows = [
            ("存诗量", fmt_int(a["存诗量"]), fmt_int(b["存诗量"])),
            ("排名", "#%d" % a["排名"], "#%d" % b["排名"]),
            ("平均字数", "%.1f" % a["平均字数"], "%.1f" % b["平均字数"]),
            ("最偏爱意象", "、".join(k for k, _ in a["偏爱意象"][:3]),
             "、".join(k for k, _ in b["偏爱意象"][:3])),
            ("特征字", "、".join(x["字"] for x in a["特征字"][:3]),
             "、".join(x["字"] for x in b["特征字"][:3])),
            ("共同意象", "、".join(data["共同意象"]) or "—", ""),
        ]
        header = tk.Frame(self.compare_metrics, bg=CARD)
        header.pack(fill="x", pady=(0, 4))
        tk.Label(header, text="", bg=CARD, width=8).pack(side="left")
        tk.Label(header, text=a["姓名"], font=(FONT_UI, 9, "bold"), bg=CARD,
                 fg=ACCENT, width=10, anchor="w").pack(side="left")
        tk.Label(header, text=b["姓名"], font=(FONT_UI, 9, "bold"), bg=CARD,
                 fg=GOLD, width=10, anchor="w").pack(side="left")
        for key, va, vb in rows:
            row = tk.Frame(self.compare_metrics, bg=CARD)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=key, font=F_TINY, bg=CARD, fg=MUTED,
                     width=8, anchor="w").pack(side="left")
            tk.Label(row, text=va, font=F_TINY, bg=CARD, fg=INK,
                     width=10, anchor="w").pack(side="left")
            tk.Label(row, text=vb, font=F_TINY, bg=CARD, fg=INK,
                     width=10, anchor="w").pack(side="left")
        for w in self.compare_quotes.winfo_children():
            w.destroy()
        for prof, color in [(a, ACCENT), (b, GOLD)]:
            lines = prof.get("名句") or []
            if not lines:
                continue
            item = lines[0]
            tk.Label(self.compare_quotes,
                     text="%s：%s" % (prof["姓名"], item["诗句"]),
                     font=(FONT_KAI, 12), bg=CARD, fg=color,
                     anchor="w", justify="left", wraplength=280).pack(fill="x")
            tk.Label(self.compare_quotes, text="——《%s》" % item["标题"],
                     font=F_TINY, bg=CARD, fg=MUTED, anchor="w").pack(
                fill="x", pady=(0, 4))

    def _draw_compare_chart(self):
        data = self.compare_data
        if not data:
            return
        a, b = data["a"], data["b"]
        labels = list(q.IMAGERY)
        a_vals = [a["意象"][k] / max(a["存诗量"], 1) * 100 for k in labels]
        b_vals = [b["意象"][k] / max(b["存诗量"], 1) * 100 for k in labels]
        draw_grouped_bars(self.compare_canvas, labels, a_vals, b_vals,
                          a["姓名"], b["姓名"])

    # ------------------------------ 关系 ------------------------------
    def _page_relations(self, page):
        page.grid_rowconfigure(1, weight=1)
        page.grid_columnconfigure(0, weight=1)

        top = self._card(page)
        top.grid(row=0, column=0, sticky="ew", padx=28, pady=(2, 10))
        inner = tk.Frame(top, bg=CARD)
        inner.pack(fill="x", padx=16, pady=10)
        self._label(inner, "甲", font=(FONT_UI, 9, "bold"), fg=INK).pack(side="left")
        self.rel_a = tk.StringVar(value="李白")
        ca = ttk.Combobox(inner, textvariable=self.rel_a, width=12, state="normal", font=F_BODY)
        ca.pack(side="left", padx=(6, 12))
        self.rel_a_cb = ca
        self._bind_poet_combo(ca, self.rel_a, self._load_relations)
        self._label(inner, "乙（可不填）", font=(FONT_UI, 9, "bold"), fg=INK).pack(side="left")
        self.rel_b = tk.StringVar(value="（不选）")
        cb = ttk.Combobox(inner, textvariable=self.rel_b, width=12, state="normal", font=F_BODY)
        cb.pack(side="left", padx=(6, 10))
        self.rel_b_cb = cb
        self._bind_poet_combo(cb, self.rel_b, self._load_relations)
        self._btn(inner, "查询关系", self._load_relations, "accent").pack(side="left")
        self.rel_summary = tk.Label(inner, text="", font=F_SMALL, bg=CARD, fg=INK)
        self.rel_summary.pack(side="left", padx=12)
        self._label(inner, "可直接输入姓名 · 仅诗题可识别 1.2%",
                    font=F_TINY, fg="#a09480").pack(side="right")

        body = tk.Frame(page, bg=BG)
        body.grid(row=1, column=0, sticky="nsew", padx=28, pady=(0, 16))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=3, uniform="body")
        body.grid_columnconfigure(1, weight=2, uniform="body")

        left = self._card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)
        lh = tk.Frame(left, bg=CARD)
        lh.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        tk.Label(lh, text="关系表", font=F_H1, bg=CARD, fg=INK).pack(side="left")
        tf, self.rel_tree = self._tree(
            left, [("发起", "发起"), ("对象", "对象"), ("次数", "次数"), ("方向", "方向")],
            [110, 110, 55, 55], ["w", "w", "center", "center"], height=12)
        tf.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 12))
        self.rel_tree.bind("<<TreeviewSelect>>", lambda e: self._show_rel_detail())
        self.rel_tree.bind("<Double-1>", lambda e: self._open_rel_detail_poem())

        right = self._card(body)
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        rh = tk.Frame(right, bg=CARD)
        rh.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        tk.Label(rh, text="他们之间写了什么", font=F_H2, bg=CARD, fg=INK).pack(side="left")
        self.rel_detail_title = tk.Label(rh, text="", font=F_TINY, bg=CARD, fg=MUTED)
        self.rel_detail_title.pack(side="right")
        self.rel_text = tk.Text(right, bg=PAPER, fg=INK, relief="flat", bd=0,
                                font=(FONT_KAI, 12), wrap="char", padx=12, pady=10,
                                spacing1=3, spacing3=3, insertwidth=0, width=1, height=1)
        vs = ttk.Scrollbar(right, orient="vertical", command=self.rel_text.yview)
        self.rel_text.configure(yscrollcommand=vs.set)
        self.rel_text.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 12))
        vs.grid(row=1, column=1, sticky="ns", pady=(0, 12))
        self.rel_text.insert("1.0", "在左边选一条关系，这里会列出对应的诗。")
        self.rel_text.configure(state="disabled")
        self._rel_rows = []

    def _load_relations(self):
        if not self.ready:
            self.set_status("数据还在载入，稍等一下…", "warn")
            return
        a = (self.rel_a.get() or "").strip()
        b = (self.rel_b.get() or "").strip()
        if b in ("（不选）", "", "不选"):
            b = ""
        if not a:
            return
        self.set_status("正在查关系…")
        self.update_idletasks()
        if b:
            ab = q.relation_poems(a, b)
            ba = q.relation_poems(b, a)
            rows = []
            for r in ab:
                rows.append({"发起": a, "对象": b, "次数": 1, "方向": "→"})
            for r in ba:
                rows.append({"发起": b, "对象": a, "次数": 1, "方向": "→"})
            # 合并计数
            merged = {}
            for r in rows:
                key = (r["发起"], r["对象"])
                merged[key] = merged.get(key, 0) + 1
            rows = [{"发起": k[0], "对象": k[1], "次数": v, "方向": "→"}
                    for k, v in merged.items()]
            self.rel_summary.configure(
                text="%s → %s：%d 首    %s → %s：%d 首" % (a, b, len(ab), b, a, len(ba)))
            self._fill_rel_tree(rows)
            self._show_pair_poems(a, b, ab, ba)
            self.set_status("查到 %d 条关系" % len(rows), "ok")
        else:
            res = q.top_relations(a, 30)
            self._fill_rel_tree(res["rows"])
            self.rel_summary.configure(
                text="%s 的关系  ·  识别覆盖率 %.1f%%" % (a, res["覆盖率"]))
            self.set_status("找到 %d 条关系" % len(res["rows"]), "ok")
        self.rel_loaded = True

    def _fill_rel_tree(self, rows):
        self._rel_rows = rows
        self.rel_tree.delete(*self.rel_tree.get_children())
        for i, r in enumerate(rows):
            self.rel_tree.insert("", "end", iid=str(i),
                                 tags=("odd" if i % 2 else "even",),
                                 values=(r.get("发起", ""), r.get("对象", ""),
                                         r.get("次数", ""), r.get("方向", "")))
        if rows:
            self.rel_tree.selection_set("0")
            self.rel_tree.focus("0")

    def _show_rel_detail(self):
        sel = self.rel_tree.selection()
        if not sel:
            return
        r = self._rel_rows[int(sel[0])]
        src, dst = r.get("发起", ""), r.get("对象", "")
        if not src or not dst:
            return
        poems = q.relation_poems(src, dst)
        self._render_rel_poems(src, dst, poems)

    def _render_rel_poems(self, a, b, poems):
        self.rel_detail_title.configure(text="%s → %s" % (a, b))
        text = self.rel_text
        text.configure(state="normal")
        text.delete("1.0", "end")
        if not poems:
            text.insert("end", "没有识别到诗题里的赠答关系。\n\n"
                              "可能原因：诗题没有以“赠/寄/送/酬/答/和”开头，"
                              "或对方的名字不在诗人词表里。")
        else:
            text.insert("end", "%s 写给 %s 的诗，共 %d 首：\n\n" % (a, b, len(poems)))
            for p in poems:
                text.insert("end", "《%s》\n" % p["标题"], "title")
                text.insert("end", "%s  ·  %s\n\n" % (p["作者"], p["诗体"]), "meta")
                text.insert("end", q.format_poem(p["正文"], 22) + "\n\n", "body")
        text.tag_configure("title", font=(FONT_KAI, 13, "bold"), foreground=ACCENT)
        text.tag_configure("meta", font=F_TINY, foreground=MUTED)
        text.configure(state="disabled")

    def _show_pair_poems(self, a, b, ab, ba):
        self.rel_detail_title.configure(text="%s ⇄ %s" % (a, b))
        text = self.rel_text
        text.configure(state="normal")
        text.delete("1.0", "end")
        for src, dst, poems in [(a, b, ab), (b, a, ba)]:
            text.insert("end", "%s → %s：%d 首\n" % (src, dst, len(poems)), "head")
            if not poems:
                text.insert("end", "（没有识别到）\n\n")
            for p in poems:
                text.insert("end", "《%s》  %s\n" % (p["标题"], p["作者"]), "title")
            text.insert("end", "\n")
        text.tag_configure("head", font=F_H2, foreground=ACCENT)
        text.tag_configure("title", font=(FONT_KAI, 12), foreground=INK)
        text.configure(state="disabled")

    def _open_rel_detail_poem(self):
        sel = self.rel_tree.selection()
        if not sel:
            return
        r = self._rel_rows[int(sel[0])]
        poems = q.relation_poems(r.get("发起", ""), r.get("对象", ""))
        if poems:
            PoemDialog(self, poems[0], on_poet=self._open_poet_from_dialog)

    # ------------------------------ 飞花令 ------------------------------
    def _page_feihua(self, page):
        page.grid_rowconfigure(1, weight=1)
        page.grid_columnconfigure(0, weight=1)

        top = self._card(page)
        top.grid(row=0, column=0, sticky="ew", padx=28, pady=(2, 10))
        inner = tk.Frame(top, bg=CARD)
        inner.pack(fill="x", padx=16, pady=10)
        self._label(inner, "关键字", font=(FONT_UI, 9, "bold"), fg=INK).pack(side="left")
        self.fh_kw = tk.StringVar(value="月")
        e = self._entry(inner, self.fh_kw, width=5, font=(FONT_KAI, 15))
        e.pack(side="left", padx=(6, 10), ipady=3)
        e.bind("<Return>", lambda ev: self._feihua_start())
        self.fh_kw_entry = e
        self._btn(inner, "开始 / 重开", self._feihua_start, "accent").pack(side="left")
        self._btn(inner, "结束本局", self._feihua_stop).pack(side="left", padx=8)

        self.fh_score = tk.Label(inner, text="你已接 0 句 · 纪录 0 句", font=(FONT_UI, 14, "bold"),
                                 bg=CARD, fg=INK)
        self.fh_score.pack(side="left", padx=24)
        self.fh_timer = tk.Label(inner, text="—", font=(FONT_UI, 18, "bold"),
                                 bg=CARD, fg=ACCENT, width=3)
        self.fh_timer.pack(side="left")
        self.fh_remaining = tk.Label(inner, text="", font=F_TINY, bg=CARD, fg=MUTED)
        self.fh_remaining.pack(side="right")

        body = tk.Frame(page, bg=BG)
        body.grid(row=1, column=0, sticky="nsew", padx=28, pady=(0, 10))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=2, uniform="body")
        body.grid_columnconfigure(1, weight=1, uniform="body")

        log_card = self._card(body)
        log_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        log_card.grid_rowconfigure(1, weight=1)
        log_card.grid_columnconfigure(0, weight=1)
        lh = tk.Frame(log_card, bg=CARD)
        lh.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        tk.Label(lh, text="练习记录", font=F_H1, bg=CARD, fg=INK).pack(side="left")
        self._label(lh, "电脑是陪练，只帮你把接龙带下去，不计分", font=F_TINY,
                    fg=MUTED).pack(side="right")
        self.fh_log = ScrolledText(log_card, bg=PAPER, fg=INK, relief="flat", bd=0,
                                   font=(FONT_KAI, 12), wrap="char", padx=14, pady=10,
                                   spacing1=3, spacing3=3, insertwidth=0, width=1, height=1)
        self.fh_log.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 12))
        self.fh_log.tag_configure("player", foreground=INK, font=(FONT_KAI, 13, "bold"))
        self.fh_log.tag_configure("computer", foreground=ACCENT, font=(FONT_KAI, 13, "bold"))
        self.fh_log.tag_configure("source", foreground=MUTED, font=F_TINY)
        self.fh_log.tag_configure("system", foreground=MUTED, font=F_SMALL)
        self.fh_log.tag_configure("error", foreground="#b5651d", font=F_SMALL)
        self.fh_log.configure(state="disabled")

        rules = self._card(body)
        rules.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        tk.Label(rules, text="玩法", font=F_H1, bg=CARD, fg=INK).pack(
            anchor="w", padx=16, pady=(12, 4))
        rule_text = (
            "1. 定一个关键字：月、花、春。\n\n"
            "2. 说一句含这个字的诗，不能重复。\n\n"
            "3. 电脑接一句（只从库中选，有出处），不计分。\n\n"
            "4. 每句 60 秒；超时本局结束；重复或库里没有，可以重接。\n\n"
            "5. 只记你的连句数，目标超过上一局。\n\n"
            "小提示：《全唐诗》原文与通行本可能不同，如《静夜思》作“床前看月光”。以库为准。"
        )
        rule_box = tk.Text(rules, bg=CARD, fg="#5f5546", relief="flat", bd=0,
                           font=F_SMALL, wrap="char", padx=0, pady=0,
                           spacing1=4, spacing3=4, insertwidth=0,
                           highlightthickness=0, width=1, height=1)
        rule_box.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        rule_box.insert("1.0", rule_text)
        rule_box.configure(state="disabled")

        inp = self._card(page)
        inp.grid(row=2, column=0, sticky="ew", padx=28, pady=(0, 14))
        ii = tk.Frame(inp, bg=CARD)
        ii.pack(fill="x", padx=14, pady=10)
        row2 = tk.Frame(ii, bg=CARD)
        row2.pack(fill="x")
        self.fh_input = tk.StringVar()
        e2 = self._entry(row2, self.fh_input, width=48, font=(FONT_KAI, 14))
        e2.pack(side="left", ipady=6)
        e2.bind("<Return>", lambda ev: self._feihua_submit())
        self.fh_input_entry = e2
        self._btn(row2, "接一句", self._feihua_submit, "accent").pack(side="left", padx=8)
        self.fh_hint = tk.Label(ii, text="先点“开始 / 重开”。", font=F_TINY, bg=CARD, fg=MUTED,
                                anchor="w", justify="left", wraplength=820)
        self.fh_hint.pack(fill="x", pady=(6, 0))

    def _feihua_log(self, text, tag="system"):
        self.fh_log.configure(state="normal")
        self.fh_log.insert("end", text + "\n", tag)
        self.fh_log.see("end")
        self.fh_log.configure(state="disabled")

    def _feihua_score(self):
        if not self.game:
            return
        best = max(self.feihua_best, self.game.player_score)
        self.fh_score.configure(
            text="你已接 %d 句 · 纪录 %d 句" % (self.game.player_score, best))
        self.fh_remaining.configure(text="剩余 %s 句" % fmt_int(self.game.remaining))

    def _feihua_start(self):
        if not self.ready:
            self.set_status("数据还在载入，稍等一下…", "warn")
            return
        kw = (self.fh_kw.get() or "").strip()
        if not kw:
            self.set_status("先写一个关键字。", "warn")
            return
        self.set_status("正在从《全唐诗》里找含「%s」的句子…" % kw)
        self.update_idletasks()
        try:
            self.game = q.FeihuaGame(kw)
        except Exception as exc:
            self.set_status("开局失败：%s" % exc, "error")
            return
        if not self.game.pool:
            self.set_status("《全唐诗》里没有含「%s」的句子，换一个字。" % kw, "warn")
            return
        self.game_over = False
        self.feihua_turn = "player"
        self.fh_log.configure(state="normal")
        self.fh_log.delete("1.0", "end")
        self.fh_log.configure(state="disabled")
        self._feihua_log("关键字「%s」，共 %s 句可用。电脑是陪练，不计分，你先来。" % (
            kw, fmt_int(len(self.game.pool))))
        self._feihua_score()
        self.fh_hint.configure(text="练习模式：电脑是陪练，只记录你的连句。60 秒内接一句。")
        self.fh_input_entry.focus_set()
        self._feihua_restart_timer()
        self.set_status("飞花令开始：%s" % kw, "ok")

    def _feihua_restart_timer(self):
        if self.timer_id:
            self.after_cancel(self.timer_id)
            self.timer_id = None
        self.feihua_seconds = FEIHUA_LIMIT
        self.fh_timer.configure(text=str(FEIHUA_LIMIT), fg=ACCENT)
        self._feihua_tick()

    def _feihua_tick(self):
        if self.game_over or self.feihua_turn != "player":
            return
        if self.feihua_seconds <= 0:
            self._feihua_timeout()
            return
        self.fh_timer.configure(text=str(self.feihua_seconds),
                                fg=ACCENT if self.feihua_seconds <= 10 else INK)
        self.feihua_seconds -= 1
        self.timer_id = self.after(1000, self._feihua_tick)

    def _feihua_timeout(self):
        if self.game_over:
            return
        self._feihua_log("时间到。", "error")
        self._feihua_end("时间到。")

    def _feihua_submit(self):
        if self.game_over or not self.game:
            self.set_status("先点“开始 / 重开”。", "warn")
            return
        if self.feihua_turn != "player":
            return
        text = (self.fh_input.get() or "").strip()
        if not text:
            return
        ok, info = self.game.player_submit(text)
        if not ok:
            self._feihua_log("× " + info, "error")
            self.fh_hint.configure(text=info)
            self._feihua_restart_timer()
            return
        if self.timer_id:
            self.after_cancel(self.timer_id)
            self.timer_id = None
        self.fh_input.set("")
        self._feihua_log("你：%s" % info["line"], "player")
        self._feihua_log("    ——《%s》%s" % (info["title"], info["author"]), "source")
        self._feihua_score()
        self.feihua_turn = "computer"
        self.fh_hint.configure(text="机器正在想…")
        self.after(650, self._feihua_computer)

    def _feihua_computer(self):
        if self.game_over or not self.game:
            return
        item = self.game.computer_move()
        if not item:
            self._feihua_log("陪练接不上了。你过关！", "system")
            self._feihua_end("陪练接不上，你过关。")
            return
        self._feihua_log("电脑：%s" % item["line"], "computer")
        self._feihua_log("    ——《%s》%s" % (item["title"], item["author"]), "source")
        self._feihua_score()
        self.feihua_turn = "player"
        self.fh_hint.configure(text="轮到你了，60 秒内接一句。")
        self.fh_input_entry.focus_set()
        self._feihua_restart_timer()

    def _feihua_stop(self):
        if self.game and not self.game_over:
            self._feihua_end("你结束了本局。")
        else:
            self.set_status("当前没有进行中的对局。", "warn")

    def _feihua_end(self, reason):
        self.game_over = True
        if self.timer_id:
            self.after_cancel(self.timer_id)
            self.timer_id = None
        self.fh_timer.configure(text="—", fg=MUTED)
        self.fh_hint.configure(text="本局结束。点“开始 / 重开”再来。")
        if self.game:
            new_best = self.game.player_score > self.feihua_best
            if new_best:
                self.feihua_best = self.game.player_score
            self._feihua_score()
            tail = "新纪录！" if new_best else "本局纪录 %d 句。" % self.feihua_best
            self._feihua_log(
                "本局结束：你共接了 %d 句。%s%s" % (
                    self.game.player_score, tail, reason), "system")
            self.set_status("飞花令结束：你接了 %d 句" % self.game.player_score, "ok")

    # ------------------------------ 关于 ------------------------------
    def _page_about(self, page):
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        top = tk.Frame(page, bg=BG)
        top.grid(row=0, column=0, sticky="ew", padx=28, pady=(2, 8))
        tk.Label(top, text="把 57,598 首唐诗，做成一个能查、能比、能玩的小工具",
                 font=(FONT_KAI, 18, "bold"), bg=BG, fg=INK, anchor="w").pack(anchor="w")
        tk.Label(top, text="数据来自《全唐诗》；所有计算都在本地完成，不联网、不上传。",
                 font=F_SMALL, bg=BG, fg=MUTED, anchor="w").pack(anchor="w", pady=(2, 0))

        card = self._card(page)
        card.grid(row=1, column=0, sticky="nsew", padx=28, pady=(0, 16))
        card.grid_rowconfigure(1, weight=1)
        card.grid_columnconfigure(0, weight=1)
        self.about_stats = tk.Frame(card, bg=CARD)
        self.about_stats.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 4))
        self.about_text = ScrolledText(card, bg=PAPER, fg="#3b342a", relief="flat", bd=0,
                                       font=F_BODY, wrap="char", padx=20, pady=16,
                                       spacing1=4, spacing3=4, insertwidth=0,
                                       width=1, height=1)
        self.about_text.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 14))
        self.about_text.tag_configure("h", font=(FONT_UI, 12, "bold"), foreground=ACCENT,
                                      spacing1=10, spacing3=4)
        self.about_text.tag_configure("b", font=F_BODY, foreground="#3b342a")
        self.about_text.configure(state="disabled")

    def _fill_about(self):
        self.about_filled = True
        try:
            s = q.corpus_summary()
        except Exception:
            return
        for w in self.about_stats.winfo_children():
            w.destroy()
        items = [
            ("诗作", fmt_int(s["stats"]["诗作总数"])),
            ("诗人", fmt_int(s["stats"]["有名有姓的诗人"])),
            ("佚名诗", fmt_int(s["stats"]["佚名诗"])),
            ("平均字数", "%.1f" % s["stats"]["平均字数"]),
            ("体裁", str(s["stats"]["体裁数"])),
        ]
        for i, (k, v) in enumerate(items):
            f = tk.Frame(self.about_stats, bg=PAPER, highlightbackground=BORDER,
                         highlightthickness=1)
            f.grid(row=0, column=i, padx=(0 if i == 0 else 6, 0), sticky="ew")
            self.about_stats.grid_columnconfigure(i, weight=1)
            tk.Label(f, text=v, font=(FONT_UI, 14, "bold"), bg=PAPER, fg=ACCENT).pack(pady=(5, 0))
            tk.Label(f, text=k, font=F_TINY, bg=PAPER, fg=MUTED).pack(pady=(0, 5))

        top_poets = "、".join("%s %s" % (x["诗人"], fmt_int(x["存诗"])) for x in s["top_poets"][:6])
        pairs = list(s["意象"].items())
        imagery_1 = "、".join("%s %s" % (k, fmt_int(v)) for k, v in pairs[:5])
        imagery_2 = "、".join("%s %s" % (k, fmt_int(v)) for k, v in pairs[5:])
        text = self.about_text
        text.configure(state="normal")
        text.delete("1.0", "end")
        blocks = [
            ("h", "一、这个工具能做什么"),
            ("b", "查诗：关键词、诗人、意象、季节、体裁五个条件随便组合，比如“李白 + 月 + 秋”。\n"
                  "查句：只记得“山雨欲来风满楼”，也能找回许浑的《咸阳城东楼》。\n"
                  "查人：一位诗人的存诗量、排名、偏爱意象、特征字、风格最像的人和诗友圈。\n"
                  "比人：李白 vs 杜甫，并排看硬指标和十个意象的每百首频率。\n"
                  "关系：从诗题里的“赠/寄/送/酬/答/和”抽对象，看谁给谁写了多少首。\n"
                  "飞花令：电脑当陪练，只记录你能接多少句，不计电脑分。"),
            ("h", "二、数据"),
            ("b", "原始数据是 58 个 JSON 分片，清洗、去重、繁简转换后得到 57,598 首诗。\n"
                  "存诗量前六：%s。\n"
                  "十个意象的总出现次数：\n%s。\n%s。\n"
                  "意象统计跑在繁体原文上：简体里“雲”和“云”合并了，直接数“云”会把“诗云”的“云”也算进去。" % (top_poets, imagery_1, imagery_2)),
            ("h", "三、方法"),
            ("b", "查询：pandas 布尔索引，所有条件取交集；意象列在 build_cache.py 里预先算好，查询时只做比较。\n"
                  "风格相似：字符级 TF-IDF（去掉高频虚词，max_df=0.1，sublinear_tf），再算余弦相似度。\n"
                  "赠答关系：用“诗人词表 + 最长前缀匹配”从诗题里抽对象，宁可漏、不可错。\n"
                  "飞花令：把含关键字的诗切成句，去重后建池；玩家从池里说，电脑只负责接龙和校验。"),
            ("h", "四、边界"),
            ("b", "赠答关系只覆盖约 1.2% 的诗，是“下限”不是“全部”：很多赠答写在诗题之外。\n"
                  "“名句/代表诗”是按意象密度和字数挑的启发式，不是学术意义上的代表作。\n"
                  "异体字、通行本差异仍在：比如《静夜思》在《全唐诗》里作“床前看月光”。\n"
                  "风格相似度只反映用字习惯，不评价诗的好坏。"),
            ("h", "五、文件"),
            ("b", "src/loader.py       读 JSON、清洗、繁简转换\n"
                  "src/features.py     意象/季节词频\n"
                  "src/build_cache.py  生成 data/poems_full.csv\n"
                  "src/query_engine.py 查询、档案、比较、关系、飞花令（纯逻辑）\n"
                  "src/query_gui.py    这个图形界面\n"
                  "src/query_cli.py    命令行版（备用）\n"
                  "output/             八张分析图 + 十三张中间表"),
        ]
        for tag, content in blocks:
            text.insert("end", content + "\n", tag)
        text.configure(state="disabled")

    # ------------------------------------------------------------------
    # 数据载入 & 状态
    # ------------------------------------------------------------------
    def _bind_poet_combo(self, cb, var, action):
        """让比人/关系页的诗人框支持直接输入姓名。"""
        var.trace_add("write", lambda *args: self._filter_poet_combo(cb, var))
        cb.bind("<Return>", lambda event: action())
        cb.bind("<<ComboboxSelected>>",
                lambda event: cb.configure(values=self.all_poets or []))
        cb.bind("<FocusIn>", lambda event: self._restore_poet_values(cb, var))

    def _restore_poet_values(self, cb, var):
        text = (var.get() or "").strip()
        if self.all_poets and (not text or text in self.all_poets):
            cb.configure(values=self.all_poets)

    def _filter_poet_combo(self, cb, var):
        if not self.all_poets:
            return
        text = (var.get() or "").strip()
        if not text or text == "（不选）":
            cb.configure(values=self.all_poets)
            return
        matches = [n for n in self.all_poets if text in n]
        cb.configure(values=matches[:300] if matches else self.all_poets)

    # ------------------------------------------------------------------
    def _load_data(self):
        self.set_status("正在载入 57,598 首诗…")
        self.update_idletasks()
        try:
            q.get_df()
        except Exception as exc:
            self.set_status("载入失败：%s" % exc, "error")
            messagebox.showerror("载入失败", str(exc))
            return
        stats = q.corpus_stats()
        self.corpus_label.configure(
            text="%s 首\n%s 位诗人 · 本地离线" % (
                fmt_int(stats["诗作总数"]), fmt_int(stats["有名有姓的诗人"])))
        self.all_poets = q.poet_names()
        poets = self.all_poets[:500]
        self.search_poet_cb.configure(values=[q.ALL] + poets)
        self.search_genre_cb.configure(values=[q.ALL] + q.genres())
        self.profile_cb.configure(values=poets)
        self.compare_a_cb.configure(values=self.all_poets)
        self.compare_b_cb.configure(values=self.all_poets)
        self.rel_a_cb.configure(values=self.all_poets)
        self.rel_b_cb.configure(values=["（不选）"] + self.all_poets)
        self.ready = True
        self.set_status("就绪 · 数据已载入", "ok")
        self._show_search_placeholder()
        threading.Thread(target=self._warmup, daemon=True).start()
        self.after(300, self._poll_warmup)

    def _warmup(self):
        try:
            q._poet_matrix()
            q._edges()
            self._warmup_msg = "就绪 · 风格模型已预热"
        except Exception as exc:
            self._warmup_msg = "就绪（风格模型预热失败：%s）" % exc
        # 后台线程不碰 Tk，主线程会轮询 _warmup_msg

    def _poll_warmup(self):
        if self._warmup_msg:
            self.set_status(self._warmup_msg, "ok")
            self._warmup_msg = None
        else:
            self.after(300, self._poll_warmup)

    def set_status(self, text, kind="info"):
        colors = {"info": MUTED, "ok": GREEN, "warn": "#9a6a1f", "error": "#a33a2a"}
        self.status_var.set(text)
        self.status_label.configure(fg=colors.get(kind, MUTED))

    def _on_close(self):
        if self.timer_id:
            self.after_cancel(self.timer_id)
        self.destroy()


def main():
    app = QueryApp()
    app.mainloop()


if __name__ == "__main__":
    main()
