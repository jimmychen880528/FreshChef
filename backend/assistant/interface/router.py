"""POST /assistant/ask：全站助手。只查詢和帶路，不新增、修改、刪除任何資料。"""

from fastapi import APIRouter, Depends

from ...identity.api import authorized
from ...integrations.llm.client import LLMClient, get_llm_client
from ...kernel.clock import Clock, get_clock
from ...kernel.deps import Member
from ...kernel.envelope import ok
from ..application import answers
from ..application.picker import pick
from ..domain.routing import Route, plan
from ..infrastructure import help_file
from .schemas import AskInput

router = APIRouter(prefix="/api/v1")


@router.post("/assistant/ask", operation_id="post_assistant_ask")
def ask(body: AskInput, claims: Member, llm: LLMClient | None = Depends(get_llm_client),
        clock: Clock = Depends(get_clock)):
    """程式規則先判斷；認不出來、而且使用者同意（allow_ai）才請 LLM 選工具。資料由程式查、答案由程式寫。"""
    entries = help_file.load()
    found, by = plan(body.message, body.history, entries), "rule"  # 一句問兩件事時有兩段
    needs_consent = not found and llm is not None and not body.allow_ai
    if not found and body.allow_ai:
        with authorized(claims):  # 先確認登入仍有效才花 LLM 額度；等 LLM 時不佔用資料庫交易
            pass
        route = pick(llm, body.message, body.history)
        if route:
            found, by = [(route, body.message)], "ai"
    with authorized(claims) as (session, user, _):
        answers.read_only(session)
        reply = answers.join([answers.answer(session, user.id, route, said, clock.today(), entries)
                              for route, said in found or [(Route("unknown"), body.message)]])
    return ok({**reply, "answered_by": by, "needs_consent": needs_consent})
