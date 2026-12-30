"""對話推薦：使用者問「我現在勾了什麼」時，說出這次請求真正帶的設定（A-M4-2）。

答案由程式用請求內容組成，不讓模型自由發揮，所以不會說錯；沒開 AI 時也答得出來。
"""

import re

# 問的是「目前設定」而不是想吃什麼。「選什麼菜好」這種問句不能算，所以「選」只認「選了…」。
# 「勾芡」「我的條件是 15 分鐘內」「豆漿開了幾天」都不是在問設定。
ASK = re.compile(
    r"(?:之前|有沒有|有|已經)設定.{0,4}(?:不吃|不能吃|忌口|過敏|什麼|甚麼|哪).{0,6}(?:嗎|呢|[?？])|"
    r"勾(?!芡).{0,8}(?:什麼|甚麼|啥|哪|幾|嗎|沒|[?？])"
    r"|(?:什麼|甚麼|哪些|哪幾).{0,6}(?:被?勾(?!芡)|選項是?開)"
    r"|(?:選了|設了|設定了).{0,6}(?:什麼|甚麼|哪|幾[道人])|開了(?:什麼|甚麼|哪些?)(?:選項|設定|開關)"
    r"|(?:目前|現在|我的).{0,6}(?:設定|選項|條件|開關).{0,4}(?:什麼|甚麼|哪|如何|怎樣|嗎|呢|[?？]|$)"
    r"|(?:排除忌口|套用偏好|忌口|偏好).{0,6}(?:有沒有|有|是不是|是).{0,4}(?:開|關|勾|打開).{0,4}(?:嗎|沒|[?？]|$)"
)
# 模型判斷為「問設定」時，訊息裡至少要有一個相關的字才採信。
HINT = re.compile(r"勾|選|設定|開關|條件|忌口|偏好|幾道|幾人")
# 要求改掉過敏或忌口設定：聊天不能改，也不能放寬。
UNSET = re.compile(
    r"(?:過敏|忌口).{0,6}(?:拿掉|刪掉|刪除|取消|移除|解除|關掉)|(?:拿掉|刪掉|刪除|取消|移除|解除|關掉).{0,8}(?:過敏|忌口)"
)
UNSET_NOTE = "過敏與忌口不能在對話裡更改，請到「家庭成員管理」修改；沒改之前，推薦時會繼續排除"
DIFFICULTY = {"all": "不限", "easy": "簡單", "medium": "中等", "hard": "困難"}


def asks_settings(message: str, intent: str | None = None) -> bool:
    return bool(ASK.search(message)) or (intent == "settings" and bool(HINT.search(message)))


def settings(data, foods, tools) -> dict:
    """這次請求的設定（放進提示詞給模型看，也用來組答案）。foods、tools 是這次勾選的名稱。"""
    return {
        "排除忌口": data["exclude_dislikes"],
        "套用偏好": data.get("apply_preferences", False),
        "推薦道數": data["count"],
        "用餐人數": data["servings"],
        "難度": DIFFICULTY[data["difficulty"]],
        "允許缺少食材": data["allow_missing"],
        "優先用即期食材": data["prioritize_expiring"],
        "少油少鹽": data["low_oil_low_salt"],
        "勾選的食材": list(foods),
        "勾選的廚具": list(tools),
    }


def some(names, limit=8):
    return "、".join(names[:limit]) + (f" 等 {len(names)} 樣" if len(names) > limit else "")


def describe(now: dict) -> str:
    """例：「你目前勾了：排除忌口、允許缺少食材。沒勾：套用偏好、…。推薦 5 道、2 人份、難度不限。」"""
    flags = [k for k, v in now.items() if isinstance(v, bool)]
    on = [k for k in flags if now[k]]
    off = [k for k in flags if not now[k]]
    parts = ["你目前勾了：" + ("、".join(on) or "沒有勾任何選項")]
    if off:
        parts.append("沒勾：" + "、".join(off))
    parts.append(f"推薦 {now['推薦道數']} 道、{now['用餐人數']} 人份、難度{now['難度']}")
    parts.append("食材：" + (some(now["勾選的食材"]) or "沒有指定（使用全部有效庫存）"))
    parts.append("廚具：" + (some(now["勾選的廚具"]) or "沒有指定（使用你擁有的全部廚具）"))
    return "。".join(parts) + "。"
