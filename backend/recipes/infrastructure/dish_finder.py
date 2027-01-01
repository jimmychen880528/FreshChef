"""「AI 先想菜」的組裝：用哪個模型想，以及怎麼在食譜庫找相近的食譜（由 .env 的 RECIPE_IDEAS 決定）。"""

import functools, hashlib, importlib.util, json, logging, os, re, sys, threading
from array import array
from difflib import SequenceMatcher
from pathlib import Path
from ...integrations.llm.client import LLMClient, LLMError, get_gemini_clients
from ...kernel.paths import REPO_ROOT
from ..application.ideas import DishFinder

try:  # 選裝：有就用它算內積（快很多），沒有就用純 Python
    import numpy
except ImportError:
    numpy = None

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
    """RECIPE_IDEAS=name 比對菜名；vector 用向量找，缺套件、模型或向量檔時改比對菜名；留空、off 或其他值回 None（不請 AI 想菜）。"""
    mode = os.getenv("RECIPE_IDEAS", "").strip().lower()
    if mode == "vector":
        return vector_finder() or NameFinder()
    return NameFinder() if mode == "name" else None


# ── 向量模式：設定照學校的實驗，結果才能比較 ──
VECTOR_MODEL = "BAAI/bge-m3"
VECTOR_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"  # 固定版本：模型更新也不會和向量檔對不上
MAX_SEQ_LENGTH = 640
TEXT_VERSION = 1  # 改了 recipe_text 的格式就加 1，舊的向量檔會被當成不合
SIM_MIN = 0.57  # 相似度低於這個就當成不像。2026-12-31 用 40 個菜名看過：同名的菜約 0.70～0.81，每個菜名前 1% 約 0.57，一般食譜 0.31～0.47
STALE_MAX = 0.1  # 超過這個比例的食譜沒有向量（新增或改過），整個改比對菜名
VECTORS, META = "vectors.f32", "meta.json"
log = logging.getLogger(__name__)


def vector_dir() -> Path:
    return Path(os.getenv("RECIPE_VECTOR_DIR") or REPO_ROOT / "instance" / "recipe_vectors")


def recipe_text(r) -> str:
    """菜名。食材：A、B、C。做法：步驟全部接起來"""
    return f"{r['title']}。食材：{'、'.join(i['name'] for i in r['ingredients'])}。做法：{''.join(r['steps'])}"


def text_hash(r) -> str:
    """同樣的文字一定得到同樣的向量，所以用文字的 sha1 對應向量：食譜新增或改過，就對不到。"""
    return hashlib.sha1(recipe_text(r).encode("utf-8")).hexdigest()


def settings() -> dict:
    return {
        "model": VECTOR_MODEL,
        "revision": VECTOR_REVISION,
        "max_seq_length": MAX_SEQ_LENGTH,
        "normalize": True,
        "text_version": TEXT_VERSION,
    }


class VectorStore:
    """向量檔：vectors.f32（float32、一列一道）＋ meta.json（設定與每列的文字 sha1）。只用標準函式庫就能讀寫。"""

    def __init__(self, hashes, vectors: array, dim: int):
        if len(vectors) != len(hashes) * dim:
            raise ValueError("向量數量和食譜數量不合")
        self.hashes, self.vectors, self.dim = list(hashes), vectors, dim
        self.index = {h: n for n, h in enumerate(self.hashes)}
        self.matrix = None
        if numpy is not None and self.hashes:
            self.matrix = numpy.frombuffer(vectors.tobytes(), dtype="<f4").reshape(len(self.hashes), dim)

    def row(self, n) -> array:
        return self.vectors[n * self.dim : (n + 1) * self.dim]

    def dots(self, query, rows: list[int]) -> list[float]:
        if self.matrix is not None:
            # 先整個矩陣乘再取列：matrix[rows] 會先複製一份（全部約 11 MB）
            return [float(x) for x in (self.matrix @ numpy.asarray(query, dtype="<f4"))[rows]]
        return [sum(a * b for a, b in zip(self.row(n), query)) for n in rows]

    def save(self, folder: Path):
        """先寫暫存檔再換掉，寫到一半中斷也不會留下對不上的兩個檔案。"""
        folder.mkdir(parents=True, exist_ok=True)
        data = array("f", self.vectors)
        if sys.byteorder == "big":
            data.byteswap()
        meta = {**settings(), "dim": self.dim, "count": len(self.hashes), "hashes": self.hashes}
        (folder / (VECTORS + ".tmp")).write_bytes(data.tobytes())
        (folder / (META + ".tmp")).write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        os.replace(folder / (VECTORS + ".tmp"), folder / VECTORS)
        os.replace(folder / (META + ".tmp"), folder / META)

    @classmethod
    def load(cls, folder: Path) -> "VectorStore":
        """檔案不在、壞掉或設定和現在不同時丟 ValueError（OSError），說明原因。"""
        meta = json.loads((folder / META).read_text(encoding="utf-8"))
        changed = [k for k, v in settings().items() if meta.get(k) != v]
        if changed:
            raise ValueError(f"向量檔的設定和現在不同：{'、'.join(changed)}")
        data = array("f")
        data.frombytes((folder / VECTORS).read_bytes())
        if sys.byteorder == "big":
            data.byteswap()
        if len(meta["hashes"]) != meta["count"]:
            raise ValueError("meta.json 的筆數不合")
        return cls(meta["hashes"], data, int(meta["dim"]))


class VectorFinder:
    """把 AI 想到的菜名轉成向量，和每道食譜的向量比；分數＝相似度 − SIM_MIN，不像的給 0。

    指名一道菜（ideas.closest）看名字像不像，用 by_name 比對菜名。
    任何一步出錯（模型載入失敗、對不上的食譜太多）都改用比對菜名的分數，網站照常運作。"""

    def __init__(self, store: VectorStore, encode):
        self.store, self.encode = store, encode
        self.by_name = NameFinder()
        self.broken = False
        self.warned = set()

    def warn(self, key, text, *args):
        if key not in self.warned:
            self.warned.add(key)
            log.warning(text, *args)

    def scores(self, dish, rows):
        if self.broken or not rows:
            return self.by_name.scores(dish, rows)
        found = [self.store.index.get(text_hash(r)) for r in rows]
        missing = sum(n is None for n in found)
        if missing > STALE_MAX * len(rows):
            self.warn(
                "stale", "%d／%d 道食譜沒有向量，改比對菜名；請重跑 scripts/build_recipe_vectors.py", missing, len(rows)
            )
            return self.by_name.scores(dish, rows)
        if missing:
            self.warn(
                "missing",
                "%d 道食譜沒有向量（新增或改過），這次當成不像；請重跑 scripts/build_recipe_vectors.py",
                missing,
            )
        try:
            sims = iter(self.store.dots(self.encode(dish), [n for n in found if n is not None]))
        except Exception as e:  # 模型載入或計算失敗：之後都改比對菜名，不讓錯誤傳到網頁
            self.broken = True
            log.warning("向量模式失敗，改比對菜名：%s", type(e).__name__)
            return self.by_name.scores(dish, rows)
        return [0.0 if n is None else max(0.0, next(sims) - SIM_MIN) for n in found]


def has_package(name) -> bool:
    return importlib.util.find_spec(name) is not None


def model_source() -> str | None:
    """模型的位置：RECIPE_VECTOR_MODEL 指定的資料夾，或 HuggingFace 快取裡已下載的；都沒有回 None。絕不自動下載。"""
    folder = os.getenv("RECIPE_VECTOR_MODEL", "").strip()
    if folder:
        return folder if (Path(folder) / "config.json").is_file() else None
    if not has_package("huggingface_hub"):
        return None
    from huggingface_hub import try_to_load_from_cache

    cached = try_to_load_from_cache(VECTOR_MODEL, "config.json", revision=VECTOR_REVISION)
    return VECTOR_MODEL if isinstance(cached, str) else None


_MODELS = {}
_MODEL_LOCK = threading.Lock()


def load_model(source, opener=None):
    """整個程式只載入一次（約 2.2 GB）。剛啟動時兩個請求同時進來也只載一次：先不鎖看一次，沒有才鎖住再看一次（雙重檢查）。
    opener(source) 只給測試替換載入方式。"""
    model = _MODELS.get(source)
    if model is not None:
        return model
    with _MODEL_LOCK:
        if source not in _MODELS:
            _MODELS[source] = (opener or _open_bge)(source)
        return _MODELS[source]


def _open_bge(source):
    from sentence_transformers import SentenceTransformer

    return open_model(source, SentenceTransformer)


def open_model(source, SentenceTransformer):
    """CPU、max_seq_length=640，只讀本機檔案。source 是資料夾時不用 revision。"""
    pinned = {} if Path(source).is_dir() else {"revision": VECTOR_REVISION}
    model = SentenceTransformer(source, device="cpu", local_files_only=True, **pinned)
    model.max_seq_length = MAX_SEQ_LENGTH
    return model


def bge_encoder(source):
    """第一次用到才載入模型（約 2.2 GB，要等十幾秒），之後共用。查詢文字不加前綴。"""

    def encode(text):
        return load_model(source).encode(text, normalize_embeddings=True)

    return encode


def vector_finder() -> VectorFinder | None:
    """套件、模型、向量檔都在才回 VectorFinder；缺一樣就記一次原因、回 None。向量檔重建後會自動重讀。"""
    if not has_package("sentence_transformers"):
        return _unavailable("沒有安裝向量套件（uv sync --extra vector）")
    source = model_source()
    if source is None:
        return _unavailable(f"本機沒有模型 {VECTOR_MODEL}")
    folder = vector_dir()
    try:
        stamp = (folder / META).stat().st_mtime_ns, (folder / VECTORS).stat().st_mtime_ns
    except OSError:
        return _unavailable("沒有向量檔，請先跑 scripts/build_recipe_vectors.py")
    return _finder(str(folder), stamp, source)


@functools.lru_cache(maxsize=1)
def _finder(folder, stamp, source):
    try:
        return VectorFinder(VectorStore.load(Path(folder)), bge_encoder(source))
    except (OSError, ValueError, KeyError, TypeError) as e:
        return _unavailable(f"向量檔不能用：{e}")


@functools.lru_cache(maxsize=8)
def _unavailable(reason):
    log.warning("RECIPE_IDEAS=vector 但%s，改比對菜名", reason)
    return None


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
