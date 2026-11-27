agent = {"id": "pm", "name": "Planner", "status": "idle"}

print(agent["name"])        # อ่านค่า -> Planner
agent["status"] = "working" # แก้ค่า
print(agent)

agents = [
    {"id": "pm",         "name": "Planner",    "status": "idle"},
    {"id": "researcher", "name": "Researcher", "status": "idle"},
    {"id": "developer",  "name": "Developer",  "status": "idle"},
    {"id": "qa",         "name": "QA",         "status": "idle"},
]

print("Welcome to AI Office!")
print("Our Agents:")

for agent in agents:
    print(agent["name"])
for a in agents:
    print(a["id"], "->", a["status"])

VALID_STATUS = ["idle", "working", "error"]
def set_status(agent_id, new_status):
    if new_status not in VALID_STATUS:
        return None                      # สถานะที่ไม่รู้จัก ไม่รับ
    for a in agents:
        if a["id"] == agent_id:
            a["status"] = new_status
            return a
    return None                          # หา agent ไม่เจอ
print(set_status("qa", "working"))
print(set_status("qa", "sleeping"))      # ควรได้ None
print(set_status("boss", "idle"))        # ควรได้ None  

def next_status(agent_id):
    for a in agents:
        if a["id"] == agent_id:

            current_index = VALID_STATUS.index(a["status"])

            next_index = (current_index + 1) % len(VALID_STATUS)

            a["status"] = VALID_STATUS[next_index]

            return a

    return None
print(next_status("qa"))
print(next_status("qa"))
print(next_status("qa"))

def count_working():
    count = 0

    for a in agents:
        if a ["status"] == "working":
            count += 1
    return count
print("จำนวน Agent ที่กำลังทำงาน:", count_working())

def find_agent(agent_id):
    for a in agents:
        if a["id"] == agent_id:
            return a
    return None

import json
print(json.dumps(agents))
