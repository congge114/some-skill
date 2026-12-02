"""Foreign-language video automated bilingual hard-subtitle workflow."""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

MEDIA_EXTENSIONS = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".m4v",
    ".mp3", ".wav", ".m4a", ".aac", ".flac",
}

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_FONT_FILE = Path(r"C:\Windows\Fonts\msyh.ttc")


def find_ffmpeg() -> str:
    """Locate ffmpeg executable from FFMPEG_PATH env, PATH, or local folder."""
    env_ffmpeg = os.environ.get("FFMPEG_PATH")
    if env_ffmpeg and Path(env_ffmpeg).is_file():
        return env_ffmpeg

    in_path = shutil.which("ffmpeg")
    if in_path:
        return in_path

    local_ffmpeg = SCRIPT_DIR / "ffmpeg" / "bin" / "ffmpeg.exe"
    if local_ffmpeg.is_file():
        return str(local_ffmpeg)

    raise FileNotFoundError(
        "未找到 ffmpeg，请将其添加到系统 PATH，或设置环境变量 FFMPEG_PATH。"
    )


def find_model_path(explicit_model: str | None = None) -> str:
    """Locate Faster-Whisper model directory or fallback to Hugging Face model id."""
    if explicit_model:
        return explicit_model

    env_model = os.environ.get("WHISPER_MODEL_PATH")
    if env_model and Path(env_model).is_dir():
        return env_model

    local_model = SCRIPT_DIR / "models" / "large-v3"
    if local_model.is_dir() and (local_model / "model.bin").is_file():
        return str(local_model)

    return "large-v3"


def format_srt_timestamp(seconds: float) -> str:
    """Convert float seconds into SRT timestamp format HH:MM:SS,mmm."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def select_media_file(work_dir: Path, arg_input: str | None) -> Path:
    """Resolve input media file from CLI argument or by scanning work_dir."""
    if arg_input:
        candidate = Path(arg_input).expanduser().resolve()
        if not candidate.is_file():
            raise FileNotFoundError(f"输入文件不存在: {candidate}")
        return candidate

    candidates = sorted(
        p for p in work_dir.iterdir()
        if p.is_file()
        and p.suffix.lower() in MEDIA_EXTENSIONS
        and p.name not in {"preview_watermark.mp4", "final_output.mp4"}
    )
    if not candidates:
        raise FileNotFoundError(
            f"当前目录 {work_dir} 未找到音视频文件，请将视频拖入 run_workflow.bat 或放在当前目录。"
        )
    if len(candidates) == 1:
        print(f"[自动选择] 发现唯一媒体文件: {candidates[0].name}")
        return candidates[0]

    print("\n检测到以下音视频文件：")
    for idx, path in enumerate(candidates, start=1):
        print(f"  [{idx}] {path.name}")
    while True:
        choice = input("请输入要处理的文件编号: ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(candidates):
            return candidates[int(choice) - 1]
        print("输入无效，请重新输入编号。")


def prompt_language(cli_lang: str | None, non_interactive: bool) -> str | None:
    """Ask user for source audio language or return None for auto-detect."""
    if cli_lang is not None:
        return None if cli_lang.lower() in {"", "auto"} else cli_lang
    if non_interactive:
        return None
    raw = input("请输入视频原声语言代码 (如 en / ja / ko，直接回车自动识别): ").strip()
    return None if raw.lower() in {"", "auto"} else raw


def extract_subtitles(
    media_path: Path,
    source_srt: Path,
    model_path: str,
    language: str | None,
    device: str,
    compute_type: str,
) -> None:
    """Run Faster-Whisper and write source.srt."""
    from faster_whisper import WhisperModel

    print(f"\n[步骤 A] 正在加载 Faster-Whisper 模型: {model_path} ({device} / {compute_type})...")
    model = WhisperModel(model_path, device=device, compute_type=compute_type)

    print(f"[步骤 A] 正在识别音频: {media_path.name} (语言={language or '自动识别'})...")
    segments, info = model.transcribe(
        str(media_path),
        language=language,
        vad_filter=True,
        beam_size=5,
    )
    print(
        f"[步骤 A] 识别语言: {info.language} "
        f"(置信度: {info.language_probability:.2%}, 时长: {info.duration:.1f}s)"
    )

    lines: list[str] = []
    count = 0
    for count, seg in enumerate(segments, start=1):
        start = format_srt_timestamp(seg.start)
        end = format_srt_timestamp(seg.end)
        text = seg.text.strip()
        lines.append(f"{count}\n{start} --> {end}\n{text}\n")

    source_srt.write_text("\n".join(lines), encoding="utf-8")
    print(f"[步骤 A 完成] 已导出 {count} 条字幕到: {source_srt}")


def wait_for_bilingual_srt(source_srt: Path, bilingual_srt: Path, non_interactive: bool) -> None:
    """Pause and guide the user to translate source.srt into bilingual.srt."""
    print("\n" + "=" * 60)
    print("[步骤 B] 请翻译字幕并保存为双语字幕文件")
    print(f"  1. 打开原文字幕: {source_srt}")
    print("  2. 复制内容到 LLM（如 Gemini），要求输出「外语原文 + 中文翻译」双语 SRT（保持时间轴不变）")
    print(f"  3. 将结果以 UTF-8 编码保存为: {bilingual_srt}")
    print("=" * 60)

    if non_interactive:
        if not bilingual_srt.is_file() or bilingual_srt.stat().st_size == 0:
            raise FileNotFoundError(f"非交互模式下未找到有效的 {bilingual_srt}")
        return

    while True:
        input("\n完成 bilingual.srt 后请按回车键继续步骤 C (显卡压制)... ")
        if bilingual_srt.is_file() and bilingual_srt.stat().st_size > 0:
            # Strip UTF-8 BOM if Notepad/editor added one so libass parses cleanly
            raw = bilingual_srt.read_text(encoding="utf-8-sig")
            bilingual_srt.write_text(raw, encoding="utf-8")
            break
        print(f"未检测到非空的 {bilingual_srt}，请确认文件名和路径后再按回车。")


def run_ffmpeg_burn(
    ffmpeg_bin: str,
    media_path: Path,
    bilingual_srt: Path,
    output_path: Path,
    watermark: bool,
    watermark_text: str,
    encoder: str,
) -> None:
    """Burn bilingual.srt into video using hardware or software encoding."""
    work_dir = bilingual_srt.parent
    sub_style = (
        "FontName=Microsoft YaHei,"
        "FontSize=20,"
        "PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,"
        "BorderStyle=1,"
        "Outline=2,"
        "Shadow=1,"
        "MarginV=24"
    )
    vf_parts = [f"subtitles='{bilingual_srt.name}':force_style='{sub_style}'"]

    if watermark:
        font_escaped = str(DEFAULT_FONT_FILE).replace("\\", "/").replace(":", r"\:")
        text_escaped = watermark_text.replace("'", r"\'")
        vf_parts.append(
            f"drawtext=fontfile='{font_escaped}':"
            f"text='{text_escaped}':"
            "fontsize=36:"
            "fontcolor=white@0.45:"
            "shadowcolor=black@0.35:shadowx=2:shadowy=2:"
            "x=w-tw-30:y=30"
        )

    cmd = [
        ffmpeg_bin,
        "-y",
        "-i", str(media_path),
        "-vf", ",".join(vf_parts),
        "-c:v", encoder,
    ]
    if encoder == "h264_nvenc":
        cmd.extend(["-cq", "20", "-preset", "p5"])
    else:
        cmd.extend(["-crf", "20", "-preset", "medium"])
    cmd.extend([
        "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        str(output_path),
    ])

    label = "样片预览 (带水印)" if watermark else "成品视频 (无水印)"
    print(f"\n[步骤 C] 正在压制 {label} -> {output_path.name} ({encoder})...")
    subprocess.run(cmd, cwd=str(work_dir), check=True)
    print(f"[步骤 C 完成] 已生成: {output_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="外语视频全自动双语硬字幕处理工作流")
    parser.add_argument("input", nargs="?", help="输入视频路径（支持拖拽或自动扫描当前目录）")
    parser.add_argument("--lang", default=None, help="原声语言代码 (如 en, ja, ko, auto)")
    parser.add_argument("--model", default=None, help="Faster-Whisper 模型路径或名称 (默认 large-v3)")
    parser.add_argument("--device", default="cuda", help="推理设备 (cuda 或 cpu，默认 cuda)")
    parser.add_argument("--compute-type", default="float16", help="计算精度 (默认 float16，CPU 可用 int8)")
    parser.add_argument("--encoder", default="h264_nvenc", help="视频编码器 (默认 h264_nvenc，无 N 卡可用 libx264)")
    parser.add_argument("--watermark-text", default="样片预览", help="预览视频右上角水印文字")
    parser.add_argument("--non-interactive", action="store_true", help="非交互模式（用于自动化测试）")
    args = parser.parse_args()

    print("=== 外语视频全自动双语硬字幕处理工作流 ===")
    ffmpeg_bin = find_ffmpeg()
    model_path = find_model_path(args.model)
    print(f"[环境检查] FFmpeg : {ffmpeg_bin}")
    print(f"[环境检查] Model  : {model_path}")

    cwd = Path.cwd()
    media_path = select_media_file(cwd, args.input)
    work_dir = media_path.parent
    source_srt = work_dir / "source.srt"
    bilingual_srt = work_dir / "bilingual.srt"
    preview_out = work_dir / "preview_watermark.mp4"
    final_out = work_dir / "final_output.mp4"

    skip_step_a = False
    if bilingual_srt.is_file() and bilingual_srt.stat().st_size > 0 and not args.non_interactive:
        ans = input(f"\n检测到已存在 {bilingual_srt.name}，是否直接跳过步骤 A/B 执行步骤 C？(Y/n): ").strip().lower()
        if ans in {"", "y", "yes"}:
            skip_step_a = True

    if not skip_step_a:
        run_extract = True
        if source_srt.is_file() and source_srt.stat().st_size > 0 and not args.non_interactive:
            ans = input(f"\n检测到已存在 {source_srt.name}，是否跳过重新识别直接去翻译？(Y/n): ").strip().lower()
            if ans in {"", "y", "yes"}:
                run_extract = False
        if run_extract:
            lang = prompt_language(args.lang, args.non_interactive)
            extract_subtitles(
                media_path, source_srt, model_path, lang,
                device=args.device, compute_type=args.compute_type,
            )
        wait_for_bilingual_srt(source_srt, bilingual_srt, args.non_interactive)

    run_ffmpeg_burn(
        ffmpeg_bin, media_path, bilingual_srt, preview_out,
        watermark=True, watermark_text=args.watermark_text, encoder=args.encoder,
    )
    run_ffmpeg_burn(
        ffmpeg_bin, media_path, bilingual_srt, final_out,
        watermark=False, watermark_text=args.watermark_text, encoder=args.encoder,
    )

    print("\n=== 全部处理完成 ===")
    print(f"  1. 样片预览 (右上角水印): {preview_out}")
    print(f"  2. 无水印高清成品      : {final_out}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n用户已取消操作。")
        sys.exit(130)
    except Exception as exc:
        print(f"\n[错误] {exc}", file=sys.stderr)
        sys.exit(1)
