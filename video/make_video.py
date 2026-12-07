"""ApaKhabar Lah 一键出片 v2

用法：python video/make_video.py video/scripts/2026-W50.json [--only long|short] [--offline]
输出（video/out/）：
  <周>-long.mp4   横版 1920x1080，5–7 分钟
  <周>-short.mp4  直版 1080x1920，约 1 分钟
  <周>-long.srt / -short.srt   字幕
  <周>-youtube.txt             两支影片的标题和描述（含原文链接、互链、网站周页面）
  <周>-photos.txt              用了哪些照片、作者、授权

画面版面（scene.layout）：
  cover     开场：本集日期 + 5 件事目录
  photo     全幅照片 + 底部标题条（照片从 Wikimedia Commons 按关键词自动找，可商用授权）
  stat      大数字
  list      清单（例如“你要做什么”）
  timeline  时间线
  compare   左右对比
  outro     结尾
"""
import argparse, asyncio, json, re, subprocess, sys, urllib.parse, urllib.request
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
CACHE = ROOT / "out" / "photos"
BG, CARD, LINE = "#121011", "#1d191b", "#3a2e33"
PINK, CORAL, ROSE, SOFT, MUTE, CREAM = "#F4A7B9", "#FF8FA3", "#E75480", "#E8B4BC", "#a88a90", "#F1E9D2"
FONTS = {"b": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"],
         "r": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
               "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"]}
UA = {"User-Agent": "ApaKhabarLah/1.0 (https://apakhabar.vercel.app; video builder)"}
_fc = {}


def F(size, w="b"):
    k = (size, w)
    if k not in _fc:
        p = next((p for p in FONTS[w] if Path(p).exists()), None)
        if not p:
            sys.exit("找不到中文字体，请安装 fonts-noto-cjk")
        _fc[k] = ImageFont.truetype(p, size)
    return _fc[k]


def wrap_px(d, text, font, maxw):
    lines = []
    for para in str(text).split("\n"):
        cur = ""
        for ch in re.findall(r"[A-Za-z0-9'’.,:%+\-/&()]+|\s|.", para):
            if d.textlength(cur + ch, font=font) > maxw and cur.strip():
                lines.append(cur.rstrip()); cur = ch.lstrip()
            else:
                cur += ch
        lines.append(cur.rstrip())
    return lines


def text_block(d, xy, text, font, fill, maxw, lh=1.35, max_lines=None):
    x, y = xy
    lines = wrap_px(d, text, font, maxw)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]; lines[-1] = lines[-1][:-1] + "…"
    for ln in lines:
        d.text((x, y), ln, font=font, fill=fill); y += int(font.size * lh)
    return y


# ---------- 照片 ----------
def commons_photo(q, file=None):
    CACHE.mkdir(parents=True, exist_ok=True)
    key = re.sub(r"\W+", "_", file or q)[:80]
    meta_p = CACHE / f"{key}.json"
    if meta_p.exists():
        m = json.loads(meta_p.read_text())
        return (Image.open(CACHE / m["img"]).convert("RGB"), m) if m.get("img") else (None, None)
    api = "https://commons.wikimedia.org/w/api.php?"
    base = {"action": "query", "format": "json", "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime",
            "iiextmetadatafilter": "Artist|LicenseShortName", "iiurlwidth": "2400"}
    if file:
        base["titles"] = "File:" + file
    else:
        base.update({"generator": "search", "gsrnamespace": "6", "gsrlimit": "20", "gsrsearch": q + " filetype:bitmap"})
    try:
        with urllib.request.urlopen(urllib.request.Request(api + urllib.parse.urlencode(base), headers=UA), timeout=30) as r:
            pages = json.load(r).get("query", {}).get("pages", {})
    except Exception as e:
        print("  [照片] 搜索失败:", e); meta_p.write_text("{}"); return None, None
    for p in sorted(pages.values(), key=lambda p: p.get("index", 0)):
        ii = (p.get("imageinfo") or [{}])[0]
        lic = ii.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "")
        if ii.get("mime") != "image/jpeg" or ii.get("width", 0) < 1600 or ii.get("width", 0) < ii.get("height", 1):
            continue
        if not re.search(r"CC BY|CC0|Public domain", lic, re.I) or re.search(r"NC|ND", lic):
            continue
        artist = re.sub(r"<[^>]+>", "", ii.get("extmetadata", {}).get("Artist", {}).get("value", "")).strip() or "Unknown"
        try:
            with urllib.request.urlopen(urllib.request.Request(ii["thumburl"], headers=UA), timeout=60) as r:
                im = Image.open(BytesIO(r.read())).convert("RGB")
        except Exception:
            continue
        name = key + ".jpg"; im.save(CACHE / name, quality=90)
        m = {"img": name, "title": p["title"], "artist": artist[:60], "license": lic, "page": ii.get("descriptionurl", "")}
        meta_p.write_text(json.dumps(m, ensure_ascii=False))
        print(f"  [照片] {q or file} → {p['title']}（{artist[:30]}，{lic}）")
        return im, m
    print("  [照片] 没找到合适的：", q or file); meta_p.write_text("{}")
    return None, None


def cover_fit(im, W, H):
    r = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * r + 1), int(im.height * r + 1)), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((x, y, x + W, y + H))


def shade(im, top=0.25, bottom=0.92, start=0.35):
    W, H = im.size
    g = Image.new("L", (1, H))
    for y in range(H):
        t = y / H
        a = top if t < start else top + (bottom - top) * ((t - start) / (1 - start)) ** 1.2
        g.putpixel((0, y), int(255 * min(a, 1)))
    g = g.resize((W, H))
    return Image.composite(Image.new("RGB", (W, H), BG), im, g)


# ---------- 共用框架 ----------
def logo(size):
    p = OUT / f"logo-{size}.png"
    if not p.exists():
        try:
            subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), str(ROOT.parent / "logo.svg"), "-o", str(p)],
                           check=True, capture_output=True)
        except Exception:
            return None
    return Image.open(p).convert("RGBA")


def chrome(im, ep, story_i, n, V):
    d = ImageDraw.Draw(im)
    W, H = im.size
    pad = 56 if not V else 60
    lg = logo(84 if not V else 96)
    if lg:
        im.paste(lg, (pad - 8, pad - 22), lg)
    x = pad + (92 if not V else 104)
    d.text((x, pad - 8), "ApaKhabar Lah", font=F(34 if not V else 38), fill=PINK)
    d.text((x, pad + 36), f"一周大马 5 件事 · {ep['range_zh']}", font=F(22 if not V else 26, "r"), fill=SOFT)
    if story_i is not None:
        r, gap = (9, 30) if not V else (11, 36)
        x0 = W - pad - (n - 1) * gap - r
        for k in range(n):
            d.ellipse((x0 + k * gap - r, pad + 18 - r, x0 + k * gap + r, pad + 18 + r), fill=CORAL if k == story_i else LINE)
    return d


def tagline(d, x, y, story, V):
    f = F(26 if not V else 32)
    w = d.textlength(story["tag"], font=f)
    d.rounded_rectangle((x, y, x + w + 32, y + f.size + 18), 10, fill=ROSE)
    d.text((x + 16, y + 6), story["tag"], font=f, fill="#ffffff")
    d.text((x + w + 52, y + 6), story["date_zh"], font=F(26 if not V else 32, "r"), fill=SOFT)
    return y + f.size + 40


def footer(d, W, H, text, V):
    pad = 56 if not V else 60
    if text:
        d.text((pad, H - pad - 4), text, font=F(20 if not V else 24, "r"), fill=MUTE)
    d.text((W - pad, H - pad - 4), "apakhabar.vercel.app", font=F(20 if not V else 24, "r"), fill=MUTE, anchor="ra")


# ---------- 版面 ----------
def render(sc, ep, stories, W, H, credits):
    V = H > W
    pad = 56 if not V else 60
    si = sc.get("story")
    s = stories[si] if si is not None else None
    lay = sc["layout"]
    im = Image.new("RGB", (W, H), BG)
    foot = "来源：" + "、".join(x["name"] for x in s["sources"]) if s else ""

    if lay == "photo":
        ph, m = commons_photo(sc.get("photo", ""), sc.get("photo_file"))
        if ph:
            im = shade(cover_fit(ph, W, H), 0.30 if not V else 0.35, 0.95)
            credits.append(m)
            foot = f"照片：{m['artist']} / Wikimedia Commons（{m['license']}）"
        else:
            im = Image.new("RGB", (W, H), CARD)
        d = chrome(im, ep, si, len(stories), V)
        y = int(H * (0.56 if not V else 0.55))
        y = tagline(d, pad, y, s, V)
        y = text_block(d, (pad, y), sc.get("heading", s["title"]), F(68 if not V else 76), PINK, W - 2 * pad, 1.25, 3)
        if sc.get("sub"):
            text_block(d, (pad, y + 10), sc["sub"], F(34 if not V else 40, "r"), CREAM, W - 2 * pad, 1.4, 3)
        footer(d, W, H, foot, V)
        return im

    d = chrome(im, ep, si, len(stories), V)
    top = pad + (130 if not V else 170)
    bottom = H - pad - (60 if not V else 260)  # 直版底部留给字幕
    k = 1.0 if not V else 1.22  # 直版字放大
    S = lambda n: int(n * k)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    L = ImageDraw.Draw(layer)
    y = 0
    if lay == "cover":
        L.text((pad, y), ep["title"], font=F(S(84)), fill=PINK); y += S(110)
        y = text_block(L, (pad, y), ep["range_full"] if not V else ep["range_full"].replace("（星期一）", "").replace("（星期日）", ""), F(S(34), "r"), SOFT, W - 2 * pad, 1.3) + S(50)
        for n, st in enumerate(stories):
            L.text((pad, y), f"{n + 1:02d}", font=F(S(44)), fill=CORAL)
            if not V:
                L.text((pad + 90, y + 10), st["tag"], font=F(28, "r"), fill=MUTE)
                text_block(L, (pad + 270, y + 2), st["title"], F(42), CREAM, W - 2 * pad - 270, 1.2, 1)
                y += 86
            else:
                L.text((pad + 110, y + 4), st["tag"], font=F(S(28), "r"), fill=MUTE)
                y = text_block(L, (pad + 110, y + S(48)), st["title"], F(S(44)), CREAM, W - 2 * pad - 110, 1.25, 2) + S(40)
    elif lay == "stat":
        y = tagline(L, pad, y, s, V)
        big = F(S(220))
        L.text((pad - 8, y - 30), sc["value"], font=big, fill=CORAL)
        vw = L.textlength(sc["value"], font=big)
        y += 250 if not V else 300
        if sc.get("unit"):
            if not V and vw < W - 600:
                L.text((pad + vw + 24, y - 120), sc["unit"], font=F(64), fill=PINK)
            else:
                L.text((pad, y), sc["unit"], font=F(S(64)), fill=PINK); y += S(100)
        y = text_block(L, (pad, y + 10), sc["label"], F(S(50)), PINK, W - 2 * pad, 1.3, 3)
        if sc.get("note"):
            y = text_block(L, (pad, y + 20), sc["note"], F(S(36), "r"), SOFT, W - 2 * pad, 1.5, 5)
    elif lay == "list":
        if s:
            y = tagline(L, pad, y, s, V)
        y = text_block(L, (pad, y), sc["heading"], F(S(62)), PINK, W - 2 * pad, 1.25, 2) + S(34)
        fb = F(S(40), "r")
        box = S(48)
        for n, b in enumerate(sc["items"]):
            if sc.get("numbered"):
                L.rounded_rectangle((pad, y + 4, pad + box, y + 4 + box), 10, fill=CORAL)
                L.text((pad + box / 2, y + 4 + box / 2), str(n + 1), font=F(S(28)), fill=BG, anchor="mm")
            else:
                L.rounded_rectangle((pad, y + 6, pad + box, y + 6 + box), 8, outline=CORAL, width=4)
                L.line((pad + box * .22, y + 6 + box * .52, pad + box * .42, y + 6 + box * .72, pad + box * .8, y + 6 + box * .28), fill=CORAL, width=5)
            y = text_block(L, (pad + box + 28, y), b, fb, CREAM, W - 2 * pad - box - 28, 1.4, 3) + S(28)
    elif lay == "timeline":
        y = tagline(L, pad, y, s, V)
        y = text_block(L, (pad, y), sc["heading"], F(S(60)), PINK, W - 2 * pad, 1.25, 2) + S(40)
        col = 330
        xl = pad + col - 34 if not V else pad + 14
        y0 = y
        for n, (dt, ev) in enumerate(sc["items"]):
            last = n == len(sc["items"]) - 1
            if not V:
                L.text((pad, y), dt, font=F(36), fill=CORAL if last else SOFT)
                L.ellipse((xl - 12, y + 12, xl + 12, y + 36), fill=CORAL if last else "#5a4249")
                y = text_block(L, (pad + col, y), ev, F(38, "r"), CREAM, W - 2 * pad - col, 1.35, 2) + 34
            else:
                L.ellipse((xl - 14, y + 12, xl + 14, y + 40), fill=CORAL if last else "#5a4249")
                L.text((pad + 56, y), dt, font=F(S(40)), fill=CORAL if last else SOFT)
                y = text_block(L, (pad + 56, y + S(58)), ev, F(S(38), "r"), CREAM, W - 2 * pad - 56, 1.4, 3) + S(44)
        L.line((xl, y0 + 36, xl, y - 70), fill="#5a4249", width=4)
    elif lay == "compare":
        y = tagline(L, pad, y, s, V)
        y = text_block(L, (pad, y), sc["heading"], F(S(60)), PINK, W - 2 * pad, 1.25, 2) + S(34)
        cols = sc["cols"]
        fi = F(S(36), "r")
        def items_h(c, w):
            return sum(len(wrap_px(L, "· " + it, fi, w)) * int(fi.size * 1.4) + 12 for it in c["items"])
        if not V:
            cw = (W - 2 * pad - 40) // 2
            h = max(items_h(c, cw - 72) for c in cols) + 150
            for n, c in enumerate(cols):
                x = pad + n * (cw + 40)
                L.rounded_rectangle((x, y, x + cw, y + h), 24, fill=CARD, outline=CORAL if n else "#5a4249", width=3)
                L.text((x + 36, y + 32), c["title"], font=F(44), fill=CORAL if n else SOFT)
                yy = y + 112
                for it in c["items"]:
                    yy = text_block(L, (x + 36, yy), "· " + it, fi, CREAM, cw - 72, 1.4, 3) + 12
            y += h
        else:
            for n, c in enumerate(cols):
                h = items_h(c, W - 2 * pad - 72) + S(140)
                L.rounded_rectangle((pad, y, W - pad, y + h), 24, fill=CARD, outline=CORAL if n else "#5a4249", width=3)
                L.text((pad + 36, y + 30), c["title"], font=F(S(46)), fill=CORAL if n else SOFT)
                yy = y + S(110)
                for it in c["items"]:
                    yy = text_block(L, (pad + 36, yy), "· " + it, fi, CREAM, W - 2 * pad - 72, 1.4, 3) + 12
                y += h + 36
    elif lay == "outro":
        y = text_block(L, (pad, y), sc["heading"], F(S(84)), PINK, W - 2 * pad, 1.25, 2) + S(50)
        for b in sc.get("items", []):
            y = text_block(L, (pad, y), b, F(S(44), "r"), CREAM, W - 2 * pad, 1.45, 2) + 24
        lg = logo(280 if not V else 380)
        if lg:
            im.paste(lg, (W - pad - lg.width, bottom - lg.height), lg)
    # 内容垂直置中
    off = top + max(0, (bottom - top - y) // 2) if lay != "cover" else top + max(0, (bottom - top - y) // 3)
    im.paste(layer, (0, off), layer)
    footer(d, W, H, foot, V)
    return im


# ---------- 声音、字幕、合成 ----------
async def tts_async(text, voice, rate, mp3):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(str(mp3))


def run(*a):
    subprocess.run([str(x) for x in a], check=True)


def duration(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return float(r.stdout.strip())


def ts(t):
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}".replace(".", ",")


def sub_chunks(text, n):
    parts = [p for p in re.split(r"(?<=[。！？；，,!?;：])", text) if p.strip()]
    out, cur = [], ""
    for p in parts:
        if len(cur) + len(p) > n and cur:
            out.append(cur); cur = p
        else:
            cur += p
    if cur:
        out.append(cur)
    return [c.strip("，,。 ") for c in out if c.strip("，,。 ")]


def build(sc_all, fmt, offline):
    V = fmt == "short"
    W, H = (1080, 1920) if V else (1920, 1080)
    ep, stories, scenes = sc_all["episode"], sc_all["stories"], sc_all[fmt]
    name = f"{ep['week']}-{fmt}"
    work = OUT / name; work.mkdir(parents=True, exist_ok=True)
    voice = sc_all.get("voice", "zh-CN-XiaoxiaoNeural")
    rate = sc_all.get("short_rate", "+15%") if V else sc_all.get("rate", "+8%")
    clips, srt, chapters, credits, t0 = [], [], [], [], 0.0
    for i, sc in enumerate(scenes):
        png, mp3, mp4 = work / f"{i:02d}.png", work / f"{i:02d}.mp3", work / f"{i:02d}.mp4"
        render(sc, ep, stories, W, H, credits).save(png)
        spoken = sc["say"]
        for k, v in sc_all.get("readings", {}).items():
            spoken = spoken.replace(k, v)
        if offline:
            run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{max(2.5, len(spoken) / 4.6):.2f}", mp3)
        else:
            asyncio.run(tts_async(spoken, voice, rate, mp3))
        dur = duration(mp3) + 0.5
        fr = int(dur * 30) + 1
        z = 0.0006 if sc["layout"] == "photo" else 0.00018
        vf = (f"scale={W * 2}:{H * 2},zoompan=z='min(zoom+{z},1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
              f":d={fr}:s={W}x{H}:fps=30,fade=t=in:st=0:d=0.25,fade=t=out:st={dur - 0.3:.2f}:d=0.3,format=yuv420p")
        run("ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", png, "-i", mp3, "-filter_complex",
            f"[0:v]{vf}[v];[1:a]apad=pad_dur=0.5[a]", "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-t", f"{dur:.2f}", mp4)
        if sc["layout"] == "cover":
            chapters.append((t0, None))
        elif si_new(sc, chapters):
            chapters.append((t0, sc["story"]))
        chunks = sub_chunks(sc["say"], 16 if not V else 13)
        tot = sum(len(c) for c in chunks) or 1
        t = t0
        for c in chunks:
            dd = (dur - 0.5) * len(c) / tot
            srt.append((t, t + dd, c)); t += dd
        t0 += dur
        clips.append(mp4)
        print(f"[{fmt} {i + 1}/{len(scenes)}] {sc['layout']:<8} {dur:5.1f}s  {sc['say'][:24]}")
    (work / "list.txt").write_text("".join(f"file '{c.name}'\n" for c in clips))
    run("ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", work / "list.txt", "-c", "copy", work / "joined.mp4")
    srt_p = OUT / f"{name}.srt"
    srt_p.write_text("\n".join(f"{n}\n{ts(a)} --> {ts(b)}\n{x}\n" for n, (a, b, x) in enumerate(srt, 1)), encoding="utf-8")
    style = (f"FontName=Noto Sans CJK SC,FontSize={13 if not V else 11},PrimaryColour=&H00FFFFFF,BackColour=&H90100E10,"
             f"BorderStyle=4,Outline=0,Shadow=0,MarginV={30 if not V else 150}")
    final = OUT / f"{name}.mp4"
    run("ffmpeg", "-y", "-loglevel", "error", "-i", work / "joined.mp4", "-vf", f"subtitles={srt_p}:force_style='{style}'",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "copy", "-movflags", "+faststart", final)
    print(f"完成：{final.name}（{duration(final):.0f} 秒）")
    return chapters, credits, duration(final)


def si_new(sc, chapters):
    return sc.get("story") is not None and (not chapters or chapters[-1][1] != sc["story"])


def mmss(t):
    return f"{int(t // 60)}:{int(t % 60):02d}"


def description(sc_all, results):
    ep, stories = sc_all["episode"], sc_all["stories"]
    site = f"https://apakhabar.vercel.app/?week={ep['week']}"
    src = "\n".join(f"{k + 1}. {s['title']}（{s['date_zh']}）\n" + "\n".join(f"   · {x['name']}：{x['url']}" for x in s["sources"])
                    for k, s in enumerate(stories))
    out = []
    for fmt, label in (("long", "横版完整版"), ("short", "Shorts 直版")):
        if fmt not in results:
            continue
        chapters, credits, dur = results[fmt]
        other = "▶ Shorts 1 分钟版：{{SHORT_URL}}" if fmt == "long" else "▶ 完整版（每件事详细解说）：{{LONG_URL}}"
        ch = ""
        if fmt == "long":
            ch = "\n⏱ 章节\n" + "\n".join(f"{mmss(t)} {'开场' if s is None else stories[s]['title']}" for t, s in chapters) + "\n"
        photos = ""
        if credits:
            uniq = {c["title"]: c for c in credits}.values()
            photos = "\n📷 照片来源（Wikimedia Commons）\n" + "\n".join(f"· {c['artist']}，{c['license']}，{c['page']}" for c in uniq) + "\n"
        tags = sc_all.get("hashtags", "#马来西亚 #大马新闻 #ApaKhabarLah")
        out.append(f"===== {label}（{mmss(dur)}）=====\n\n标题：\n{ep['title_' + fmt]}\n\n描述：\n"
                   f"{ep.get('intro', '')}\n\n{other}\n🌐 本周完整整理、截止日期与官方来源：{site}\n{ch}\n"
                   f"📰 原文与延伸阅读\n{src}\n{photos}\n"
                   "内容整理自官方公告与各大马媒体报道，仅供参考，请以官方公告为准。\n\n" + tags + "\n")
    out.append("上传后：把 {{LONG_URL}} / {{SHORT_URL}} 换成两支影片的实际网址，再分别更新描述。\n")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("script")
    ap.add_argument("--only", choices=["long", "short"])
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    sc = json.loads(Path(a.script).read_text(encoding="utf-8"))
    OUT.mkdir(exist_ok=True)
    results = {}
    for fmt in ("long", "short"):
        if a.only and a.only != fmt:
            continue
        results[fmt] = build(sc, fmt, a.offline)
    wk = sc["episode"]["week"]
    (OUT / f"{wk}-youtube.txt").write_text(description(sc, results), encoding="utf-8")
    creds = {c["title"]: c for r in results.values() for c in r[1]}.values()
    (OUT / f"{wk}-photos.txt").write_text("\n".join(f"{c['title']} | {c['artist']} | {c['license']} | {c['page']}" for c in creds) or "（无）",
                                          encoding="utf-8")


if __name__ == "__main__":
    main()
