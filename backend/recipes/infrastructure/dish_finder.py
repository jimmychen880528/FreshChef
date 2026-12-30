"""「AI 先想菜」的組裝：用哪個模型想，以及怎麼在食譜庫找相近的食譜（由 .env 的 RECIPE_IDEAS 決定）。"""

import os, re
from difflib import SequenceMatcher
from ...integrations.llm.client import LLMClient, LLMError, get_gemini_clients
from ..application.ideas import DishFinder

ALIKE = 0.25  # 相鄰兩個字的重疊低於這個比例就當成不像


def pairs(text):
    return {text[i : i + 2] for i in range(len(text) - 1)}


class NameFinder:
    """比菜名的字：「香煎鮭魚排」和「奶油香煎鮭魚」有「香煎、煎鮭、鮭魚」相同。不需要模型。"""

    def scores(self, dish, rows):
        want = pairs(dish)
        out = []
        for r in rows:
            title = re.sub(r"[（(].*?[）)]", "", r["title"])
            have = pairs(title)
            same = 2 * len(want & have) / max(1, len(want) + len(have))
            out.append(same + 0.5 * SequenceMatcher(None, dish, title).ratio() if same >= ALIKE else 0.0)
        return out


def get_dish_finder() -> DishFinder | None:
    """RECIPE_IDEAS=name 時比對菜名；留空、off 或其他值時回 None（不請 AI 想菜）。"""
    return NameFinder() if os.getenv("RECIPE_IDEAS", "").strip().lower() == "name" else None


class PatientLLM:
    """依序試，全部失敗才算失敗。不用 FallbackLLMClient：它一次逾時就停用 Gemini 5 分鐘，而想菜沒有別的模型可以代替。"""

    def __init__(self, clients):
        self.clients = clients
        self.name = clients[0].name

    def chat_json(self, system, user):
        for client in self.clients[:-1]:
            try:
                return client.chat_json(system, user)
            except LLMError:
                continue
        return self.clients[-1].chat_json(system, user)


IDEA_TIMEOUT = 8  # 秒；實測平常約 1 秒，Google 忙碌時偶爾會卡住，重試比一直等快


def get_idea_llm() -> LLMClient | None:
    """只用 Gemini 想菜，最多試 2 次；沒有設定時回 None。"""
    clients = get_gemini_clients()
    for c in clients:
        c.timeout = min(c.timeout, IDEA_TIMEOUT)
    return PatientLLM((clients * 2)[:2]) if clients else None
