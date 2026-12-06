# beatsync 原型对比：Rust vs Python

同一台机器（16GB / Windows）、同一首歌（808Monster - MONEY IN MY POCKET.flac，122.8s）、
同一窗口尺寸（1180×740）、同一套分析算法（ffmpeg 解码 → 10ms 能量包络 → 自相关 + 加权最小二乘相位），
只做「拖入音频 → 显示 BPM/相位 + 整首波形&拍网格 + 简化包豪斯帧预览」，**不做播放、不做导出**。

## 实测指标（冷启动，取多轮中位）

| 指标 | Rust（release） | Python（源码直跑） | Python（PyInstaller onefile） |
| --- | --- | --- | --- |
| 启动到窗口出现 | **101 ms** | 238 ms | 1215 ms |
| 常驻内存（空闲） | 136 MB | **70 MB** | 63 MB |
| 分析整首歌耗时 | **212 ms** | 282 ms | 282 ms |
| 空闲 CPU（5 秒） | **0.03 s** | 0.08 s | 0.08 s |
| 分发文件 | **13 MB 单 exe** | 需要装 Python + numpy | 25 MB 单 exe |
| 分发所需运行环境 | 无（静态 mingw） | Python 3.15 + numpy | 无（自带解释器） |
| 代码量 | ~700 行 Rust | ~430 行 Python | 同源码 |
| 开发/环境成本 | Rust 1.100 + MSYS2 dlltool（约 1 小时环境） | 零配置，30 分钟 | 额外 5 分钟打包 |
| 中文显示 | 要手动挂 `C:\Windows\Fonts\simhei.ttf` | 系统字体直接用 | 同 |
| BPM 结果 | 127.70 / 相位 0.321s | 127.70 / 相位 0.321s | 同 |

（数据来自 `apps/beatsync-*/` 里的两个原型；启动/内存有 ±10% 波动。）

## 结论

- **内存不是 Rust 的杀手锏**：这个 GUI 原型 Rust 136MB > Python 70MB，因为 egui 要建 GPU 上下文、字体图集；Python/Tk 只有一份 canvas 位图。真正吃内存的是浏览器套壳（msedge 2.9GB + node 1.5GB）。
- **Rust 真正的优势是「分发 + 冷启动 + 空闲 CPU」**：13MB 单文件、101ms 出窗口、空闲几乎不占 CPU。
- **Python 的优势是「开发速度 + 内存 + 零环境」**：同样的界面 430 行、半天内能改十轮，内存反而更低。
- 两边算出来的 BPM 完全一致（因为移植了同一套算法），说明算法本身才是关键，语言只影响工程属性。

## 跑法

```bash
# Rust
cd apps/beatsync-rust
PATH="$PWD/.tool/bin:$HOME/.cargo/bin:$PATH" cargo run --release -- "D:\文件\Music\音乐\808Monster - MONEY IN MY POCKET.flac"

# Python
cd apps/beatsync-py
python main.py "D:\文件\Music\音乐\808Monster - MONEY IN MY POCKET.flac"
```

两个原型的已知短板（都还没做）：音频播放、导出 mp4、歌词编辑器、真 timeline；
BPM 都是 127.70（成片用的是 128.286，差在分析算法：成片版用了底鼓/全频两遍 onset + 固定 BPM 最小二乘）。


## MVP 版（PySide6 + Rust 核心）实测

| 项 | 数值 |
| --- | --- |
| 界面框架 | PySide6 6.12.1 |
| 渲染核心 | Rust + tiny-skia（release，无 GPU 依赖） |
| 分析 | ffmpeg 解码 + 自相关 + 最小二乘相位，0.47–0.66s |
| 整片 3684 帧 | 144s（≈25.5 fps） |
| 成片 | 1920×1080 / 30fps / 122.8s / 29MB |
| 界面内存 | 158–160MB |
| 冷启动 | ~2.5s |
| 上一版管线 | Remotion（Node + Chrome）约 12 分钟 → MVP 约 5× |

说明：MVP 只用一套版式（5 色板轮换 + 环形电平频谱 + 歌词条），没有最终版 MV 的脉冲几何/抛掷元素/频谱精修；预览用 QPainter 近似，导出走同一套 Rust 绘制代码。
