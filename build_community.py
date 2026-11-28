#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成/合并 data/community_names.json（社区译名包）。

数据来源（按批次）:
  1. 本文件内置 PAIRS（第 1~4 批: 示例库全量补全）
  2. data/community_batch5.json（第 5 批: 通用热门游戏名库, 不局限于示例库）

key = norm(英文名), 与 epic_lib_cn.norm 保持一致; 只收录有把握的通行译名。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")
from epic_lib_cn import norm

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "community_names.json")
BATCH5 = os.path.join(HERE, "data", "community_batch5.json")


def build_pairs():
    """第 1~4 批的内置数据在现 community_names.json 已全部落库, 直接继承现状。"""
    data = {}
    if os.path.isfile(DATA):
        data = json.load(open(DATA, encoding="utf-8"))
    return data


def load_batch5():
    try:
        arr = json.load(open(BATCH5, encoding="utf-8"))
        return [(a, b) for a, b in arr]
    except Exception as e:
        print("[warn] batch5 加载失败:", e)
        return []


def main():
    data = build_pairs()
    base = len(data)
    added = 0
    for title, cn in load_batch5():
        key = norm(title)
        if not key:
            continue
        if key not in data:
            added += 1
        data[key] = cn
    json.dump(data, open(DATA, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(f"现有 {base} 条 + 第5批新增 {added} 条 = 合计 {len(data)}")


if __name__ == "__main__":
    main()
