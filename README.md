# EpicLibCN — Epic Games Launcher v2 库游戏名汉化

针对 Epic Games Launcher v2（Preview，应用目录 `com.epicgames.eglv2`）的库游戏名汉化工具。
单文件 GUI 程序（`EpicLibCN.exe`），双击即用；也提供 CLI 版本（`epic_lib_cn.py`）。

## 原理

EGLv2 库界面显示的游戏名直接来自本地 catalog 缓存：

```
%LOCALAPPDATA%\com.epicgames.eglv2\cache\prod\catalog-cache.json
```

工具改写其中每个游戏的 `item.title` 并把 `expiresAt` 推远（启动器信任未过期缓存，
不会重拉云端英文名），从而让列表、搜索、详情页、按钮全链路显示中文。
实测：启动器运行中与关闭时均不会回写覆盖（0.123.0）；缓存 TTL 原本仅 30 分钟。

## 使用（GUI）

1. 下载 `EpicLibCN.exe`（与 `data/` 目录放在一起），双击运行；
2. 自动扫描库并列出「当前显示名 / 汉化名 / 来源」；
3. 关闭 Epic 启动器后点「一键汉化」，启动启动器即可看到效果；
4. 「还原原名」一键恢复全部原始名称（备份在 `data/original_titles.json`）；
5. 「刷新在线译名包」从本仓库实时拉取最新社区译名（jsDelivr CDN，失败自动降级内置包）；
6. 「导入译名包」可导入他人分享的 `{英文名: 中文名}` 映射 JSON。

## 译名来源（按优先级）

1. 本机自定义 `data/custom_map.json`
2. 在线社区译名包（本仓库 `data/community_names.json`，运行时实时读取）
3. 内置社区译名包（随软件分发）
4. Steam 官方简中标题（`data/name_map.json`，全部经 appid 英文名回验防错配）
5. Epic 官方中文标题（catalog 缓存自带，直接保留）
6. 其余保留英文

## 维护者：更新译名包

- 编辑 `data/community_names.json`（key 必须是 `norm()` 规范化后的英文名，
  可用 `build_community.py` 追加生成）；
- `data/name_map.json` 由 `python epic_lib_cn.py map` 构建（Steam 商店搜索 API +
  appdetails 回验；⚠️ 禁止并发运行多个 map 进程，会互相覆盖内存态污染数据；
  验证任何条目用 `appdetails?appids=<id>&l=english` 的 name 与 key 比对）；
- push 后用户端「刷新在线译名包」即可拿到最新数据。

## 已知限制

- EGLv2 仍在 Preview，缓存格式/路径/行为可能随版本变化（当前适配 0.123.0）；
- 库里混排的 Steam 外部源游戏（"XXX - Steam - 运行"）显示名归 Steam 管，不在本工具范围；
- Epic/Steam 官方都没维护中文标题的游戏，依赖社区译名包或自行导入。

## 开发与自行打包

环境要求：**Python 3.9+**（python.org 安装包自带 tkinter，无需额外 GUI 依赖），打包工具 PyInstaller 由脚本自动安装。

```bat
:: Windows 一键构建（推荐）：自动装 PyInstaller → 打包 exe → 组装分发目录
build.bat
```

构建产物为 `dist\EpicLibCN\`（含 `EpicLibCN.exe` 与 `data\`），整目录压缩即可分享。

手动命令：

```bash
# CLI（开发调试）
python epic_lib_cn.py scan|map|apply|restore
# GUI 打包
python -m PyInstaller --onefile --noconsole --name EpicLibCN epic_lib_cn_gui.py
```

> 注意：发布时务必把 `data\` 目录与 exe 放在一起（exe 运行时从自身目录读取内置译名包）；
> `data\custom_map.json`、`data\original_titles.json` 是用户本机数据，不要随包分发。

## 隐私说明

软件仅在本地读写上述 EGLv2 缓存文件、访问 Steam 商店公开 API 与本仓库的译名 JSON；
不收集、不上传任何用户数据。
