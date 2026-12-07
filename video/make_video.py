"""一键出片：把 video/scripts/*.json 的文字稿变成 MP4。

流程：每一段 → 免费 TTS 配音（edge-tts） → 用 Pillow 画字卡 → ffmpeg 合成 → 串接 → 烧入字幕
用法：python video/make_video.py video/scripts/2026-W50.json [--vertical] [--voice zh-CN-XiaoxiaoNeural]
输出：video/out/<脚本名>.mp4（横版 1920x1080）或 <脚本名>-shorts.mp4（直版 1080x1920）
"""
import argparse, asyncio, json, re, subprocess, sys, textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
BG, PINK, ROSE, CORAL, SOFT, MUTE = "#121011", "#F4A7B9", "#E75480", "#FF8FA3", "#E8B4BC", "#a88a90"
FONT_CANDIDATES = ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                   "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc"]


def font(size):
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    sys.exit("找不到中文字体，请安装 fonts-noto-cjk")


def wrap(text, n):
    lines = []
    for para in text.split("\n"):
        lines += textwrap.wrap(para, n) or [""]
    return lines


def logo_png(size):
    """把 logo.svg 转成 PNG（用 ffmpeg 内建的 svg 支持不稳定，这里用 rsvg-convert 或跳过）"""
    p = OUT / f"logo-{size}.png"
    if not p.exists():
        try:
            subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), str(ROOT.parent / "logo.svg"), "-o", str(p)],
                           check=True, capture_output=True)
        except Exception:
            return None
    return Image.open(p).convert("RGBA")


def card(seg, idx, total, W, H, path):
    vert = H > W
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    pad = 90 if not vert else 80
    lg = logo_png(140 if not vert else 160)
    if lg:
        im.paste(lg, (pad - 10, pad - 30), lg)
    d.text((pad + (150 if lg else 0), pad), "ApaKhabar Lah", font=font(44), fill=PINK)
    d.text((pad + (150 if lg else 0), pad + 60), "kopi · teh · cerita semasa", font=font(26), fill=MUTE)
    if seg.get("kind") != "intro" and total > 2:
        d.text((W - pad, pad + 10), f"{idx}/{total - 2}" if seg.get("kind") == "item" else "", font=font(40), fill=MUTE, anchor="ra")

    y = pad + (260 if not vert else 340)
    tag = seg.get("tag")
    if tag:
        f = font(34); w = d.textlength(tag, font=f)
        d.rounded_rectangle((pad, y, pad + w + 40, y + 60), 14, fill="#2c1f24")
        d.text((pad + 20, y + 8), tag, font=f, fill=ROSE)
        y += 100
    tf = font(76 if not vert else 72)
    for line in wrap(seg["heading"], 22 if not vert else 12):
        d.text((pad, y), line, font=tf, fill=PINK); y += 100
    y += 30
    bf = font(42)
    for b in seg.get("bullets", []):
        lines = wrap(b, 36 if not vert else 21)
        d.ellipse((pad, y + 18, pad + 16, y + 34), fill=CORAL)
        for line in lines:
            d.text((pad + 40, y), line, font=bf, fill=SOFT); y += 62
        y += 18
    if seg.get("deadline"):
        f = font(46)
        d.text((pad, y + 20), seg["deadline"], font=f, fill=CORAL)
    if seg.get("source"):
        d.text((pad, H - pad - 30), "来源：" + seg["source"], font=font(28), fill=MUTE)
    d.text((W - pad, H - pad - 30), "apakhabar.vercel.app", font=font(28), fill=MUTE, anchor="ra")
    im.save(path)


def say_for_tts(text, readings):
    for k, v in readings.items():
        text = text.replace(k, v)
    return text


async def tts(text, voice, rate, mp3, words):
    import edge_tts
    com = edge_tts.Communicate(text, voice, rate=rate, boundary="SentenceBoundary")
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] in ("SentenceBoundary", "WordBoundary"):
                words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))


def silent(mp3, secs):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{secs:.2f}", str(mp3)], check=True)


def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return float(r.stdout.strip())


def ts(t):
    h, m = int(t // 3600), int(t % 3600 // 60)
    return f"{h:02d}:{m:02d}:{t % 60:06.3f}".replace(".", ",")


def sub_chunks(text, n):
    """把旁白切成字幕：按标点切，每条不超过 n 个字"""
    parts = [p for p in re.split(r"(?<=[。！？；，,!?;])", text) if p.strip()]
    out, cur = [], ""
    for p in parts:
        if len(cur) + len(p) > n and cur:
            out.append(cur); cur = p
        else:
            cur += p
    if cur:
        out.append(cur)
    return [c.strip("，,。 ") for c in out]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("script")
    ap.add_argument("--vertical", action="store_true")
    ap.add_argument("--voice", default=None)
    ap.add_argument("--offline", action="store_true", help="不连网测试：用静音代替配音")
    a = ap.parse_args()
    sc = json.loads(Path(a.script).read_text(encoding="utf-8"))
    voice = a.voice or sc.get("voice", "zh-CN-XiaoxiaoNeural")
    rate = sc.get("rate", "+8%")
    W, H = (1080, 1920) if a.vertical else (1920, 1080)
    name = Path(a.script).stem + ("-shorts" if a.vertical else "")
    work = OUT / name; work.mkdir(parents=True, exist_ok=True)
    segs = sc["segments"]
    clips, srt, t0 = [], [], 0.0
    for i, seg in enumerate(segs):
        png, mp3, mp4 = work / f"{i:02d}.png", work / f"{i:02d}.mp3", work / f"{i:02d}.mp4"
        card(seg, i, len(segs), W, H, png)
        spoken = say_for_tts(seg["say"], sc.get("readings", {}))
        if a.offline:
            silent(mp3, max(3, len(spoken) / 4.2))
        else:
            asyncio.run(tts(spoken, voice, rate, mp3, []))
        dur = duration(mp3) + 0.6
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(png), "-i", str(mp3),
                        "-af", "apad=pad_dur=0.6", "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
                        "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "128k", "-t", f"{dur:.2f}", str(mp4)], check=True)
        # 字幕：按字数比例分配时间（显示原稿文字，不显示读音替换）
        chunks = sub_chunks(seg["say"], 18 if not a.vertical else 14)
        total = sum(len(c) for c in chunks) or 1
        t = t0
        for c in chunks:
            d = (dur - 0.6) * len(c) / total
            srt.append((t, t + d, c)); t += d
        t0 += dur
        clips.append(mp4)
        print(f"[{i + 1}/{len(segs)}] {seg['heading'][:20]}  {dur:.1f}s")
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{c.name}'\n" for c in clips))
    joined = work / "joined.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(joined)], check=True)
    srt_path = OUT / f"{name}.srt"
    srt_path.write_text("\n".join(f"{n}\n{ts(s)} --> {ts(e)}\n{tx}\n" for n, (s, e, tx) in enumerate(srt, 1)), encoding="utf-8")
    final = OUT / f"{name}.mp4"
    fs = 15 if not a.vertical else 12
    style = f"FontName=Noto Sans CJK SC,FontSize={fs},PrimaryColour=&H00FFFFFF,OutlineColour=&H00111011,BorderStyle=3,Outline=1,Shadow=0,MarginV={34 if not a.vertical else 70}"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(joined), "-vf", f"subtitles={srt_path}:force_style='{style}'",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-c:a", "copy", str(final)], check=True)
    (OUT / f"{name}-youtube.txt").write_text(
        f"标题：{sc['title']}\n\n说明栏：\n{sc.get('description', '')}\n\n章节：\n" +
        "\n".join(f"{int(s // 60)}:{int(s % 60):02d} {seg['heading']}" for s, seg in zip(
            [sum(duration(c) for c in clips[:k]) for k in range(len(clips))], segs)) +
        "\n\n网站：https://apakhabar.vercel.app\n", encoding="utf-8")
    print(f"完成：{final}（{duration(final):.0f} 秒）")


if __name__ == "__main__":
    main()
