from fastapi.testclient import TestClient

import main
import settings
from tests.testdb import test_db

with test_db(), TestClient(main.app, headers={"Authorization": f"Dev {settings.DEV_STUDENT_ID}"}) as client:
    # 1. A unit is stored under one spelling of its code
    created = client.post("/units", json={"id": "  csc   2101 ", "name": " Data Structures "})
    assert created.status_code == 201 and created.json() == {"id": "CSC 2101", "name": "Data Structures"}
    assert client.post("/units", json={"id": "CSC 2101", "name": "Again"}).status_code == 409

    # 2. Bad input is refused
    assert client.post("/units", json={"id": " ", "name": "x"}).status_code == 400
    assert client.post("/units", json={"id": "X" * 21, "name": "x"}).status_code == 400
    assert client.post("/units", json={"id": "MAT 1101", "name": ""}).status_code == 400
    assert client.post("/units", json={"name": "no code"}).status_code == 422

    # 3. Listed in code order
    client.post("/units", json={"id": "BIO 1001", "name": "Biology"})
    assert [u["id"] for u in client.get("/units").json()] == ["BIO 1001", "CSC 2101"]
print("ok")
