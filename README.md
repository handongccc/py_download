# YouTube 下载器

基于 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 的 YouTube 视频/合集下载工具。在 `config.json` 中配置链接，一键批量下载。

## 功能

- 支持单个视频和合集（播放列表）链接
- 单视频统一保存到 `videos/` 文件夹
- 每个合集保存到独立文件夹，支持自定义文件夹名
- 自动合并音视频为 mp4（内置 ffmpeg，无需额外安装）
- 合集逐个下载，失败自动重试并汇总报告

## 环境要求

- Python 3.10+
- 可访问 YouTube 的网络环境

## 安装

```bash
cd youtube_downloader

# 创建虚拟环境
python3 -m venv .venv
source .venv/bin/activate

# 安装依赖
pip install -r requirements.txt
```

## 配置

编辑项目根目录下的 `config.json`：

```json
{
  "output_dir": "downloads",
  "audio_only": false,
  "max_height": 1080,
  "cookies_from_browser": "",
  "cookies_file": "",
  "videos": [
    "https://www.youtube.com/watch?v=xxxxx"
  ],
  "playlists": [
    "https://www.youtube.com/playlist?list=xxxxx",
    {
      "url": "https://www.youtube.com/playlist?list=xxxxx",
      "folder": "自定义文件夹名"
    }
  ]
}
```

| 字段 | 说明 |
|------|------|
| `output_dir` | 下载根目录，默认 `downloads` |
| `audio_only` | 设为 `true` 时仅下载 mp3 音频 |
| `max_height` | 最高分辨率，默认 `1080`，可设为 `2160` 尝试 4K |
| `cookies_from_browser` | 从浏览器读取登录态，如 `chrome`、`firefox`；留空则不使用 |
| `cookies_file` | cookies.txt 文件路径；留空则不使用，与上一项二选一 |
| `videos` | 单个视频链接列表，统一保存到 `videos/` |
| `playlists` | 合集链接列表，每个合集单独一个文件夹 |

> 注意：`config.json` 为标准 JSON 格式，不支持 `//` 注释。

## 使用

```bash
source .venv/bin/activate
python downloader.py
```

指定其他配置文件：

```bash
python downloader.py -c /path/to/config.json
```

## 下载目录结构

```
downloads/
├── videos/              # 所有单视频
│   └── 视频标题 [视频ID].mp4
├── 合集名称1/           # 第 1 个合集
│   ├── 视频1 [视频ID].mp4
│   └── 视频2 [视频ID].mp4
└── 自定义文件夹名/       # 使用 folder 字段命名的合集
    └── ...
```

## 常见问题

**下载速度慢或失败**

如需代理，在运行前设置环境变量：

```bash
export HTTPS_PROXY=http://127.0.0.1:7890
python downloader.py
```

**合集视频数量不对**

程序会逐个下载合集中的每个视频，失败的会自动重试一次，并在终端列出仍未成功的链接。重新运行 `python downloader.py` 即可补下缺失视频。

**画质**

默认优先下载 1080p 以内的 mp4。程序会自动使用 Node.js 解析 YouTube 格式列表（比旧版 `android` 客户端画质更高）。

若仍只有 360p，或遇到年龄限制视频，可在 `config.json` 中配置浏览器 Cookies（**一般不需要 PO Token**）：

```json
{
  "max_height": 1080,
  "cookies_from_browser": "chrome"
}
```

或使用导出的 cookies 文件（Netscape 格式，可用浏览器扩展导出）：

```json
{
  "cookies_file": "/path/to/cookies.txt"
}
```

| 字段 | 说明 |
|------|------|
| `max_height` | 最高分辨率，默认 `1080`，设为 `2160` 可尝试 4K |
| `cookies_from_browser` | 从浏览器读取登录态，如 `chrome`、`firefox`、`edge` |
| `cookies_file` | cookies.txt 文件路径，与上一项二选一即可 |

PO Token 是 YouTube 的高级校验令牌，通常由 yt-dlp 自动获取；只有极少数情况才需要手动配置，一般用户无需关心。

## 免责声明

请仅下载你有权使用的内容，并遵守 YouTube 服务条款及当地法律法规。
