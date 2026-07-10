#!/usr/bin/env python3
"""Batch download Bilibili videos from spaces, favorites, collections, and series."""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Iterable

from yt_dlp import YoutubeDL
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import DownloadError


DEFAULT_OUTPUT_TEMPLATE = (
    "%(top_folder)s/"
    "%(sequence_prefix)s"
    "%(title).200B [%(id)s].%(ext)s"
)
INVALID_PATH_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
BILIBILI_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.bilibili.com/",
    "Origin": "https://www.bilibili.com",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def read_urls(urls: list[str], url_file: Path | None) -> list[str]:
    """Merge URLs from CLI arguments and an optional text file."""
    merged: list[str] = []
    merged.extend(url.strip() for url in urls if url.strip())

    if url_file:
        if not url_file.exists():
            raise FileNotFoundError(
                f"URL 文件不存在: {url_file}\n"
                "请先创建该文件，或从示例复制: cp urls.txt.example urls.txt"
            )
        for line in url_file.read_text(encoding="utf-8").splitlines():
            value = line.strip()
            if not value or value.startswith("#"):
                continue
            merged.append(value)

    return dedupe_preserving_order(merged)


def dedupe_preserving_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def build_ydl_options(args: argparse.Namespace) -> dict:
    output_dir = args.output.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_location = find_ffmpeg_location(args)

    options: dict = {
        "format": args.format,
        "outtmpl": {"default": str(output_dir / DEFAULT_OUTPUT_TEMPLATE)},
        "ignoreerrors": args.ignore_errors,
        "noplaylist": False,
        "continuedl": True,
        "retries": args.retries,
        "fragment_retries": args.fragment_retries,
        "merge_output_format": args.merge_output_format,
        "windowsfilenames": True,
        "restrictfilenames": False,
        "trim_file_name": 240,
        "concurrent_fragment_downloads": args.concurrent_fragments,
        "http_headers": BILIBILI_HEADERS,
        "socket_timeout": args.socket_timeout,
        "sleep_interval_requests": args.sleep_interval_requests,
        "sleep_interval": args.sleep_interval,
        "max_sleep_interval": args.max_sleep_interval,
    }

    if ffmpeg_location:
        options["ffmpeg_location"] = ffmpeg_location

    if args.cookies:
        options["cookiefile"] = str(args.cookies.expanduser().resolve())

    if args.cookies_from_browser:
        options["cookiesfrombrowser"] = (args.cookies_from_browser,)

    archive_path = resolve_download_archive_path(args, output_dir)
    if archive_path:
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        options["download_archive"] = str(archive_path)

    if args.proxy:
        options["proxy"] = args.proxy

    if args.limit_rate:
        options["ratelimit"] = args.limit_rate

    return options


def resolve_download_archive_path(args: argparse.Namespace, output_dir: Path) -> Path | None:
    if args.no_download_archive:
        return None

    if args.download_archive:
        return args.download_archive.expanduser().resolve()

    return output_dir / ".downloaded.txt"


class FolderMetadataPP(PostProcessor):
    def __init__(self, downloader: YoutubeDL) -> None:
        super().__init__(downloader)
        self.single_video_index = 0

    def run(self, info: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
        info["top_folder"] = resolve_output_top_folder(info)
        info["sequence_prefix"] = self.resolve_sequence_prefix(info)
        return [], info

    def resolve_sequence_prefix(self, info: dict[str, Any]) -> str:
        # Playlist entries already arrive in the business order provided by the
        # extractor: favorites by favorite time, uploads/series by publish order.
        playlist_index = resolve_playlist_sequence_index(info)
        if playlist_index is not None:
            return format_sequence_prefix(playlist_index)

        self.single_video_index += 1
        return format_sequence_prefix(self.single_video_index)


def resolve_playlist_sequence_index(info: dict[str, Any]) -> int | None:
    return first_int(
        info.get("playlist_index"),
        info.get("playlist_autonumber"),
        info.get("autonumber"),
    )


def format_sequence_prefix(index: int) -> str:
    return f"{index:03d} - "


def first_int(*values: Any) -> int | None:
    for value in values:
        if value is None:
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def resolve_output_top_folder(info: dict[str, Any]) -> str:
    folders = resolve_output_folders(info)
    if not folders:
        return "."
    return folders[0]


def resolve_output_folder_path(info: dict[str, Any]) -> str:
    folder = resolve_output_top_folder(info)
    if folder == ".":
        return ""
    return f"{folder}/"


def resolve_output_folders(info: dict[str, Any]) -> tuple[str, ...]:
    playlist_title = clean_optional_text(info.get("playlist_title") or info.get("playlist"))
    playlist_id = clean_optional_text(info.get("playlist_id"))
    uploader = clean_optional_text(info.get("uploader")) or "未知UP主"

    if is_favorite_context(info) and is_meaningful_playlist_title(playlist_title, playlist_id):
        return (sanitize_folder_name(playlist_title),)

    if is_space_upload_context(info):
        return (sanitize_folder_name(uploader),)

    if is_meaningful_playlist_title(playlist_title, playlist_id):
        return (sanitize_folder_name(playlist_title),)

    return ()


def is_favorite_context(info: dict[str, Any]) -> bool:
    text = metadata_context_text(info)
    return any(marker in text for marker in ("favlist", "fid=", "medialist", "favorite", "收藏夹"))


def is_space_upload_context(info: dict[str, Any]) -> bool:
    text = metadata_context_text(info)
    return "space.bilibili.com" in text and "/upload/video" in text


def metadata_context_text(info: dict[str, Any]) -> str:
    fields = (
        "extractor",
        "extractor_key",
        "webpage_url",
        "original_url",
        "playlist_webpage_url",
        "playlist",
        "playlist_title",
    )
    return "\n".join(str(info.get(field) or "") for field in fields).casefold()


def is_meaningful_playlist_title(title: str | None, playlist_id: str | None) -> bool:
    if not title:
        return False
    if playlist_id and title == playlist_id:
        return False
    return not title.isdigit()


def clean_optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def sanitize_folder_name(value: str) -> str:
    folder_name = INVALID_PATH_CHARS.sub("_", value).strip(" .")
    return folder_name or "未命名"


def find_ffmpeg_location(args: argparse.Namespace) -> str | None:
    if args.skip_ffmpeg_check:
        return None

    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg

    try:
        import imageio_ffmpeg
    except ImportError:
        return None

    return imageio_ffmpeg.get_ffmpeg_exe()


def check_runtime_dependencies(args: argparse.Namespace) -> bool:
    if args.skip_ffmpeg_check or find_ffmpeg_location(args):
        return True

    print(
        "缺少 ffmpeg，无法合并 B 站最高画质的视频流和音频流。\n"
        "请先运行：pip install -r requirements.txt\n"
        "也可以用 Homebrew 安装：brew install ffmpeg\n"
        "如果只想让 yt-dlp 自行尝试不合并的格式，可加 --skip-ffmpeg-check 并自定义 --format。",
        file=sys.stderr,
    )
    return False


def download(urls: list[str], options: dict) -> int:
    failures = 0
    with YoutubeDL(options) as ydl:
        ydl.add_post_processor(FolderMetadataPP(ydl), when="pre_process")

        for url in urls:
            print(f"\n==> 开始处理: {url}", flush=True)
            try:
                ydl.download([url])
            except DownloadError as exc:
                failures += 1
                print(f"下载失败: {url}\n{exc}", file=sys.stderr)
    return failures


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "批量下载 Bilibili 用户投稿、收藏夹、合集和系列视频。"
            "需要账号权限的视频请传入 Cookie。"
        )
    )
    parser.add_argument("urls", nargs="*", help="要下载的 Bilibili 页面 URL，可传多个")
    parser.add_argument(
        "-f",
        "--file",
        dest="url_file",
        type=Path,
        help="从文本文件读取 URL，每行一个，支持 # 注释",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("downloads"),
        help="下载根目录，默认 downloads",
    )
    parser.add_argument(
        "--cookies",
        type=Path,
        help="Netscape 格式 Cookie 文件，用于下载登录后可访问的清晰度或私有内容",
    )
    parser.add_argument(
        "--cookies-from-browser",
        choices=("brave", "chrome", "chromium", "edge", "firefox", "opera", "safari", "vivaldi"),
        help="从本机浏览器读取 Cookie，例如 chrome、edge、firefox、safari",
    )
    parser.add_argument(
        "--download-archive",
        type=Path,
        help="记录已下载视频的 txt 文件；默认使用输出目录下的 .downloaded.txt",
    )
    parser.add_argument(
        "--no-download-archive",
        action="store_true",
        help="关闭下载归档；重复运行时不会根据 txt 跳过已下载视频",
    )
    parser.add_argument(
        "--format",
        default="bv*+ba/best",
        help="yt-dlp format 表达式，默认下载可用的最高视频+音频",
    )
    parser.add_argument(
        "--merge-output-format",
        default="mp4",
        help="音视频合并后的封装格式，默认 mp4；需要系统可执行 ffmpeg",
    )
    parser.add_argument(
        "--skip-ffmpeg-check",
        action="store_true",
        help="跳过 ffmpeg 预检，适合自行指定不需要合并的 --format",
    )
    parser.add_argument("--proxy", help="代理地址，例如 http://127.0.0.1:7890")
    parser.add_argument("--limit-rate", help="限速，例如 2M、500K")
    parser.add_argument(
        "--socket-timeout",
        type=float,
        default=30,
        help="网络超时时间，默认 30 秒",
    )
    parser.add_argument(
        "--sleep-interval-requests",
        type=float,
        default=1,
        help="每次网页/API 请求之间等待秒数，默认 1 秒",
    )
    parser.add_argument(
        "--sleep-interval",
        type=float,
        default=1,
        help="每个视频下载前的最小随机等待秒数，默认 1 秒",
    )
    parser.add_argument(
        "--max-sleep-interval",
        type=float,
        default=5,
        help="每个视频下载前的最大随机等待秒数，默认 5 秒",
    )
    parser.add_argument("--retries", type=int, default=10, help="整体重试次数，默认 10")
    parser.add_argument(
        "--fragment-retries",
        type=int,
        default=10,
        help="分片重试次数，默认 10",
    )
    parser.add_argument(
        "--concurrent-fragments",
        type=int,
        default=4,
        help="并发下载分片数，默认 4",
    )
    parser.add_argument(
        "--ignore-errors",
        action="store_true",
        help="遇到单个视频失败时继续处理后续视频",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    try:
        urls = read_urls(args.urls, args.url_file)
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 2

    if not urls:
        print("请提供至少一个 Bilibili URL，或使用 -f 指定 URL 文件。", file=sys.stderr)
        return 2

    if not check_runtime_dependencies(args):
        return 2

    options = build_ydl_options(args)
    failures = download(urls, options)
    if failures:
        print(f"\n完成，但有 {failures} 个 URL 处理失败。", file=sys.stderr)
        return 1

    print("\n全部下载完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
