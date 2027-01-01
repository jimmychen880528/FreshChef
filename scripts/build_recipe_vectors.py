"""產生 RECIPE_IDEAS=vector 用的食譜向量檔（instance/recipe_vectors/，不進 git）。

  uv run python scripts/build_recipe_vectors.py --check   # 只檢查：幾道沒有向量、幾筆已經用不到；不需要模型
  uv run python scripts/build_recipe_vectors.py           # 只補算新增或改過的食譜（要先 uv sync --extra vector、下載模型）

- 讀網站用的 recipe_catalog。資料庫一定要用環境變數 POSTGRES_HOST、POSTGRES_PORT、POSTGRES_DB、POSTGRES_USER、POSTGRES_PASSWORD
  指定，不用 .env 的預設（那是開發資料庫）。
- 設定照學校的實驗：BAAI/bge-m3、CPU、max_seq_length=640、向量正規化；文字「菜名。食材：A、B、C。做法：步驟全部接起來」。
- 整批重算約要幾十分鐘、3～4 GB 記憶體；batch 調小可以少用記憶體。
"""

from __future__ import annotations
import argparse, os, sys, time
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

NEEDED = ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
MISSING_ENV = [k for k in NEEDED if not os.environ.get(k)]  # 在載入 backend（會讀 .env）之前看

from backend.recipes.infrastructure.dish_finder import (  # noqa: E402
    VectorStore,
    model_source,
    open_model,
    recipe_text,
    text_hash,
    vector_dir,
)


def unique_texts(rows) -> dict[str, str]:
    """文字的 sha1 → 文字；文字完全相同的食譜共用一個向量。"""
    return {text_hash(r): recipe_text(r) for r in rows}


def plan(rows, store: VectorStore | None):
    """(全部的 sha1, 要算的 sha1, 用不到的 sha1)。"""
    texts = unique_texts(rows)
    have = set(store.hashes) if store else set()
    return list(texts), [h for h in texts if h not in have], sorted(have - set(texts))


def build(rows, store: VectorStore | None, encode_many, batch=8, say=print, limit=None) -> VectorStore:
    """沿用舊檔裡還用得到的向量，只算缺的；用不到的丟掉。encode_many(文字清單) → 正規化後的向量清單。
    limit：這次最多算幾道（分批產生，每批都存檔；還沒算的下次再補）。"""
    texts = unique_texts(rows)
    hashes, todo, _ = plan(rows, store)
    todo = todo[:limit] if limit is not None else todo
    new = {}
    for start in range(0, len(todo), batch):
        part = todo[start : start + batch]
        for h, vec in zip(part, encode_many([texts[h] for h in part])):
            new[h] = [float(x) for x in vec]
        say(f"  {min(start + batch, len(todo))}／{len(todo)}")
    dim = store.dim if store else len(next(iter(new.values()), []))
    hashes = [h for h in hashes if h in new or (store and h in store.index)]
    data = array("f")
    for h in hashes:
        vec = new[h] if h in new else store.row(store.index[h])
        if len(vec) != dim:
            raise ValueError("向量長度不一致")
        data.extend(vec)
    return VectorStore(hashes, data, dim)


def read_store(folder: Path) -> VectorStore | None:
    try:
        return VectorStore.load(folder)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"舊的向量檔不能用，全部重算：{e}")
        return None


def bge_encode_many(batch):
    source = model_source()
    if source is None:
        sys.exit("本機沒有模型 BAAI/bge-m3，請先下載（要先得到使用者同意，約 2.2 GB）")
    from sentence_transformers import SentenceTransformer

    model = open_model(source, SentenceTransformer)
    return lambda texts: model.encode(texts, batch_size=batch, normalize_embeddings=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--check", action="store_true", help="只檢查，不算向量")
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--limit", type=int, help="這次最多算幾道（分批跑；每批都存檔，下次接著補）")
    args = p.parse_args(argv)
    if MISSING_ENV:
        sys.exit(f"請用環境變數指定資料庫，不讀 .env 的預設：{'、'.join(MISSING_ENV)}")
    from backend.kernel.db import transaction
    from backend.recipes.application.candidates import catalog_rows

    with transaction() as s:
        rows = catalog_rows(s)
    folder = vector_dir()
    store = read_store(folder)
    hashes, todo, extra = plan(rows, store)
    print(
        f"食譜 {len(rows)} 道（文字不同的 {len(hashes)} 種）；沒有向量 {len(todo)}；用不到 {len(extra)}；位置 {folder}"
    )
    if args.check:
        return 1 if todo or extra else 0
    if not todo and not extra:
        print("向量檔已經是最新的。")
        return 0
    started = time.perf_counter()
    build(rows, store, bge_encode_many(args.batch), args.batch, limit=args.limit).save(folder)
    left = len(todo) - (args.limit if args.limit is not None else len(todo))
    print(
        f"這次花 {time.perf_counter() - started:.0f} 秒；"
        + (f"還有 {left} 道沒算，請再跑一次。" if left > 0 else "完成。")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
