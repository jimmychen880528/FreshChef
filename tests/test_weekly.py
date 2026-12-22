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
