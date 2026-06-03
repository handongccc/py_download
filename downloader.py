#!/usr/bin/env python3
"""YouTube 视频/合集下载器 — 从 config.json 读取地址"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import yt_dlp

DEFAULT_CONFIG = Path(__file__).parent / "config.json"
DEFAULT_MAX_HEIGHT = 1080
VIDEO_OUTTMPL = "%(title)s [%(id)s].%(ext)s"


@dataclass(frozen=True, slots=True)
class PlaylistConfig:
    url: str
    folder: str | None = None


@dataclass(frozen=True, slots=True)
class DownloadConfig:
    output_dir: Path
    audio_only: bool
    max_height: int
    cookies_from_browser: str | list[str] | None
    cookies_file: Path | None
    videos: list[str]
    playlists: list[PlaylistConfig]


@dataclass(frozen=True, slots=True)
class RuntimeInfo:
    ffmpeg: str | None
    js_runtimes: dict[str, dict[str, str]] | None

    @property
    def has_node(self) -> bool:
        return bool(self.js_runtimes and "node" in self.js_runtimes)


@dataclass(frozen=True, slots=True)
class SkippedEntry:
    title: str
    url: str
    reason: str


@dataclass(frozen=True, slots=True)
class DownloadBatchResult:
    failed: list[tuple[str, str]]
    skipped: list[SkippedEntry]


def _clean_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        print(f"配置文件不存在: {path}")
        print("请复制 config.json 并填入视频/合集链接。")
        sys.exit(1)

    with path.open(encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, dict):
        print("配置文件格式错误: 顶层必须是 JSON object。")
        sys.exit(1)
    return data


def _parse_playlist_entry(entry: Any) -> PlaylistConfig | None:
    if isinstance(entry, str):
        url = entry.strip()
        return PlaylistConfig(url=url) if url else None

    if isinstance(entry, dict):
        url = _clean_str(entry.get("url"))
        folder = _clean_str(entry.get("folder")) or None
        return PlaylistConfig(url=url, folder=folder) if url else None

    return None


def load_config(path: Path) -> DownloadConfig:
    raw = _load_json(path)

    videos = [_clean_str(url) for url in raw.get("videos", [])]
    playlists = [_parse_playlist_entry(entry) for entry in raw.get("playlists", [])]

    cookies_file = _clean_str(raw.get("cookies_file"))
    max_height = raw.get("max_height", DEFAULT_MAX_HEIGHT)
    try:
        max_height = int(max_height)
    except (TypeError, ValueError):
        print(f"max_height 配置无效: {max_height!r}")
        sys.exit(1)

    return DownloadConfig(
        output_dir=Path(raw.get("output_dir") or "downloads"),
        audio_only=bool(raw.get("audio_only", False)),
        max_height=max_height,
        cookies_from_browser=raw.get("cookies_from_browser") or None,
        cookies_file=Path(cookies_file).expanduser() if cookies_file else None,
        videos=[url for url in videos if url],
        playlists=[playlist for playlist in playlists if playlist],
    )


def _find_ffmpeg() -> str | None:
    path = shutil.which("ffmpeg")
    if path:
        return path

    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return None


def _find_node() -> str | None:
    path = shutil.which("node")
    if path:
        return path

    nvm_dir = Path.home() / ".nvm" / "versions" / "node"
    if nvm_dir.is_dir():
        for version_dir in sorted(nvm_dir.iterdir(), reverse=True):
            candidate = version_dir / "bin" / "node"
            if candidate.is_file():
                return str(candidate)

    for candidate in ("/opt/homebrew/bin/node", "/usr/local/bin/node"):
        if Path(candidate).is_file():
            return candidate
    return None


def _find_js_runtimes() -> dict[str, dict[str, str]] | None:
    node = _find_node()
    if node:
        return {"node": {"path": node}}

    deno = shutil.which("deno")
    if deno:
        return {"deno": {"path": deno}}

    return None


def detect_runtime() -> RuntimeInfo:
    return RuntimeInfo(ffmpeg=_find_ffmpeg(), js_runtimes=_find_js_runtimes())


def _apply_auth_opts(opts: dict[str, Any], config: DownloadConfig) -> None:
    if config.cookies_file:
        opts["cookiefile"] = str(config.cookies_file)
        return

    browser = config.cookies_from_browser
    if isinstance(browser, str) and browser.strip():
        opts["cookiesfrombrowser"] = (browser.strip(),)
    elif isinstance(browser, list) and browser:
        opts["cookiesfrombrowser"] = tuple(browser)


def _base_opts(
    config: DownloadConfig,
    runtime: RuntimeInfo,
    *,
    progress: bool,
) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "ignoreerrors": False,
        "retries": 5,
        "fragment_retries": 5,
        "file_access_retries": 5,
    }

    if progress:
        opts["progress_hooks"] = [_progress_hook]

    if runtime.ffmpeg:
        opts["ffmpeg_location"] = runtime.ffmpeg

    if runtime.js_runtimes:
        opts["js_runtimes"] = runtime.js_runtimes
        if runtime.has_node:
            opts["remote_components"] = ["ejs:github"]

    _apply_auth_opts(opts, config)
    return opts


def _format_selector(config: DownloadConfig, runtime: RuntimeInfo) -> str:
    if config.audio_only:
        return "bestaudio/best"

    if runtime.ffmpeg:
        return (
            f"bestvideo[height<={config.max_height}]+bestaudio/"
            f"best[height<={config.max_height}]/"
            "best"
        )

    return f"best[height<={config.max_height}]/best"


def build_download_opts(
    output_dir: Path,
    config: DownloadConfig,
    runtime: RuntimeInfo,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    opts = _base_opts(config, runtime, progress=True)
    opts["format"] = _format_selector(config, runtime)
    opts["outtmpl"] = str(output_dir / VIDEO_OUTTMPL)
    opts["noplaylist"] = True

    if config.audio_only:
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ]
    elif runtime.ffmpeg:
        opts["merge_output_format"] = "mp4"

    return opts


def build_playlist_probe_opts(
    config: DownloadConfig,
    runtime: RuntimeInfo,
) -> dict[str, Any]:
    opts = _base_opts(config, runtime, progress=False)
    opts.update(
        {
            "extract_flat": "in_playlist",
            "ignoreerrors": True,
            "quiet": True,
            "skip_download": True,
        }
    )
    return opts


def _progress_hook(d: dict[str, Any]) -> None:
    if d["status"] == "downloading":
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        downloaded = d.get("downloaded_bytes", 0)
        filename = Path(d.get("filename", "")).name
        if total:
            pct = downloaded / total * 100
            print(f"\r  下载中: {filename} [{pct:.1f}%]", end="", flush=True)
        else:
            print(f"\r  下载中: {filename}", end="", flush=True)
    elif d["status"] == "finished":
        filename = Path(d.get("filename", "")).name
        print(f"\r  完成: {filename}          ")


def download_video(url: str, output_dir: Path, config: DownloadConfig, runtime: RuntimeInfo) -> None:
    opts = build_download_opts(output_dir, config, runtime)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if info is None:
            print(f"  跳过，无法解析: {url}")
            return
        print(f"  视频: {info.get('title', '未知')}")
        ydl.download([url])


def _extract_list_id(url: str) -> str | None:
    qs = parse_qs(urlparse(url).query)
    return qs.get("list", [None])[0]


def _unique_playlist_dir(
    base_dir: Path,
    playlist: PlaylistConfig,
    title: str,
    used_dirs: set[Path],
) -> Path:
    safe_name = yt_dlp.utils.sanitize_filename(playlist.folder or title or "未知合集")
    target = base_dir / safe_name
    if target not in used_dirs:
        used_dirs.add(target)
        return target

    list_id = _extract_list_id(playlist.url)
    if list_id:
        target = base_dir / f"{safe_name}_{list_id[:8]}"
    else:
        n = 2
        while base_dir / f"{safe_name}_{n}" in used_dirs:
            n += 1
        target = base_dir / f"{safe_name}_{n}"

    used_dirs.add(target)
    return target


def _entry_url(entry: dict[str, Any]) -> str:
    webpage_url = _clean_str(entry.get("webpage_url"))
    if webpage_url:
        return webpage_url

    video_id = _clean_str(entry.get("id"))
    if video_id:
        return f"https://www.youtube.com/watch?v={video_id}"

    url = _clean_str(entry.get("url"))
    if "youtube.com" in url or "youtu.be" in url:
        return url

    raise ValueError("无法解析视频链接")


def _entry_title(entry: dict[str, Any]) -> str:
    return _clean_str(entry.get("title")) or _clean_str(entry.get("id")) or "未知视频"


def _unavailable_reason(entry: dict[str, Any]) -> str | None:
    title = _entry_title(entry).lower()
    availability = _clean_str(entry.get("availability")).lower()

    if "deleted video" in title:
        return "视频已被删除"
    if "private video" in title:
        return "私有视频"
    if availability in {"unavailable", "private"}:
        return f"视频不可用 ({availability})"
    return None


def _download_one(url: str, output_dir: Path, config: DownloadConfig, runtime: RuntimeInfo) -> None:
    opts = build_download_opts(output_dir, config, runtime)
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])


def _download_entries(
    entries: list[dict[str, Any]],
    output_dir: Path,
    config: DownloadConfig,
    runtime: RuntimeInfo,
) -> DownloadBatchResult:
    failed: list[tuple[str, str]] = []
    skipped: list[SkippedEntry] = []
    count = len(entries)

    for i, entry in enumerate(entries, 1):
        vid_title = _entry_title(entry)
        reason = _unavailable_reason(entry)
        if reason:
            try:
                vid_url = _entry_url(entry)
            except ValueError:
                vid_url = ""
            print(f"\n  [{i}/{count}] {vid_title}")
            print(f"  - 跳过: {reason}")
            skipped.append(SkippedEntry(vid_title, vid_url, reason))
            continue

        vid_url = _entry_url(entry)
        print(f"\n  [{i}/{count}] {vid_title}")
        try:
            _download_one(vid_url, output_dir, config, runtime)
        except yt_dlp.utils.DownloadError as e:
            print(f"  ✗ 失败: {e}")
            failed.append((vid_title, vid_url))

    return DownloadBatchResult(failed=failed, skipped=skipped)


def _report_skipped(skipped: list[SkippedEntry]) -> None:
    if not skipped:
        return

    print(f"\n  跳过 {len(skipped)} 个不可下载视频:")
    for entry in skipped:
        suffix = f" ({entry.url})" if entry.url else ""
        print(f"    - {entry.title}: {entry.reason}{suffix}")


def _report_retry_result(title: str, still_failed: list[tuple[str, str]]) -> None:
    if not still_failed:
        print("\n  ✓ 重试后全部下载成功")
        return

    print(f"\n  ⚠ 合集「{title}」有 {len(still_failed)} 个视频未能下载:")
    for vid_title, vid_url in still_failed:
        print(f"    - {vid_title}")
        print(f"      {vid_url}")


def download_playlist(
    playlist: PlaylistConfig,
    base_dir: Path,
    config: DownloadConfig,
    runtime: RuntimeInfo,
    used_dirs: set[Path],
) -> None:
    with yt_dlp.YoutubeDL(build_playlist_probe_opts(config, runtime)) as ydl:
        info = ydl.extract_info(playlist.url, download=False)

    if info is None:
        print(f"  跳过，无法解析: {playlist.url}")
        return

    title = playlist.folder or info.get("title") or "未知合集"
    entries = [entry for entry in (info.get("entries") or []) if entry]
    print(f"  合集: {title}，共 {len(entries)} 个视频")

    output_dir = _unique_playlist_dir(base_dir, playlist, title, used_dirs)
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"  保存到: {output_dir.resolve()}")

    failed = _download_entries(entries, output_dir, config, runtime)
    _report_skipped(failed.skipped)
    if not failed.failed:
        downloaded_count = len(entries) - len(failed.skipped)
        print(f"\n  ✓ 合集「{title}」可下载视频 {downloaded_count} 个已完成")
        return

    print(f"\n  重试 {len(failed.failed)} 个失败视频...")
    retry_entries = [{"title": vid_title, "webpage_url": vid_url} for vid_title, vid_url in failed.failed]
    still_failed = _download_entries(retry_entries, output_dir, config, runtime)
    _report_retry_result(title, still_failed.failed)


def _print_runtime_summary(config: DownloadConfig, runtime: RuntimeInfo) -> None:
    if runtime.ffmpeg:
        print(f"ffmpeg: {runtime.ffmpeg}")
    else:
        print("警告: 未找到 ffmpeg，将尝试下载单文件格式（可能画质较低）")

    if runtime.js_runtimes:
        print(f"JS 运行时: {', '.join(runtime.js_runtimes)}")
    else:
        print("警告: 未找到 node/deno，高画质格式可能不可用（建议安装 Node.js）")

    if config.cookies_file:
        print(f"Cookies 文件: {config.cookies_file}")
    elif config.cookies_from_browser:
        print(f"浏览器 Cookies: {config.cookies_from_browser}")


def run(config: DownloadConfig) -> None:
    if not config.videos and not config.playlists:
        print("配置中没有任何链接，请在 config.json 的 videos 或 playlists 中添加。")
        sys.exit(1)

    runtime = detect_runtime()
    _print_runtime_summary(config, runtime)

    base_dir = config.output_dir
    videos_dir = base_dir / "videos"
    print(f"保存根目录: {base_dir.resolve()}")
    print(f"单视频目录: {videos_dir.resolve()}")
    print(f"合集目录:   {base_dir.resolve()}/<合集名称>/\n")

    if config.videos:
        print(f"--- 单视频 ({len(config.videos)} 个) ---")
        for i, url in enumerate(config.videos, 1):
            print(f"[{i}/{len(config.videos)}] {url}")
            download_video(url, videos_dir, config, runtime)
            print()

    if config.playlists:
        print(f"--- 合集 ({len(config.playlists)} 个，各存独立文件夹) ---")
        used_dirs: set[Path] = set()
        for i, playlist in enumerate(config.playlists, 1):
            print(f"[{i}/{len(config.playlists)}] {playlist.url}")
            download_playlist(playlist, base_dir, config, runtime, used_dirs)
            print()

    print("全部下载完成。")


def main() -> None:
    parser = argparse.ArgumentParser(description="YouTube 视频/合集下载器")
    parser.add_argument(
        "-c",
        "--config",
        default=str(DEFAULT_CONFIG),
        help="配置文件路径 (默认: config.json)",
    )
    args = parser.parse_args()

    try:
        config = load_config(Path(args.config))
        run(config)
    except yt_dlp.utils.DownloadError as e:
        print(f"\n下载失败: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n\n下载已取消。")
        sys.exit(130)


if __name__ == "__main__":
    main()
