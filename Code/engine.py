"""주간 수불 계산기. 시험에서는 이 모듈을 그대로 사용해도 됩니다."""
import csv
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

SHOCK_CAP, OT_LIMIT, BUDGET = 85, 30, 120
ROOT = Path(__file__).resolve().parent


def read(name, folder):
    with (folder / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return [{k: int(v) if v.isdigit() else v for k,v in row.items()} for row in csv.DictReader(f)]


def save(name, rows, folder=ROOT / "out"):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / name).open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def load(folder=ROOT / "data"):
    names = "site item bom bod opening inbound scp_production scp_transfer scp_orders"
    data = {k:read(k, folder) for k in names.split()}
    data["capacity"] = {r["site"]:r["weekly_capacity"] for r in data["site"]}
    data["bom"].sort(key=lambda r:(r["site"],r["priority"]))
    data["bod"].sort(key=lambda r:(r["source"],r["destination"],r["priority"]))
    data["make"] = {(r["week"],r["site"],r["item"]):r["qty"] for r in data["scp_production"]}
    data["ship"] = {(r["week"],r["source"],r["destination"],r["item"]):r["qty"] for r in data["scp_transfer"]}
    data["orders"] = {(r["week"],r["site"],r["item"]):r["qty"] for r in data["scp_orders"]}
    data["weeks"] = max(w for w,s,i in data["orders"])
    return data


@dataclass
class Action:
    # prebuild[(주차, 품목)] = 추가로 생산하고 즉시 같은 경로로 보낼 수량
    prebuild: dict = field(default_factory=dict)
    # overtime[주차] = 차질 한도에 더할 임시 생산 능력
    overtime: dict = field(default_factory=dict)
    # reverse에 넣은 주는 A03 생산 순위를 뒤집습니다.
    reverse: tuple = ()


def validate(data, action):
    for (w,i),q in action.prebuild.items():
        if w not in (12,13) or i not in ("X006","X007") or type(q)!=int or q<0:
            raise ValueError(f"선생산 지시 확인 {(w,i,q)}")
    for w,q in action.overtime.items():
        if w not in (14,15) or type(q)!=int or not 0<=q<=OT_LIMIT:
            raise ValueError(f"추가 조업 한도 확인 {(w,q)}")
    if any(w not in (14,15) for w in action.reverse):
        raise ValueError("우선순위 변경 주차 확인")
    cost = sum(action.prebuild.values()) + 3*sum(action.overtime.values())
    if cost>BUDGET:
        raise ValueError(f"예산 초과 {cost}")
    for w in (12,13):
        extra = sum(action.prebuild.get((w,i),0) for i in ("X006","X007"))
        if sum(data["make"][w,"A03",i] for i in ("X006","X007"))+extra>data["capacity"]["A03"]:
            raise ValueError(f"W{w} 생산 한도 초과")
        for r in data["bod"]:
            s,d,i = r["source"],r["destination"],r["item"]
            if s=="A03" and data["ship"][w,s,d,i]+action.prebuild.get((w,i),0)>r["lane_limit"]:
                raise ValueError(f"W{w} {s} → {d} 출하 한도 초과")
    return cost


def replay(data, shocked=False, action=None):
    """생산·이동·납품은 실현된 수량만 반환합니다. 인덱스는 API.md를 참조하세요."""
    if not shocked and action is not None:
        raise ValueError("대응은 차질 상황에서만 적용합니다.")
    act = action or Action()
    cost = validate(data,act)
    inv = Counter({(r["site"],r["item"]):r["qty"] for r in data["opening"]})
    transit = Counter()
    for row in data["inbound"]:
        transit[row["week"],row["site"],row["item"]] += row["qty"]
    result = dict(made={},sent={},delivered={},received={},closing={},cost=cost)
    reverse_order = sorted(data["bom"],key=lambda r:(r["site"],
        -r["priority"] if r["site"]=="A03" else r["priority"]))
    final = [(r["site"],r["item"]) for r in data["bom"] if r["site"].startswith("C")]
    for w in range(1,data["weeks"]+1):
        cap = data["capacity"].copy()
        if shocked and w in (14,15):
            cap["A03"] = SHOCK_CAP + act.overtime.get(w,0)
        for s,i in inv:
            q = transit[w,s,i]
            inv[s,i] += q
            result["received"][w,s,i] = q
        for r in (reverse_order if w in act.reverse else data["bom"]):
            s,i,j = r["site"],r["item"],r["input_item"]
            plan = data["make"][w,s,i]+act.prebuild.get((w,i),0)
            q = min(plan,cap[s])
            if j:
                q = min(q,inv[s,j]//r["units"])
                inv[s,j] -= q*r["units"]
            cap[s] -= q
            inv[s,i] += q
            result["made"][w,s,i] = q
        lane = Counter()
        for r in data["bod"]:
            s,d,i = r["source"],r["destination"],r["item"]
            k = (w,s,d,i)
            plan = data["ship"][k]+act.prebuild.get((w,i),0)
            q = min(plan,inv[s,i],r["lane_limit"]-lane[s,d])
            lane[s,d] += q
            inv[s,i] -= q
            transit[w+r["lead_weeks"],d,i] += q
            result["sent"][k] = q
        for s,i in final:
            k = (w,s,i)
            q = min(inv[s,i],data["orders"][k])
            inv[s,i] -= q
            result["delivered"][k] = q
        for (s,i),q in inv.items():
            result["closing"][w,s,i] = q
    return result
