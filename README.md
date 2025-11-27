## Bilibili 收藏夹音频下载脚本

> 使用 `a.py` 批量抓取指定收藏夹的音频流，保存为本地 `.m4a`，并支持增量更新。

### 环境要求
- Python 3.9+（脚本当前使用 `/usr/bin/python3`）
- `requests` 库：`/usr/bin/python3 -m pip install --user requests`

### 配置
1. 在 `a.py` 中设置 `FAV_ID` 为目标收藏夹 ID。
2. 如需访问私密收藏，替换 `SESSION.headers["Cookie"]` 中的 `SESSDATA`。
3. 运行脚本前可清空或保留 `bili_audio/` 目录；脚本会自动创建并维护 `state.json`。

### 使用方式
```bash
# 进入项目根目录
cd /Users/xxx/word_demo/python

# 执行脚本
/usr/bin/python3 a.py
```

### 功能说明
- **完整下载**：以 `fav_time` 排序生成 `001 歌名.m4a` 等文件。
- **增量更新**：`state.json` 记录 `bvid -> 文件名`，再次运行只为新增条目分配新的序号（延续已有最大编号），旧条目的序号保持不变，仅在标题变化时重命名到原序号。
- **重试机制**：音频抓取失败会自动重试 3 次，并在日志中输出失败条目。
- **音频兜底**：优先使用 DASH 音频流，若无则回退到普通 `durl`。

### 目录结构
```
├── a.py              # 主脚本
├── bili_audio/
│   ├── 001 歌名.m4a
│   └── state.json    # 下载映射
├── assets/
│   └── assets.png    # 示例截图
└── README.md
```

### 运行截图
![运行示例](assets/assets.png)

### 常见问题
- **未找到音频流**：原视频可能无音频轨或被限制，可稍后再试或更换来源。
- **SSL 警告**：`urllib3` 在 LibreSSL 上会提示 `NotOpenSSLWarning`，不影响下载；如需消除可使用 OpenSSL 环境的 Python。

