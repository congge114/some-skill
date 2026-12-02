# 外语视频全自动双语硬字幕处理工作流 (v1.0.0 正式版)

基于 **Faster-Whisper (CUDA)** 与 **FFmpeg (`h264_nvenc`)** 的 Windows 本地外语视频双语硬字幕自动化处理工作流。支持拖拽视频一键运行、断点续跑、分辨率自适应双样式 ASS 字幕渲染，以及一次输出双层防裁切水印样片与无水印高清成品。

## 核心特性

- **本地 GPU 语音识别**：调用 Faster-Whisper `large-v3` 模型 + CUDA `float16` 加速，自动识别或手动指定原声语言（`en` / `ja` / `ko` 等），导出带精准时间轴的 `source.srt`。
- **SRT 自动转双样式 ASS（中上英下）**：通过 `ffprobe` 自动读取源视频分辨率并显式写入 `PlayResX`/`PlayResY`，字号、描边、阴影与边距按高度自适应缩放：
  - **中文字幕（上方）**：大号微软雅黑粗体纯白，突出主阅读层级
  - **外文字幕（下方）**：小号柔和暖金色，清晰对照不喧宾夺主
  - 自动兼容 UTF-8 BOM（避免记事本保存后解析异常）与单行字幕条目
- **断点续跑与快速重压**：暂停提示将 `source.srt` 交给 Gemini / ChatGPT 翻译保存为 `bilingual.srt`；后续修改字幕后可直接用 `--burn-only` 或交互跳过识别秒速重压。
- **显卡硬件加速双版本输出**：使用 NVIDIA `h264_nvenc`（`-cq 20`，`-c:a copy` 无损音轨，`-movflags +faststart` 网页/微信秒开），一次生成：
  - `preview_watermark.mp4`：双层自适应防裁切水印（右上角半透明深底角标 + 画面中央低透明度暗纹）
  - `final_output.mp4`：无水印高清双语硬字幕成品
- **Windows 开箱即用避坑**：`requirements.txt` 锁定 `av<16`，`setup_env.bat` 自动写入 `sitecustomize.py` 注册 CUDA 动态库路径，规避 `metadata_errors` 与 `cublas64_12.dll not found`。

## 环境要求

- Windows 10 / 11 (64-bit)
- Python 3.10+（推荐 3.12）
- NVIDIA 显卡（支持 CUDA 12 与 NVENC；无 N 卡可通过 `--device cpu --compute-type int8 --encoder libx264` 运行）
- [FFmpeg](https://www.gyan.dev/ffmpeg/builds/)（含 `ffmpeg` 与 `ffprobe`，支持 `libass`、`drawtext` 与 `h264_nvenc`，加入系统 `PATH` 或放至 `./ffmpeg/bin/`）

## 快速安装

1. 下载或克隆本仓库到本地目录。
2. 双击运行 **`setup_env.bat`**（自动创建 `./venv`、安装依赖并配置 Windows CUDA DLL 加载路径）。
3. 确保终端可执行 `ffmpeg -version`（或将 FFmpeg 解压至项目目录下的 `ffmpeg/bin/ffmpeg.exe`）。

> 可选：如需离线运行，可将 Faster-Whisper 模型提前放到 `./models/large-v3`，或设置环境变量 `WHISPER_MODEL_PATH`；未指定时首次运行会自动从 Hugging Face 下载。

## 使用方法

### 1. 启动方式（二选一）
- **拖拽启动（推荐）**：直接将外语视频（`.mp4` / `.mkv` / `.mov` 等）拖到 `run_workflow.bat` 图标上松开。
- **目录扫描**：将视频放进项目目录，双击 `run_workflow.bat`。

### 2. 三步流程
1. **步骤 A（提取原文）**：输入语言代码（`en` / `ja` / `ko`）或直接回车自动识别，在视频同目录生成 `source.srt`。
2. **步骤 B（翻译双语字幕）**：将 `source.srt` 发给 Gemini，参考提示词：
   > 请把下面这段 SRT 字幕翻译成「原外语 + 简体中文」双语字幕，保持编号和时间轴完全不变，中文简洁自然不带多余句末标点，直接输出纯 SRT 文本：

   将结果保存为视频同目录下的 **`bilingual.srt`**（UTF-8 编码），回终端按回车继续。
3. **步骤 C（显卡压制）**：自动在视频同目录生成 `bilingual_styled.ass`、`preview_watermark.mp4` 与 `final_output.mp4`。

### 3. 命令行参数（进阶）

```powershell
# 常规指定语言与模型
venv\Scripts\python.exe workflow.py video.mp4 --lang ja --model turbo

# 修改 bilingual.srt 后跳过识别直接重压
venv\Scripts\python.exe workflow.py video.mp4 --burn-only

# 无 NVIDIA 显卡的 CPU 兼容模式
venv\Scripts\python.exe workflow.py video.mp4 --device cpu --compute-type int8 --encoder libx264
```

| 参数 | 说明 | 默认值 |
| :--- | :--- | :--- |
| `--lang` | 原声语言代码（`en`/`ja`/`ko`/`auto`） | 交互询问 |
| `--model` | 本地模型目录或 Hugging Face 模型名 | `./models/large-v3` 或 `large-v3` |
| `--device` | 推理设备（`cuda` / `cpu`） | `cuda` |
| `--compute-type` | 推理精度（`float16` / `int8`） | `float16` |
| `--encoder` | 视频编码器（`h264_nvenc` / `libx264`） | `h264_nvenc` |
| `--watermark-text` | 预览版角标水印文字 | `样片预览` |
| `--burn-only` | 跳过识别与暂停，直接使用现有 `bilingual.srt` 压制 | 关闭 |
| `--non-interactive` | 非交互模式（用于批处理/自动化） | 关闭 |

## 更新日志

详见 [CHANGELOG.md](CHANGELOG.md)。

## 开源协议

[MIT License](LICENSE)
