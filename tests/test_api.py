"""安裝完整依賴後執行；不需要 PostgreSQL。"""
import pytest
from fastapi.testclient import TestClient
from backend.main import create_app

@pytest.fixture
def client():
    return TestClient(create_app())

def test_openapi(client):
    spec=client.get("/openapi.json").json()
    assert len([o for methods in spec["paths"].values() for o in methods.values() if isinstance(o,dict) and "operationId" in o])==61
    assert spec["paths"]["/ingredients/photo-intake"]["post"]["operationId"]=="post_ingredients_photo_intake"
    assert client.get("/openapi.yaml").status_code==200

@pytest.mark.parametrize("method,path",[
    ("POST","/auth/logout"),("GET","/users/me"),("PATCH","/users/me"),
    ("POST","/users/me/avatar"),("PATCH","/users/me/password"),
    ("POST","/admin/logout"),("GET","/admin/members"),("GET","/admin/logs"),
    ("GET","/dashboard"),("GET","/ingredients"),("POST","/ingredients"),("GET","/ingredients/1"),
    ("PATCH","/ingredients/1"),("DELETE","/ingredients/1"),("POST","/ingredients/1/consume"),
    ("GET","/ingredients/expiring"),("GET","/ingredients/categories"),("GET","/ingredients/catalog"),
    ("POST","/ingredients/estimate-expiry"),("GET","/kitchenware"),("PUT","/kitchenware/1/ownership"),
    ("GET","/admin/categories"),("POST","/admin/categories"),("PATCH","/admin/categories/1"),("DELETE","/admin/categories/1"),
    ("GET","/family/members"),("POST","/family/members"),("PATCH","/family/members/1"),("DELETE","/family/members/1"),
    ("GET","/family/settings"),("PUT","/family/settings"),("GET","/notifications"),("PATCH","/notifications/1"),("POST","/notifications/read-all"),
    ("POST","/ingredients/recognize"),("POST","/ingredients/photo-intake"),("POST","/recipes/recommendations"),("GET","/recipes/1"),("POST","/recipes/1/complete"),("GET","/recipes/history"),
    ("GET","/shopping/items"),("POST","/shopping/items"),("PATCH","/shopping/items/1"),("DELETE","/shopping/items/1"),("POST","/shopping/from-recipe"),
    ("GET","/nutrition?q=雞蛋"),("POST","/meal-plans"),("GET","/meal-plans/1"),("POST","/meal-plans/1/shopping"),
    ("GET","/admin/price-offers"),("PUT","/admin/price-offers"),
    ("GET","/admin/tools"),("POST","/admin/tools"),("PATCH","/admin/tools/1"),("DELETE","/admin/tools/1")
])
def test_no_token(client,method,path):
    response=client.request(method,"/api/v1"+path)
    assert response.status_code==401
    assert response.json()["error"]["code"]=="UNAUTHORIZED"

def test_invalid_registration(client):
    response=client.post("/api/v1/auth/register",json={"email":"bad","password":"p","display_name":"x"})
    assert response.status_code==400
    assert response.json()=={"success":False,"error":{"code":"VALIDATION_ERROR","message":"輸入資料錯誤"}}

def test_unmigrated_not_fake(client):
    assert client.get("/api/v1/nonexistent").status_code==404


def test_public_prices_validation(client):
    assert client.get("/api/v1/shopping/prices?keyword=").status_code==400
    assert client.get("/api/v1/shopping/prices?store=invalid").status_code==400
    assert client.get("/openapi.json").json()["paths"]["/shopping/prices"]["get"]["security"]==[]
