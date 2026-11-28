#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
epic_lib_cn.py — Epic Games Launcher v2 (eglv2) 库游戏名汉化工具

原理: EGLv2 库界面显示的游戏名直接来自本地 catalog 缓存
  %LOCALAPPDATA%/com.epicgames.eglv2/cache/prod/catalog-cache.json
  条目结构: {"items": {<itemId>: {"item": {"title": ...}, "expiresAt", "cachedAt"}}, "locale"}
改写 item.title 并把 expiresAt 推远(启动器信任未过期缓存不重拉)即可全链路生效。
经 PoC 验证: 列表/搜索/详情/按钮均显示新名, 启动器运行与关闭均不会回写覆盖。

用法:
  python epic_lib_cn.py scan                     # 查看库内游戏当前名/是否中文/映射结果
  python epic_lib_cn.py map [--limit N] [--sleep S]  # 构建中文名映射(Steam商店搜索API在线查询)
  python epic_lib_cn.py apply [--kill]           # 汉化写回(启动器须关闭; --kill 自动结束启动器)
  python epic_lib_cn.py restore                  # 还原全部原始名

数据文件(存于本脚本同级 data/):
  name_map.json         英文名 -> 中文名映射缓存
  custom_map.json       手动映射(优先级最高), 形如 {"Grand Theft Auto V Enhanced": "侠盗猎车手5"}
  original_titles.json  首次 apply 时的原始 title/expiresAt 备份(restore 依据)
"""
import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HOME = os.path.expanduser("~")
EGLV2 = os.path.join(HOME, "AppData", "Local", "com.epicgames.eglv2")
CATALOG_PATH = os.path.join(EGLV2, "cache", "prod", "catalog-cache.json")
ACCOUNT_DIR = os.path.join(EGLV2, "cache", "prod", "account")
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
NAME_MAP_PATH = os.path.join(DATA_DIR, "name_map.json")
CUSTOM_MAP_PATH = os.path.join(DATA_DIR, "custom_map.json")
ORIGINAL_PATH = os.path.join(DATA_DIR, "original_titles.json")
# PoC 时期的备份 (可选): 环境变量 EPICLIBCN_POC_BACKUP 指向旧 catalog 备份时, apply 会
# 自动把历史试验名还原后再正常汉化; 一般用户无需配置。
POC_BACKUP = os.environ.get("EPICLIBCN_POC_BACKUP", "")

STORESEARCH = "https://store.steampowered.com/api/storesearch/?term={term}&cc=CN&l=schinese"
# 可选代理: 仅在直连 Steam 失败时使用, 通过环境变量 EPICLIBCN_PROXY 提供 (如 http://127.0.0.1:7890)
PROXY = os.environ.get("EPICLIBCN_PROXY", "")
TEN_YEARS_MS = 315360000000  # 10 年, 防止缓存过期被云端英文名覆盖
CN_RE = re.compile(r"[\u4e00-\u9fff]")


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def find_library_cache():
    """定位当前账号的 library-cache.json, 返回库内游戏 itemId 集合。"""
    if not os.path.isdir(ACCOUNT_DIR):
        print("未找到 account 目录:", ACCOUNT_DIR)
        sys.exit(1)
    items = set()
    for acc in os.listdir(ACCOUNT_DIR):
        lib = os.path.join(ACCOUNT_DIR, acc, "library-cache.json")
        if os.path.isfile(lib):
            d = load_json(lib)
            for it in d.get("items", []):
                if it.get("owned") and it.get("recordType") == "APPLICATION":
                    app_id = it.get("appId") or {}
                    iid = app_id.get("itemId")
                    if iid:
                        items.add(iid)
    return items


def load_catalog():
    return load_json(CATALOG_PATH)


def norm(s):
    """规范化英文名: 去商标符号/标点/多余空白, 转小写。"""
    s = s.replace("™", "").replace("®", "").replace("©", "")
    s = s.lower()
    s = re.sub(r"[^\w\s\u4e00-\u9fff]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def strip_cn(s):
    """去掉字符串中的中文片段后规范化(用于比较 Steam 中文名的英文骨架)。"""
    return norm(CN_RE.sub(" ", s))


CN_EDITION_WORDS = {
    "增强版": "enhanced", "重制版": "remastered", "决定版": "definitive",
    "终极版": "definitive", "年度版": "year", "完整版": "complete",
    "黄金版": "gold", "传奇版": "legendary", "豪华版": "deluxe",
    "标准版": "standard", "合集": "collection", "演示版": "demo",
}
EN_EDITION_WORDS = [
    "enhanced", "remastered", "definitive", "ultimate", "game of the year",
    "goty", "complete edition", "gold edition", "deluxe edition",
    "legendary edition", "standard edition", "demo", "year edition",
]


def edition_mismatch(q_norm, cn_name, r_eng):
    """版本词校验: 结果名与查询名的版本/续作词不一致 -> 视为错配。"""
    for cn_w, en_w in CN_EDITION_WORDS.items():
        if cn_w in cn_name and en_w not in q_norm:
            return True
    tail_num = re.search(r"(\d+)\s*$", cn_name)
    if tail_num and not re.search(r"(\d+)\s*$", q_norm):
        return True  # 结果带续作数字而查询名没有(如《异形: 隔离 2》 vs "Alien: Isolation")
    for en_w in EN_EDITION_WORDS:
        if en_w in q_norm:
            r_all = r_eng + " " + cn_name
            if not any(c in r_all for c in CN_EDITION_WORDS):
                return True  # 查询带版本词而结果完全没有
    return False


def match_score(query_title, result_name):
    """给 Steam 返回的(中文)名打排序分; 版本词不符直接排除。

    分数只决定回验顺序, 采纳与否一律由 appdetails 英文名回验决定。
    """
    if not CN_RE.search(result_name):
        return None
    q = norm(query_title)
    r_eng = strip_cn(result_name)
    if edition_mismatch(q, result_name, r_eng):
        return None
    if not r_eng or r_eng == q:
        return 1.0
    return difflib.SequenceMatcher(None, r_eng, q).ratio()


def appdetails_name(app_id, timeout=15):
    """拿 Steam app 的英文官方名(appdetails 默认语言), 用于纯中文名候选回验。"""
    url = f"https://store.steampowered.com/api/appdetails?appids={app_id}&l=english"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 epic-lib-cn"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            d = json.loads(resp.read().decode("utf-8"))
        return (d.get(str(app_id), {}).get("data") or {}).get("name")
    except Exception:
        return None


def fetch_storesearch(term, timeout=15):
    """查询 Steam 商店搜索 API; 先直连, 失败自动换 NAS 代理。"""
    url = STORESEARCH.format(term=urllib.parse.quote(term))
    headers = {"User-Agent": "Mozilla/5.0 epic-lib-cn"}
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        pass
    proxy_handler = urllib.request.ProxyHandler(
        {"http": PROXY, "https": PROXY}
    )
    opener = urllib.request.build_opener(proxy_handler)
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def lookup_cn(title, sleep_s, stats, verify_cache=None):
    """对单个英文 title 查询中文名; 返回 (中文名或None, steamId或None)。

    含中文候选按排序分逐个用 appdetails 英文名回验(nom(en)==查询名),
    统一防住续作/版本词/DLC 错配。
    """
    time.sleep(sleep_s)
    term = re.sub(r"[《》™®©]+", "", title).strip()
    try:
        data = fetch_storesearch(term)
    except Exception as e:
        stats["errors"] += 1
        print(f"    [warn] 查询失败: {e}")
        return None, None
    q = norm(title)
    cands = []
    for item in data.get("items", []):
        name = item.get("name", "")
        score = match_score(title, name)
        if score is not None and item.get("id"):
            cands.append((score, name, item["id"]))
    cands.sort(reverse=True)
    if verify_cache is None:
        verify_cache = {}
    for _score, name, app_id in cands[:4]:
        if app_id in verify_cache:
            en = verify_cache[app_id]
        else:
            time.sleep(sleep_s)
            en = appdetails_name(app_id)
            verify_cache[app_id] = en
        if en and norm(en) == q:
            return name, app_id
    return None, None


def cmd_scan(_args):
    catalog = load_catalog()
    owned = find_library_cache()
    rows = []
    for iid in owned:
        entry = catalog["items"].get(iid)
        if not entry:
            rows.append((iid[:12], "(catalog 缓存缺失)", False, "-"))
            continue
        title = entry["item"].get("title", "")
        rows.append((iid[:12], title, bool(CN_RE.search(title)), "-"))
    rows.sort(key=lambda r: (not r[2], r[1]))
    cn = sum(1 for r in rows if r[2])
    print(f"库内游戏: {len(rows)} | Epic 官方中文: {cn} | 待汉化: {len(rows) - cn}")
    name_map = load_json(NAME_MAP_PATH) if os.path.isfile(NAME_MAP_PATH) else {}
    custom = load_json(CUSTOM_MAP_PATH) if os.path.isfile(CUSTOM_MAP_PATH) else {}
    for iid, title, has_cn, _ in rows:
        if has_cn:
            tag = "[官方中文]"
        elif norm(title) in custom:
            tag = "[自定义]"
        elif norm(title) in name_map:
            tag = "[已映射]"
        else:
            tag = "[未映射]"
        print(f"  {tag:8} {title}")


def cmd_map(args):
    catalog = load_catalog()
    owned = find_library_cache()
    name_map = load_json(NAME_MAP_PATH) if os.path.isfile(NAME_MAP_PATH) else {}
    custom = load_json(CUSTOM_MAP_PATH) if os.path.isfile(CUSTOM_MAP_PATH) else {}

    todo = []
    for iid in owned:
        entry = catalog["items"].get(iid)
        if not entry:
            continue
        title = entry["item"].get("title", "")
        if not title or CN_RE.search(title) or norm(title) in custom:
            continue
        cached = name_map.get(norm(title))
        if cached and cached.get("cn"):
            continue  # 已命中, 永不重查
        if cached and not args.retry_empty:
            continue  # 曾查过未命中, 默认跳过
        todo.append((norm(title), title))
    todo.sort(key=lambda x: x[0])
    if args.limit:
        todo = todo[: args.limit]
    print(f"待查询: {len(todo)} (缓存已有 {len(name_map)} 条)")
    stats = {"errors": 0}
    for i, (key, title) in enumerate(todo):
        print(f"[{i + 1}/{len(todo)}] {title}")
        cn, sid = lookup_cn(title, args.sleep, stats)
        if cn:
            name_map[key] = {"cn": cn, "steam_id": sid, "title_en": title}
            print(f"    -> {cn}")
        else:
            name_map[key] = {"cn": None, "steam_id": None, "title_en": title}
            print("    -> (未找到中文名, 留英文)")
        # 每条落盘一次, 中断不丢进度
        save_json(NAME_MAP_PATH, name_map)
    got = sum(1 for v in name_map.values() if v.get("cn"))
    print(f"完成. 映射缓存共 {len(name_map)} 条, 其中取得中文名 {got} 条, 查询错误 {stats['errors']} 次.")


def launcher_running():
    r = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq EpicGamesLauncher.exe"],
        capture_output=True, text=True,
    )
    return "EpicGamesLauncher.exe" in (r.stdout or "")


def kill_launcher():
    subprocess.run(["taskkill", "/IM", "EpicGamesLauncher.exe", "/F"],
                   capture_output=True, text=True)
    time.sleep(4)



def clean_title(s):
    """去除书名号 (Epic 官方中文标题自带《》), 统一与其他来源一致的命名风格。"""
    out = s.replace("《", "").replace("》", "")
    return re.sub(r"\s+", " ", out).strip()

def load_community():
    """内置社区译名包 (与 GUI 版共用)。"""
    path = os.path.join(DATA_DIR, "community_names.json")
    if not os.path.isfile(path):
        return {}
    d = load_json(path)
    if not isinstance(d, dict):
        return {}
    out = {}
    for k, v in d.items():
        cn = v.get("cn") if isinstance(v, dict) else v
        if isinstance(cn, str) and cn.strip():
            out[k] = {"cn": cn.strip(), "title_en": k}
    return out


def cmd_apply(args):
    if launcher_running():
        if args.kill:
            print("启动器运行中, 按要求结束它...")
            kill_launcher()
        else:
            print("错误: Epic 启动器正在运行, 写回会被覆盖. 先关闭启动器, 或使用 --kill.")
            sys.exit(1)
    catalog = load_catalog()
    owned = find_library_cache()
    name_map = load_json(NAME_MAP_PATH) if os.path.isfile(NAME_MAP_PATH) else {}
    custom = load_json(CUSTOM_MAP_PATH) if os.path.isfile(CUSTOM_MAP_PATH) else {}

    originals = load_json(ORIGINAL_PATH) if os.path.isfile(ORIGINAL_PATH) else {}
    poc_bak = load_json(POC_BACKUP) if os.path.isfile(POC_BACKUP) else None
    # 合并社区译名包 (Steam 官方已命中的优先保留; 空值条目由社区包填充/覆盖)
    community = load_community()
    for k, v in community.items():
        ex = name_map.get(k)
        if not ex or not ex.get("cn"):
            name_map[k] = v

    changed, kept_official, unmatched, cleaned_n = 0, 0, [], 0
    now_ms = int(time.time() * 1000)
    for iid in owned:
        entry = catalog["items"].get(iid)
        if not entry:
            continue
        item = entry["item"]
        title = item.get("title", "")
        # 记录原始值(仅首次; POC 试验名不属于原始值, 用 PoC 备份替代)
        if iid not in originals:
            orig_title = title
            if "【POC】" in title and poc_bak and iid in poc_bak.get("items", {}):
                bak = poc_bak["items"][iid]["item"].get("title", "")
                if bak:
                    orig_title = bak
                    item["title"] = bak
                    entry["expiresAt"] = poc_bak["items"][iid].get("expiresAt", entry["expiresAt"])
                    entry["cachedAt"] = poc_bak["items"][iid].get("cachedAt", entry.get("cachedAt"))
                    title = bak
            originals[iid] = {
                "title": orig_title,
                "expiresAt": entry.get("expiresAt"),
                "cachedAt": entry.get("cachedAt"),
            }
        if not title:
            continue
        # 统一去除书名号 (Epic 官方标题自带《》), 不论内容是否中文
        if "《" in title or "》" in title:
            cleaned = clean_title(title)
            if cleaned != title:
                item["title"] = cleaned
                entry["expiresAt"] = now_ms + TEN_YEARS_MS
                cleaned_n += 1
                title = cleaned
        if CN_RE.search(title):
            kept_official += 1
            continue
        key = norm(title)
        cn = custom.get(key) or (name_map.get(key) or {}).get("cn")
        if not cn:
            unmatched.append(title)
            continue
        item["title"] = cn
        entry["expiresAt"] = now_ms + TEN_YEARS_MS
        changed += 1

    save_json(CATALOG_PATH, catalog)
    save_json(ORIGINAL_PATH, originals)
    total = kept_official + changed + len(unmatched)
    print(f"写回完成: 共 {total} 个库内游戏")
    print(f"  Epic 官方中文(保留): {kept_official} (去书名号统一: {cleaned_n})")
    print(f"  本次汉化(Steam映射/自定义): {changed}")
    print(f"  未匹配到中文名(留英文): {len(unmatched)}")
    if unmatched:
        for t in unmatched[:20]:
            print(f"    - {t}")
        if len(unmatched) > 20:
            print(f"    ... 等共 {len(unmatched)} 条")
    print("可启动 Epic 启动器查看效果; python epic_lib_cn.py restore 可一键还原.")


def cmd_restore(_args):
    if launcher_running():
        print("启动器运行中, 按要求结束它...")
        kill_launcher()
    if not os.path.isfile(ORIGINAL_PATH):
        print("没有 original_titles.json 备份, 无需还原.")
        return
    catalog = load_catalog()
    originals = load_json(ORIGINAL_PATH)
    n = 0
    for iid, orig in originals.items():
        entry = catalog["items"].get(iid)
        if not entry:
            continue
        entry["item"]["title"] = orig["title"]
        if orig.get("expiresAt"):
            entry["expiresAt"] = orig["expiresAt"]
        if orig.get("cachedAt"):
            entry["cachedAt"] = orig["cachedAt"]
        n += 1
    save_json(CATALOG_PATH, catalog)
    print(f"已还原 {n} 个游戏的原始名称. 可删除 original_titles.json 或保留.")


def main():
    ap = argparse.ArgumentParser(description="EGLv2 库游戏名汉化工具")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scan")
    p_map = sub.add_parser("map")
    p_map.add_argument("--limit", type=int, default=0, help="本次最多查询数(0=不限)")
    p_map.add_argument("--sleep", type=float, default=1.2, help="请求间隔秒")
    p_map.add_argument("--retry-empty", action="store_true", help="重查之前未命中的条目")
    p_apply = sub.add_parser("apply")
    p_apply.add_argument("--kill", action="store_true", help="自动结束运行中的启动器")
    sub.add_parser("restore")
    args = ap.parse_args()
    os.makedirs(DATA_DIR, exist_ok=True)
    {"scan": cmd_scan, "map": cmd_map, "apply": cmd_apply, "restore": cmd_restore}[args.cmd](args)


if __name__ == "__main__":
    main()
