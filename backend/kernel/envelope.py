"""Uniform success envelope for API responses: {"success": true, "data": ...}."""


def ok(data):
    return {"success":True,"data":data}


def message(text="操作成功"):
    return ok({"message":text})


def utc(value):
    return value.isoformat().replace("+00:00","Z") if value else None
