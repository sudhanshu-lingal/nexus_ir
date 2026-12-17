import os, tempfile
os.environ["DB_PATH"] = tempfile.mktemp(); os.environ.pop("HINDSIGHT_URL", None)
from fastapi.testclient import TestClient
from app import app
c = TestClient(app)
N = {"title": "Zebra cache stampede", "service": "catalog", "severity": "high", "symptoms": "zebra cache misses surge"}
FIX = {"root_cause": "Expired keys", "resolution": "Stagger expiry", "worked": True}

def test_learning_loop():
    k = c.post("/api/incidents", json=N).json()["key"]
    assert c.post(f"/api/incidents/{k}/resolve", json=FIX).status_code == 409
    for _ in range(4): c.post(f"/api/incidents/{k}/advance")
    assert c.post(f"/api/incidents/{k}/resolve", json=FIX).status_code == 200
    k2 = c.post("/api/incidents", json=N).json()["key"]
    r = c.post(f"/api/incidents/{k2}/investigate").json()
    assert r["hypothesis"] == "Expired keys"
    assert c.get("/").status_code == 200
