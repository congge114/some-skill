# 更新日志 (Changelog)

## v1.0.0 正式版 (2026-12-02)

### 新增与升级
- **SRT 自动转双样式 ASS 渲染管线**：通过 `ffprobe` 自动探测输入视频分辨率并写入 `PlayResX`/`PlayResY`，实现「中上英下」自适应排版（中文粗体纯白居上、英文柔和暖金居下），彻底解决 SRT 默认低分辨率放大导致的字号与描边失真。
- **双层自适应防裁切水印**：`preview_watermark.mp4` 升级为右上角半透明深色底框角标 + 画面中央低透明度暗纹，按视频尺寸自动缩放。
- **封装与工程优化**：新增 `-movflags +faststart`（`moov` 前置，支持网页/社交平台秒开）、`--burn-only` 快速重压参数，以及全模式 `utf-8-sig` 自动去 BOM 处理。
- **Windows 零报错环境脚本**：`setup_env.bat` 自动锁定 `av<16` 并写入 `sitecustomize.py` 注册 CUDA 12 动态库目录。
