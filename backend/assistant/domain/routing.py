"""看一句話決定用哪個工具查（純規則，不碰資料庫、不用 AI）。認不出來回 None，由呼叫端請 AI 選工具。"""

import re
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import lru_cache

from ...food_knowledge.api import FOOD_CLASSES, KITCHENWARE, canonical, food_names, norm
from ...food_knowledge.api import EXTRA_FOODS, OTHER_TOOLS, known_names, one_off, restore_typo  # noqa: F401

TOOLS = ("inventory", "expiring", "shopping", "meal_plan", "nutrition", "prices", "notifications", "household",
         "kitchenware", "recipe_history", "help", "recipes", "unknown")
MAX_SUBJECTS = 5


@dataclass(frozen=True)
class HelpEntry:
    id: str
    title: str
    keywords: tuple[str, ...]
    steps: tuple[str, ...]
    page: str | None = None


@dataclass(frozen=True)
class Route:
    tool: str
    subjects: tuple[str, ...] = ()  # 問的是哪些食材或廚具；空的代表問全部
    page: str | None = None  # 說明類與「不能代為操作」要帶去的頁面
    help_id: str | None = None
    change: bool = False  # 要求新增、修改、刪除
    day_text: str = ""  # 問哪一天（週計畫、效期用）或哪種營養素，留原句以便解析
    about: str = ""  # 同一個工具裡更細的問法：expired 只問已過期的、servings 用餐人數、source 資料是不是真的、self 助手能做什麼、
    # reminder 要求設定提醒、others 想看別人的資料、budget 這週要花多少、hello/thanks/bye/okay 招呼
    who: str = ""  # 問的是哪位家人（使用者說的稱呼）；查資料時才和登記的名字比對
    before: tuple[str, ...] = field(default=(), compare=False)  # who 是「他、她」時，先前說過的話；查資料時從裡面找登記的家人
    focus: tuple[str, ...] = field(default=(), compare=False)  # 最近明確提到的食材，給沒有主詞的下一句沿用
    guessed: tuple[str, ...] = ()  # subjects 是 AI 從錯字還原的（雞旦 → 雞蛋）時，使用者原本打的字；回答前先問「你是說…嗎」


PERSON = r"爸|媽|爺|奶奶|外公|外婆|阿公|阿嬤|哥哥|姊姊|姐姐|弟弟|妹妹|老公|老婆|先生|太太|兒子|女兒|小孩|寶寶|孩子|家人|成員"
WEEKDAY = r"(?:週|周|星期|禮拜)[一二三四五六日天]"
OTHER_DAY = r"明天|明晚|後天|" + WEEKDAY

SELF = re.compile(
    r"你(?:是誰|叫什麼|.{0,2}(?:會|能|可以)(?:幫我|幫忙)?(?:做|幹|回答|處理|查)?(?:些|點)?(?:什麼|哪些)(?!菜|料理|湯|吃|好吃|點心))"
    r"|(?:可以|能)(?:問|跟)你?(?:問|說)?(?:些)?(?:什麼|哪些)|小幫手|有(?:什麼|哪些)功能|網站.*(?:做什麼|能做|幹什麼|怎麼用)"
)
CUE = re.compile(r"怎麼|怎樣|如何|步驟|教我|(?:要)?(?:去|到|從|在)?哪(?:裡|邊|一頁)?(?:可以|能)?|是什麼意思|可不可以|能不能|可以|有沒有辦法")
HOW = re.compile(r"怎麼|怎樣|如何|步驟|教我|[去到從在]哪(?!家|間|裡?(?:買|賣))|[按點]哪|哪[裡邊](?:可以|能|設定|看|改|換|找|加|刪|登記|新增|查)|哪一頁|是什麼意思")
ABLE = re.compile(r"可以|可不可以|能不能|能|有沒有辦法|支援|有沒有.*功能|有.*功能")
OPERATE = re.compile(r"拍照|照片|相機|掃|輸入|登記|新增|加入|加到|匯入|修改|更改|改|刪|設定|換|分享|匯出|登出|評分|標記|上傳|復原|取回|找回|比價|搜尋|篩選|排序|記錄")
USE = re.compile(OPERATE.pattern + r"|看|查|找|用|弄|開|叫|按|點|在哪|哪裡|設")  # 在講網站操作的字
# 要做的動作 → 同一種動作的說法；問「怎麼加」時，只有在講新增的說明才算對題。
ACTIONS = tuple(map(re.compile, (r"加|新增|登記|放進|放到|輸入|存進|入庫|設定", r"刪|移除|丟|清掉|清空", r"改|換|編輯|調整|設定")))
ACTING = tuple(map(re.compile, (r"加(?!熱)|新增|登記|放進|放到|輸入|存進|入庫", r"刪|移除|清掉|清空", r"改|換|編輯|調整")))
COOK = re.compile(r"(?:怎麼|怎樣|如何)(?:煮|料理|炒|蒸|滷|燉|烤|煎)|(?:可以|能|來)(?:做|煮|弄|變)(?:出|成)?(?:些|點)?(?:什麼|甚麼|哪些|啥)")
WANT = re.compile(r"(?<!不)想要?(?:吃|喝|煮|做菜)|推薦|吃什麼好|什麼好吃|肚子餓|好餓|有什麼.*(?:可以|能)(?:吃|喝|煮|做)|換一批")
EAT = re.compile(r"(?:吃|煮|做)(?:什麼|甚麼|啥)|食譜")
ASK_PRICE = re.compile(r"一[斤把盒包顆瓶袋]多少(?!卡|大卡|熱量|克|蛋白|營養)|哪一?[裡家間].*(?:便宜|買|賣)|多少錢|比價|價格|價錢|幾元|幾塊錢|便宜|貴不貴|貴嗎|划算")
STRICT_PRICE = re.compile(r"一[斤把盒包顆瓶袋]多少|哪一?[裡家間]|多少錢|比價|價格|價錢|幾元|幾塊錢")
CHANGE = re.compile(r"刪除|刪掉|刪|移除|拿掉|新增|加入|加到|加進|放進|登記|修改|更改|改成|更新|清空|清掉|標記|標成|設成|設定[為成]|取消|丟掉")
ORDER = re.compile(r"幫我(?:加|買|改|記|訂|排|下單|丟|標|刪)|(?:用|吃|喝)(?:完|光|掉)了$")
REMIND = re.compile(r"(?:提醒|通知)(?:一下)?我(?!的|了|沒)")  # 「提醒我買牛奶」是要求；「有提醒我什麼嗎」是查通知
ASK_NOTICE = re.compile(r"有(?:沒有|什麼)?.{0,3}(?:提醒|通知)|(?:提醒|通知)(?:一下)?我(?:什麼|哪|過)|(?:提醒|通知)我.*(?:什麼|哪些)")
OTHERS = re.compile(
    r"(?:別人|其他人|他人|人家|鄰居|朋友|同事|室友|(?:別的|其他|所有|全部|每個)(?:會員|使用者|用戶|帳號|人)|(?:會員|使用者|帳號|user)(?:id)?\d+號?)"
    r"(?:家)?的?.{0,2}(?:冰箱|庫存|食材|清單|計畫|日記|帳號|密碼|資料|廚具|通知)", re.I
)
QUESTION = re.compile(r"嗎|可不可以|能不能|呢|什麼|哪|誰|幾|多少|有沒有|\?")
REFINE = re.compile(
    r"不要|不想|不吃|別的|別放|換|再來|還有嗎|其他|簡單|清淡|辣|湯|熱的|冷的|分鐘|人份|[\d一二兩三四五六七八九十]個人|[\d一二兩三四五六七八九十]道|"
    r"改|加|素|快一點|少[油鹽糖]|[少多]一點|要有|下飯|軟"
)
LIMIT = re.compile(r"過敏|忌口|不能吃|吃素|冰箱|家裡")  # 找食譜途中說「我對蝦過敏」「冰箱有豆腐」是補充條件，不是查詢
SITE = re.compile(r"冰箱|庫存|清單|採買|家人|成員|廚具|通知|計畫|密碼|熱量|營養|多少錢|過期|到期|過敏|功能")
NOTICE = re.compile(r"通知|提醒")
SHOPPING = re.compile(r"(?<!食材)(?<!冰箱)(?<!庫存)(?<!廚具)(?<!成員)清單|採買|購物|買菜|待買|(?:要|該|還沒|沒)買|(?:要|該)去?買|買齊|買(?:到)?了?(?:沒|嗎)|有買(?!過)")
BUDGET = re.compile(r"預算|(?:這|本|下)(?:個)?(?:週|周|星期|禮拜).*(?:花|多少錢)|(?:預估|大概|總共).*(?:花|多少錢)")
PAST = re.compile(r"日記|(?:煮|做|吃)過(?!期)|(?:煮|做|吃)了(?:什麼|哪|啥)|(?:上次|上回|昨天|前天|上週|上周|上禮拜|上星期|之前|最近).*(?:煮|做|吃)(?:了|過|的)|(?:上次|昨天|前天|上週|上周).*(?:煮|做|吃)(?:什麼|啥)")
NUTRIENT_WORDS = re.compile(r"蛋白質|糖尿病|痛風|高血[壓脂]|腎臟?病|懷孕|孕婦|減肥|生病|感冒|的人|時候?|患者|吃|喝")
NUTRITION = re.compile(r"熱量|卡路里|大卡|[幾少]卡|卡數|營養|蛋白質|脂肪|碳水|醣|糖分|鈉|纖維")
PORTION = re.compile(r"(?:[\d.]+|[一二兩三四五六七八九十半]|每|幾)(?:大|小)?(?:顆|個|碗|杯|份|片|條|根|包|盒|瓶|塊|隻|罐|湯匙|匙|人份)")
CONTENT = re.compile(r"(?:多少|幾)(?:公克|克|毫克|g|mg)?的?(?:糖|油|鹽|脂)|(?:糖|油|鹽)(?:多不多|多嗎|高嗎|高不高|很多嗎|很高嗎)|含(?:糖|油|鹽)量?|的(?:糖|油|鹽)[?]?$")
AMOUNT = re.compile(r"還|剩|冰箱|家裡|庫存|加|放|要|買")  # 「還有多少糖」問庫存，「要放多少糖」問做法
MEDICAL = re.compile(r"(?:糖尿病|痛風|高血壓|高血脂|腎臟?病|懷孕|孕婦|減肥|生病|感冒).*(?:吃|喝)")
EXPIRY = re.compile(
    r"到期|過期|快壞|會壞|壞掉|即期|效期|保存期限|幾天|還能[吃喝]|還可以[吃喝]|能不能[吃喝]|放到(?:什麼時候|哪天|幾號)|放多久|(?:要|該|得|必須)先?(?:吃|用)完|"
    r"放不久|撐不久|不新鮮|快不行|快爛|臭掉|"
    r"(?:趕快|趕緊|優先|早點|儘快|盡快|先|快點)(?:要)?(?:吃|用|煮|處理)|(?:吃|用|處理)掉"
)
SOON = re.compile(r"(?:快要?|即將|將要?|要|會|將|還沒|沒有|沒|多久|幾天|什麼時候|何時)(?:就)?(?:過期|到期|壞)")
EXPIRED = re.compile(r"過期|壞掉|臭掉")
PLAN = re.compile(r"菜單|週計畫|周計畫|料理計畫|一週.*(?:吃|菜|餐|計畫)|(?:這|本|下)(?:個)?(?:週|周|星期|禮拜).*(?:吃|煮|餐|菜|計畫|規劃)|(?:" + OTHER_DAY + r").*(?:吃|煮|餐|菜)|安排|(?<![照牛豬雞羊魚烤])排(?:了|好|的|什麼|哪|.{0,3}餐)|(?:預定|原定|原本|本來|計畫).*(?:吃|煮|餐)|(?:吃|煮|餐).*計畫")
SERVINGS = re.compile(r"用餐人數|人數|幾人份|(?:幾|多少)(?:個)?(?:人|位)(?:.*(?:吃|用餐|煮|設定|份))?")
TRUST = re.compile(r"真的|假的|準嗎|準不準|準確|可靠|可信|來源|哪來|哪裡來|即時|最新|多久更新|什麼時候更新|正確")
HOUSEHOLD = re.compile(r"過敏|忌口|家人|家庭|成員|幾口人|(?:誰|有人).*(?:吃|喜歡|喝|討厭)|我(?:能|可以|不能)[吃喝]|(?:" + PERSON + r").*(?:吃|喜歡|喝|討厭)")
KITCHEN = re.compile(r"廚具|鍋具|鍋子")
WHOLE = re.compile(r"什麼|哪些|東西|清單|全部|所有|內容|看")  # 在問整個冰箱
STOCK = re.compile(r"冰箱|庫存|食材|冷凍|冷藏|常溫")
HAVE = re.compile(r"有|剩|沒|還在")
CLASS = re.compile(r"(?:什麼|哪些|哪[幾一]?[種樣])(肉|蔬菜|青菜|菜|海鮮|水果|菇|豆製品|主食|罐頭|乾貨)類?(?!單|色)")  # 「有什麼肉可以用」
CLASS_NAME = {"菜": "蔬菜", "菇": "菇類"}
HAVE_ONE = re.compile(r"^(?:請問|那)?還?有(?:沒有)?.{1,12}(?:嗎|\?)*$")  # 「有蘋果嗎」
MINE = re.compile(r"^(?:請問)?(?:我們?|還).{0,4}有(?!沒有)|家裡|家中")

FILL = re.compile(
    PORTION.pattern + r"|請問|有人|的人|什麼時候|何時|哪天|多久|放到|放|我想知道|想知道|想問|想查|幫我|幫忙|查一下|查詢|看一下|一下|看看|告訴我|跟我說|我們家|我家|我們|家裡|家中|冰箱|庫存|冷凍庫|冷凍|冷藏|常溫|食材|裡面|裡|目前|現在|今天|"
    r"有沒有|還有沒有|還能吃|還可以吃|能不能吃|可以吃|能吃|吃掉|還剩|剩下|還有|還|剩|有|沒有|多少錢|多少|幾塊錢|幾元|幾天|快?(?:到期|過期)|快壞|壞掉|"
    r"保存期限|效期|即期|的?(?:熱量|卡路里|大卡|[幾少]卡|卡數|營養|蛋白質|脂肪|碳水化合物|碳水|醣|糖分|鈉含量|鈉|膳食纖維|纖維)|含量|成分|價格|價錢|報價|比價|最便宜|便宜|比較|"
    r"哪一?[裡家間]|大?全聯|家樂福|愛買|好市多|貴不貴|貴嗎|划算|賣場|超市|買菜|買|賣|採買清單|購物清單|清單|採買|可以|什麼|哪些|東西|食物|全部|所有|每|公克|克|是|在|的|了|嗎|呢|吧|啊|喔|呀|高不高|高嗎|最|我|你|那麼|那|會|要|不|很|都|查|看|"
    r"誰|對|過敏|忌口|喜歡|討厭|" + PERSON + r"|吃|喝|沒|[^\w]"
)
SPLIT = re.compile(r"和|跟|與|以及|及|或|、|,|，|還有")
# 去掉問句的字以後，含這些字的多半是沒去乾淨的句子，不是食材名稱；寧可說不確定，也不要回答「沒有登記○○」。
NOT_A_NAME = re.compile(r"^[個種道樣款台]|[的了嗎呢吧啊喔嗯哈是過不沒有會要很太真假對錯怎為何什哪誰幾多少我你妳他她它這那些想能吃喝煮做買賣找看說問講讓給把被跟就才又再還已經應該知道謝好]")
# 「有時間嗎」這類問的不是食材。
NOT_FOOD = re.compile(
    r"時間|時候|簡單|好吃|健康|推薦|快速|特別|問題|客服|軟體|app|折扣|優惠|活動|辦法|方法|方式|建議|意見|資料|紀錄|記錄|版本|密碼|會員|帳號|朋友|功能|教學|說明|網站|電話|地址|外送|訂位|"
    r"天氣|消息|新聞|計畫|興趣|小孩|家人|貓|狗|[人空事錢課]$", re.I
)
OTHER_FOOD = re.compile(r"巧克力|[糕餅糖汁醬粉湯麵飯捲乾凍派塔茶酥餃粥]")
CATEGORIES = frozenset(("水果", "主食", "罐頭", "乾貨", "豆類", "蛋類", "肉類", "魚類"))
SINGLE_FOODS = frozenset("米油鹽糖肉魚蝦雞鴨牛豬羊菇蔥薑蒜麵醋蛋豆奶茶")

# 要處理的事 → (工具, 頁碼)；依序比對，前面的優先。
AREAS = (
    (re.compile(r"採買|購物|清單|買菜|待買|(?:要|幫我|去|該)買"), "shopping", "12"),
    (re.compile(r"通知|提醒"), "notifications", "18"),
    (re.compile(r"密碼|名字|暱稱|頭像|大頭|頭貼|帳號|個人資料"), "help", "20"),
    (re.compile(PERSON + r"|過敏|忌口|人數"), "household", "19"),
    (re.compile("|".join(KITCHENWARE) + r"|廚具|鍋子|鍋具"), "kitchenware", "7"),
    (re.compile(r"計畫|菜單|一週|這週|下週"), "meal_plan", "16"),
    (re.compile(r"日記|評分|星星"), "recipe_history", "21"),
    (re.compile(r"食譜"), "help", "8"),
)


SPOKEN = str.maketrans({"啥": "什麼", "裏": "裡", "咧": "呢", "哩": "呢", **dict.fromkeys("欸誒耶齁啦蛤嘿喂唷呦餒嘛哦噢ㄟ~～…")})


def clean(message: str) -> str:
    """去掉空白與口語的語助詞，並把口語的寫法換成一般寫法（啥→什麼、咧→呢）。"""
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", message)).replace("幹嘛", "做什麼").translate(SPOKEN)
    return text.replace("甚麼", "什麼").replace("計劃", "計畫").replace("規畫", "規劃").replace("有木有", "有沒有")


def is_food(word: str) -> bool:
    return word in SINGLE_FOODS or word in FOOD_CLASSES or word in CATEGORIES or norm(word) in _names() or canonical(word) != norm(word)


@lru_cache(maxsize=1)
def _names():
    return frozenset(map(norm, known_names()))


# --- 錯字還原（food_knowledge.typos：AI 路徑、規則路徑與對話推薦共用同一套檢查）---
def known(word: str) -> bool:
    """程式本機的字表：食材、同義詞、過敏原、廚具。"""
    return word in KITCHENWARE or word in OTHER_TOOLS or word in EXTRA_FOODS or (len(word) >= 2 and is_food(word))


def restore(typed: str, words) -> str | None:
    """typed 是錯字時還原成哪個名稱：words 裡只差一個字的剛好一個才採用，兩個以上（吵鍋：炒鍋、湯鍋、電鍋）就不猜。
    typed 本身認得就不改。"""
    return restore_typo(typed, words, known)


def subjects(text: str) -> tuple[str, ...]:
    """句子裡問的東西：先找認得的食材（長的優先），都沒有就去掉問句的字，剩下的當作名稱。"""
    rest, found = text, []
    for name in (*KITCHENWARE, *known_names()):
        at = rest.find(name)
        if at >= 0:
            # 「雞蛋糕」不是雞蛋：後面接著另一種食品的字時，連那個字一起當名稱
            tail = OTHER_FOOD.match(rest, at + len(name))
            whole = name + (tail[0] if tail else "")
            found.append((at, whole))
            rest = rest.replace(whole, "\n" * len(whole))
    if found:
        at = 0
        for part in SPLIT.split(rest):  # 「蛋跟牛奶」：一個字的食材也要算
            if FILL.sub("", part) in SINGLE_FOODS:
                found.append((rest.find(part, at), FILL.sub("", part)))
            at += len(part)
        return tuple(dict.fromkeys(n for _, n in sorted(found)))[:MAX_SUBJECTS]
    parts = (FILL.sub("", p) for p in SPLIT.split(text))
    # 原句裡要連在一起才算名稱：「冰相裡的雞退」去掉「裡的」會拼出「冰相雞退」
    return tuple(dict.fromkeys(p for p in parts if p in text and like_a_name(p)))[:MAX_SUBJECTS]


def unclear(text: str) -> bool:
    """句子裡有看不懂的字（錯字、拼起來不像名稱）。"""
    return not subjects(text) and any(len(FILL.sub("", p)) > 1 for p in SPLIT.split(text))


def like_a_name(word: str) -> bool:
    return is_food(word) or is_tool(word) or (2 <= len(word) <= 10 and not NOT_A_NAME.search(word) and not NOT_FOOD.search(word))


def is_tool(word: str) -> bool:
    return word in KITCHENWARE or bool(re.search(r"(?:(?<!火)鍋|爐|(?<!有)機|烤箱|蒸籠)$", word))


def best_help(text: str, entries) -> tuple[int, HelpEntry | None]:
    """命中的關鍵字越多越長分數越高。句子裡的食材名稱先換成「食材」，「怎麼刪除牛奶」才找得到「刪除食材」。
    問的是新增、刪除或修改時，沒有在講那個動作的說明不算，免得問「怎麼加」卻回答「怎麼看」。"""
    general = text
    for name in food_names():
        general = general.replace(name, "食材")
    text, general = CUE.sub("", text), CUE.sub("", general).replace("東西", "食材")
    where = next((pattern for pattern, _, _ in AREAS if pattern.search(text)), None)  # 問通知就不找食材的說明
    wanted = [same for same, doing in zip(ACTIONS, ACTING) if doing.search(general)]
    best, near = (0, None), 0
    for e in entries:
        # 只是操作（掃描、新增）的關鍵字分數減半，讓講到對象（發票、清單）的說明優先
        score = sum(len(k) * (1 if len(OPERATE.sub("", k)) <= 1 else 2)
                    for k in e.keywords if k in text or (k in general and k != "食材"))
        about = e.title + "\n" + "\n".join(e.keywords)
        if not score or (where and not where.search(about)) or (wanted and not any(w.search(about) for w in wanted)):
            continue
        same = sum(general[i : i + 2] in e.title for i in range(len(general) - 1))  # 同分時看標題像不像
        if (score, same) > (best[0], near):
            best, near = (score, e), same
    return best


def covers(entry: HelpEntry, text: str) -> bool:
    """說明裡真的有講到句子問的操作；沒講到（例如「可以分享食譜嗎」）就不能當成有這個功能。"""
    about = entry.title + "\n" + "\n".join(entry.keywords)
    return all(w[0] in about or any(d.search(w[0]) and a.search(about) for a, d in zip(ACTIONS, ACTING)) for w in OPERATE.finditer(text))


def area(text: str, foods=()) -> tuple[str, str] | None:
    for pattern, tool, page in AREAS:
        if pattern.search(text):
            return tool, page
    if foods or STOCK.search(text):
        return "inventory", "5" if re.search(r"新增|加|登記|放進", text) else "4"
    return None


def classify(message: str, prev: Route | None = None, entries=()) -> Route | None:
    t = clean(message)
    named = subjects(t)
    foods = tuple(n for n in named if is_food(n))
    if (limited := whose_limits(t)) is not None:
        return Route("household", who=limited)
    if prev and prev.tool == "recipes" and not HOW.search(t):  # 接著補充條件：不要辣、換一批、改四人份
        said_limit = LIMIT.search(t) and not QUESTION.search(t) and not CHANGE.search(t) and not ORDER.search(t)
        if said_limit or (REFINE.search(t) and not SITE.search(t)):
            return Route("recipes")
    if OTHERS.search(t):
        return Route("unknown", about="others")
    if SELF.search(t) and not CHANGE.search(t):
        return Route("help", about="self")
    if TRUST.search(t) and not foods and (ASK_PRICE.search(t) or re.search(r"報價|示範價", t)):
        return Route("prices", about="source")
    if COOK.search(t):
        return Route("recipes")
    if EXPIRY.search(t) and re.search(r"怎麼辦|(?:怎麼|如何)處理", t) and not re.search(r"不知道|不曉得|沒寫|沒有寫", t):
        return expiring(t, named, foods)
    if STRICT_PRICE.search(t) and ASK_PRICE.search(t) and foods:
        return Route("prices", foods)
    if HOW.search(t):
        if prev and prev.tool in TOPIC and not NO_OBJECT.sub("", t):  # 接著問「要怎麼改」「要去哪裡點」：講的是剛才的主題
            topic = "用餐人數" if prev.about == "servings" else TOPIC[prev.tool]
            _, entry = best_help(topic + t + topic, entries)
            return Route("help", help_id=entry.id, page=entry.page) if entry else None
        score, entry = best_help(t, entries)
        if score > 4 or (score and USE.search(t)):  # 只碰到「冰箱」兩個字的（冰箱壞了怎麼辦）不算問網站
            return Route("help", help_id=entry.id, page=entry.page)
        if re.search(r"(?:怎麼|如何)做", t):
            return Route("recipes")
        where = area(t)
        return Route("help", page=where[1]) if where and where[0] != "inventory" else None
    if REMIND.search(t) and not ASK_NOTICE.search(t):
        return Route("notifications", page="18", change=True, about="reminder")
    if ABLE.search(t) and OPERATE.search(t) and QUESTION.search(t) and not re.search(r"幫|推薦|想吃|告訴", t):
        _, entry = best_help(t, entries)  # 「可以用拍照的方式輸入嗎」：問有沒有這個功能
        return Route("help", help_id=entry.id, page=entry.page) if entry and covers(entry, t) else None
    if WANT.search(t):
        return Route("recipes")
    if ORDER.search(t) or (CHANGE.search(t) and ("幫" in t or "把" in t or not QUESTION.search(t))):
        where = area(t, foods) or (PAGE_OF.get(prev.tool) if prev else None) or (("inventory", "4") if re.search(r"[用吃喝][完光掉]了", t) else None)
        return Route(where[0], page=where[1], change=True) if where else None
    if eater := find_eater(t, foods):
        return Route("household", eater[1], who=eater[0])
    if NOTICE.search(t):
        return Route("notifications")
    if foods and re.search(r"(?:可以|能|能不能|可不可以)[吃喝]嗎?[?]?$", t):  # 「豆腐可以吃嗎」：看登記的效期
        return expiring(t, named, foods)
    if BUDGET.search(t) and not foods:
        return Route("meal_plan", day_text=t, about="budget")
    if SHOPPING.search(t):
        return Route("shopping", foods or (named if re.search(r"買(?:到)?了?[沒嗎]|有.*[嗎沒]", t) else ()))
    if ASK_PRICE.search(t):
        return Route("prices", named)
    if re.search(r"(?:煮|做|吃)過(?!期|什麼|哪|的|幾|嗎).+嗎", t):
        return None  # 「我煮過咖哩嗎」：沒有查某一道菜的功能，不拿最近的紀錄充數
    if PAST.search(t):
        return Route("recipe_history")
    if EXPIRY.search(t):
        return expiring(t, named, foods)
    if MEDICAL.search(t) and EAT.search(t) and not foods:
        return Route("recipes")  # 「想減肥晚餐吃什麼」：要的是菜，不是某樣食材的營養
    if NUTRITION.search(t) or MEDICAL.search(t):
        return Route("nutrition", subjects(NUTRIENT_WORDS.sub("", t)), day_text=t)
    if CONTENT.search(t) and not AMOUNT.search(t) and (eaten := subjects(CONTENT.sub("", t))):
        return Route("nutrition", eaten, day_text=t)
    if PLAN.search(t) and not SERVINGS.search(t):
        return Route("meal_plan", day_text=t)
    if SERVINGS.search(t):
        return Route("household", about="servings")
    if HOUSEHOLD.search(t):
        return Route("household", tuple(n for n in named if is_food(n)))
    if EAT.search(t):  # 「吃藥不能吃什麼」不是要找菜，也不是家人登記的資料
        return None if re.search(r"(?:不能|不可以?|不敢)[吃喝]", t) else Route("recipes")
    tools = tuple(n for n in named if is_tool(n))
    if tools or KITCHEN.search(t):
        return Route("kitchenware", tools)
    if HAVE.search(t) and (kind := CLASS.search(t)):
        if prev and prev.tool == "recipes" and not STOCK.search(t):
            return Route("recipes")  # 找食譜途中問「還有什麼菜」
        return Route("inventory", (CLASS_NAME.get(kind[1], kind[1]),))
    if STOCK.search(t) and (foods or WHOLE.search(t) or t in ("冰箱", "庫存", "我的冰箱")):
        return Route("inventory", foods)  # 問整個冰箱時，沒去乾淨的字不當成食材
    if STOCK.search(t) and HAVE.search(t) and named:
        return Route("inventory", named)
    if HAVE.search(t) and named and (len(foods) == len(named) or (QUESTION.search(t) and (MINE.search(t) or HAVE_ONE.search(t)))):
        return Route("inventory", named)
    if prev and (followed := follow(t, prev, named, foods)):
        return followed
    score, entry = best_help(t, entries)
    if score >= 8:  # 沒有說「怎麼」但關鍵字很明確，例如「忘記密碼」
        return Route("help", help_id=entry.id, page=entry.page)
    return None


def follow(t: str, prev: Route, named, foods) -> Route | None:
    """「那牛奶呢」「牛奶」：沿用上一句的工具，只換掉問的東西。"""
    asked = t.startswith("那") or t.rstrip("?").endswith("呢")
    if prev.tool == "meal_plan":
        return Route("meal_plan", day_text=t, about=prev.about) if find_day(t, date(2000, 1, 3)) or re.search(r"[這本下](?:個)?(?:週|周|星期|禮拜)", t) else None
    if prev.tool == "expiring" and find_window(t, date(2000, 1, 3)):  # 「那後天呢」
        return Route("expiring", day_text=t)
    if not asked and not (named and named == foods):
        return None
    if prev.tool == "household" and prev.about:
        return None
    if prev.tool == "household":  # 「那蝦子呢」換食材、「那爸爸呢」換人，另一半沿用
        return Route("household", foods, who=prev.who) if foods else Route("household", prev.subjects, who=who_is(re.sub(r"^那|呢|[^\w]", "", t)))
    if prev.tool == "recipes":
        return Route("recipes")
    if named and prev.tool in ("inventory", "expiring", "kitchenware", "shopping", "nutrition", "prices"):
        if prev.change:
            return None
        if prev.tool in ("inventory", "kitchenware"):
            return Route("kitchenware" if all(map(is_tool, named)) else "inventory", named)
        return Route(prev.tool, named, day_text=prev.day_text if prev.tool == "nutrition" else "")  # 問同一種營養素
    return None


def expiring(t: str, named, foods) -> Route | None:
    single = ONE["expiring"].search(t) and not GENERAL.search(t)
    if single and unclear(t):
        return None  # 問的是某一樣，但看不出是哪一樣
    asked = foods or (named if single or re.search(r"剩幾天", t) else ())
    only_old = not asked and EXPIRED.search(t) and not SOON.search(t)
    return Route("expiring", asked, day_text=t, about="expired" if only_old else "")


TOPIC = {"household": "家人過敏", "inventory": "食材", "expiring": "食材", "shopping": "採買清單", "kitchenware": "廚具",
         "meal_plan": "週計畫", "notifications": "通知", "recipe_history": "日記"}

PAGE_OF = {"inventory": ("inventory", "4"), "expiring": ("inventory", "4"), "shopping": ("shopping", "12"),
           "kitchenware": ("kitchenware", "7"), "meal_plan": ("meal_plan", "16"), "household": ("household", "19")}
# 去掉這些字就沒剩下的句子沒有說要處理什麼（剛買了一台要去哪裡點）
NO_OBJECT = re.compile(
    r"剛剛?|才|買了|一[台個]|請問|怎麼|怎樣|如何|哪[裡邊]?|可以|能|想|要|去|到|從|在|按|點|勾選?|選|新增|登記|加入|加|修改|更改|改|設定|刪除|刪掉|刪|"
    r"移除|換|弄|用|放進?|我|把|它|[這那]個?|的|了|呢|嗎|啊|吧|[^\w]"
)

# --- 家人能不能吃 ---
EVERYONE = re.compile(r"[他她]們|誰|什麼|哪|大家|全家|家人|家裡|家庭|成員|有人|每個人|所有人|我們")
EATER = re.compile(
    r"^(?:那(?![個位一])|請問)?(?P<who>[^,，。?]{1,10}?)(?:現在|是不是|到底)?"
    r"(?:可不可以|能不能|不可以|可以|不能|能|敢不敢|不敢|敢|會不會|不)(?:吃|喝)(?P<what>.+)"
    r"|^(?:那(?![個位一])|請問)?(?P<who2>[^,，。?]{1,10}?)(?:有沒有|會不會|是不是|有|會)?(?:對.+過敏|過敏|忌口|不喜歡|討厭|的(?:過敏|忌口|飲食限制))"
)
PRONOUN = frozenset("他她牠")
LIMITS_OF = re.compile(
    r"^(?:那(?![個位一])|請問)?(?P<who>[^,，。?]{1,8}?)(?:現在|到底|有)?(?:不能|不可以|不敢|不可|不會|不)(?:吃|喝)(?:的)?(?:東西|食物|食材)?(?:是|有)?(?:什麼|哪些)"
    r"|^(?:那(?![個位一])|請問)?(?P<who2>[^,，。?]{1,8}?)(?:現在|到底)?(?:會|有|對)?(?:什麼|哪些)?(?:東西|食物|食材)?過敏(?:的)?(?:東西|食物|食材)?(?:是|有)?(?:什麼|哪些)"
)
NOT_A_PERSON = re.compile(r"隔夜|藥|病|貓|狗|昨|[餐天時候晚早]|過期|到期|食物|冰箱|生病|懷孕|孕婦")


VAGUE = re.compile(r"[他她它牠]|那(?:個|位|一位)")
VAGUE_WHO = "?"  # 稱呼裡有「她可以吃那個」「那個人」這類指代：不是登記的名字，也不猜是哪一位


def who_is(text: str) -> str:
    """去掉「我家的」這類字，留下稱呼；說的是全家或沒有指名時回空字串，稱呼裡夾著代名詞時回 VAGUE_WHO。"""
    if EVERYONE.search(text):
        return ""
    rest = re.sub(r"^(?:請問)?那(?![個位一])", "", text)  # 開頭的「那」是接話（那小美呢），「那個人」才是指代
    if rest not in PRONOUN and VAGUE.search(rest):
        return VAGUE_WHO
    return re.sub(r"我們家|我家|我們|我|的|請問|那|如果|不知道|想問", "", text)


def whose_limits(t: str) -> str | None:
    """「小美不能吃什麼」「她會過敏的東西是什麼」→ 稱呼，沒指名是空字串；不是在問這個時回 None。"""
    m = LIMITS_OF.search(t)
    said = m and (m["who"] or m["who2"])
    if not said or MEDICAL.search(t) or NOT_A_PERSON.search(said) or STOCK.search(said) or re.search(r"想|推薦|什麼", said):
        return None
    if any(is_food(n) for n in subjects(said)):
        return None
    return who_is(said)


def find_eater(t: str, foods) -> tuple[str, tuple[str, ...]] | None:
    """「小美可以吃花生嗎」「對蝦過敏的是誰」→（稱呼，食材），沒指名時稱呼是空字串；不是在問人能不能吃時回 None。"""
    if MEDICAL.search(t) or re.search(r"過期|到期", t):
        return None
    if foods and re.search(r"(?:吃|喝|喜歡|討厭|過敏|忌口).*(?:的人|誰)|(?:誰|有人).*(?:吃|喝|喜歡|討厭|過敏|忌口)", t):
        return "", foods
    m = EATER.search(t)
    if m is None:
        return None
    said = m["who"] or m["who2"]
    if m["who"]:  # 只看「吃」後面的食材，名字不當成食材
        foods = tuple(n for n in subjects(m["what"]) if is_food(n))
        if not foods:
            return None
    if any(f in said for f in foods) or NOT_A_PERSON.search(said):
        return None
    who = who_is(said)
    return (who, foods) if who or EVERYONE.search(said) or said.startswith("我") else None


# --- 接著聊：招呼、沿用食材、一句兩問 ---
GREETINGS = (
    ("thanks", r"(?:非常|真的)?(?:謝謝|感謝|感恩|多謝|謝了|thanks|thankyou|thx)(?:你|妳|您|喔|哦|了)?"),
    ("bye", r"掰+|拜拜|bye(?:bye)?|再見|晚安|下次見"),
    ("hello", r"(?:你|妳|您|大家)好(?:啊|呀|喔)?|嗨+|哈囉|哈嘍|hi+|hello|hey|安安|早安?|午安|在嗎"),
    ("okay", r"好(?:的|喔|啊|吧|呀)*|ok(?:ay)?|嗯+|了解|瞭解|知道了|明白了?|收到|沒事了?|沒問題|辛苦了|不用了|(?:還是)?算了|先不要|不[排買煮]了|沒有了|太好了|太棒了|讚"),
)
GREETING = re.compile("(?:" + "|".join(p for _, p in GREETINGS) + ")+", re.I)


def greeting(t: str) -> str:
    """整句都是招呼時回哪一種，否則空字串。"""
    said = re.sub(r"[^\w]", "", t)
    if not said:
        return "hello"  # 「欸」「嘿」去掉語助詞後就空了
    if not GREETING.fullmatch(said):
        return ""
    return next(kind for kind, p in GREETINGS if re.search(p, said, re.I))


GENERAL = re.compile(r"哪些|哪一?[樣種項]|什麼(?!時候)|所有|全部|整個|東西|食材|幾[樣項]|[過到]期的|壞的|沒買的|個菜")  # 在問整體，不沿用上一樣食材
ONE = {  # 沒有主詞、問的是單一食材的說法
    "expiring": re.compile(r"什麼時候|何時|哪天|幾號|幾天|多久|期了?(?:嗎|沒)|壞掉?了?(?:嗎|沒)|(?:能|可以)[吃喝]|怎麼辦|到期日|有效日期|效期"),
    "nutrition": re.compile(r"."),
    "prices": re.compile(r"."),
    "shopping": re.compile(r"買(?:到)?了?(?:沒|嗎)|要不要買|要買嗎|該買嗎|有嗎"),
}
LEFT = re.compile(r"(?:那|我們?家?|家裡|冰箱|裡面?|現在|目前|還|它)*(?:有嗎|有沒有|有剩嗎|(?:有|剩)(?:下)?(?:多少|幾\w)|夠嗎|夠不夠)\??")
CAN_EAT = re.compile(r"(?:那|它|這個|這|還)*(?:可不可以|能不能|可以|能)[吃喝]嗎?\??")


def inherit(t: str, route: Route | None, prev: Route | None) -> Route | None:
    """「有雞蛋嗎」之後的「什麼時候到期」「熱量多少」：沿用雞蛋。問整體的說法不沿用。"""
    if prev is None:
        return route
    if CAN_EAT.fullmatch(t):  # 剛才在問家人能不能吃，就還是查登記的限制，不看效期
        if prev.tool == "household":
            return replace(prev, focus=())
        return Route("expiring", prev.focus, day_text=t) if prev.focus else route
    if not prev.focus:
        return route
    if prev.tool == "nutrition" and re.fullmatch(r"(?:那|那麼)?(?:糖|油|鹽)(?:呢|多少)?[?]?", t):  # 「糖呢」問的是同一種食材的糖
        return Route("nutrition", prev.focus, day_text=t)
    if route is None:
        if CONTENT.search(t) and not AMOUNT.search(t):
            return Route("nutrition", prev.focus, day_text=t)
        return Route("inventory", prev.focus) if LEFT.fullmatch(t) else None
    general = re.search(r"哪些|推薦|東西|個菜", t) if route.tool == "nutrition" else GENERAL.search(t)
    if route.subjects or route.change or route.about not in ("", "expired") or route.tool not in ONE or general:
        return route
    return replace(route, subjects=prev.focus, about="") if ONE[route.tool].search(t) else route


def understand(said: str, prev: Route | None, entries) -> Route | None:
    t = clean(said)
    route = inherit(t, classify(said, prev, entries), prev)
    if route is None or (route.tool == "expiring" and not route.subjects and re.search(r"放(?:多久|到)", t)):
        return None  # 「冷凍可以放多久」：沒說是哪樣食材，列出整個冰箱不算回答
    foods = tuple(n for n in subjects(t) if is_food(n))
    return replace(route, focus=foods if route.tool == "kitchenware" else route.subjects or foods)


RETRACT = re.compile(r"^(?:.*?算了[\s,，。!！吧啦]*|(?:[^,，。?？]*?)(?:先不要|不用了|不要了|不[排買煮]了)[啦吧]*[\s,，。!！]+)(?=\S)")


def current(said: str) -> str:
    """「算了不排了 牛奶還在嗎」：算了、先不要之後的才是現在要問的；後面沒有別的就留原句。"""
    rest = said.strip()
    while (m := RETRACT.match(rest)) and re.sub(r"[^\w]", "", rest[m.end():]):
        rest = rest[m.end():]
    return rest


CUT = re.compile(r"[,。;!\n]+|(?<=\?)(?=.)")
ALSO = re.compile(r"(?:還有|另外|順便|以及)")


def parts_of(message: str) -> list[str]:
    """用標點或「還有、另外、順便」明確分開的兩段；其他情況回整句。"""
    text = unicodedata.normalize("NFKC", message).strip()
    pieces = [p.strip() for p in CUT.split(text) if p.strip(" ?")]
    if len(pieces) == 1:
        pieces = [p.strip() for p in ALSO.split(text, maxsplit=1)]
    pieces = [re.sub(r"^(?:還有|另外|順便|以及|然後)", "", p) for p in pieces]
    return pieces if len(pieces) == 2 and all(pieces) else [text]


def understand_all(said: str, prev: Route | None, entries) -> list[tuple[Route, str]]:
    """一句話要回答的每一段（最多兩段）。兩段都各自認得出來才拆；不確定就當成一句。"""
    said = current(said)
    kind = greeting(clean(said))
    if kind:
        return [(Route("help", about=kind, day_text=prev.tool if prev else ""), said)]
    pieces = parts_of(said)
    if len(pieces) == 2:
        rest = [p for p in pieces if not greeting(clean(p))]
        if len(rest) == 1:  # 「你好，冰箱有什麼」
            return understand_all(rest[0], prev, entries)
        if QUESTION.search(clean(pieces[0])):
            first = understand(pieces[0], prev, entries)
            alone = classify(pieces[1], None, entries)
            second = understand(pieces[1], first, entries) if first and alone else None
            if second and all(r.tool not in ("recipes", "unknown") and not r.change for r in (first, alone, second)):
                return [(first, pieces[0]), (second, pieces[1])]
    route = understand(said, prev, entries)
    return [(route, said)] if route else []


def plan(message: str, history=(), entries=()) -> list[tuple[Route, str]]:
    prev = None
    for said in history:  # 由舊到新；招呼不影響話題
        found = understand_all(said, prev, entries)
        if found and found[-1][0].about in dict(GREETINGS):
            continue
        if found:
            prev = found[-1][0]
        elif prev:
            prev = replace(prev, focus=())  # 中間說了聽不懂的話：不再猜是同一樣食材
    return [(replace(r, before=tuple(history)) if r.who in PRONOUN else r, said) for r, said in understand_all(message, prev, entries)]


def resolve(message: str, history=(), entries=()) -> Route | None:
    found = plan(message, history, entries)
    return found[0][0] if found else None


DAY = re.compile(r"(大後天|後天|明天|明晚|今天|今晚|今日|昨天)|(這|本|下下|下|上)?(?:個)?(?:週|周|星期|禮拜)([一二三四五六日天])")
OFFSET = {"大後天": 3, "後天": 2, "明天": 1, "明晚": 1, "今天": 0, "今晚": 0, "今日": 0, "昨天": -1}


def find_day(text: str, today: date) -> date | None:
    """句子說的日期。一週從週一開始；只說「週三」而這週三已過，就當作下週三。"""
    m = DAY.search(text)
    if m is None:
        return None
    if m[1]:
        return today + timedelta(days=OFFSET[m[1]])
    monday = today - timedelta(days=today.weekday())
    day = monday + timedelta(days="一二三四五六日".index(m[3].replace("天", "日")))
    weeks = {"下": 1, "下下": 2, "上": -1}.get(m[2], 0)
    if m[2] is None and day < today:
        weeks = 1
    return day + timedelta(days=7 * weeks)


WITHIN = re.compile(r"(?:未來|接下來|之後|這)?([\d一二兩三四五六七八九十]{1,3})(?:個)?(天|日|週|周|星期|禮拜)(?:內|以內|之內)|(?:未來|接下來|這)([\d一二兩三四五六七八九十]{1,3})天")
WEEK = re.compile(r"(這|本|下)(?:個)?(?:週|周|星期|禮拜)(末)?|週末")
DIGITS = {"兩": 2, **{c: n for n, c in enumerate("一二三四五六七八九十", 1)}}


def number_of(text: str) -> int | None:
    if text.isdecimal():
        return int(text)
    if len(text) == 1:
        return DIGITS[text]
    if "十" not in text or not all(c in DIGITS for c in text):
        return None
    tens, _, ones = text.partition("十")
    return DIGITS.get(tens, 1) * 10 + DIGITS.get(ones, 0)


def find_window(text: str, today: date) -> tuple[date, date] | None:
    """句子指定的期間（含頭尾）：明天、三天內、這週；沒有指定時回 None。"""
    if m := WITHIN.search(text):
        n = number_of(m[1] or m[3])
        if n is None:
            return None
        if m[2] in ("週", "周", "星期", "禮拜"):
            n *= 7
        return today, today + timedelta(days=min(n, 366) - (1 if m[3] else 0))  # 「這兩天」是今天和明天
    if day := find_day(text, today):
        return (min(today, day), day) if re.search(r"以前|之前|前[要得該]|為止", text) else (day, day)
    if m := WEEK.search(text):
        monday = today - timedelta(days=today.weekday()) + timedelta(days=7 * (m[1] == "下"))
        weekend = "末" in m[0]
        return max(today, monday + timedelta(days=5 if weekend else 0)), monday + timedelta(days=6)
    return None
