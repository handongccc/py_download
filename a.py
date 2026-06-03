#!/usr/bin/env python3
import json
import re
import time
from pathlib import Path
from typing import Optional

import requests

# 3452001331 说唱
# 3584695731 流行
# 3922782131 梁博
FAV_ID = "3584695731"
LIMIT = 36
MAX_RETRY = 5
PAGE_COUNT = 8

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0",
    "Referer": f"https://space.bilibili.com/16916731/favlist?fid={FAV_ID}&ftype=create",
    "Cookie": "SESSDATA=YOUR_SESSDATA"
})

SAVE_DIR = Path(FAV_ID)
SAVE_DIR.mkdir(exist_ok=True)
STATE_PATH = SAVE_DIR / "state.json"

BRACKET_PATTERN = re.compile(r"《([^》]+)》")
INDEX_PREFIX = re.compile(r"^(\d{3})\s")

def sanitize(name: str) -> str:
    return re.sub(r'[\\/:"*?<>|]+', "_", name).strip()

def load_state() -> dict[str, str]:
    if not STATE_PATH.exists():
        return {}
    try:
        data = json.loads(STATE_PATH.read_text())
        if isinstance(data, dict):
            downloaded = data.get("downloaded")
            if isinstance(downloaded, dict):
                return {str(k): str(v) for k, v in downloaded.items()}
    except json.JSONDecodeError:
        pass
    return {}

def save_state(state: dict[str, str]) -> None:
    STATE_PATH.write_text(json.dumps({"downloaded": state}, ensure_ascii=False, indent=2))

def format_filename(idx: int, song: str) -> str:
    return f"{idx:03d} {song}.m4a"

def extract_index(filename: str) -> Optional[int]:
    match = INDEX_PREFIX.match(filename)
    if match:
        return int(match.group(1))
    return None

def fetch_fav_items() -> list[dict]:
    items = []
    pn = 1
    while True:
        params = {
            "media_id": FAV_ID,
            "ps": LIMIT,
            "pn": pn,
            "platform": "web"
        }
        resp = SESSION.get("https://api.bilibili.com/x/v3/fav/resource/list", params=params, timeout=10)
        data = resp.json()
        medias = data.get("data", {}).get("medias") or []
        if not medias:
            break
        items.extend(medias)
        if pn >= PAGE_COUNT:
            break
        pn += 1
        time.sleep(0.3)
    return sorted(items, key=lambda m: m["fav_time"])

def _request_playurl(params: dict) -> dict:
    resp = SESSION.get("https://api.bilibili.com/x/player/wbi/playurl", params=params, timeout=10)
    payload = resp.json()
    if payload.get("code") != 0:
        raise ValueError(payload.get("message") or "播放接口返回异常")
    return payload.get("data") or {}

def extract_audio_url(bvid: str, cid: int) -> str:
    base_params = {
        "bvid": bvid,
        "cid": cid,
        "qn": 0,
        "fnver": 0,
        "fourk": 1
    }
    data = _request_playurl({**base_params, "fnval": 16})
    dash_audio = (data.get("dash") or {}).get("audio") or []
    if dash_audio:
        stream = max(dash_audio, key=lambda s: s.get("bandwidth", 0))
        return stream.get("baseUrl") or stream.get("base_url")
    fallback = _request_playurl({**base_params, "fnval": 0})
    durl = fallback.get("durl") or []
    if durl:
        return durl[0].get("url")
    raise ValueError("未找到音频流")

def fetch_view_pages(bvid: str) -> list[dict]:
    resp = SESSION.get("https://api.bilibili.com/x/web-interface/view", params={"bvid": bvid}, timeout=10)
    return resp.json().get("data", {}).get("pages") or []

def extract_song_name(raw: str) -> str:
    match = BRACKET_PATTERN.search(raw)
    return sanitize(match.group(1)) if match else sanitize(raw)

def build_tasks(item: dict) -> list[dict]:
    bvid = item.get("bvid")
    if not bvid:
        return []
    title = item.get("title") or f"未命名-{bvid}"
    if (item.get("page") or 1) <= 1:
        cid = (item.get("ugc") or {}).get("first_cid") or item.get("cid")
        if not cid:
            pages = fetch_view_pages(bvid)
            cid = pages[0]["cid"] if pages else None
        if not cid:
            return []
        return [{"key": bvid, "bvid": bvid, "cid": int(cid), "raw_name": title, "is_multi": False}]
    pages = fetch_view_pages(bvid)
    tasks = []
    for idx, p in enumerate(pages, start=1):
        page_num = p.get("page") or idx
        cid = p.get("cid")
        if not cid:
            continue
        part = p.get("part") or f"{title}-P{page_num}"
        tasks.append({
            "key": f"{bvid}#p{page_num}",
            "bvid": bvid,
            "cid": int(cid),
            "raw_name": part,
            "is_multi": True
        })
    return tasks

def download(url: str, path: Path) -> None:
    with SESSION.get(url, stream=True, timeout=20) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)

def main() -> None:
    items = fetch_fav_items()
    with open("resp_list.json", "w") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    if not items:
        print("收藏夹为空或接口无返回")
        return
    state = load_state()
    existing_indices = {}
    for bvid, name in state.items():
        idx = extract_index(name)
        if idx is not None:
            existing_indices[bvid] = idx
    next_idx = max(existing_indices.values(), default=0)
    success = 0
    failed: list[str] = []
    skipped = 0
    for item in items:
        tasks = build_tasks(item)
        if not tasks:
            print(f"跳过：{item.get('title') or item.get('bvid') or '未知条目'}")
            continue
        bvid = tasks[0]["bvid"]
        # 历史 state 用裸 bvid 记录了合集首P，这里迁移到 #p1
        if tasks[0]["is_multi"] and bvid in state and tasks[0]["key"] not in state:
            state[tasks[0]["key"]] = state.pop(bvid)
            save_state(state)
        for task in tasks:
            key = task["key"]
            song = extract_song_name(task["raw_name"])
            previous_name = state.get(key)
            if previous_name:
                prefix = previous_name[:4]
                desired_name = f"{prefix}{song}.m4a"
                target_name = desired_name if previous_name != desired_name else previous_name
            else:
                next_idx += 1
                target_name = format_filename(next_idx, song)
            target = SAVE_DIR / target_name
            if previous_name and previous_name != target_name:
                old_path = SAVE_DIR / previous_name
                if old_path.exists():
                    if target.exists():
                        target.unlink()
                    old_path.rename(target)
                    print(f"重命名：{previous_name} -> {target_name}")
                state[key] = target_name
                save_state(state)
            if target.exists():
                skipped += 1
                continue
            for attempt in range(1, MAX_RETRY + 1):
                try:
                    audio_url = extract_audio_url(task["bvid"], task["cid"])
                    download(audio_url, target)
                    print(f"完成：{target_name}")
                    state[key] = target_name
                    save_state(state)
                    success += 1
                    break
                except Exception as err:
                    if attempt == MAX_RETRY:
                        print(f"失败：{target_name} -> {err}")
                        failed.append(target_name)
                    else:
                        print(f"重试({attempt}/{MAX_RETRY})：{target_name} -> {err}")
                        time.sleep(0.8)
            time.sleep(0.5)
    print(f"新增完成：{success} 首，已存在：{skipped} 首，失败：{len(failed)} 首")
    if failed:
        print("失败列表：")
        for name in failed:
            print(f" - {name}")

if __name__ == "__main__":
    main()