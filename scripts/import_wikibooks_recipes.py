"""匯入維基教科書《食譜》分類的公開授權食譜。

來源採 MediaWiki 官方 API，不繞過 robots 或網站限制。資料以 CC BY-SA 4.0
授權使用，並在每筆資料保留來源 URL 與授權文字。執行：
  uv run python scripts/import_wikibooks_recipes.py --limit 120
"""
from __future__ import annotations
import argparse, json, re, sys, time
from urllib.parse import quote
from urllib.request import Request, urlopen
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.kernel.db import transaction
from backend.models import RecipeCatalog
from sqlalchemy import select

API = "https://zh.wikibooks.org/w/api.php"
LICENSE = "CC BY-SA 4.0"

def api(params):
    url = API + "?" + "&".join(f"{quote(str(k))}={quote(str(v))}" for k,v in params.items())
    req = Request(url, headers={"User-Agent":"FreshChef recipe importer/1.0"})
    with urlopen(req, timeout=30) as r:
        return json.load(r)

def category_titles(limit):
    data = api({"action":"query","list":"categorymembers","cmtitle":"Category:食譜","cmlimit":min(limit*2,500),"format":"json"})
    return [(str(x["pageid"]), x["title"]) for x in data["query"]["categorymembers"]
            if x["ns"] == 0 and not (x["title"].endswith("參考附錄") or x["title"].endswith("参考附录"))][:limit]

def extracts(pageids):
    out = {}
    for start in range(0, len(pageids), 20):
        time.sleep(0.4)
        data = api({"action":"query","pageids":"|".join(pageids[start:start+20]),
                   "prop":"extracts","explaintext":"1","exsectionformat":"plain","format":"json"})
        for p in data["query"]["pages"].values(): out[str(p["pageid"])] = p.get("extract", "")
    return out

def cuisine(title, text):
    t = title + text[:400]
    rules = [("印度式", "印度|咖哩|香料|masala|naan"), ("日式", "日式|壽司|味噌|拉麵|親子丼|天婦羅|照燒"),
             ("韓式", "韓式|泡菜|石鍋|韓國"), ("台式", "台式|台灣|三杯|滷肉|蚵仔|鹹酥雞|刈包|牛肉麵|蛋餅|鹽酥"),
             ("西式", "義式|義大利|披薩|漢堡|焗烤|排"), ("中式", "餃子|炒飯|宮保|麻婆|叉燒|粵式|川味")]
    for tag, pat in rules:
        if re.search(pat, t, re.I): return tag
    return "中式"

def parse(pageid, title, text):
    lines=[re.sub(r"\[|\]", "", x).strip() for x in text.splitlines()]
    ingredients=[]; steps=[]; mode=None
    for line in lines:
        if not line: continue
        if re.search(r"食材|材料|配料|所需材料", line): mode="ingredients"; continue
        if re.search(r"做法|作法|步驟|方法|作法步驟", line): mode="steps"; continue
        if re.match(r"^(?:[*\-．•]|\d+[.)、])", line) and mode=="ingredients":
            value=re.sub(r"^(?:[*\-．•]|\d+[.)、])\s*", "", line)
            value=re.sub(r"[（(].*?[）)]", "", value).strip()
            if value: ingredients.append({"name":value[:80],"quantity":1,"unit":"份"})
        elif mode=="ingredients" and ("..." in line or "．．．" in line):
            value=re.split(r"\.{2,}|．．．", line, maxsplit=1)[0].strip()
            if value and len(value)<80: ingredients.append({"name":value,"quantity":1,"unit":"份"})
        elif mode=="steps" and re.match(r"^(?:#|\d+[.)、])", line):
            value=re.sub(r"^(?:#|\d+[.)、])\s*", "", line)
            if value: steps.append(value[:500])
        elif mode=="steps" and len(line)>8 and not re.search(r"備註|注：", line):
            steps.append(line[:500])
    if not ingredients:
        # 少數頁面使用純文字排版，保留菜名作為可人工整理的初始資料。
        ingredients=[{"name":title.split("/")[-1],"quantity":1,"unit":"份"}]
    if not steps: steps=["依來源頁面整理步驟後烹調。"]
    tools=[]
    if re.search("烤|焗|烘", text+title): tools.append("烤箱")
    if re.search("煎|炒|炸", text+title): tools.append("平底鍋")
    if re.search("煮|燉|湯", text+title): tools.append("湯鍋")
    return {"source":"wikibooks","external_id":pageid,"source_url":"https://zh.wikibooks.org/wiki/"+quote(title.replace(" ","_")),
            "source_license":LICENSE,"title":title.split("/",1)[-1],"cuisine_tag":cuisine(title,text),
            "tags":[cuisine(title,text),"公開授權","待人工校對"],"ingredients":ingredients[:30],"steps":steps[:30],
            "required_kitchenware":sorted(set(tools)),"servings":2,"minutes":30,"difficulty":"medium"}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--limit",type=int,default=120); args=ap.parse_args()
    titles=category_titles(args.limit); texts=extracts([p for p,_ in titles])
    rows=[parse(pid,title,texts.get(pid,"")) for pid,title in titles]
    with transaction() as s:
        existing={r.external_id:r for r in s.scalars(select(RecipeCatalog).where(RecipeCatalog.source=="wikibooks"))}
        added=0
        for row in rows:
            old=existing.get(row["external_id"])
            if old:
                for key,value in row.items(): setattr(old,key,value)
            else:
                s.add(RecipeCatalog(**row)); added+=1
    print(f"匯入完成：新增 {added} 筆，讀取 {len(rows)} 筆；來源：Wikibooks {LICENSE}")

if __name__ == "__main__": main()
