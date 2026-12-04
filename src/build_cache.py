# -*- coding: utf-8 -*-
"""
build_cache.py  ——  生成查询台专用缓存

原始的 poems.csv 只有 9 列，而且为了省体积把「正文繁」丢掉了。
查询台要做意象筛选（月/酒/山/水……），必须用繁体原文统计——简体里
「雲」和「云」合并了，直接数字会混进「诗云」的「云」。

所以这里把 loader + features 跑一遍，把「正文繁」、10 个意象列、
4 个季节列、意象总数一起存成 data/poems_full.csv。
查询台启动时直接读这个文件，不再每次重算。

用法（在 src 目录下）：
    python build_cache.py          # 已有缓存就跳过
    python build_cache.py --force  # 强制重建
"""

import os
import sys
import time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import loader
import features

BASE_DIR = os.path.dirname(HERE)
DATA_DIR = os.path.join(BASE_DIR, "data")
CACHE = os.path.join(DATA_DIR, "poems_full.csv")


def build(force=False):
    if os.path.exists(CACHE) and not force:
        size = os.path.getsize(CACHE) / 1024 / 1024
        print("缓存已存在：%s（%.1f MB），跳过。加 --force 可重建。" % (CACHE, size))
        return CACHE

    t0 = time.time()
    print("1/2  读取 58 个 JSON 分片并清洗……")
    df = loader.build(save=False)
    print("      得到 %d 首诗，用时 %.1f 秒" % (len(df), time.time() - t0))

    print("2/2  统计意象、季节特征……")
    df = features.build_features(df)
    print("      特征列：%s" % ", ".join(df.columns[-15:]))

    os.makedirs(DATA_DIR, exist_ok=True)
    df.to_csv(CACHE, index=False, encoding="utf-8-sig")
    size = os.path.getsize(CACHE) / 1024 / 1024
    print("完成：%s（%.1f MB，总用时 %.1f 秒）" % (CACHE, size, time.time() - t0))
    return CACHE


if __name__ == "__main__":
    build(force="--force" in sys.argv)
