"""Shared FastAPI dependency types and query validators used across routers."""
from typing import Annotated
from fastapi import Depends, Path, Query
from .security import Claims, invalid, require

Member=Annotated[Claims,Depends(require("user"))]
Admin=Annotated[Claims,Depends(require("admin"))]
Ident=Annotated[int,Path(ge=1,lt=2**63)]
QueryID=Annotated[int|None,Query(ge=1,lt=2**63)]


def days_value(days:int=Query(3)):
    if days not in (1,3,5): invalid("days 僅接受 1、3、5")
    return days


def bool_query(value):
    if value not in ("true","false"): invalid("布林查詢參數僅接受 true、false")
    return value=="true"
