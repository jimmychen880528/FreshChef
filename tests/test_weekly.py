from unittest.mock import Mock

import pytest

from backend.weekly import arrange, LLMError


def meals():
    return [dict(title=str(i), ingredients=[{"name": "地瓜" if i == 3 else "雞蛋"}])
            for i in range(7)]


def test_expiry_precedes_llm_order():
    client = Mock()
    client.chat_json.return_value = {"order": list(reversed(range(7)))}
    days, mode = arrange(meals(), ["地瓜"], None, client)
    assert mode == "AI 排程"
    assert [d["title"] for d in days] == list("3654210")
    assert days[0]["missing_groups"] == ["蔬菜", "蛋白質"]


@pytest.mark.parametrize("reply", [{}, {"order": [0]*7}, {"order": [True,0,2,3,4,5,6]}, LLMError("timeout")])
def test_invalid_ai_falls_back(reply):
    client = Mock()
    client.chat_json.side_effect = [reply]
    days, mode = arrange(meals(), ["地瓜"], None, client)
    assert mode == "規則排程"
    assert [d["title"] for d in days] == list("3012456")


def test_weekly_market_packs_and_false_matches():
    from backend.weekly_prices import package
    assert package("高麗菜", "冷凍高麗菜水餃 910g") is None
    assert package("地瓜", "有機地瓜葉 250g") is None
    assert package("鹽", "無鹽奶油 100g") is None
    assert package("雞蛋", "洗選蛋 600g±15g(10入)") == (10,"顆")
    assert package("白米", "有機白米(1.5kg/包)") == (1500,"克")
    assert package("沙拉油", "大豆沙拉油760ml") == (760,"毫升")


def test_weekly_units():
    from backend.weekly_catalog import measure
    def convert(name, unit):
        return measure(dict(name=name, quantity=2, unit=unit), {})[:3]
    assert convert("胡蘿蔔","公克") == ("紅蘿蔔",2,"克")
    assert convert("醬油","湯匙") == ("醬油",30,"毫升")
    assert convert("鹽","茶匙") == ("鹽",10,"克")
    assert convert("香油","cc") == ("香油",2,"毫升")
    assert convert("香菇","盒") == ("香菇",2,"盒")
