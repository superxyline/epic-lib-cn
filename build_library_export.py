#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 data/epic_library_zh.json: 库内全部游戏的英文名→中文名完整对照（开源分享用）。
en=英文原名(取自 apply 时的原始备份), zh=当前显示名, source=译名来源。
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")
from epic_lib_cn import norm, CN_RE, CATALOG_PATH, find_library_cache, EGLV2

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "epic_library_zh.json")
NAME_MAP = os.path.join(HERE, "data", "name_map.json")
COMMUNITY = os.path.join(HERE, "data", "community_names.json")
CUSTOM = os.path.join(HERE, "data", "custom_map.json")
ORIGINAL = os.path.join(HERE, "data", "original_titles.json")


def load(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return {}


def main():
    cat = load(CATALOG_PATH)
    if not cat:
        print("catalog 读取失败")
        return
    ids = find_library_cache()
    originals = load(ORIGINAL)
    community = {k for k, v in load(COMMUNITY).items()
                 if (v.get("cn") if isinstance(v, dict) else v)}
    steam = {k for k, v in load(NAME_MAP).items()
             if (v.get("cn") if isinstance(v, dict) else v)}
    custom = load(CUSTOM)

    games = []
    for iid in ids:
        e = cat["items"].get(iid)
        if not e:
            continue
        zh = e["item"].get("title", "")
        orig = (originals.get(iid) or {}).get("title") or zh
        en = orig if not CN_RE.search(orig) else zh  # Epic 官方中文游戏无英文原名
        if zh == en and not CN_RE.search(zh):
            src = "none"
        elif CN_RE.search(orig):
            src = "epic"
        elif norm(en) in {k for k in custom if (isinstance(custom[k], str) and custom[k] == zh) or (isinstance(custom[k], dict) and custom[k].get("cn") == zh)}:
            src = "custom"
        elif norm(en) in community:
            src = "community"
        elif norm(en) in steam:
            src = "steam"
        else:
            src = "none"
        games.append({"en": en, "zh": zh, "source": src})
    games.sort(key=lambda g: g["en"].lower())
    out = {
        "meta": {
            "generator": "EpicLibCN",
            "repo": "https://github.com/superxyline/epic-lib-cn",
            "generated_at": time.strftime("%Y-%m-%d"),
            "note": "Epic Games Launcher v2 (eglv2) 库游戏名汉化对照表。en=英文原名, zh=中文显示名, source=epic|steam|community|none。配合 epic_lib_cn_gui.py 使用。",
        },
        "games": games,
    }
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n = sum(1 for g in games if g["source"] != "none")
    from collections import Counter
    print(f"导出 {len(games)} 个游戏, 已汉化 {n}, 来源分布: {dict(Counter(g['source'] for g in games))}")
    print("->", OUT)


if __name__ == "__main__":
    main()
