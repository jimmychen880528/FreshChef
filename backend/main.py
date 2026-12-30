"""FastAPI 入口；全部 60 支原契約 API 已有實作，原 YAML 保留。"""
from contextlib import asynccontextmanager
import os
from starlette.middleware.cors import CORSMiddleware
from .kernel.settings import pages_origin
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException
import yaml
from .identity import api as identity_api
from .household import api as household_api
from .inventory import api as inventory_api
from .shopping import api as shopping_api
from .identity.router import router as auth_router
from .kernel.ratelimit import Limiter
from .identity.avatar import router as avatar_router
from .inventory.interface.router import router as ingredients_router
from .household.kitchenware import router as kitchenware_router
from .food_knowledge.interface.admin_router import router as food_categories_router
from .household.router import router as family_router
from .notifications.router import router as notifications_router
from .intake.interface.router import router as recognition_router
from .intake.infrastructure.m2_acl import build_service
from .recipes.interface.router import router as recipes_router
from .shopping.router import router as shopping_router
from .shopping.actions import router as shopping_actions_router
from .pricing.interface.router import router as prices_router
from .nutrition.router import router as nutrition_router
from .meal_planning.interface.router import router as meal_plan_router
from .assistant.interface.router import router as assistant_router
from .kernel.errors import APIError, DomainError
from .kernel.paths import REPO_ROOT
from .kernel.http_safety import ResponseSafetyMiddleware, security_headers
from .kernel.observability import Monitor, ObservabilityMiddleware
from .ops.router import router as ops_router, DatabaseProbe

ROOT=REPO_ROOT
CONTRACT=ROOT/"docs"/"FreshChef_API_V1.3.5.yaml"

def failure(status,code,message):
    return JSONResponse({"success":False,"error":{"code":code,"message":message}},status_code=status)

@asynccontextmanager
async def lifespan(app):
    if os.getenv("M6_WARM_CACHE") == "1" and os.getenv("M6_MARKET_CACHE"):
        from .pricing.infrastructure.price_cache import live_prices
        live_prices()
    yield


# Wiring between contexts lives here, the composition root: a new member gets empty family settings.
identity_api.on_member_registered(household_api.create_default_settings)
inventory_api.set_pending_shopping_counter(shopping_api.pending_count)


def create_app(*, m2_service=None):
    app=FastAPI(title="FreshChef AI｜Modern V1.3.5 RC1",version="1.3.5",lifespan=lifespan,
                description="60 項原契約操作程式碼已遷移；含管理者報價維護，實機驗收尚待執行。")
    app.add_middleware(ResponseSafetyMiddleware)
    app.state.monitor=Monitor()
    app.state.database_probe=DatabaseProbe()
    # 後加入的 middleware 位於外層，包含 request size 拒絕及所有 API 例外。
    app.add_middleware(ObservabilityMiddleware, monitor=app.state.monitor)
    app.state.limiter=Limiter()
    app.state.m2_food = build_service() if m2_service is None else m2_service
    app.include_router(ops_router)
    app.include_router(auth_router)
    app.include_router(avatar_router)
    app.include_router(recognition_router)
    app.include_router(ingredients_router)
    app.include_router(kitchenware_router)
    app.include_router(food_categories_router)
    app.include_router(family_router)
    app.include_router(notifications_router)
    app.include_router(recipes_router)
    app.include_router(shopping_router)
    app.include_router(shopping_actions_router)
    app.include_router(prices_router)
    app.include_router(nutrition_router)
    app.include_router(meal_plan_router)
    app.include_router(assistant_router)

    @app.exception_handler(APIError)
    async def api_error(request,exc):
        return failure(exc.status,exc.code,exc.message)

    @app.exception_handler(DomainError)
    async def domain_error(request,exc):
        return failure(exc.status,exc.code,exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation(request,exc):
        # 與原 API 契約一致，400 而非 FastAPI 預設 422；不回傳原始密碼。
        return failure(400,"VALIDATION_ERROR","輸入資料錯誤")

    @app.exception_handler(HTTPException)
    async def http_error(request,exc):
        return failure(exc.status_code,{404:"NOT_FOUND",405:"METHOD_NOT_ALLOWED",413:"FILE_TOO_LARGE"}.get(exc.status_code,"HTTP_ERROR"),"請求無法處理")

    @app.exception_handler(Exception)
    async def unexpected(request,exc):
        response = failure(500,"INTERNAL_ERROR","伺服器錯誤")
        response.headers.update(security_headers(request.url.path))
        request_id = getattr(request.state,"request_id",None)
        if request_id:
            response.headers["X-Request-ID"] = request_id
        return response

    @app.get("/openapi.yaml",include_in_schema=False)
    def original_contract():
        return FileResponse(CONTRACT,media_type="application/yaml")

    # Swagger 使用原 YAML 的已註冊子集，避免未遷移端點被誤認為能執行。
    generated_openapi=app.openapi
    def openapi():
        if app.openapi_schema:
            return app.openapi_schema
        spec=yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
        # FastAPI 版本可能使用巢狀 IncludedRouter；直接以原生成器的 paths 為準。
        implemented={(path.removeprefix("/api/v1"),method)
                     for path,methods in generated_openapi()["paths"].items()
                     if path.startswith("/api/v1/") for method in methods}
        spec["paths"]={p:{m:op for m,op in methods.items() if (p,m) in implemented}
                       for p,methods in spec["paths"].items() if any((p,m) in implemented for m in methods)}
        spec["info"]["description"]="Modern V1.3.5 RC1：保留原 60 項契約及原始 YAML（/openapi.yaml）。營運端點不納入原契約；驗收範圍見本批文件。"
        # 保留原始 OpenAPI 檔的發布指紋，只在目前的 Swagger 合併 API-021 更新。
        if "/ingredients/recognize" in spec["paths"]:
            m2_contract = yaml.safe_load((CONTRACT.parent / "W2_M2_API.yaml").read_text(encoding="utf-8"))
            spec["paths"]["/ingredients/recognize"]["post"] = m2_contract["operation"]
            category_operation = spec["paths"]["/ingredients/categories"]["get"]
            category_operation.setdefault("parameters", []).append({
                "name": "scope", "in": "query", "description": "recognition 只回傳五種辨識入庫分類",
                "schema": {"type": "string", "enum": ["all", "recognition"], "default": "all"},
            })
            spec["components"]["schemas"].update(m2_contract["schemas"])
        if ("/ingredients/photo-intake","post") in implemented:
            contract=yaml.safe_load((CONTRACT.parent / "W2_PHOTO_INTAKE_API.yaml").read_text(encoding="utf-8"))
            spec["paths"]["/ingredients/photo-intake"]={"post":contract["operation"]}
            schemas=spec["components"]["schemas"]
            schemas.update(contract["schemas"])
            estimate_request=schemas["ExpiryEstimate"]
            estimate_request["required"].remove("storage")
            estimate_request["properties"]["storage"]["nullable"]=True
            estimate_request["properties"]["shelf_life"]={"type":"string","maxLength":40,"nullable":True}
            schemas["ExpiryResult"]["properties"]["recommended_storage"]={
                "type":"string","enum":["room_temperature","refrigerated","frozen",None],"nullable":True,
            }
            for model in ("Ingredient","IngredientCreate","IngredientUpdate"):
                schemas[model]["properties"]["shelf_life"]={"type":"string","maxLength":40,"nullable":True}
            schemas["Ingredient"]["properties"]["review_pending"]={"type":"boolean","default":False}
            schemas["IngredientUpdate"]["properties"]["review_pending"]={"type":"boolean","enum":[False]}
        spec["servers"]=[{"url":"/api/v1"}]
        app.openapi_schema=spec
        return spec
    app.openapi=openapi
    return app

app=create_app()
if origin := pages_origin():
    app.add_middleware(CORSMiddleware, allow_origins=[origin], allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"], expose_headers=["X-Request-ID"])
