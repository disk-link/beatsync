# beatsync · 本地开发目录

这个目录是 beatsync 的开发工作区（界面 + Rust 核心 + 打包配置）。对外文档见仓库：

- 仓库：https://github.com/disk-link/beatsync
- 功能与用法：仓库 `README.md`
- 改动记录：仓库 `CHANGELOG.md`（开发中内容在 `Unreleased`）

### v2.7.0 功能包
- 预览 1:1、歌词逐词高亮与行级 ±0.1s、撤销/重做、分段拖动排序、预设缩略图与按 BPM 推荐、拖拽打开/最近工程/导出后开目录、片头封面、mp4/gif/PNG 序列与编码选项、检查更新、分析磁盘缓存。

### v2.8.3 版式与渐变
- 版式现在 8 种：包豪斯 / 录像带 / HUD / 拼贴 / 极简 / 瑞士网格 / 杂志排版 / 粗野大字。
- 自定义配色可设置多阶渐变（2–4 个色阶 + 角度），背景渐变、文字配色不变。

### v2.8.3 封面图层
- 「封面」现在是独立图层（图层对话框里），可调大小/透明度/偏移，不再绑定片头 3 秒；不想要就勾掉。

## 本目录结构

```
app.py              入口
gui.py              主界面（PySide6）
analysis.py         节奏/频谱/起音分析（v2 起为频谱通量 + DP 拍点跟踪）
project_builder.py  把分析结果与设置组装成 core 的 project.json
project_io.py       .bsproj 工程读写
lyrics_io.py        LRC/纯文本歌词解析
lyrics_netease.py   网易云搜索、取词、歌曲信息、封面
netease_ui.py       网易云对话框与后台线程
editors.py          分段 / 歌词编辑 / 自定义配色对话框
presets.py          内置与用户预设
cover_palette.py    从封面提取配色
lrc_backfill.py     音乐库批量补歌词
export_dialog.py    导出设置
i18n.py             中英文案
fonts/              打包字体（Anton / IBM Plex Mono / HarmonyOS Sans SC）
assets/             图标
beatsync.spec       PyInstaller 配置
```

## 开发运行

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python app.py
```

渲染核心在 `..\beatsync-core`，构建：

```powershell
cd ..\beatsync-core
cargo build --release
```

## 打包

```powershell
python -m PyInstaller beatsync.spec --noconfirm
# dist\beatsync.exe
```
