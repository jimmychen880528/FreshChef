"""讀 backend/assistant/data/help.json。每次問到才讀；檔案不存在、格式錯或某一則寫錯，都只是少了說明，不影響網站。"""

import json
import logging
import re
from pathlib import Path

from ..domain.routing import HelpEntry

PATH = Path(__file__).resolve().parents[1] / "data" / "help.json"
PAGE = re.compile(r"[0-9a-zA-Z/%._-]{1,100}")
log = logging.getLogger("backend.assistant.help")


def texts(value):
    return isinstance(value, list) and bool(value) and all(isinstance(x, str) and x.strip() for x in value)


def load() -> tuple[HelpEntry, ...]:
    try:
        raw = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as e:
        log.warning("說明檔無法讀取：%s", type(e).__name__)
        return ()
    entries = []
    for x in raw if isinstance(raw, list) else ():
        if not (isinstance(x, dict) and all(isinstance(x.get(k), str) and x[k] for k in ("id", "title"))
                and texts(x.get("keywords")) and texts(x.get("steps"))):
            continue
        page = x.get("page")
        page = page if isinstance(page, str) and PAGE.fullmatch(page) else None
        entries.append(HelpEntry(x["id"], x["title"], tuple(x["keywords"]), tuple(x["steps"]), page))
    return tuple(entries)
