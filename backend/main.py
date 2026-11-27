from pydantic import BaseModel
from fastapi import FastAPI, HTTPException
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

tasks = []
class TaskCreate(BaseModel):
    title: str
    description: str = ""
    assigned_to: str
    status: str = "todo"

def find_agent(agent_id):
    for a in agents:
        if a["id"] == agent_id:
            return a
    return None

@app.get("/agents")
def get_agents():
    return agents


@app.post("/agents/{agent_id}/status/{new_status}")
def set_status(agent_id: str, new_status: str):
    if new_status not in VALID_STATUS:
        raise HTTPException(status_code=400, detail="unknown status")
    a = find_agent(agent_id)
    if a is None:
        raise HTTPException(status_code=404, detail="agent not found")
    a["status"] = new_status
    return a


@app.post("/agents/{agent_id}/next")
def next_status(agent_id: str):
    a = find_agent(agent_id)
    if a is None:
        raise HTTPException(status_code=404, detail="agent not found")
    i = VALID_STATUS.index(a["status"])
    a["status"] = VALID_STATUS[(i + 1) % len(VALID_STATUS)]
    return a

@app.get("/tasks")
def get_tasks():
    return tasks

@app.post("/tasks")
def create_task(data: TaskCreate):

    # ตรวจสอบว่ามี Agent ที่ได้รับมอบหมายจริงหรือไม่
    a = find_agent(data.assigned_to)

    if a is None:
        raise HTTPException(
            status_code=404,
            detail="agent not found"
        )

    # ตรวจสอบสถานะงาน
    if data.status not in VALID_TASK_STATUS:
        raise HTTPException(
            status_code=400,
            detail="unknown task status"
        )

    # สร้าง Task ใหม่
    task = {
        "id": len(tasks) + 1,
        "title": data.title,
        "description": data.description,
        "assigned_to": data.assigned_to,
        "status": data.status
    }

    tasks.append(task)

    return task