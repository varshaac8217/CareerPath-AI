import os, json, sqlite3, hashlib, secrets, requests
from typing import List
from fastapi import FastAPI, HTTPException, Header
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

DB = "careerpath.db"
def _load_env():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8-sig"):
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
_load_env()
KEY = os.getenv("GEMINI_API_KEY")
print("Gemini key loaded" if KEY else "WARNING: GEMINI_API_KEY not set")
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
app = FastAPI(title="CareerPath AI")

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

with db() as c:
    c.executescript("""
    create table if not exists users(id integer primary key, name, email unique, pw, token,
      education default '', year default '', interests default '', goal default '', hours int default 8, weeks int default 12,
      skills text default '[]', scores text default '{}', quiz text default '[]', role text);
    create table if not exists tasks(id integer primary key, user_id int, weeks, focus, activity, milestone, done int default 0);""")

ROLES = {
 "AI/ML Engineer": {"kw": ["ai", "ml", "machine learning", "math", "deep learning", "neural"], "skills": ["Python", "Statistics", "Linear Algebra", "Data Analysis", "Machine Learning", "Deep Learning", "Git"]},
 "Data Scientist": {"kw": ["data", "analytics", "statistics", "visualization", "ai"], "skills": ["Python", "SQL", "Statistics", "Data Analysis", "Data Visualization", "Machine Learning", "Git"]},
 "Full Stack Developer": {"kw": ["web", "frontend", "backend", "ui", "javascript", "react"], "skills": ["HTML", "CSS", "JavaScript", "React", "Backend Development", "APIs", "Databases", "Git"]},
 "Backend Developer": {"kw": ["backend", "api", "server", "database", "system"], "skills": ["Python", "APIs", "Databases", "SQL", "Backend Development", "Git", "Docker"]},
 "Cloud/DevOps Engineer": {"kw": ["cloud", "devops", "linux", "infrastructure", "automation"], "skills": ["Linux", "Git", "Docker", "Cloud Basics", "CI/CD", "Networking", "Python"]},
 "Cybersecurity Analyst": {"kw": ["security", "hacking", "network", "cyber", "privacy"], "skills": ["Networking", "Linux", "Security Fundamentals", "Python", "Cryptography", "Git"]},
}

BANK = {
 "python": [("Which keyword defines a function in Python?", ["func", "def", "lambda only", "function"], 1), ("What does len([1,2,3]) return?", ["2", "3", "4", "Error"], 1)],
 "javascript": [("Which keyword declares a block-scoped variable?", ["var", "let", "dim", "int"], 1), ("What does '===' check?", ["Value only", "Type only", "Value and type", "Reference only"], 2)],
 "html": [("Which tag creates a hyperlink?", ["<a>", "<link>", "<href>", "<url>"], 0), ("Which tag holds the page title shown in the browser tab?", ["<h1>", "<title>", "<head>", "<meta>"], 1)],
 "css": [("Which property changes text colour?", ["font-color", "text-style", "color", "fg"], 2), ("Which layout model is one-dimensional?", ["Grid", "Flexbox", "Table", "Float"], 1)],
 "sql": [("Which clause filters rows?", ["ORDER BY", "WHERE", "GROUP", "LIMIT"], 1), ("Which statement adds rows?", ["INSERT", "ADD", "PUT", "APPEND"], 0)],
 "git": [("Which command saves staged changes?", ["git push", "git commit", "git add", "git save"], 1), ("Which command copies a remote repo?", ["git copy", "git fork", "git clone", "git pull"], 2)],
 "statistics": [("The median is the...", ["Average", "Middle value", "Most frequent", "Range"], 1)],
 "machine learning": [("Overfitting means the model...", ["Is too simple", "Memorises training data", "Has no data", "Trains too fast"], 1)],
}

def ask(prompt, fallback):
    if not KEY:
        return fallback
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={KEY}",
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}}, timeout=45)
        return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    except Exception as e:
        print("LLM fallback:", e)
        return fallback

def hpw(p, s): return hashlib.pbkdf2_hmac("sha256", p.encode(), s.encode(), 50000).hex()

def me(tok):
    with db() as c:
        u = c.execute("select * from users where token=?", (tok,)).fetchone()
    if not u: raise HTTPException(401, "Please log in again")
    return u

def profile_text(u):
    return (f"Education: {u['education']} {u['year']}; Interests: {u['interests']}; Goal: {u['goal'] or 'not sure'}; "
            f"Skills: {', '.join(json.loads(u['skills']))}; Quiz scores: {u['scores']}; {u['hours']} h/week for {u['weeks']} weeks")

def analyze(u, role):
    req = ROLES[role]["skills"]
    have = [s.lower() for s in json.loads(u["skills"])]
    sc = {k.lower(): v for k, v in json.loads(u["scores"]).items()}
    strong, weak, missing = [], [], []
    for s in req:
        k = s.lower()
        m = [x for x in have if x == k or (len(x) > 2 and (k in x or x in k))]
        if not m: missing.append(s)
        else: (strong if max(sc.get(x, 60) for x in m) >= 60 else weak).append(s)
    ready = round((len(strong) + .5 * len(weak)) / len(req) * 100)
    return {"role": role, "strong": strong, "weak": weak, "missing": missing, "readiness": ready}

class Reg(BaseModel): name: str; email: str; password: str
class Login(BaseModel): email: str; password: str
class Profile(BaseModel):
    education: str; year: str = ""; interests: str = ""; goal: str = ""; hours: int = 8; weeks: int = 12; skills: List[str] = []
class Answers(BaseModel): answers: List[int]
class Role(BaseModel): role: str
class Done(BaseModel): done: bool

@app.post("/api/register")
def register(b: Reg):
    t = secrets.token_hex(16); s = secrets.token_hex(8)
    try:
        with db() as c: c.execute("insert into users(name,email,pw,token) values(?,?,?,?)", (b.name, b.email.lower(), s + "$" + hpw(b.password, s), t))
    except sqlite3.IntegrityError: raise HTTPException(400, "Email already registered")
    return {"token": t, "name": b.name}

@app.post("/api/login")
def login(b: Login):
    with db() as c:
        u = c.execute("select * from users where email=?", (b.email.lower(),)).fetchone()
        if not u or u["pw"].split("$")[1] != hpw(b.password, u["pw"].split("$")[0]): raise HTTPException(401, "Wrong email or password")
        t = secrets.token_hex(16); c.execute("update users set token=? where id=?", (t, u["id"]))
    return {"token": t, "name": u["name"]}

@app.post("/api/profile")
def save_profile(b: Profile, x_token: str = Header("")):
    u = me(x_token)
    with db() as c:
        c.execute("update users set education=?,year=?,interests=?,goal=?,hours=?,weeks=?,skills=? where id=?",
                  (b.education, b.year, b.interests, b.goal, b.hours, b.weeks, json.dumps([s.strip() for s in b.skills if s.strip()]), u["id"]))
    return {"ok": True}

@app.get("/api/me")
def get_me(x_token: str = Header("")):
    u = me(x_token)
    return {k: u[k] for k in ["name", "education", "year", "interests", "goal", "hours", "weeks", "role"]} | {"skills": json.loads(u["skills"]), "scores": json.loads(u["scores"])}

@app.get("/api/assessment")
def assessment(x_token: str = Header("")):
    u = me(x_token); skills = json.loads(u["skills"])[:4]
    fb = [{"skill": s, "q": q, "options": o, "answer": a} for s in skills for (q, o, a) in BANK.get(s.lower(), [])]
    prompt = (f"Write 3 multiple-choice questions (4 options each) per skill for a {u['year']} student, beginner-to-intermediate, for skills: {skills}. "
              'Return JSON {"questions":[{"skill":"","q":"","options":["","","",""],"answer":0}]} where answer is the index of the correct option.')
    qs = ask(prompt, {"questions": fb}).get("questions") or fb
    qs = [q for q in qs if isinstance(q.get("options"), list) and isinstance(q.get("answer"), int) and q["answer"] < len(q["options"])]
    with db() as c: c.execute("update users set quiz=? where id=?", (json.dumps(qs), u["id"]))
    return {"questions": [{"skill": q["skill"], "q": q["q"], "options": q["options"]} for q in qs]}

@app.post("/api/assessment")
def submit(b: Answers, x_token: str = Header("")):
    u = me(x_token); qs = json.loads(u["quiz"]); tot, ok = {}, {}
    for q, a in zip(qs, b.answers):
        tot[q["skill"]] = tot.get(q["skill"], 0) + 1; ok[q["skill"]] = ok.get(q["skill"], 0) + (a == q["answer"])
    scores = {s: round(ok[s] / tot[s] * 100) for s in tot}
    with db() as c: c.execute("update users set scores=? where id=?", (json.dumps(scores), u["id"]))
    return {"scores": scores}

@app.post("/api/careers")
def careers(x_token: str = Header("")):
    u = me(x_token); txt = (u["interests"] + " " + u["goal"] + " " + u["skills"]).lower()
    rank = sorted(ROLES, key=lambda r: -sum(k in txt for k in ROLES[r]["kw"]))[:3]
    fb = [{"role": r, "fit": 85 - i * 10, "why": f"Matches your interests and skills in {', '.join(ROLES[r]['skills'][:3])}.",
           "next_step": f"Try an intro module on {ROLES[r]['skills'][0]} and build one small project.", "skills": ROLES[r]["skills"][:4]} for i, r in enumerate(rank)]
    prompt = (f"You are a tech career counsellor. Student profile: {profile_text(u)}. Pick the 3 best roles ONLY from {list(ROLES)}. "
              'Return JSON {"careers":[{"role":"","fit":0-100,"why":"1-2 sentences tied to the profile","next_step":"","skills":["4 key skills"]}]}')
    cs = [c for c in ask(prompt, {"careers": fb}).get("careers", []) if c.get("role") in ROLES] or fb
    return {"careers": cs}

@app.post("/api/select-role")
def select_role(b: Role, x_token: str = Header("")):
    u = me(x_token)
    if b.role not in ROLES: raise HTTPException(400, "Unknown role")
    with db() as c: c.execute("update users set role=? where id=?", (b.role, u["id"]))
    a = analyze(u, b.role)
    fb = {"summary": f"For {b.role} you are strong in {', '.join(a['strong']) or 'no required skills yet'}. Priority gaps: {', '.join(a['missing'] + a['weak']) or 'none'}."}
    prompt = (f"Student: {profile_text(u)}. Target role: {b.role}. Strong: {a['strong']}; weak: {a['weak']}; missing: {a['missing']}. "
              'Write a 3-sentence personalised skill-gap summary and the single most important next step. Return JSON {"summary":""}')
    a["summary"] = ask(prompt, fb).get("summary", fb["summary"])
    return a

@app.post("/api/roadmap")
def roadmap(x_token: str = Header("")):
    u = me(x_token)
    if not u["role"]: raise HTTPException(400, "Choose a target role first")
    a = analyze(u, u["role"]); n = u["weeks"]
    with db() as c: done = [r["focus"] for r in c.execute("select focus from tasks where user_id=? and done=1", (u["id"],))]
    todo = [s for s in a["missing"] + a["weak"] if s not in done]
    phases = todo + [f"Capstone project ({u['role']})"]; per = max(1, n // len(phases)); w = 1; fb = []
    for i, p in enumerate(phases):
        if w > n: break
        e = n if i == len(phases) - 1 else min(n, w + per - 1)
        cap = p.startswith("Capstone")
        fb.append({"weeks": f"Weeks {w}-{e}", "focus": p,
                   "activity": "Build and document an end-to-end project" if cap else f"Learn {p} basics (~{u['hours']} h/week) and practise with small exercises",
                   "milestone": "Project published on GitHub" if cap else f"Complete a mini task using {p}"}); w = e + 1
    prompt = (f"Create a personalised learning roadmap. Student: {profile_text(u)}. Target role: {u['role']}. Skills to learn (priority order): {todo}. "
              f"Already completed: {done}. Use exactly {n} weeks, {u['hours']} hours/week, ending with a capstone project. "
              'Return JSON {"roadmap":[{"weeks":"Weeks 1-3","focus":"","activity":"concrete tasks","milestone":""}]}')
    rm = [r for r in ask(prompt, {"roadmap": fb}).get("roadmap", []) if all(k in r for k in ("weeks", "focus", "activity", "milestone"))] or fb
    with db() as c:
        c.execute("delete from tasks where user_id=? and done=0", (u["id"],))
        c.executemany("insert into tasks(user_id,weeks,focus,activity,milestone) values(?,?,?,?,?)", [(u["id"], r["weeks"], r["focus"], r["activity"], r["milestone"]) for r in rm])
    return {"ok": True}

@app.get("/api/dashboard")
def dashboard(x_token: str = Header("")):
    u = me(x_token)
    with db() as c: ts = [dict(r) for r in c.execute("select * from tasks where user_id=? order by id", (u["id"],))]
    a = analyze(u, u["role"]) if u["role"] else None
    pct = round(sum(t["done"] for t in ts) / len(ts) * 100) if ts else 0
    return {"name": u["name"], "role": u["role"], "tasks": ts, "progress": pct, "scores": json.loads(u["scores"]), "analysis": a}

@app.post("/api/task/{tid}")
def toggle(tid: int, b: Done, x_token: str = Header("")):
    u = me(x_token)
    with db() as c: c.execute("update tasks set done=? where id=? and user_id=?", (int(b.done), tid, u["id"]))
    return {"ok": True}

@app.get("/api/extras/{kind}")
def extras(kind: str, x_token: str = Header("")):
    u = me(x_token)
    if not u["role"] or kind not in ("projects", "interview"): raise HTTPException(400, "Choose a role first")
    a = analyze(u, u["role"]); gaps = a["missing"] + a["weak"] or ROLES[u["role"]]["skills"][:2]
    if kind == "projects":
        fb = [{"title": f"{g} mini project", "desc": f"A small portfolio project that applies {g} for {u['role']} work.", "skills": [g]} for g in gaps[:3]]
        p = f'Suggest 3 portfolio projects for a student targeting {u["role"]}. Profile: {profile_text(u)}. Gaps: {gaps}. Return JSON {{"items":[{{"title":"","desc":"","skills":[""]}}]}}'
    else:
        fb = [{"title": f"Explain {g} in your own words", "desc": "Practise a clear 2-minute answer with one example.", "skills": [g]} for g in gaps[:4]]
        p = f'Give 5 interview questions (with a one-line hint each) for a junior {u["role"]}, focused on: {gaps}. Return JSON {{"items":[{{"title":"question","desc":"hint","skills":[""]}}]}}'
    return {"items": ask(p, {"items": fb}).get("items") or fb}


import datetime, xml.etree.ElementTree as ET
with db() as c: c.execute("create table if not exists daily(user_id int, day text, data text, primary key(user_id,day))")

def ask_text(prompt, fallback):
    if not KEY: return fallback
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={KEY}",
            json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=45)
        return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as e:
        print("LLM fallback:", e); return fallback

def fetch_news(topic):
    items = []
    for q in (topic, "new AI model"):
        try:
            r = requests.get("https://hn.algolia.com/api/v1/search_by_date", params={"query": q, "tags": "story", "hitsPerPage": 8}, timeout=10)
            for h in r.json().get("hits", []):
                if h.get("title"): items.append({"title": h["title"], "url": h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}", "src": "Hacker News"})
        except Exception as e: print("HN:", e)
    try:
        root = ET.fromstring(requests.get("https://huggingface.co/blog/feed.xml", timeout=10).content)
        for e in list(root.iter("item"))[:5]:
            items.append({"title": e.findtext("title"), "url": e.findtext("link"), "src": "Hugging Face"})
        ns = "{http://www.w3.org/2005/Atom}"
        for e in list(root.iter(ns + "entry"))[:5]:
            l = e.find(ns + "link")
            items.append({"title": e.findtext(ns + "title"), "url": l.get("href") if l is not None else "", "src": "Hugging Face"})
    except Exception as e: print("HF:", e)
    seen, out = set(), []
    for i in items:
        if i["title"] and i["title"] not in seen: seen.add(i["title"]); out.append(i)
    return out[:20]

def next_task(u):
    with db() as c: return c.execute("select * from tasks where user_id=? and done=0 order by id limit 1", (u["id"],)).fetchone()

@app.get("/api/daily")
def daily(refresh: int = 0, x_token: str = Header("")):
    u = me(x_token); day = datetime.date.today().isoformat()
    with db() as c: row = c.execute("select data from daily where user_id=? and day=?", (u["id"], day)).fetchone()
    if row and not refresh: return json.loads(row["data"])
    topic = u["role"] or (u["interests"].split(",")[0] if u["interests"] else "") or "AI"
    raw = fetch_news(topic); t = next_task(u)
    tip = (f"Today: spend about {max(1, round(u['hours'] / 5))} hour on {t['focus']}. {t['activity']}." if t
           else "Today: pick one small project idea, outline it, and start the first step.")
    fb = {"tip": tip, "items": [{"title": i["title"], "url": i["url"], "why": f"Fresh from {i['src']} and related to {topic}.", "action": "Skim it for 10 minutes and note one idea you could use."} for i in raw[:5]]}
    if raw:
        prompt = (f"You curate a daily tech briefing for a student. Profile: {profile_text(u)}. Target role: {u['role'] or 'undecided'}. Pending task: {t['focus'] if t else 'none'}. "
                  f"Today is {day}. From these items choose the 5 most useful (new AI tools, models, releases, skills) and ignore anything irrelevant: {json.dumps(raw)}. "
                  'Return JSON {"tip":"one personalised suggestion for today","items":[{"title":"","url":"copy from input","why":"why it matters for this student","action":"one concrete thing to do today"}]}')
        data = ask(prompt, fb)
        good = [i for i in data.get("items", []) if i.get("title") and str(i.get("url", "")).startswith("http")]
        fb = {"tip": data.get("tip") or tip, "items": good or fb["items"]}
    fb["day"] = day
    with db() as c: c.execute("insert or replace into daily values(?,?,?)", (u["id"], day, json.dumps(fb)))
    return fb

class Chat(BaseModel): message: str; lang: str = "en-IN"; history: List[str] = []

@app.post("/api/chat")
def chat(b: Chat, x_token: str = Header("")):
    u = me(x_token); t = next_task(u); hist = " | ".join(b.history[-6:])
    q = b.message.lower(); role = u["role"] or "your target role"
    step = f"Your next step is {t['focus']}: {t['activity']}." if t else "Choose a target career and generate your roadmap first."
    if any(k in q for k in ("interview", "question")): fb = f"For {role} interviews, open the Interview prep button on the Progress tab, practise a two-minute answer for each skill gap, and build one project you can explain. " + step
    elif any(k in q for k in ("project", "portfolio")): fb = "Open Project ideas on the Progress tab and pick one that uses your weakest skill. " + step
    elif any(k in q for k in ("complete", "done", "finish")): fb = "Great. Tick the task on the Progress tab, then press Adapt roadmap so I can re-plan the remaining weeks."
    else: fb = step
    prompt = (f"You are a friendly voice career mentor for a tech student. Profile: {profile_text(u)}. Target role: {u['role'] or 'undecided'}. "
              f"Next pending task: {t['focus'] if t else 'none'}. Answer ANY question the student asks (studies, coding, exams, interviews, careers, general knowledge) accurately and helpfully, in plain text without markdown, up to about 6 sentences, with a short example when useful. Conversation so far: {hist}. "
              f"Reply in the same language the student used. Student says: {b.message}")
    out = ask_text(prompt, None) if KEY else None
    return {"reply": out or fb, "ai": bool(out), "error": "" if out else (LAST_ERR or "No GEMINI_API_KEY is set")}

_MODELS = []
def _model_list():
    global _MODELS
    if _MODELS: return _MODELS
    names = []
    try:
        j = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={KEY}&pageSize=200", timeout=15).json()
        for x in j.get("models", []):
            n = x["name"].split("/")[-1]
            if "generateContent" in x.get("supportedGenerationMethods", []) and n.startswith("gemini") and not any(k in n for k in ("image", "tts", "audio", "live", "embedding", "robotics", "computer", "vision")):
                names.append(n)
        if not names: print("ListModels returned nothing:", j.get("error", j))
    except Exception as e: print("ListModels failed:", e)
    flash = sorted((n for n in names if "flash" in n), reverse=True)
    flash.sort(key=lambda n: ("preview" in n or "exp" in n, "lite" in n))
    rest = [n for n in sorted(names, reverse=True) if n not in flash]
    pick = list(dict.fromkeys(([MODEL] if os.getenv("GEMINI_MODEL") else []) + flash + rest))[:5]
    if names: _MODELS = pick
    return pick or ["gemini-2.5-flash", "gemini-2.0-flash"]

_MODELS = None
def _candidates():
    global _MODELS
    if _MODELS is None:
        found = []
        try:
            j = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={KEY}&pageSize=100", timeout=15).json()
            for x in j.get("models", []):
                n = x["name"].split("/")[-1]
                if "generateContent" in x.get("supportedGenerationMethods", []) and "flash" in n and not any(k in n for k in ("image", "tts", "live", "audio", "thinking", "exp", "preview", "8b")):
                    found.append(n)
            print("Gemini flash models available to your key:", found[:10])
        except Exception as e: print("ListModels failed:", e)
        found.sort(reverse=True); found.sort(key=lambda n: "lite" not in n)
        em = os.getenv("GEMINI_MODEL")
        pre = [em] if em and (not found or em in found) else []
        _MODELS = list(dict.fromkeys(pre + found + ["gemini-flash-latest", "gemini-2.5-flash"]))
    return _MODELS

def _gen(body):
    global LAST_ERR
    err = None
    for mod in _candidates()[:3]:
        for _ in range(2):
            try:
                j = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{mod}:generateContent?key={KEY}", json=body, timeout=(10, 90)).json()
            except Exception as ex:
                err = ex
                continue
            c = (j.get("candidates") or [{}])[0]
            if c.get("content"):
                return "".join(p.get("text", "") for p in c["content"]["parts"]).strip()
            err = j.get("error", j)
            if isinstance(err, dict) and err.get("code") == 429:
                err = "Gemini quota reached (429). Wait a minute, or use a key from a new Google AI Studio project."
                LAST_ERR = err; print("GEMINI FAILED:", err); return None
            if isinstance(err, dict) and err.get("code") in (400, 401, 403):
                LAST_ERR = str(err)[:300]; print("GEMINI FAILED:", err); return None
            break
    LAST_ERR = str(err)[:300]; print("GEMINI FAILED:", err); return None

def ask(prompt, fallback):
    if not KEY: return fallback
    t = _gen({"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}})
    try: return json.loads(t) if t else fallback
    except Exception as e: print("Bad JSON from model:", e); return fallback

def ask_text(prompt, fallback):
    if not KEY: return fallback
    return _gen({"contents": [{"parts": [{"text": prompt}]}]}) or fallback

LAST_ERR = ""
with db() as c: c.execute("create table if not exists agent_log(user_id int, day text, data text, primary key(user_id,day))")

def today_s(): return datetime.date.today().isoformat()
def get_log(uid, day):
    with db() as c: r = c.execute("select data from agent_log where user_id=? and day=?", (uid, day)).fetchone()
    return json.loads(r["data"]) if r else {}
def put_log(uid, day, d):
    with db() as c: c.execute("insert or replace into agent_log values(?,?,?)", (uid, day, json.dumps(d)))
def split_concepts(s): return [x.strip() for x in s.replace("\n", ",").split(",") if x.strip()][:6]
def num(v):
    try: return int(float(v))
    except Exception: return 0

class Concepts(BaseModel): concepts: str
class Ans(BaseModel): answers: List[str]

@app.get("/api/agent/state")
def agent_state(x_token: str = Header("")):
    u = me(x_token); d = datetime.date.today()
    with db() as c: days = {r["day"]: json.loads(r["data"]) for r in c.execute("select day,data from agent_log where user_id=?", (u["id"],))}
    prev = sorted(k for k in days if k < d.isoformat())
    cur = d if d.isoformat() in days else d - datetime.timedelta(days=1); streak = 0
    while cur.isoformat() in days: streak += 1; cur -= datetime.timedelta(days=1)
    return {"yesterday_plan": days[prev[-1]].get("today_concepts", "") if prev else "", "today": days.get(d.isoformat(), {}), "streak": streak}

@app.post("/api/agent/recap")
def agent_recap(b: Concepts, x_token: str = Header("")):
    u = me(x_token); cs = split_concepts(b.concepts)
    if not cs: raise HTTPException(400, "Type at least one concept you learned")
    fb = {"questions": [{"concept": c, "q": q} for c in cs for q in (f"Explain {c} in your own words.", f"Give one real example where {c} is used.")][:6]}
    prompt = (f"You are a friendly but strict study coach. The student ({u['education']} {u['year']}) says they learned these concepts yesterday: {cs}. "
              'Ask 4-6 short revision questions mixing definition, why it works, an example and one small problem. Return JSON {"questions":[{"concept":"","q":""}]}')
    qs = [x for x in ask(prompt, fb).get("questions", []) if x.get("q")] or fb["questions"]
    d = get_log(u["id"], today_s()); d.update(learned=b.concepts, questions=qs, evaluation=None); put_log(u["id"], today_s(), d)
    return {"questions": qs}

@app.post("/api/agent/evaluate")
def agent_eval(b: Ans, x_token: str = Header("")):
    u = me(x_token); d = get_log(u["id"], today_s()); qs = d.get("questions")
    if not qs: raise HTTPException(400, "Do the yesterday recap first")
    pairs = [{"concept": q["concept"], "q": q["q"], "answer": b.answers[i] if i < len(b.answers) else ""} for i, q in enumerate(qs)]
    items = []
    for p in pairs:
        n = len(p["answer"].split()); sc = 0 if n == 0 else min(90, 35 + n * 4)
        items.append({"concept": p["concept"], "score": sc, "correct": "",
                      "feedback": "No answer given. Try writing at least two sentences." if n == 0 else ("Good start. Add a concrete example and explain why." if n < 25 else "Solid effort. Compare it with your notes for missing details.")})
    fb = {"results": items, "revise": [i["concept"] for i in items if i["score"] < 60], "overall": "Keep going. Consistent daily review is what makes concepts stick."}
    prompt = (f"You are a fair study coach. Grade each student answer from 0 to 100, give 1-2 sentences of feedback, and the key points of a correct answer. Items: {json.dumps(pairs)}. "
              'Return JSON {"results":[{"concept":"","score":0,"feedback":"","correct":"key points"}],"revise":["concepts needing revision"],"overall":"one encouraging sentence"}')
    data = ask(prompt, fb); res = data.get("results") or fb["results"]
    data["results"] = res; data["revise"] = data.get("revise") or fb["revise"]; data["overall"] = data.get("overall") or fb["overall"]
    data["average"] = round(sum(num(r.get("score")) for r in res) / len(res))
    d["answers"] = b.answers; d["evaluation"] = data; put_log(u["id"], today_s(), d)
    return data

@app.post("/api/agent/today")
def agent_today(b: Concepts, x_token: str = Header("")):
    u = me(x_token); cs = split_concepts(b.concepts)
    if not cs: raise HTTPException(400, "Type at least one concept for today")
    fb = {"plan": "Study each concept for about 45 minutes, then spend 15 minutes on practice and short notes.",
          "items": [{"concept": c, "explain": f"{c} is a core topic. Start with the definition, look at one example, then practise it yourself.", "example": f"Find a simple {c} example and re-create it without looking.",
                     "prereqs": [], "requirements": ["Notebook", "Laptop with VS Code or Python", "One reliable tutorial or the official documentation"], "practice": f"Write 5 key points about {c} and solve 2 practice problems."} for c in cs]}
    prompt = (f"You are a patient teacher for a {u['education']} {u['year']} student who has {u['hours']} hours per week. They will study today: {cs}. "
              "For each concept give a simple explanation (3-4 sentences), one concrete example, prerequisites, the requirements (tools, software, datasets or resources needed) and one practice task. Also give a short time plan for today. "
              'Return JSON {"items":[{"concept":"","explain":"","example":"","prereqs":[""],"requirements":[""],"practice":""}],"plan":""}')
    data = ask(prompt, fb); data["items"] = [i for i in data.get("items", []) if i.get("concept")] or fb["items"]; data["plan"] = data.get("plan") or fb["plan"]
    d = get_log(u["id"], today_s()); d.update(today_concepts=b.concepts, plan=data); put_log(u["id"], today_s(), d)
    return data

app.mount("/", StaticFiles(directory="static", html=True), name="static")
