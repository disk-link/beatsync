# MusicTag v1.0.8.0 拆解笔记（2026-12-06）

起因：用户想给本地 1770 首音乐批量补网易云歌词，问 MusicTag 里有没有能复用的东西。
早先给的 `.7z` 包是加密的（需要密码）；这次给的 `MusicTag v1.0.8.0.zip` 未加密，可以直接拆。

## 包内容
- `MusicTag.exe`（WinForms 主程序，.NET）、`MusicTag.dll`（1.0MB，业务逻辑）、`MediaInfo.dll`、`SQLite.Interop.dll`、`System.Data.SQLite.dll`、`Newtonsoft.Json.dll`、`Fkosoft.FontAwesome4.dll`。
- 带 `MusicTag.db`（SQLite）与 `temp/Log/*.log`（AutoMatchTags、ClearTags 日志），说明它的"自动匹配标签"是本地库 + 在线源联合匹配。

## 它的在线源（从 DLL 的 UTF-16 字符串里扒出来的）
- 网易云：
  - 搜索 `http://music.163.com/weapi/cloudsearch/pc`（**weapi = AES-128-CBC 两次 + RSA 加密参数**）
  - 专辑 `http://music.163.com/weapi/v1/album/{0}`、详情 `http://music.163.com/weapi/v3/song/detail`
  - 歌词 `http://music.163.com/api/song/lyric?os=pc&id={0}&lv=-1&kv=-1&tv=-1`
- QQ 音乐：搜索 `https://c.y.qq.com/soso/fcgi-bin/client_search_cp?...`，歌词 `https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg?songmid={0}&g_tk=5381&format=jsonp`
- 酷狗：搜索 `http://mobilecdn.kugou.com/api/v3/search/song`，KRC 歌词 `https://m3ws.kugou.com/api/v1/krc/get_krc?keyword={0}&hash={1}&timelength={2}`
- 酷我：`https://search.kuwo.cn/r.s?...`、`https://m.kuwo.cn/newh5/singles/songinfoandlrc?musicId={0}`
- 虾米（已停服）：`https://acs.m.xiami.com/...`
- iTunes：`https://itunes.apple.com/search?...`（只用于封面/元数据）
- MiniLyrics / Crintsoft：`http://search.crintsoft.com/searchlyrics.htm`（老牌歌词库）
- 另有 `client="ViewLyricsOpenSearcher"` 之类调用。

## 我们拿来实测后的结论
1. **网易云歌词接口跟我们已经用的完全一样**（`/api/song/lyric`）；`lv=-1&kv=-1&tv=-1` 与 `lv=1&kv=1&tv=-1` 返回一致（Mood：lrc 2918 字符、tlyric 1349 字符），所以无迁移价值。
2. **它的 weapi 搜索**我们用公开的 `music.163.com/api/cloudsearch/pc`（POST 表单，无需加密）实测返回同样前 3 条结果（Glass Animals 等），所以不需要引入 AES/RSA。
3. **QQ 音乐作为补充源反而更差**：6 首对比里 3 首命中翻唱/remix、1 首只有纯音乐占位（`bonanza!` 两边都没有词）；`Mood` 拿到 109 行但版本不对。故不接入。
4. **酷狗搜索**同曲只返回 remix 版本，KRC 还需要私有解码（zlib+xor），收益低，不接。
5. 真正有价值的是它"**批量自动匹配**"的产品思路：先扫描库、按文件名/时长匹配、再落歌词/标签；我们的 `lrc_backfill.py` 就是按这个思路做的命令行版（网易云单源、可 dry-run、可覆盖占位并备份）。

## 顺带在用户库里发现的真 bug（已修）
用户 1760 个 `.lrc` 里有一批用 `[00:12.34-1]` 这种"毫秒后带 `-1`"的时间戳（某些转换工具/网易云旧客户端导出格式）。
- 我们的 `lyrics_io.TS` 只认 `[mm:ss]` / `[mm:ss.xx]`，遇到 `-1` 后缀会整行落到纯文本模式，导致时间轴变成「每行 2 秒」且把 `[00:00.00-1] 作词 : xxx` 当歌词显示。
- 已修：`TS`/`PLAIN_TS` 都允许 `(?:-\d+)?` 后缀；修复后库内分类从 `ok=1399 / empty=176` 变为 `ok=1537 / empty=38`，等于救回 138 首本来能正常显示的歌词。

## 可复用的文件
- 拆包后的原始二进制：`playground/musictag2/extracted/MusicTag v1.0.8.0/`
- 7zr（早先解加密包用）：`playground/musictag/7zr.exe`
