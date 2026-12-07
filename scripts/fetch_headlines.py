"""抓取马来西亚每日重大新闻（Google 新闻“头条”已按重要性排序），写入 data/headlines.json。
每次覆盖，只保留过去一天（26 小时，留一点缓冲），中英文各取前 15 条。"""
import json, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from fetch_sources import fetch, parse_rss, norm_title

ROOT = Path(__file__).resolve().parent.parent
FEEDS = [
    ("zh", "https://news.google.com/rss/search?q=%E9%A9%AC%E6%9D%A5%E8%A5%BF%E4%BA%9A+when:1d&hl=zh-CN&gl=MY&ceid=MY:zh-Hans"),
    ("en", "https://news.google.com/rss?hl=zh-CN&gl=MY&ceid=MY:zh-Hans"),
    ("en", "https://news.google.com/rss?hl=en-MY&gl=MY&ceid=MY:en"),
]
MY_OUTLETS = ["nst online", "new straits times", "the star", "malaysiakini", "malay mail", "bernama", "free malaysia today", "the edge",
    "the sun", "vibes", "sinar", "harian metro", "berita harian", "utusan", "kosmo", "astro awani", "awani", "says.com",
    "lowyat", "soyacincau", "daily express", "borneo post", "dayak daily", "businesstoday", "focus malaysia",
    "星洲", "东方", "東方", "南洋", "光华", "光明", "中国报", "当今大马", "sin chew", "oriental daily", "china press", "kwongwah"]
def is_my(src): return any(k in src.lower() for k in MY_OUTLETS)
cutoff = datetime.now(timezone.utc) - timedelta(hours=26)
out, seen = [], set()
for lang, url in FEEDS:
    try:
        items = parse_rss(fetch(url), "")
    except Exception as e:
        print(f"[跳过] {url}: {e}", file=sys.stderr); continue
    n = 0
    for i in items:
        if datetime.fromisoformat(i["published"]) < cutoff: continue
        t = i["title"]; src = ""
        if " - " in t: t, src = t.rsplit(" - ", 1)
        if not is_my(src): continue
        if lang == "zh" and not any("\u4e00" <= c <= "\u9fff" for c in t): continue
        k = norm_title(t)
        if k in seen: continue
        seen.add(k); n += 1
        out.append({"title": t, "source": src, "link": i["link"], "published": i["published"], "lang": lang})
        if n >= 20: break
if out:
    (ROOT / "data/headlines.json").write_text(json.dumps({"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": out}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"头条 {len(out)} 条")
