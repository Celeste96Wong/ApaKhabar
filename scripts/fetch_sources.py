"""抓取 data/sources.json 里的 RSS，把新标题写入 data/inbox.json（只用标准库，零依赖）。

inbox 是“待整理收件箱”：只存标题、链接、来源、时间，不做 AI 处理。
整理方式见 CURATE.md。
"""
import json, re, sys, html, hashlib, urllib.request
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "data" / "sources.json"
INBOX = ROOT / "data" / "inbox.json"
KEEP_DAYS = 14
MAX_ITEMS = 400

# 关键词：命中越多越可能“影响大马人钱包/证件/截止日期”，用来排序收件箱
KEYWORDS = [
    "截止", "申请", "补助", "津贴", "援助", "税", "公积金", "油价", "电费", "水费", "新规", "罚款", "生效",
    "STR", "SARA", "BUDI", "PADU", "LHDN", "e-Filing", "e-Invois", "KWSP", "EPF", "SOCSO", "PERKESO",
    "SST", "RON95", "subsidy", "subsidi", "bantuan", "deadline", "tarikh akhir", "effective", "fine",
    "MyKad", "passport", "JPJ", "JPN", "license", "lesen", "tol", "toll", "minimum wage", "gaji minimum",
]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (mykini-bot)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def parse_rss(raw, source_name):
    root = ET.fromstring(raw)
    out = []
    for it in root.iter("item"):
        title = html.unescape((it.findtext("title") or "").strip())
        link = (it.findtext("link") or "").strip()
        pub = it.findtext("pubDate")
        try:
            dt = parsedate_to_datetime(pub).astimezone(timezone.utc) if pub else datetime.now(timezone.utc)
        except Exception:
            dt = datetime.now(timezone.utc)
        if not title or not link:
            continue
        out.append({
            "id": hashlib.sha1(link.encode()).hexdigest()[:12],
            "title": title,
            "link": link,
            "source": source_name,
            "published": dt.isoformat(timespec="seconds"),
            "score": score(title),
        })
    return out


def score(title):
    t = title.lower()
    return sum(1 for k in KEYWORDS if k.lower() in t)


def norm_title(t):
    t = re.sub(r"\s+-\s+[^-]+$", "", t)  # 去掉 Google 新闻结尾的 " - 媒体名"
    return re.sub(r"\W+", "", t.lower())[:40]


def main():
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))
    inbox = json.loads(INBOX.read_text(encoding="utf-8")) if INBOX.exists() else []
    seen_ids = {i["id"] for i in inbox}
    seen_titles = {norm_title(i["title"]) for i in inbox}
    added = 0
    for s in sources:
        try:
            items = parse_rss(fetch(s["url"]), s["name"])
        except Exception as e:
            print(f"[跳过] {s['name']}: {e}", file=sys.stderr)
            continue
        for i in items:
            nt = norm_title(i["title"])
            if i["id"] in seen_ids or nt in seen_titles:  # 简单去重/聚类
                continue
            inbox.append(i); seen_ids.add(i["id"]); seen_titles.add(nt); added += 1
    cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
    inbox = [i for i in inbox if datetime.fromisoformat(i["published"]) >= cutoff]
    inbox.sort(key=lambda i: (i["score"], i["published"]), reverse=True)
    inbox = inbox[:MAX_ITEMS]
    INBOX.write_text(json.dumps(inbox, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"新增 {added} 条，收件箱共 {len(inbox)} 条")


if __name__ == "__main__":
    main()
