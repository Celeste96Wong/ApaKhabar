"""把收件箱里高分、还没整理过的标题导出成一段文字，直接贴给 Claude 整理。

用法：python scripts/export_for_claude.py [条数，默认40] > batch.txt
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
inbox = json.loads((ROOT / "data/inbox.json").read_text(encoding="utf-8"))
items = json.loads((ROOT / "data/items.json").read_text(encoding="utf-8"))
done = {src.get("url") for it in items for src in it.get("sources", [])}
n = int(sys.argv[1]) if len(sys.argv) > 1 else 40

prompt = (ROOT / "prompts/curate_prompt.md").read_text(encoding="utf-8")
print(prompt)
print("\n## 本批候选标题\n")
for i in [x for x in inbox if x["link"] not in done][:n]:
    print(f"- [{i['published'][:10]}] {i['title']} ({i['source']})\n  {i['link']}")
