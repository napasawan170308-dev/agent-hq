import asyncio
import json
import time
from pathlib import Path, path

import httpx

from fastapi import BackgroundTasks,FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="AGENT HQ")

# อนุญาตให้หน้าเกม (เปิดจากไฟล์หรือพอร์ตอื่น) เรียกเซิร์ฟเวอร์นี้ได้
# ตอนนี้ใช้ "*" เพื่อทดลองในเครื่อง ตอน deploy จริงค่อยจำกัดให้เฉพาะเว็บของเรา
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

VALID_STATUS = ["idle", "working", "error"]
VALID_TASK_STATUS = ["todo", "in_progress", "done"]

agents = [
    {"id": "pm",         "name": "Planner",    "status": "idle"},
    {"id": "researcher", "name": "Researcher", "status": "idle"},
    {"id": "developer",  "name": "Developer",  "status": "idle"},
    {"id": "qa",         "name": "QA",         "status": "idle"},
]



PIPELINE = [
    ("pm","วางแผนงาน"),
    ("researcher","ค้นคว้าข้อมูล"),
    ("developer","เขียนโค้ด"),
    ("qa","ตรวจสอบคุณภาพ"),
]

log = []
busy = False

# ===== ประวัติงาน (เก็บลงไฟล์ เพื่อให้อยู่ต่อหลังรีสตาร์ตเซิร์ฟเวอร์) =====
DATA_FILE = Path(__file__).parent / "data.json"
MAX_TASKS = 100        # เก็บงานล่าสุดไม่เกินจำนวนนี้
MAX_TEXT_LENGTH = 500  # ความยาวข้อความงานสูงสุด

tasks = []
next_task_id = 1

def save_data():
    """บันทึกประวัติงานลงไฟล์ (ถ้าบันทึกไม่ได้ ไม่ให้เซิร์ฟเวอร์พัง)"""
    try:
        DATA_FILE.write_text(
            json.dumps({"tasks": tasks}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as e:
        print("could not save data:", e)


def load_data():
    """โหลดประวัติงานจากไฟล์ตอนเปิดเซิร์ฟเวอร์ (ไม่มีไฟล์หรือไฟล์เสีย = เริ่มใหม่)"""
    global next_task_id
    tasks.clear()
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        for t in data["tasks"]:
            if t["status"] in ("todo", "in_progress"):
                t["status"] = "failed"   # งานที่ค้างตอนเซิร์ฟเวอร์ปิด ถือว่าไม่สำเร็จ
            t.setdefault("results", {})
            tasks.append(t)
    except Exception:
        tasks.clear()
    next_task_id = max([t["id"] for t in tasks], default=0) + 1


def find_task(task_id):
    for t in tasks:
        if t["id"] == task_id:
            return t
    return None

def find_agent(agent_id):
    for a in agents:
        if a["id"] == agent_id:
            return a
    return None

def add_log(agent_id,message):
    log.append({"time": time.strftime("%H:%M:%S"),"agent": agent_id,"message": message})
    del log[:-50] # เก็บ log ล่าสุด 50 รายการ

# ===== เชื่อมต่อ AI ที่รันในเครื่อง (Ollama) =====
OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "llama3.2:1b"   # ถ้าอยากลองโมเดลใหญ่ขึ้น เช่น "llama3.2:3b" แก้ตรงนี้ที่เดียว

# บทบาทของแต่ละ agent (เป็นภาษาอังกฤษ เพราะโมเดลเล็กตอบอังกฤษได้ดีกว่าไทย)
ROLE_PROMPTS = {
    "pm": (
        "You are the Planner of a small team. "
        "Write exactly 3 numbered steps for the task. "
        "Each step: at most 12 words. No introduction, no markdown."
    ),
    "researcher": (
        "You are the Researcher of a small team. "
        "Do not repeat the plan. Give 3 concrete facts, examples or options "
        "that help carry out the plan. One per line starting with '-'. "
        "At most 15 words per line. No markdown."
    ),
    "developer": (
        "You are the Developer of a small team. "
        "Do not repeat the team notes. Write the actual deliverable for the task "
        "as a short draft of at most 80 words, using the plan and the research. No markdown."
    ),
    "qa": (
        "You are the QA tester of a small team. "
        "Do not repeat the team notes. Name exactly 2 risks in the draft, "
        "and for each risk one way to check it. At most 60 words. No markdown."
    ),
}

results = {}   # คำตอบเต็มของแต่ละ agent ในงานล่าสุด


async def ask_model(system_prompt, user_text):
    """ถามโมเดลใน Ollama แล้วคืนข้อความคำตอบ"""
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(OLLAMA_URL, json={
            "model": OLLAMA_MODEL,
            "stream": False,
            "options": {"temperature": 0.4, "num_predict": 200},   # ตอบสั้นและนิ่งขึ้น
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
        })
        r.raise_for_status()
        text = r.json()["message"]["content"].strip()
        return text.replace("**", "")   # ตัดเครื่องหมายตัวหนาที่โมเดลชอบใส่


async def run_workflow(task_id, text):
    """ส่งงานต่อทีละคน: แต่ละ agent ถามโมเดล แล้วส่งคำตอบให้คนถัดไป"""
    global busy
    task = find_task(task_id)
    try:
       for a in agents:
        a["status"] = "idle"
        task["status"] = "in_progress"
        save_data()
        add_log("system", f"New task #{task_id}: {text}")
        notes = ""   # บันทึกของทีมที่สะสมมาจนถึงตอนนี้ (ทุกคนเห็นงานของคนก่อนหน้าทั้งหมด)
        for agent_id, action in PIPELINE:
            a = find_agent(agent_id)
            a["status"] = "working"
            add_log(agent_id, f"{action}...")
            try:
                prompt = f"Task: {text}"
                if notes:
                    prompt += f"\n\nTeam notes so far:\n{notes}"
                answer = await ask_model(ROLE_PROMPTS[agent_id], prompt)
            except Exception as e:
                a["status"] = "error"
                add_log(agent_id, f"error: {type(e).__name__}")
                return   # หยุดงานนี้ (สถานะงานเป็น failed ใน finally)
            task["results"][agent_id] = answer
            save_data()
            notes += f"\n{a['name']}: {answer}\n"
            await asyncio.sleep(1.5)   # ให้เห็นสถานะ working อย่างน้อยช่วงสั้นๆ
            a["status"] = "idle"
            add_log(agent_id, f"{action} done")
        task["status"] = "done"
        add_log("system", "task completed")
    finally:
        if task is not None and task["status"] == "in_progress":
            task["status"] = "failed"
        save_data()
        busy = False


@app.post("/agents/{agent_id}/status/{new_status}")
def set_status(agent_id: str, new_status: str):
    if new_status not in VALID_STATUS:
        raise HTTPException(status_code=400, detail="unknown status")
    a = find_agent(agent_id)
    if a is None:
        raise HTTPException(status_code=404, detail="agent not found")
    a["status"] = new_status
    return a

@app.get("/agents")
def get_agents():
    return agents


@app.post("/agents/{agent_id}/next")
def next_status(agent_id: str):
    a = find_agent(agent_id)
    if a is None:
        raise HTTPException(status_code=404, detail="agent not found")
    i = VALID_STATUS.index(a["status"])
    a["status"] = VALID_STATUS[(i + 1) % len(VALID_STATUS)]
    return a



@app.post("/tasks")
def create_task(text: str, background_tasks: BackgroundTasks):
    global busy, next_task_id
    text = text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="task text is empty")
    if len(text) > MAX_TEXT_LENGTH:
        raise HTTPException(status_code=400, detail="task text is too long")
    if busy:
        raise HTTPException(status_code=409, detail="agents are busy")
    busy = True
    task = {
        "id": next_task_id,
        "text": text,
        "status": "todo",
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "results": {},
    }
    next_task_id += 1
    tasks.append(task)
    del tasks[:-MAX_TASKS]
    save_data()
    background_tasks.add_task(run_workflow, task["id"], text)
    return {"started": True, "id": task["id"], "text": text}

@app.get("/log")
def get_log():
    return log

@app.get("/results")
def get_results():
    """คำตอบของงานล่าสุด"""
    return tasks[-1]["results"] if tasks else {}


@app.get("/tasks")
def get_tasks():
    """รายการงานทั้งหมด (ไม่รวมคำตอบ เพื่อให้เบา)"""
    return [{k: v for k, v in t.items() if k != "results"} for t in tasks]

@app.get("/tasks/{task_id}")
def get_task(task_id: int):
    t = find_task(task_id)
    if t is None:
        raise HTTPException(status_code=404, detail="task not found")
    return t


load_data()