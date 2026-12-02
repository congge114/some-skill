# 外语视频全自动双语硬字幕处理工作流

基于 **Faster-Whisper (CUDA)** 与 **FFmpeg (`h264_nvenc`)** 的 Windows 本地外语视频双语硬字幕自动化处理工作流。支持拖拽视频一键运行、断点续跑、以及同时输出带水印预览版与无水印高清成品。

## 功能特点

- **本地 GPU 语音识别**：调用 Faster-Whisper `large-v3` 模型 + CUDA `float16` 加速，自动识别或手动指定原声语言（`en` / `ja` / `ko` 等），导出带精准时间轴的 `source.srt`。
- **断点续跑**：支持暂停后将 `source.srt` 交给 Gemini / ChatGPT 等大模型翻译为双语 `bilingual.srt`；若修改字幕后需重压，重新运行即可跳过识别步骤直接压制。
- **显卡硬件加速压制**：使用 NVIDIA `h264_nvenc`（`-cq 20`，音轨 `-c:a copy` 无损直通），烧录微软雅黑白字黑描边字幕，一次同时输出两个视频：
  - `preview_watermark.mp4`：右上角带半透明“样片预览”水印（适合交付前发给客户确认）
  - `final_output.mp4`：无水印高清双语硬字幕成品
- **Windows 避坑预配置**：内置 `av<16` 版本约束与 `sitecustomize.py` 自动注册 CUDA 动态库，避免 `metadata_errors` 参数报错与 `cublas64_12.dll not found`。

## 环境要求

- Windows 10 / 11 (64-bit)
- Python 3.10+（推荐 3.12）
- NVIDIA 显卡（支持 CUDA 12 与 NVENC；无 N 卡也可通过 `--device cpu --compute-type int8 --encoder libx264` 运行）
- [FFmpeg](https://www.gyan.dev/ffmpeg/builds/)（需支持 `libass`、`drawtext` 与 `h264_nvenc`，并添加到系统 `PATH`）

## 快速安装

1. 克隆或下载本仓库到本地。
2. 双击运行 **`setup_env.bat`**（自动创建 `./venv` 虚拟环境、安装依赖并配置 Windows CUDA 动态库路径）。
3. 确保命令行中可以运行 `ffmpeg -version`（或将 FFmpeg 解压至项目目录下的 `ffmpeg/bin/ffmpeg.exe`）。

> 可选：如需离线使用模型，可将 Faster-Whisper 模型提前下载到 `./models/large-v3`，或通过环境变量 `WHISPER_MODEL_PATH` 指定本地模型目录；未指定时首次运行将自动从 Hugging Face 下载。

## 使用方法

### 1. 启动工作流（二选一）
- **拖拽启动（推荐）**：直接将外语视频文件（`.mp4` / `.mkv` / `.mov` 等）拖到 `run_workflow.bat` 图标上松开。
- **目录扫描**：将视频放入本项目目录，直接双击运行 `run_workflow.bat`。

### 2. 三步流程
1. **步骤 A（提取原文）**：按提示输入原声语言代码（如 `en` / `ja` / `ko`），或直接回车自动识别，程序将在视频同目录生成 `source.srt`。
2. **步骤 B（翻译双语字幕）**：打开 `source.srt` 复制内容到 Gemini，参考提示词：
   > 请把下面这段 SRT 字幕翻译成「原外语 + 简体中文」双语字幕，保持编号和时间轴完全不变，直接输出纯 SRT 文本：

   将结果保存为视频同目录下的 **`bilingual.srt`**（UTF-8 编码），回到终端按回车继续。
3. **步骤 C（显卡压制）**：自动在视频同目录生成 `preview_watermark.mp4` 与 `final_output.mp4`。

### 3. 命令行参数（进阶）

```powershell
venv\Scripts\python.exe workflow.py video.mp4 --lang ja --model turbo --watermark-text "样片预览"
```

| 参数 | 说明 | 默认值 |
| :--- | :--- | :--- |
| `--lang` | 原声语言代码（`en`/`ja`/`ko`/`auto`） | 交互询问 |
| `--model` | 本地模型目录或 Hugging Face 模型名 | `./models/large-v3` 或 `large-v3` |
| `--device` | 推理设备（`cuda` / `cpu`） | `cuda` |
| `--compute-type` | 推理精度（`float16` / `int8`） | `float16` |
| `--encoder` | 视频编码器（`h264_nvenc` / `libx264`） | `h264_nvenc` |
| `--watermark-text` | 预览版右上角水印文字 | `样片预览` |

## 开源协议

[MIT License](LICENSE)
