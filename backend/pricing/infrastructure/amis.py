"""M6 only. Official vegetable wholesale averages in TWD/kg, Taipei II."""
from datetime import date, datetime, timedelta, timezone
import html
import json
import re

import httpx

URL = "https://amis.afa.gov.tw/main/Main.aspx"
REPORT = "https://amis.afa.gov.tw/veg/VegProdDayTransInfo.aspx"
CROPS = dict(pair.split(":") for pair in """
FA1:秋葵 FB1:白花椰菜 FC1:大黃瓜 FD1:小黃瓜 FE1:冬瓜 FF1:絲瓜 FG1:苦瓜 FH3:扁蒲
FI1:茄子 FJ3:牛番茄 FK41:紅甜椒 FK42:黃甜椒 FK5:青椒 FN1:四季豆 FQ2:毛豆 FR1:青花菜
FT2:南瓜 FU1:隼人瓜 FU2:龍鬚菜 FV1:紅辣椒 FV4:朝天椒 FY4:玉米筍 FY6:玉米
LA1:高麗菜 LA4:紫高麗菜 LB1:小白菜 LC1:大白菜 LD1:青江菜 LE1:皇宮菜 LF2:空心菜
LG2:芹菜 LH1:菠菜 LI2:美生菜 LI5:油麥菜 LI6:蘿美生菜 LJ3:芥菜 LK2:芥藍菜
LL1:茼蒿 LM2:莧菜 LN1:油菜 LO1:地瓜葉 LP1:香菜 LP2:九層塔 LQ1:紅鳳菜 LT3:水蓮
LX1:過貓 LX2:山蘇 MA1:蘑菇 MB1:草菇 MC1:黑木耳 MD1:香菇 ME1:金針菇 MI1:秀珍菇
MJ1:杏鮑菇 MK1:鴻喜菇 MN1:柳松菇 OB1:雪裡紅 OD1:蘿蔔乾 SA3:白蘿蔔 SA7:甜菜根
SB2:紅蘿蔔 SC1:馬鈴薯 SD1:洋蔥 SE2:青蔥 SE5:紅蔥頭 SF1:韭菜 SF2:韭黃 SF3:韭菜花
SG5:蒜頭 SH7:竹筍 SJ2:芋頭 SK1:荸薺 SL1:豆薯 SM9:牛蒡 SN1:蓮藕 SO1:地瓜 SP1:薑
SP2:嫩薑 SQ3:茭白筍 SU2:山藥 SV2:蘆筍 SX1:綠豆芽 SX2:黃豆芽 SX4:苜蓿芽 SZ8:香茅
""".split())


def parse_report(page, today):
    match = re.search(r'lblTransDate">(\d{3})/(\d\d)/(\d\d)', page)
    if not match:
        return []
    year, month, day = map(int, match.groups())
    traded = date(year+1911, month, day)
    if not 0 <= (today-traded).days <= 3:
        return []
    quotes = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", page, re.S):
        cells = [re.sub("<[^>]*>", "", s).strip() for s in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) != 9 or cells[0] != "104 台北二":
            continue
        name = CROPS.get(cells[1].partition(" ")[0])
        if not name or not re.fullmatch(r"\d+(?:\.\d{1,2})?", cells[5]) or float(cells[5]) <= 0:
            continue
        quotes.append(dict(product_name=name, unit="克", package_quantity=1000,
                           price=float(cells[5]), currency="TWD", store="農糧署 · 台北二批發均價",
                           product_title=cells[1], source_url=REPORT, source_type="wholesale",
                           observed_at=traded.isoformat()+"T00:00:00+08:00", availability="unknown"))
    return quotes


def refresh_report(folder):
    with httpx.Client(timeout=10, follow_redirects=True) as client:
        page = client.get(URL).raise_for_status().text
        fields = {k: html.unescape(v) for k,v in re.findall(
            r'<input type="hidden" name="([^"]+)"[^>]*?value="([^"]*)"', page)}
        for key, options in re.findall(r'<select name="([^"]+)"[^>]*>(.*?)</select>', page, re.S):
            selected = re.search(r'selected="selected" value="([^"]+)"', options)
            if selected:
                fields[key] = selected[1]
        fields["ctl00$contentPlaceHolder$ucMarketTransInfo$btnQueryDetail"] = "查看所有資料"
        report = client.post(URL, data=fields).raise_for_status().text
    now = datetime.now(timezone.utc)
    quotes = parse_report(report, now.astimezone(timezone(timedelta(hours=8))).date())
    if quotes:
        tmp = folder / "amis.tmp"
        tmp.write_text(json.dumps(dict(observed_at=now.isoformat(), quotes=quotes)), encoding="utf8")
        tmp.replace(folder / "amis.json")
