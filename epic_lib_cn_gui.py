#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EpicLibCN — Epic Games Launcher v2 库游戏名汉化工具 (GUI)

数据源优先级:
  1. 本机自定义     <exe目录>/data/custom_map.json
  2. 在线社区译名包  GitHub 仓库 data/community_names.json (jsDelivr CDN, 启动时自动尝试)
  3. 内置社区译名包  本地 data/community_names.json (离线兜底)
  4. Steam 官方简中  data/name_map.json (首次运行可用"在线补全"重新构建)
  5. Epic 官方中文   catalog 缓存自带 (直接保留)

仅支持 EGLv2 Preview (数据目录 %LOCALAPPDATA%/com.epicgames.eglv2)。
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0] if getattr(sys, "frozen", False) else __file__))
DATA_DIR = os.path.join(APP_DIR, "data")
CUSTOM_PATH = os.path.join(DATA_DIR, "custom_map.json")
COMMUNITY_PATH = os.path.join(DATA_DIR, "community_names.json")
NAME_MAP_PATH = os.path.join(DATA_DIR, "name_map.json")
ONLINE_CACHE_PATH = os.path.join(DATA_DIR, "community_names.online.json")
ORIGINAL_PATH = os.path.join(DATA_DIR, "original_titles.json")

# 开源仓库的数据地址 (运行时实时读取最新译名包; 改仓库名/分支后同步修改这里)
REPO = "superxyline/epic-lib-cn"
BRANCH = "main"
ONLINE_URLS = [
    f"https://cdn.jsdelivr.net/gh/{REPO}@{BRANCH}/data/community_names.json",
    f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/data/community_names.json",
]

LAUNCHER_EXE = "EpicGamesLauncher.exe"
TEN_YEARS_MS = 315360000000


def app_data_dir():
    """EGLv2 数据目录 (标准路径, 不存在则提示未安装)。"""
    home = os.path.expanduser("~")
    return os.path.join(home, "AppData", "Local", "com.epicgames.eglv2")


def catalog_path():
    return os.path.join(app_data_dir(), "cache", "prod", "catalog-cache.json")


def find_library_ids(cat_dir):
    ids = set()
    acc_dir = os.path.join(cat_dir, "cache", "prod", "account")
    if not os.path.isdir(acc_dir):
        return ids
    for acc in os.listdir(acc_dir):
        lib = os.path.join(acc_dir, acc, "library-cache.json")
        if os.path.isfile(lib):
            d = json.load(open(lib, encoding="utf-8"))
            for it in d.get("items", []):
                if it.get("owned") and it.get("recordType") == "APPLICATION":
                    iid = (it.get("appId") or {}).get("itemId")
                    if iid:
                        ids.add(iid)
    return ids


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def fetch_online(timeout=8):
    """拉取在线社区译名包; 任一源成功即返回 dict, 全部失败返回 None。"""
    for url in ONLINE_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "EpicLibCN"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict) and data:
                json.dump(data, open(ONLINE_CACHE_PATH, "w", encoding="utf-8"),
                          ensure_ascii=False, indent=1)
                return data
        except Exception:
            continue
    return None


def launcher_running():
    try:
        r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {LAUNCHER_EXE}"],
                           capture_output=True, text=True, creationflags=0x08000000)
        return LAUNCHER_EXE in (r.stdout or "")
    except Exception:
        return False


def kill_launcher():
    subprocess.run(["taskkill", "/IM", LAUNCHER_EXE, "/F"],
                   capture_output=True, text=True, creationflags=0x08000000)
    time.sleep(4)


class App:
    def __init__(self, root):
        self.root = root
        root.title("EpicLibCN — Epic 库游戏名汉化")
        root.geometry("880x620")
        self.rows = []  # (itemId, 原名, 新名, 来源)
        self._build_ui()
        self.after_init()

    def _build_ui(self):
        top = ttk.Frame(self.root, padding=6)
        top.pack(fill="x")
        self.lbl_path = ttk.Label(top, text=f"EGLv2: {app_data_dir()}", foreground="#555")
        self.lbl_path.pack(anchor="w")
        btns = ttk.Frame(top)
        btns.pack(fill="x", pady=4)
        self.btn_scan = ttk.Button(btns, text="扫描库", command=lambda: self.run(self.scan))
        self.btn_online = ttk.Button(btns, text="刷新在线译名包", command=lambda: self.run(self.refresh_online))
        self.btn_apply = ttk.Button(btns, text="一键汉化", command=lambda: self.run(self.apply))
        self.btn_restore = ttk.Button(btns, text="还原原名", command=lambda: self.run(self.restore))
        self.btn_import = ttk.Button(btns, text="导入译名包", command=self.import_pack)
        for b in (self.btn_scan, self.btn_online, self.btn_apply, self.btn_restore, self.btn_import):
            b.pack(side="left", padx=3)

        cols = ("orig", "new", "src")
        self.tree = ttk.Treeview(self.root, columns=cols, show="headings", height=18)
        for c, w, t in (("orig", 340, "当前显示名"), ("new", 300, "汉化名"), ("src", 110, "来源")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=6)

        bottom = ttk.Frame(self.root, padding=6)
        bottom.pack(fill="x")
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(fill="x")
        self.status = ttk.Label(bottom, text="就绪", foreground="#333")
        self.status.pack(anchor="w")

    def after_init(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        if not os.path.isfile(catalog_path()):
            self.status.config(text="未检测到 Epic Games Launcher v2 (eglv2) 数据目录", foreground="#b00")
            return
        self.run(self.scan)
        self.run(self.refresh_online, after=True)

    def run(self, fn, after=False):
        """后台线程执行 fn(self), 结束后可选自动续跑。"""
        def worker():
            try:
                nxt = fn()
                self.root.after(0, lambda: self._finish(fn, nxt))
            except Exception as exc:
                import traceback
                traceback.print_exc()
                msg = f"出错: {exc}"  # 立即固化, 避免 except 变量延迟访问的闭包坑
                self.root.after(0, lambda: self.status.config(text=msg, foreground="#b00"))
                self.root.after(0, lambda: self._enable(True))
        self._enable(False)
        threading.Thread(target=worker, daemon=True).start()

    def _finish(self, fn, nxt):
        self._enable(True)
        if isinstance(nxt, tuple) and nxt and nxt[0] == "scan":
            self.run(self.scan)

    def _enable(self, on):
        for b in (self.btn_scan, self.btn_online, self.btn_apply, self.btn_restore, self.btn_import):
            b.config(state="normal" if on else "disabled")

    def set_status(self, text, color="#333"):
        self.status.config(text=text, foreground=color)

    # ---------- 数据源合成 ----------
    def build_map(self):
        custom = load_json(CUSTOM_PATH, {}) or {}
        community = load_json(COMMUNITY_PATH, {}) or {}
        online = load_json(ONLINE_CACHE_PATH, None)
        if online is None:
            online = load_json(ONLINE_CACHE_PATH, {}) or {}
        name_map = load_json(NAME_MAP_PATH, {}) or {}
        merged = {}
        for src, weight in ((community, 1), (name_map, 2), (online, 3), (custom, 4)):
            for k, v in src.items():
                cn = v.get("cn") if isinstance(v, dict) else v
                if isinstance(cn, str) and cn.strip():
                    merged[k] = {"cn": cn.strip(), "src": src_name(weight)}
        return merged

    # ---------- 动作 ----------
    def scan(self):
        self.set_status("扫描中...")
        cat = load_json(catalog_path())
        if not cat:
            raise RuntimeError("catalog-cache.json 读取失败")
        ids = find_library_ids(app_data_dir())
        merged = self.build_map()
        rows = []
        for iid in ids:
            e = cat["items"].get(iid)
            if not e:
                continue
            title = e["item"].get("title", "")
            if not title:
                continue
            import re as _re
            key_src = norm_compat(title)
            if has_cn(title):
                new, src = title, "Epic官方"
            elif key_src in merged:
                new, src = merged[key_src]["cn"], merged[key_src]["src"]
            else:
                new, src = title, "保留英文"
            rows.append((iid, title, new, src))
        rows.sort(key=lambda r: (r[3] != "Epic官方", r[1].lower()))
        self.rows = rows
        self.root.after(0, lambda: self._fill(rows))
        n_cn = sum(1 for r in rows if has_cn(r[2]))
        self.root.after(0, lambda: self.set_status(
            f"库内 {len(rows)} 个游戏 | 汉化可用 {n_cn} | 剩余英文 {len(rows) - n_cn}",
            "#060"))
        return None

    def _fill(self, rows):
        self.tree.delete(*self.tree.get_children())
        for iid, orig, new, src in rows:
            tag = "cn" if has_cn(new) else ""
            self.tree.insert("", "end", values=(orig, new, src), tags=(tag,))
        self.tree.tag_configure("cn", foreground="#060")

    def refresh_online(self, after=False):
        self.set_status("拉取在线译名包...")
        data = fetch_online()
        if data:
            self.set_status(f"在线译名包已更新 ({len(data)} 条)", "#060")
        else:
            self.set_status("在线译名包不可达, 使用内置数据", "#a60")
        return ("scan",) if after else None

    def _check_launcher(self):
        if launcher_running():
            ok = messagebox.askyesno("EpicLibCN", "Epic 启动器正在运行, 必须关闭才能写回。\n现在自动结束启动器吗?")
            if ok:
                kill_launcher()
                return True
            return False
        return True

    def apply(self):
        if not self._check_launcher():
            return
        cat = load_json(catalog_path())
        if not cat:
            raise RuntimeError("catalog-cache.json 读取失败")
        ids = find_library_ids(app_data_dir())
        merged = self.build_map()
        originals = load_json(ORIGINAL_PATH, {}) or {}
        changed = 0
        now = int(time.time() * 1000)
        items = list(cat["items"].items())
        self.progress.config(maximum=len(items), value=0)
        for i, (iid, entry) in enumerate(items):
            if iid in ids:
                item = entry["item"]
                title = item.get("title", "")
                if iid not in originals:
                    originals[iid] = {"title": title,
                                      "expiresAt": entry.get("expiresAt"),
                                      "cachedAt": entry.get("cachedAt")}
                if title and not has_cn(title):
                    cn = (merged.get(norm_compat(title)) or {}).get("cn")
                    if cn:
                        item["title"] = cn
                        entry["expiresAt"] = now + TEN_YEARS_MS
                        changed += 1
            if i % 40 == 0:
                self.progress.config(value=i)
                self.root.update_idletasks()
        json.dump(cat, open(catalog_path(), "w", encoding="utf-8"),
                  ensure_ascii=False, separators=(",", ":"))
        json.dump(originals, open(ORIGINAL_PATH, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        self.progress.config(value=len(items))
        self.set_status(f"汉化完成: 本次写回 {changed} 个, 可启动 Epic 启动器查看", "#060")
        messagebox.showinfo("EpicLibCN", f"汉化完成, 本次写回 {changed} 个游戏名。\n"
                                         f"启动 Epic 启动器即可看到效果。")
        return ("scan",)

    def restore(self):
        if not self._check_launcher():
            return
        originals = load_json(ORIGINAL_PATH, {})
        if not originals:
            messagebox.showinfo("EpicLibCN", "没有备份记录, 无需还原。")
            return
        cat = load_json(catalog_path())
        n = 0
        for iid, orig in originals.items():
            e = cat["items"].get(iid)
            if not e:
                continue
            e["item"]["title"] = orig["title"]
            if orig.get("expiresAt"):
                e["expiresAt"] = orig["expiresAt"]
            if orig.get("cachedAt"):
                e["cachedAt"] = orig["cachedAt"]
            n += 1
        json.dump(cat, open(catalog_path(), "w", encoding="utf-8"),
                  ensure_ascii=False, separators=(",", ":"))
        self.set_status(f"已还原 {n} 个游戏的原名", "#060")
        return ("scan",)

    def import_pack(self):
        p = filedialog.askopenfilename(title="选择译名包 JSON",
                                       filetypes=[("JSON", "*.json")])
        if not p:
            return
        data = load_json(p)
        if not isinstance(data, dict) or not data:
            messagebox.showerror("EpicLibCN", "文件格式不对 (需要 {英文名: 中文名} 映射)")
            return
        custom = load_json(CUSTOM_PATH, {}) or {}
        n = 0
        for k, v in data.items():
            cn = v.get("cn") if isinstance(v, dict) else v
            if isinstance(cn, str) and cn.strip():
                custom[norm_compat(k)] = cn.strip()
                n += 1
        json.dump(custom, open(CUSTOM_PATH, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1, sort_keys=True)
        self.set_status(f"已导入 {n} 条到本机自定义映射", "#060")
        return ("scan",)


def has_cn(s):
    import re
    return bool(re.search(r"[\u4e00-\u9fff]", s))


def norm_compat(s):
    """与 CLI 版 norm 一致的规范化 (GUI 独立实现, 避免引入 CLI 依赖)。"""
    import re
    s = s.replace("™", "").replace("®", "").replace("©", "")
    s = s.lower()
    s = re.sub(r"[^\w\s\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def src_name(weight):
    return {1: "内置社区包", 2: "Steam官方", 3: "在线社区包", 4: "本机自定义"}[weight]


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
