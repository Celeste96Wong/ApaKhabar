"""每天早上 7 点：收集过去一天的马来西亚重大新闻，附媒体自己写的简介，存入当周档案。

- 重大新闻的挑选：Google 新闻头条（已按重要性排序）+ 各大马媒体 RSS 的最新文章
- 简介：优先用媒体 RSS 里的 description；没有的话，抓原文网页的 og:description
- 存档：data/news/YYYY-Www.json（周一到周日，马来西亚时间），data/news/index.json 列出所有周
"""
import json, re, sys, html, urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

sys.path.insert(0, str(Path(__file__).parent))
from fetch_sources import fetch, norm_title

ROOT = Path(__file__).resolve().parent.parent
NEWS = ROOT / "data" / "news"
MYT = timezone(timedelta(hours=8))
WINDOW_HOURS = 26
PER_DAY = 40

# 直连媒体 RSS：带简介，也提供中文新闻。抓不到的会自动跳过。
OUTLET_FEEDS = [
    ("en", "Free Malaysia Today", "https://www.freemalaysiatoday.com/feed/"),
    ("en", "Malay Mail", "https://www.malaymail.com/feed/rss/malaysia"),
    ("en", "The Star", "https://www.thestar.com.my/rss/News/Nation"),
    ("en", "Malaysiakini", "https://www.malaysiakini.com/rss/en/news.rss"),
]
# Google 新闻头条：决定“哪些算重大”
TOP_FEEDS = ["https://news.google.com/rss?hl=en-MY&gl=MY&ceid=MY:en"]
# 中文媒体的 RSS 有防机器人验证，改用 Google 新闻按网站搜索（只有标题，没有简介）
ZH_FEEDS = [("星洲日报", "sinchew.com.my"), ("中国报", "chinapress.com.my"), ("东方日报", "orientaldaily.com.my"), ("当今大马", "malaysiakini.com/zh")]

MY_OUTLETS = ["nst online", "new straits times", "the star", "malaysiakini", "malay mail", "bernama",
    "free malaysia today", "the edge", "the sun", "vibes", "sinar", "harian metro", "berita harian", "utusan",
    "kosmo", "astro awani", "says.com", "lowyat", "soyacincau", "daily express", "borneo post", "dayak daily",
    "businesstoday", "focus malaysia", "星洲", "东方", "東方", "南洋", "光华", "光明", "中国报", "当今大马",
    "sin chew", "oriental daily", "china press"]

TOPICS = [
    ("经济与钱包", r"ringgit|\brm\s?\d|price|harga|\btax|cukai|\bepf\b|kwsp|subsid|\bsara\b|\bstr\b|budget|bajet|econom|ekonomi|\bbank|bursa|stock|petrol|ron95|toll|\btol\b|salary|gaji|wage|inflation|令吉|经济|税|补贴|油价|公积金|股|工资|物价"),
    ("政治", r"parliament|dewan|minister|menteri|\bpm\b|anwar|election|\bpru\b|umno|pkr|\bdap\b|\bpas\b|bersatu|cabinet|govt|government|politic|国会|部长|首相|选举|政府|政党|朝野"),
    ("社会与治安", r"police|polis|court|mahkamah|charged|arrest|dead|death|killed|crash|accident|fire|flood|banjir|\bmacc\b|sprm|refugee|scam|murder|drown|警|法庭|车祸|水灾|诈骗|死|捕|火灾|命案"),
    ("教育", r"school|sekolah|\bspm\b|stpm|student|pelajar|universit|teacher|guru|exam|学校|学生|教育|老师|考试|大学"),
    ("健康", r"health|hospital|kesihatan|hiv|dengue|denggi|covid|vaccine|doctor|patient|卫生|医院|骨痛热症|疫苗|病"),
    ("体育", r"badminton|football|bola|harimau|sukan|olymp|sea games|\bfam\b|champion|tournament|羽球|足球|体育|运动员|冠军"),
    ("国际", r"\bus\b|china|singapore|indonesia|thailand|asean|trump|israel|gaza|ukraine|japan|中国|美国|新加坡|印尼|泰国|东盟|国际"),
]


def topic_of(text):
    for name, pat in TOPICS:
        if re.search(pat, text, re.I):
            return name
    return "其他"


def clean(s, limit=220):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"The post .* appeared first on .*$", "", s).strip()
    return (s[:limit].rsplit(" ", 1)[0] + "…") if len(s) > limit else s


def parse(raw):
    root = ET.fromstring(raw)
    for it in root.iter("item"):
        title = html.unescape((it.findtext("title") or "").strip())
        link = (it.findtext("link") or "").strip()
        desc = it.findtext("description") or ""
        pub = it.findtext("pubDate")
        try:
            dt = parsedate_to_datetime(pub).astimezone(timezone.utc)
        except Exception:
            dt = datetime.now(timezone.utc)
        if title and link:
            yield title, link, desc, dt


def og_description(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            page = r.read(300_000).decode("utf-8", "ignore")
        m = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:description|description)["\'][^>]+content=["\']([^"\']+)', page, re.I) \
            or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:description|description)', page, re.I)
        return clean(m.group(1)) if m else ""
    except Exception:
        return ""


def week_key(dt):
    y, w, _ = dt.astimezone(MYT).isocalendar()
    return f"{y}-W{w:02d}"


def week_range(key):
    y, w = int(key[:4]), int(key[-2:])
    mon = datetime.fromisocalendar(y, w, 1).date()
    return mon.isoformat(), (mon + timedelta(days=6)).isoformat()


def main():
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=WINDOW_HOURS)
    has_zh = lambda t: any("一" <= c <= "鿿" for c in t)

    # 1) 直连媒体：拿标题 + 简介
    outlet = []
    for lang, name, url in OUTLET_FEEDS:
        try:
            got = [x for x in parse(fetch(url)) if x[3] >= cutoff
                   and not re.search(r"/(world|leisure|lifestyle|sports?|entertainment)/", x[1])][:8]
        except Exception as e:
            print(f"[跳过] {name}: {e}", file=sys.stderr)
            continue
        print(f"{name}: {len(got)} 条")
        for t, l, d, dt in got:
            outlet.append({"title": t, "source": name, "link": l, "published": dt.isoformat(timespec="seconds"),
                           "summary": clean(d), "lang": "zh" if has_zh(t) else "en"})
    by_key = {norm_title(o["title"]): o for o in outlet}

    # 2) Google 头条：决定重大新闻；能对上直连媒体的就用它的简介和原文链接
    picked = []
    for url in TOP_FEEDS:
        try:
            for t, l, d, dt in parse(fetch(url)):
                if dt < cutoff:
                    continue
                src = ""
                if " - " in t:
                    t, src = t.rsplit(" - ", 1)
                if not any(k in src.lower() for k in MY_OUTLETS):
                    continue
                o = by_key.pop(norm_title(t), None)
                picked.append(o or {"title": t, "source": src, "link": l, "published": dt.isoformat(timespec="seconds"),
                                    "summary": "", "lang": "zh" if has_zh(t) else "en"})
        except Exception as e:
            print(f"[跳过] Google 头条: {e}", file=sys.stderr)
    # 2b) 中文：每家取前 4 条
    for name, site in ZH_FEEDS:
        u = "https://news.google.com/rss/search?q=site:" + site + "+when:1d&hl=zh-CN&gl=MY&ceid=MY:zh-Hans"
        try:
            got = [x for x in parse(fetch(u)) if x[3] >= cutoff][:4]
        except Exception as e:
            print(f"[跳过] {name}: {e}", file=sys.stderr); continue
        print(f"{name}: {len(got)} 条")
        for t, l, d, dt in got:
            t = t.rsplit(" - ", 1)[0] if " - " in t else t
            if not has_zh(t):
                continue
            picked.append({"title": t, "source": name, "link": l, "published": dt.isoformat(timespec="seconds"), "summary": "", "lang": "zh"})
    # 3) 再补上直连媒体各自的头几条（中文新闻主要来自这里）
    picked += list(by_key.values())

    # 4) 合并进当周档案
    NEWS.mkdir(parents=True, exist_ok=True)
    added = 0
    for item in picked[:PER_DAY]:
        if not item["summary"] and "news.google.com" not in item["link"]:
            item["summary"] = og_description(item["link"])
        item["topic"] = topic_of(item["title"] + " " + item["summary"])
        key = week_key(datetime.fromisoformat(item["published"]))
        f = NEWS / f"{key}.json"
        start, end = week_range(key)
        data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"week": key, "start": start, "end": end, "items": []}
        if any(norm_title(x["title"]) == norm_title(item["title"]) for x in data["items"]):
            continue
        data["items"].append(item)
        data["items"].sort(key=lambda x: x["published"], reverse=True)
        data["updated"] = now.isoformat(timespec="seconds")
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        added += 1

    weeks = sorted([p.stem for p in NEWS.glob("20*-W*.json")], reverse=True)
    index = [{"week": w, "start": week_range(w)[0], "end": week_range(w)[1],
              "count": len(json.loads((NEWS / f"{w}.json").read_text(encoding="utf-8"))["items"])} for w in weeks]
    (NEWS / "index.json").write_text(json.dumps({"updated": now.isoformat(timespec="seconds"), "weeks": index},
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"新增 {added} 条，共 {len(weeks)} 周档案")


if __name__ == "__main__":
    main()
