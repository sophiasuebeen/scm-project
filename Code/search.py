"""대응안 탐색 (보고서 2.4절, 알고리즘 2).

예산과 한도를 지키는 대응안 2,000,258,596개를 모두 비교합니다.
X006은 B03, X007은 B04에서만 쓰이고 계획이 모든 한도보다 작으므로(check_separable),
두 품목의 추가 미납을 따로 계산해 저장한 뒤 조합마다 더하기만 합니다.
"""
import numpy as np
from engine import BUDGET, OT_LIMIT, SHOCK_CAP

X6, X7 = "X006", "X007"


def simulate(data, prebuild=None, overtime=None, reverse=(), shock=(14, 15), rows=None):
    """engine.replay()와 같은 계산 (알고리즘 1).

    다른 점은 두 가지입니다.
    - 증산량에 numpy 배열을 넣으면 여러 증산량을 한꺼번에 계산합니다.
    - 차질 주차(shock)와 계산할 품목(rows)을 고를 수 있습니다.
    engine.replay()와 결과가 같은지는 test_extra.py에서 확인합니다.
    """
    prebuild, overtime = prebuild or {}, overtime or {}
    rows = data["bom"] if rows is None else rows
    items = {(r["site"], r["item"]) for r in rows}
    routes = [r for r in data["bod"] if (r["source"], r["item"]) in items and
              any(b["site"] == r["destination"] and b["input_item"] == r["item"] for b in rows)]
    stock = {(r["site"], r["item"]): r["qty"] for r in data["opening"]}
    arriving = {}
    for r in data["inbound"]:
        k = r["week"], r["site"], r["item"]
        arriving[k] = arriving.get(k, 0) + r["qty"]
    reversed_rows = sorted(rows, key=lambda r: (r["site"], -r["priority"] if r["site"] == "A03" else r["priority"]))
    made, delivered = {}, {}
    for w in range(1, data["weeks"] + 1):
        capacity = dict(data["capacity"])
        if w in shock:
            capacity["A03"] = SHOCK_CAP + overtime.get(w, 0)
        for s, i in stock:                                              # 입고
            stock[s, i] = stock[s, i] + arriving.get((w, s, i), 0)
        for r in (reversed_rows if w in reverse else rows):             # 생산
            s, i, material = r["site"], r["item"], r["input_item"]
            q = np.minimum(data["make"][w, s, i] + prebuild.get((w, i), 0), capacity[s])
            if material:
                q = np.minimum(q, stock[s, material] // r["units"])
                stock[s, material] = stock[s, material] - q * r["units"]
            capacity[s] = capacity[s] - q
            stock[s, i] = stock[s, i] + q
            made[w, s, i] = q
        used = {}
        for r in routes:                                                # 출하
            s, d, i = r["source"], r["destination"], r["item"]
            q = np.minimum(data["ship"][w, s, d, i] + prebuild.get((w, i), 0), stock[s, i])
            q = np.minimum(q, r["lane_limit"] - used.get((s, d), 0))
            used[s, d] = used.get((s, d), 0) + q
            stock[s, i] = stock[s, i] - q
            k = w + r["lead_weeks"], d, i
            arriving[k] = arriving.get(k, 0) + q
        for s, i in items:                                              # 납품
            if s.startswith("C"):
                q = np.minimum(stock[s, i], data["orders"][w, s, i])
                stock[s, i] = stock[s, i] - q
                delivered[w, s, i] = q
    return {"made": made, "delivered": delivered}


def material_of(data):
    """완제품·중간재가 어느 원재료(X)에서 나오는지 BOM을 거슬러 찾습니다."""
    parent = {r["item"]: r["input_item"] for r in data["bom"]}

    def root(item):
        while parent[item]:
            item = parent[item]
        return item
    return {i: root(i) for i in parent}


def chain(data, x):
    """A03의 두 품목과, x를 쓰는 중간재·완제품만 남긴 BOM."""
    root = material_of(data)
    return [r for r in data["bom"] if r["site"] == "A03" or root[r["item"]] == x]


def check_separable(data):
    """X006과 X007의 피해를 따로 계산해 더해도 되는지 확인합니다 (부록 C).

    1. 두 품목이 함께 쓰는 재료가 없습니다.
    2. 모든 거점과 경로의 계획이 매주 한도 안이라, 서로의 자리를 뺏지 않습니다.
    """
    root, users = material_of(data), {}
    for r in data["bom"]:
        if r["input_item"]:
            users.setdefault((r["site"], r["input_item"]), set()).add(root[r["item"]])
    assert all(len(x) == 1 for x in users.values())
    load, lane = {}, {}
    for (w, s, i), q in data["make"].items():
        load[w, s] = load.get((w, s), 0) + q
    for (w, s, d, i), q in data["ship"].items():
        lane[w, s, d] = lane.get((w, s, d), 0) + q
    limit = {(r["source"], r["destination"]): r["lane_limit"] for r in data["bod"]}
    rows = [dict(구분="생산", 이름=s, 최대_계획=max(q for (w, t), q in load.items() if t == s), 한도=c)
            for s, c in data["capacity"].items()]
    rows += [dict(구분="운송", 이름=f"{s}-{d}", 최대_계획=max(q for (w, a, b), q in lane.items() if (a, b) == (s, d)), 한도=c)
             for (s, d), c in limit.items()]
    assert all(r["최대_계획"] <= r["한도"] for r in rows)
    return rows


def headroom(data):
    """사전 증산으로 더 생산하고 출하할 수 있는 양 (표 4)."""
    limit = {r["item"]: (r["destination"], r["lane_limit"]) for r in data["bod"] if r["source"] == "A03"}
    room = {}
    for w in (12, 13):
        plan = sum(data["make"][w, "A03", i] for i in (X6, X7))
        room[w, "A03"] = data["capacity"]["A03"], plan
        for i in (X6, X7):
            room[w, i] = limit[i][1], data["ship"][w, "A03", limit[i][0], i]
    return room


def a03_output(data, o14, o15, reverse):
    """추가 조업량과 생산 순위를 정했을 때 A03이 14~15주차에 만드는 (X006, X007)."""
    out = []
    for w, o in ((14, o14), (15, o15)):
        first, second = (X7, X6) if w in reverse else (X6, X7)
        q1 = min(data["make"][w, "A03", first], SHOCK_CAP + o)
        q2 = min(data["make"][w, "A03", second], SHOCK_CAP + o - q1)
        out.append({first: q1, second: q2})
    return out


class LossTable:
    """품목 x의 증산량 목록마다 추가 미납을 계산해 저장합니다 (알고리즘 2의 L6, L7).

    값 하나에 '추가 미납 × 1000 + 16~18주차 추가 미납'을 담아 두 지표를 함께 더합니다.
    """

    def __init__(self, data, normal, x, week12, week13):
        self.data, self.normal, self.x = data, normal, x
        self.prebuild = {(12, x): np.asarray(week12, np.int32), (13, x): np.asarray(week13, np.int32)}
        self.rows, self.saved = chain(data, x), {}
        root = material_of(data)
        self.orders = [k for k in data["orders"] if k[0] >= 12 and root[k[2]] == x]

    def get(self, o14, o15, reverse):
        # A03이 x를 만드는 수량이 같으면 피해도 같으므로 한 번만 계산합니다.
        key = tuple(q[self.x] for q in a03_output(self.data, o14, o15, reverse))
        if key not in self.saved:
            result = simulate(self.data, self.prebuild, {14: o14, 15: o15}, reverse, rows=self.rows)["delivered"]
            value = np.zeros(len(self.prebuild[12, self.x]), np.int32)
            for k in self.orders:
                lost = np.maximum(self.normal["delivered"][k] - result[k], 0)
                value += lost * (1001 if 16 <= k[0] <= 18 else 1000)
            self.saved[key] = value
        return self.saved[key]


def settings(budget=BUDGET):
    """추가 조업량과 생산 순위의 모든 경우."""
    for reverse in ((), (14,), (15,), (14, 15)):
        for o14 in range(OT_LIMIT + 1):
            for o15 in range(OT_LIMIT + 1):
                if 3 * (o14 + o15) <= budget:
                    yield o14, o15, reverse


def grid(n12, n13):
    a, b = np.meshgrid(np.arange(n12 + 1), np.arange(n13 + 1), indexing="ij")
    return a.ravel(), b.ravel()


def search(data, normal):
    """모든 대응안을 비교해 과제 기준(순만회량 → 16~18주차 추가 미납 → 비용)으로 좁힙니다."""
    check_separable(data)
    room = {k: limit - plan for k, (limit, plan) in headroom(data).items()}
    a12, a13 = grid(room[12, X6], min(room[13, X6], room[13, "A03"]))   # X006 증산량
    b12, b13 = grid(room[12, X7], min(room[13, X7], room[13, "A03"]))   # X007 증산량
    L6, L7 = LossTable(data, normal, X6, a12, a13), LossTable(data, normal, X7, b12, b13)

    # 예산과 생산 한도를 지키는 (X006 증산, X007 증산) 짝을 비용순으로 준비합니다.
    cost = (a12 + a13)[:, None] + (b12 + b13)
    ok = (cost <= BUDGET) & (a12[:, None] + b12 <= room[12, "A03"]) & (a13[:, None] + b13 <= room[13, "A03"])
    i, j = np.nonzero(ok)
    cost = cost[i, j]
    order = np.argsort(cost, kind="stable")
    i, j, cost = i[order], j[order], cost[order]

    total, best, plans, no_prebuild, prebuild_only = 0, 10**9, [], [], None
    for o14, o15, reverse in settings():
        used = 3 * (o14 + o15)
        n = np.searchsorted(cost, BUDGET - used, side="right")          # 남은 예산으로 가능한 짝의 수
        value = L6.get(o14, o15, reverse)[i[:n]] + L7.get(o14, o15, reverse)[j[:n]]
        total += int(n)

        def plan(k):
            return dict(a12=int(a12[i[k]]), a13=int(a13[i[k]]), b12=int(b12[j[k]]), b13=int(b13[j[k]]),
                        o14=o14, o15=o15, reverse=reverse, cost=int(cost[k]) + used,
                        annual=int(value[k]) // 1000, urgent=int(value[k]) % 1000)
        no_prebuild.append(plan(0))
        if used == 0 and not reverse:
            prebuild_only = pick([plan(k) for k in np.nonzero(value == value.min())[0]])
        low = int(value.min()) // 1000
        if low < best:
            best, plans = low, []
        if low == best:
            plans += [plan(k) for k in np.nonzero(value // 1000 == best)[0]]

    urgent = min(p["urgent"] for p in plans)
    tied = [p for p in plans if p["urgent"] == urgent]
    cheapest = min(p["cost"] for p in tied)
    tied = [p for p in tied if p["cost"] == cheapest]
    count12 = sum(1 for a in range(room[12, X6] + 1) for b in range(room[12, X7] + 1) if a + b <= room[12, "A03"])
    count13 = sum(1 for a in range(room[13, X6] + 1) for b in range(room[13, X7] + 1) if a + b <= room[13, "A03"])
    return dict(total=total, settings=len(no_prebuild), pairs=total // 4, count12=count12, count13=count13,
                best_count=len(plans), tied=tied, final=pick(tied), prebuild_only=prebuild_only,
                overtime_only=pick([p for p in no_prebuild if not p["reverse"]]),
                reverse_only=pick([p for p in no_prebuild if p["cost"] == 0 and p["reverse"]]))


def pick(plans):
    """과제 기준으로 고르고, 모두 같으면 12주차 증산량이 가장 많은 안을 고릅니다.

    12주차에 못 만든 물량은 13주차에 보충할 수 있지만 13주차에 못 만든 물량은 보충할 수 없기 때문입니다.
    """
    return min(plans, key=lambda p: (p["annual"], p["urgent"], p["cost"], -(p["a12"] + p["b12"])))


def frontier(data, normal):
    """예산 제한 없이, 비용별로 남는 추가 미납의 최솟값을 구합니다 (그림 6, 표 11).

    피해는 12·13주차 배분과 관계없이 증산 합계로만 정해지므로(아래 assert) 합계로 계산합니다.
    """
    room = {k: limit - plan for k, (limit, plan) in headroom(data).items()}
    tables = {}
    for x in (X6, X7):
        r12, r13 = room[12, x], min(room[13, x], room[13, "A03"])
        t = np.arange(r12 + r13 + 1)
        late, early = np.maximum(t - r13, 0), np.minimum(t, r12)        # 12주차 최소 배분, 최대 배분
        tables[x] = LossTable(data, normal, x, late, t - late), LossTable(data, normal, x, early, t - early)
    a, b = np.arange(room[12, X6] + min(room[13, X6], room[13, "A03"]) + 1), np.arange(room[12, X7] + room[13, X7] + 1)
    # 합계 (a, b)를 두 주에 나눌 수 있는지 확인합니다.
    a12, a13 = grid(room[12, X6], min(room[13, X6], room[13, "A03"]))
    b12, b13 = grid(room[12, X7], room[13, X7])
    ok = np.zeros((len(a), len(b)), bool)
    fits = (a12[:, None] + b12 <= room[12, "A03"]) & (a13[:, None] + b13 <= room[13, "A03"])
    i, j = np.nonzero(fits)
    ok[(a12 + a13)[i], (b12 + b13)[j]] = True
    ia, ib = np.nonzero(ok)
    best = {}
    for o14, o15, reverse in settings(budget=10**6):
        values = []
        for x in (X6, X7):
            late, early = (table.get(o14, o15, reverse) for table in tables[x])
            assert (late == early).all()
            values.append(late)
        loss = (values[0][ia] + values[1][ib]) // 1000
        cost = ia + ib + 3 * (o14 + o15)
        for k in np.lexsort((loss, cost)):
            c = int(cost[k])
            if c not in best or loss[k] < best[c]["annual"]:
                best[c] = dict(cost=c, annual=int(loss[k]), x006=int(ia[k]), x007=int(ib[k]), o14=o14, o15=o15, reverse=reverse)
    curve, low = [], 10**9
    for c in sorted(best):
        if best[c]["annual"] < low:
            low = best[c]["annual"]
            curve.append(best[c])
    return curve
