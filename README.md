# Bilibili 批量视频下载器

基于 `yt-dlp` 的 B 站批量下载脚本，支持用户投稿页、收藏夹、合集、系列等页面。脚本会按 UP 主和播放列表/合集分文件夹保存，并按视频标题命名文件。

## 安装

建议使用 Python 3.10+。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` 已包含 `imageio-ffmpeg`，可为脚本提供合并音视频所需的 `ffmpeg`。如果你希望安装系统级 `ffmpeg`，macOS 也可以使用 Homebrew：

```bash
brew install ffmpeg
```

## 使用

下载需求中的测试地址：

```bash
python bilibili_downloader.py "https://space.bilibili.com/101513971/upload/video"
```

下载多个地址：

```bash
python bilibili_downloader.py \
  "https://space.bilibili.com/101513971/upload/video" \
  "https://www.bilibili.com/video/BVxxxx"
```

从文件读取 URL：

```bash
python bilibili_downloader.py -f urls.txt
```

`urls.txt` 放在项目根目录，每行写一个 Bilibili 地址，空行和 `#` 注释会被忽略：

```text
# UP 主投稿页
https://space.bilibili.com/101513971/upload/video

# 单个视频
https://www.bilibili.com/video/BVxxxx

# 收藏夹、合集或系列地址也可以按行继续添加
```

如果批量下载时需要登录 Cookie 和更稳的请求间隔，推荐这样运行：

```bash
python bilibili_downloader.py \
  -f urls.txt \
  --cookies-from-browser chrome \
  --sleep-interval-requests 3 \
  --sleep-interval 3 \
  --max-sleep-interval 10
```

## 登录 Cookie

如果要下载账号拥有权限的最高画质，建议先在浏览器登录 B 站，然后让脚本读取浏览器 Cookie：

```bash
python bilibili_downloader.py \
  --cookies-from-browser chrome \
  "https://space.bilibili.com/101513971/upload/video"
```

也可以传入 Netscape 格式 Cookie 文件：

```bash
python bilibili_downloader.py \
  --cookies bilibili.cookies.txt \
  "https://space.bilibili.com/101513971/upload/video"
```

## 输出结构

默认保存到 `downloads`。脚本会根据 URL 类型整理目录：

```text
downloads/
  UP主名称/
    001 - 视频标题 [BV号].mp4
```

收藏夹会优先使用收藏夹名称作为目录，并完整下载收藏夹内的视频。收藏夹只建一层收藏夹名称目录：

```text
downloads/
  收藏夹名称/
    001 - 视频标题 [BV号].mp4
    002 - 视频标题 [BV号].mp4
```

合集或系列会优先使用合集/系列名称作为目录：

```text
downloads/
  合集或系列名称/
    001 - 视频标题 [BV号].mp4
```

单个视频会直接保存到 `downloads` 根目录：

```text
downloads/
  001 - 视频标题 [BV号].mp4
```

序号规则：

- 收藏夹：按 B 站收藏夹返回的收藏时间顺序编号。
- UP 投稿页：按 B 站投稿页返回的发布时间顺序编号。
- 合集或系列：按 B 站合集/系列返回的发布时间顺序编号。
- 单个视频：没有列表顺序时，按 `urls.txt` 或命令行中出现的顺序编号。

脚本默认启用下载归档。归档文件是输出目录下的 `.downloaded.txt`，例如默认输出目录会生成：

```text
downloads/
  .downloaded.txt
```

`.downloaded.txt` 里每行记录一个已经成功下载的视频 ID，类似：

```text
bilibili BV17WTP6ZEMD
bilibili BV1JjJW6EE42
```

重复执行脚本时，`yt-dlp` 会读取这个 txt，自动跳过已记录的视频，避免重复下载。

如果你用 `-o` 指定了其他输出目录，归档文件也会跟随到那个目录下：

```bash
python bilibili_downloader.py -o my_videos -f urls.txt
```

对应归档文件是：

```text
my_videos/.downloaded.txt
```

也可以手动指定归档 txt 路径：

```bash
python bilibili_downloader.py \
  -f urls.txt \
  --download-archive downloads/my_downloaded.txt
```

如果不想跳过任何视频，可以关闭归档：

```bash
python bilibili_downloader.py \
  -f urls.txt \
  --no-download-archive
```

如果修改了目录规则后想让已经记录在归档里的视频按新路径重新下载，可以删除归档文件后重跑：

```bash
rm downloads/.downloaded.txt
```

## 常用参数

```bash
python bilibili_downloader.py \
  -o downloads \
  --ignore-errors \
  --concurrent-fragments 8 \
  --retries 20 \
  "https://space.bilibili.com/101513971/upload/video"
```

- `-o, --output`：指定下载目录。
- `--ignore-errors`：单个视频失败时继续下载后续视频。
- `--proxy`：指定代理，例如 `http://127.0.0.1:7890`。
- `--limit-rate`：限速，例如 `2M`。
- `--socket-timeout`：网络超时时间，默认 `30` 秒。
- `--sleep-interval-requests`：网页/API 请求之间的等待秒数，默认 `1` 秒。
- `--download-archive`：指定用于跳过已下载视频的归档 txt。
- `--no-download-archive`：关闭归档，不跳过已下载视频。
- `--format`：传入自定义 `yt-dlp` 清晰度选择表达式。
- `--skip-ffmpeg-check`：跳过 `ffmpeg` 预检，适合自行指定不需要合并的 `--format`。

## 常见问题

如果出现 `You have requested merging of multiple formats but ffmpeg is not installed`，说明已经解析到视频，但运行环境缺少可用的 `ffmpeg`，无法把最高画质视频流和音频流合并成一个文件。先确认已安装 Python 依赖：

```bash
pip install -r requirements.txt
```

如果仍想使用 Homebrew 安装系统级 `ffmpeg`，macOS 可执行：

```bash
brew install ffmpeg
```

安装后重新运行原命令即可。

如果 `brew install ffmpeg` 失败并提示 `/opt/homebrew` 目录不可写，可以先修复 Homebrew 权限：

```bash
sudo chown -R "$USER" /opt/homebrew "$HOME/Library/Logs/Homebrew"
chmod -R u+w /opt/homebrew "$HOME/Library/Logs/Homebrew"
```

然后重新执行 `brew install ffmpeg`。

如果出现下面任一错误，通常是网络波动、B 站风控、未带 Cookie、请求过快、代理/SSL 中断导致连接被重置：

- `Connection reset by peer`
- `UNEXPECTED_EOF_WHILE_READING`
- `EOF occurred in violation of protocol`

不建议只用最简单命令反复重试：

```bash
python bilibili_downloader.py "https://space.bilibili.com/101513971/upload/video"
```

建议带 Cookie 并降低请求频率：

```bash
python bilibili_downloader.py \
  --cookies-from-browser chrome \
  --sleep-interval-requests 3 \
  --sleep-interval 3 \
  --max-sleep-interval 10 \
  "https://space.bilibili.com/101513971/upload/video"
```

如果你在需要代理的网络环境下，可额外加 `--proxy`，端口要换成你本机代理的实际端口：

```bash
python bilibili_downloader.py \
  --cookies-from-browser chrome \
  --proxy http://127.0.0.1:7890 \
  --sleep-interval-requests 3 \
  --sleep-interval 3 \
  --max-sleep-interval 10 \
  "https://space.bilibili.com/101513971/upload/video"
```

如果仍失败，先升级 `yt-dlp` 后再重试：

```bash
pip install -U yt-dlp
```

这类错误一般发生在下载前的元数据/API 请求阶段，并不代表 URL 类型不支持。
