"""逐頁恢復 Wikibooks 原始食材與製作方法，避免批次 API 被限流。"""
import json, sys, time
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.kernel.db import transaction
from backend.models import RecipeCatalog
from scripts.import_wikibooks_recipes import parse
from sqlalchemy import select

API="https://zh.wikibooks.org/w/api.php"

def fetch(pageid):
    url=API+"?action=query&pageids="+quote(pageid)+"&prop=extracts&explaintext=1&exsectionformat=plain&format=json"
    for attempt in range(5):
        try:
            with urlopen(Request(url,headers={"User-Agent":"FreshChef recipe importer/1.0"}),timeout=30) as r:
                return json.load(r).get("query",{}).get("pages",{}).get(pageid,{}).get("extract","")
        except HTTPError as e:
            if e.code!=429 or attempt==4: return ""
            time.sleep(5*(attempt+1))
    return ""

def main():
    with transaction() as s:
        rows=list(s.scalars(select(RecipeCatalog).where(RecipeCatalog.source=="wikibooks").order_by(RecipeCatalog.id)))
        restored=0
        for index,row in enumerate(rows,1):
            text=fetch(row.external_id)
            if text:
                row.source_text=text
                parsed=parse(row.external_id,row.title,text)
                # 步驟常包含完整食材描述；只要抓到多個步驟就恢復原文。
                if parsed["steps"] != ["依來源頁面整理步驟後烹調。"]:
                    if len(parsed["ingredients"])>1:
                        row.ingredients=parsed["ingredients"]
                    row.steps=parsed["steps"]
                    row.required_kitchenware=parsed["required_kitchenware"]
                    row.tags=sorted(set((row.tags or [])+['來源內容已解析']))
                    restored+=1
            print(f"[{index}/{len(rows)}] {row.title} {'已恢復' if text else '暫未取得'}",flush=True)
            time.sleep(1)
        print(f"完成：恢復 {restored}/{len(rows)} 筆來源內容")

if __name__=="__main__": main()
