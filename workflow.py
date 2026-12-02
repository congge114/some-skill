"""Foreign-language video automated bilingual hard-subtitle workflow."""

import argparse
import os
import re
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

SRT_TIME_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
)
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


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


def find_ffprobe(ffmpeg_bin: str) -> str | None:
    """Locate ffprobe executable next to ffmpeg or in PATH."""
    ffmpeg_path = Path(ffmpeg_bin)
    sibling = ffmpeg_path.with_name("ffprobe" + ffmpeg_path.suffix)
    if sibling.is_file():
        return str(sibling)
    return shutil.which("ffprobe")


def probe_video_resolution(ffmpeg_bin: str, media_path: Path) -> tuple[int, int]:
    """Query video stream (width, height) via ffprobe, falling back to 1280x720."""
    ffprobe_bin = find_ffprobe(ffmpeg_bin)
    if not ffprobe_bin:
        print("[提示] 未找到 ffprobe，字幕排版回退使用默认分辨率 1280x720。")
        return 1280, 720

    cmd = [
        ffprobe_bin,
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=s=x:p=0",
        str(media_path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        raw = proc.stdout.strip().splitlines()[0].strip().rstrip("x")
        w_str, h_str = raw.split("x")[:2]
        width, height = int(w_str), int(h_str)
        if width > 0 and height > 0:
            return width, height
    except Exception as exc:
        print(f"[提示] ffprobe 探测分辨率失败 ({exc})，回退使用 1280x720。")
    return 1280, 720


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


def srt_parts_to_ass_time(h: str, m: str, s: str, ms: str) -> str:
    """Convert SRT timestamp components into ASS timestamp H:MM:SS.cc."""
    ms_padded = ms.ljust(3, "0")[:3]
    total_ms = ((int(h) * 3600 + int(m) * 60 + int(s)) * 1000) + int(ms_padded)
    total_cs = max(0, int(round(total_ms / 10)))
    hours, rem = divmod(total_cs, 360_000)
    minutes, rem = divmod(rem, 6_000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def escape_ass_text(text: str) -> str:
    """Escape characters that have special meaning in ASS dialogue text."""
    return text.replace("{", r"\{").replace("}", r"\}")


def parse_srt_entries(srt_path: Path) -> list[tuple[str, str, list[str]]]:
    """Parse an SRT file (stripping UTF-8 BOM) into (ass_start, ass_end, lines)."""
    raw = srt_path.read_text(encoding="utf-8-sig")
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", raw.strip())
    entries: list[tuple[str, str, list[str]]] = []

    for block in blocks:
        block_lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not block_lines:
            continue
        time_idx = -1
        match = None
        for idx, line in enumerate(block_lines):
            m = SRT_TIME_RE.search(line)
            if m:
                time_idx = idx
                match = m
                break
        if match is None:
            continue
        start_ass = srt_parts_to_ass_time(*match.groups()[:4])
        end_ass = srt_parts_to_ass_time(*match.groups()[4:])
        text_lines = [ln for ln in block_lines[time_idx + 1:] if ln]
        if text_lines:
            entries.append((start_ass, end_ass, text_lines))

    if not entries:
        raise ValueError(f"未能从 {srt_path} 解析出有效字幕条目，请检查 SRT 格式。")
    return entries


def build_bilingual_ass(
    bilingual_srt: Path,
    ass_path: Path,
    width: int,
    height: int,
) -> Path:
    """Convert bilingual.srt into a resolution-aware dual-style ASS file (Chinese top, English bottom)."""
    entries = parse_srt_entries(bilingual_srt)

    zh_size = max(24, round(height * 0.052))
    en_size = max(18, round(height * 0.036))
    margin_v_en = max(20, round(height * 0.048))
    line_gap = max(6, round(height * 0.012))
    margin_v_zh = margin_v_en + en_size + line_gap
    margin_lr = max(24, round(width * 0.05))

    zh_outline = round(max(1.4, height * 0.0028), 1)
    zh_shadow = round(max(0.8, height * 0.0014), 1)
    en_outline = round(max(1.2, height * 0.0022), 1)
    en_shadow = round(max(0.6, height * 0.0011), 1)

    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "Collisions: Normal",
        "",
        "[V4+ Styles]",
        (
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding"
        ),
        (
            f"Style: ZH,Microsoft YaHei,{zh_size},&H00FFFFFF,&H000000FF,"
            f"&H20000000,&H80000000,-1,0,0,0,100,100,0.4,0,1,"
            f"{zh_outline},{zh_shadow},2,{margin_lr},{margin_lr},{margin_v_zh},1"
        ),
        (
            f"Style: EN,Microsoft YaHei,{en_size},&H009CE2FF,&H000000FF,"
            f"&H28000000,&H85000000,0,0,0,0,100,100,0.2,0,1,"
            f"{en_outline},{en_shadow},2,{margin_lr},{margin_lr},{margin_v_en},1"
        ),
        (
            f"Style: Single,Microsoft YaHei,{zh_size},&H00FFFFFF,&H000000FF,"
            f"&H20000000,&H80000000,-1,0,0,0,100,100,0.4,0,1,"
            f"{zh_outline},{zh_shadow},2,{margin_lr},{margin_lr},{margin_v_en},1"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    events: list[str] = []
    for start_ass, end_ass, text_lines in entries:
        if len(text_lines) == 1:
            single_text = escape_ass_text(text_lines[0])
            events.append(f"Dialogue: 0,{start_ass},{end_ass},Single,,0,0,0,,{single_text}")
            continue

        cjk_lines = [ln for ln in text_lines if CJK_RE.search(ln)]
        other_lines = [ln for ln in text_lines if not CJK_RE.search(ln)]

        if cjk_lines and other_lines:
            zh_text = r"\N".join(escape_ass_text(ln) for ln in cjk_lines)
            en_text = r"\N".join(escape_ass_text(ln) for ln in other_lines)
            events.append(f"Dialogue: 0,{start_ass},{end_ass},ZH,,0,0,0,,{zh_text}")
            events.append(f"Dialogue: 0,{start_ass},{end_ass},EN,,0,0,0,,{en_text}")
        else:
            combined = r"\N".join(escape_ass_text(ln) for ln in text_lines)
            events.append(f"Dialogue: 0,{start_ass},{end_ass},Single,,0,0,0,,{combined}")

    ass_path.write_text("\n".join(header + events) + "\n", encoding="utf-8")
    print(
        f"[字幕排版] 已生成双样式 ASS ({width}x{height}, ZH={zh_size}px, EN={en_size}px): "
        f"{ass_path.name}"
    )
    return ass_path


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
        and p.name not in {
            "preview_watermark.mp4",
            "final_output.mp4",
            "preview_release.mp4",
            "final_release.mp4",
        }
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


def normalize_srt_utf8(srt_path: Path) -> None:
    """Strip UTF-8 BOM if present so downstream tools parse cleanly."""
    raw = srt_path.read_text(encoding="utf-8-sig")
    srt_path.write_text(raw, encoding="utf-8")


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
        normalize_srt_utf8(bilingual_srt)
        return

    while True:
        input("\n完成 bilingual.srt 后请按回车键继续步骤 C (显卡压制)... ")
        if bilingual_srt.is_file() and bilingual_srt.stat().st_size > 0:
            normalize_srt_utf8(bilingual_srt)
            break
        print(f"未检测到非空的 {bilingual_srt}，请确认文件名和路径后再按回车。")


def escape_drawtext(text: str) -> str:
    """Escape text for FFmpeg drawtext filter."""
    return text.replace("\\", r"\\").replace(":", r"\:").replace("'", r"\'")


def run_ffmpeg_burn(
    ffmpeg_bin: str,
    media_path: Path,
    ass_path: Path,
    output_path: Path,
    width: int,
    height: int,
    watermark: bool,
    watermark_text: str,
    encoder: str,
) -> None:
    """Burn styled ASS subtitles into video using hardware or software encoding."""
    work_dir = ass_path.parent
    vf_parts = [f"ass='{ass_path.name}'"]

    if watermark:
        font_prefix = ""
        if DEFAULT_FONT_FILE.is_file():
            font_escaped = str(DEFAULT_FONT_FILE).replace("\\", "/").replace(":", r"\:")
            font_prefix = f"fontfile='{font_escaped}':"

        top_text = escape_drawtext(watermark_text)
        mid_text = escape_drawtext(f"{watermark_text} · 仅供审片")

        wm_top_size = max(18, int(round(height * 0.036)))
        wm_margin_x = max(16, int(round(width * 0.022)))
        wm_margin_y = max(14, int(round(height * 0.033)))
        wm_box_pad = max(6, int(round(height * 0.014)))
        wm_mid_size = max(28, int(round(height * 0.065)))

        # Layer 1: Top-right pill badge with semi-transparent dark backdrop
        vf_parts.append(
            f"drawtext={font_prefix}"
            f"text='{top_text}':"
            f"fontsize={wm_top_size}:"
            "fontcolor=white@0.82:"
            f"box=1:boxcolor=black@0.45:boxborderw={wm_box_pad}:"
            f"x=w-tw-{wm_margin_x}:y={wm_margin_y}"
        )
        # Layer 2: Subtle center anti-crop watermark
        vf_parts.append(
            f"drawtext={font_prefix}"
            f"text='{mid_text}':"
            f"fontsize={wm_mid_size}:"
            "fontcolor=white@0.16:"
            "shadowcolor=black@0.12:shadowx=1:shadowy=1:"
            "x=(w-text_w)/2:y=(h-text_h)*0.45"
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
        "-movflags", "+faststart",
        str(output_path),
    ])

    label = "样片预览 (双层水印)" if watermark else "成品视频 (无水印)"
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
    parser.add_argument("--watermark-text", default="样片预览", help="预览视频水印主文案")
    parser.add_argument("--burn-only", action="store_true", help="跳过步骤 A/B，直接使用现有 bilingual.srt 压制")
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
    ass_path = work_dir / "bilingual_styled.ass"
    preview_out = work_dir / "preview_watermark.mp4"
    final_out = work_dir / "final_output.mp4"

    skip_step_a = args.burn_only
    if not skip_step_a and bilingual_srt.is_file() and bilingual_srt.stat().st_size > 0 and not args.non_interactive:
        ans = input(f"\n检测到已存在 {bilingual_srt.name}，是否直接跳过步骤 A/B 执行步骤 C？(Y/n): ").strip().lower()
        if ans in {"", "y", "yes"}:
            skip_step_a = True

    if skip_step_a:
        if not bilingual_srt.is_file() or bilingual_srt.stat().st_size == 0:
            raise FileNotFoundError(f"未找到有效的 {bilingual_srt}，无法直接压制。")
        normalize_srt_utf8(bilingual_srt)
    else:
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

    width, height = probe_video_resolution(ffmpeg_bin, media_path)
    print(f"[媒体信息] 探测分辨率: {width}x{height}")
    build_bilingual_ass(bilingual_srt, ass_path, width, height)

    run_ffmpeg_burn(
        ffmpeg_bin, media_path, ass_path, preview_out,
        width=width, height=height, watermark=True,
        watermark_text=args.watermark_text, encoder=args.encoder,
    )
    run_ffmpeg_burn(
        ffmpeg_bin, media_path, ass_path, final_out,
        width=width, height=height, watermark=False,
        watermark_text=args.watermark_text, encoder=args.encoder,
    )

    print("\n=== 全部处理完成 ===")
    print(f"  1. 双样式字幕文件      : {ass_path}")
    print(f"  2. 样片预览 (双层水印) : {preview_out}")
    print(f"  3. 无水印高清成品      : {final_out}")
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
