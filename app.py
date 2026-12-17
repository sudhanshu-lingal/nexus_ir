import collections, json, logging, math, os, re, sqlite3, time, uuid
from typing import Literal
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

STATES = ["PROPOSED", "REVIEWED", "APPROVED", "SIMULATED", "VERIFIED"]
BANK = "nexus-ir"
app = FastAPI(title="NEXUS IR")

def q(sql, *a):
    c = sqlite3.connect(os.getenv("DB_PATH", "nexus.db"))
    try:
        with c:
            c.execute("create table if not exists inc(key text primary key, d text)")
            return c.execute(sql, a).fetchall()
    finally:
        c.close()

def items(): return [json.loads(r[0]) for r in q("select d from inc order by rowid")]
def save(x): q("insert or replace into inc values(?,?)", x["key"], json.dumps(x))
def get(k):
    for x in items():
        if x["key"] == k: return x
    raise HTTPException(404, "Incident not found")

def hindsight(method, **kw):
    """Returns None if Hindsight is not configured or fails; local search still works."""
    url = os.getenv("HINDSIGHT_URL")
    if not url: return None
    try:
        from hindsight_client import Hindsight
        h = Hindsight(base_url=url, api_key=os.getenv("HINDSIGHT_API_KEY") or None, timeout=30)
        return getattr(h, method)(bank_id=BANK, **kw)
    except Exception as e:
        logging.warning("Hindsight %s failed: %s", method, e)

def remember(x):
    body = "\n".join(f"{k}: {x.get(k)}" for k in ("title","service","symptoms","root_cause","resolution","worked","lessons"))
    return hindsight("retain", content=body, document_id=x["key"]) is not None

def words(x): return collections.Counter(re.findall(r"[a-z0-9]{3,}", f'{x["title"]} {x["service"]} {x["symptoms"]}'.lower()))

def search(x):
    mem = [m for m in items() if m["status"] == "resolved" and m["key"] != x["key"]]
    docs = [words(m) for m in mem]
    idf = lambda w: math.log((1 + len(docs)) / (1 + sum(w in d for d in docs))) + 1
    vec = lambda d: {w: n * idf(w) for w, n in d.items()}
    norm = lambda v: math.sqrt(sum(n * n for n in v.values())) or 1
    a = vec(words(x))
    r = hindsight("recall", query=f'{x["title"]}. {x["symptoms"]}')
    recalled = {i.document_id for i in r.results} if r else set()
    out = []
    for m, d in zip(mem, docs):
        b = vec(d)
        score = sum(a[w] * b.get(w, 0) for w in a) / norm(a) / norm(b)
        if score > 0.1 or m["key"] in recalled:
            out.append({**m, "score": round(score, 2), "shared": sorted(set(a) & set(b)), "hindsight": m["key"] in recalled})
    return sorted(out, key=lambda m: (m["hindsight"], m["score"]), reverse=True)[:4]

class New(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    service: str = Field(min_length=2, max_length=60)
    severity: Literal["low", "medium", "high", "critical"]
    symptoms: str = Field(min_length=3, max_length=2000)

class Resolve(BaseModel):
    root_cause: str = Field(min_length=3, max_length=1000)
    resolution: str = Field(min_length=3, max_length=2000)
    lessons: str = Field("", max_length=2000)
    worked: bool

@app.post("/api/demo/reset")
def reset():
    q("delete from inc")
    for s in json.load(open("data.json")):
        x = {**s, "status": "resolved", "state": "VERIFIED"}
        save(x); remember(x)
    return {"ok": True}

if not items(): reset()

@app.get("/")
def home(): return FileResponse("static/index.html")
@app.get("/api/health")
def health(): return {"ok": True, "hindsight_configured": bool(os.getenv("HINDSIGHT_URL"))}
@app.get("/api/incidents")
def incidents(): return items()[::-1]

@app.get("/api/dashboard")
def dashboard():
    all_ = items(); done = [x for x in all_ if x["status"] == "resolved"]
    return {"active": len(all_) - len(done), "resolved": len(done),
            "critical_active": sum(x["severity"] == "critical" and x["status"] == "open" for x in all_),
            "mean_minutes_to_resolve": round(sum(x["minutes"] for x in done) / len(done)) if done else 0}

@app.post("/api/incidents", status_code=201)
def create(n: New):
    x = {**n.model_dump(), "key": uuid.uuid4().hex[:8], "status": "open", "state": "PROPOSED", "created": time.time()}
    save(x); return x

@app.post("/api/incidents/{k}/investigate")
def investigate(k: str):
    m = search(get(k))
    best = next((i for i in m if i["worked"]), None)
    return {"matches": m,
            "hypothesis": best["root_cause"] if best else None,
            "plan": best["resolution"] if best else "No proven resolution in memory. Investigate manually.",
            "evidence": f'Worked for "{best["title"]}"' if best else "None",
            "unknowns": "Root cause is unconfirmed. Check logs, recent deploys and dependencies."}

@app.post("/api/incidents/{k}/advance")
def advance(k: str):
    x = get(k)
    if x["status"] != "open" or x["state"] == "VERIFIED": raise HTTPException(409, "Nothing to advance")
    x["state"] = STATES[STATES.index(x["state"]) + 1]
    save(x); return x

@app.post("/api/incidents/{k}/resolve")
def resolve(k: str, r: Resolve):
    x = get(k)
    if x["status"] != "open" or x["state"] != "VERIFIED": raise HTTPException(409, "Verify the action first")
    x.update(r.model_dump(), status="resolved", minutes=round((time.time() - x["created"]) / 60))
    save(x)
    return {**x, "sent_to_hindsight": remember(x)}
