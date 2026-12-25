"""보고서의 표와 그림을 모두 다시 계산합니다. 먼저 starter.py를 실행하세요.

결과: out/tables/ (표 1~11, 표 B, 본문 숫자), out/figures/ (그림 2~6)
"""
import json
from collections import Counter
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import engine
from engine import ROOT, Action, load, replay, save
from search import X6, X7, check_separable, frontier, headroom, material_of, simulate
from starter import to_action

TABLES, FIGURES = ROOT / "out" / "tables", ROOT / "out" / "figures"
data = load()
normal, no_action = replay(data), replay(data, shocked=True)
found = json.loads((ROOT / "out" / "search.json").read_text(encoding="utf-8"))
final_plan = found["final"]
final = replay(data, shocked=True, action=to_action(final_plan))
root = material_of(data)
ORDERS = [k for k in data["orders"] if k[0] >= 12]                  # 의사결정 대상 12~52주차


def loss(result):
    """주문별 추가 미납 (식 1)."""
    lost = {k: int(max(normal["delivered"][k] - result["delivered"][k], 0)) for k in ORDERS}
    return {k: q for k, q in lost.items() if q}


def total(result):
    return sum(loss(result).values())


BASE = total(no_action)


def act(a12=0, a13=0, b12=0, b13=0, o14=0, o15=0, reverse=()):
    return to_action(dict(a12=a12, a13=a13, b12=b12, b13=b13, o14=o14, o15=o15, reverse=reverse))


def left(**plan):
    return total(replay(data, shocked=True, action=act(**plan)))


def table(name, rows):
    save(name + ".csv", rows, TABLES)
    print("저장", name)


# ---------------------------------------------------------------- 3장 Impact Analysis
def trace_f046():
    """표 1. 처음 영향을 받은 17주차 C02의 F046을 A03까지 거슬러 올라간 수량."""
    assert min(loss(no_action))[0] == 17
    steps = [(14, "A03", "X007 생산", lambda r: r["made"][14, "A03", X7]),
             (14, "A03 → B04", "X007 출하", lambda r: r["sent"][14, "A03", "B04", X7]),
             (16, "B04", "M009 생산", lambda r: r["made"][16, "B04", "M009"]),
             (16, "B04 → C02", "M009 출하", lambda r: r["sent"][16, "B04", "C02", "M009"]),
             (17, "C02", "F046 납품", lambda r: r["delivered"][17, "C02", "F046"])]
    table("table01_f046_trace", [dict(주차=w, 거점=s, 단계=t, 정상=f(normal), 무대응=f(no_action)) for w, s, t, f in steps])


def ledger_f046():
    """표 E. F046이 미납되는 과정을 재고까지 포함해 계산합니다."""
    def add(r, w, s, i, kind):
        q = r[kind][w, s, i]
        return f"{r['closing'][w - 1, s, i]} + {q} = {r['closing'][w - 1, s, i] + q}"
    steps = [(14, "A03", "X007 재고 + 생산", lambda r: add(r, 14, "A03", X7, "made")),
             (14, "A03 → B04", "X007 출하", lambda r: r["sent"][14, "A03", "B04", X7]),
             (16, "B04", "X007 재고 + 도착", lambda r: add(r, 16, "B04", X7, "received")),
             (16, "B04", "M008 생산 (먼저, 한 개에 X007 1개)", lambda r: r["made"][16, "B04", "M008"]),
             (16, "B04", "M009 생산 (다음, 한 개에 X007 2개)", lambda r: r["made"][16, "B04", "M009"]),
             (16, "B04", "M009 재고 + 생산", lambda r: add(r, 16, "B04", "M009", "made")),
             (16, "B04 → C01", "M009 출하 (먼저)", lambda r: r["sent"][16, "B04", "C01", "M009"]),
             (16, "B04 → C02", "M009 출하 (다음)", lambda r: r["sent"][16, "B04", "C02", "M009"]),
             (17, "C02", "M009 재고 + 도착", lambda r: add(r, 17, "C02", "M009", "received")),
             (17, "C02", "F018 생산 (먼저)", lambda r: r["made"][17, "C02", "F018"]),
             (17, "C02", "F046 생산·납품 (다음)", lambda r: r["delivered"][17, "C02", "F046"])]
    units = {(r["item"], r["input_item"]): r["units"] for r in data["bom"]}
    assert units["M008", X7] == 1 and units["M009", X7] == 2
    table("tableE_f046_ledger", [dict(주차=w, 거점=s, 계산=t, 정상=f(normal), 무대응=f(no_action)) for w, s, t, f in steps])


def origin(result):
    """추가 미납을 A03에서 생산하지 못한 주차로 나눕니다: 납기 주차 − 운송 기간."""
    parent = {r["item"]: r["input_item"] for r in data["bom"]}
    site = {r["item"]: r["site"] for r in data["bom"]}
    lead = {(r["source"], r["destination"]): r["lead_weeks"] for r in data["bod"]}
    out = Counter()
    for (w, c, f), q in loss(result).items():
        b, x = site[parent[f]], root[f]
        weeks = lead["A03", b] + lead[b, c]
        out[w - weeks, x, f"A03 → {b} → {c}", weeks, w] += q
    return out


def origin_table():
    """표 2. 추가 미납의 시작 주차."""
    rows = [dict(zip(("부족이_시작된_주차", "원재료", "이동_경로", "운송_기간", "납기"), k), 추가_미납=q)
            for k, q in sorted(origin(no_action).items(), key=lambda t: (t[0][4], t[0][0]))]
    assert sum(r["추가_미납"] for r in rows) == BASE
    table("table02_origin_week", rows)


def a03_table():
    """표 3. A03의 계획 대비 생산량."""
    rows = []
    for w in (14, 15):
        plan = {i: data["make"][w, "A03", i] for i in (X6, X7)}
        made = {i: no_action["made"][w, "A03", i] for i in (X6, X7)}
        rows.append(dict(주차=w, X006_계획=plan[X6], X006_실제=made[X6], X007_계획=plan[X7], X007_실제=made[X7],
                         못_만든_양=sum(plan.values()) - sum(made.values())))
    rows.append({k: "합계" if k == "주차" else sum(r[k] for r in rows) for k in rows[0]})
    table("table03_a03_production", rows)


def orders_table():
    """표 B. 영향을 받은 주문 전체."""
    changed = [k for k in ORDERS if len({r["delivered"][k] for r in (normal, no_action, final)}) > 1]
    rows = [dict(납기_주차=w, 거점=s, 품목=i, 주문=data["orders"][w, s, i], 정상_납품량=normal["delivered"][w, s, i],
                 무대응_납품량=no_action["delivered"][w, s, i],
                 감소량=normal["delivered"][w, s, i] - no_action["delivered"][w, s, i],
                 최종안_납품량=final["delivered"][w, s, i]) for w, s, i in sorted(changed)]
    table("tableB_affected_orders", rows)


def map_table():
    """3.3절 움직이는 지도의 숫자: 거점별 생산량(A, B)과 납품량(C)이 정상과 다른 정도."""
    rows = []
    for name, result in (("무대응", no_action), ("최종안", final)):
        lost = loss(result)
        for w in range(12, 21):
            row = dict(상황=name, 주차=w)
            for s in data["capacity"]:
                row[s] = (-sum(q for (x, c, i), q in lost.items() if (x, c) == (w, s)) if s.startswith("C") else
                          sum(result["made"][w, s, r["item"]] - normal["made"][w, s, r["item"]] for r in data["bom"] if r["site"] == s))
            rows.append(row)
    table("map_weekly_difference", rows)


# ---------------------------------------------------------------- 4장 Response Analysis
def headroom_table():
    """표 4. 사전 증산으로 더 생산하고 출하할 수 있는 양."""
    table("table04_headroom", [dict(주차=w, 항목="A03 생산" if i == "A03" else i + " 운송", 한도=limit, 이미_잡힌_계획=plan,
                                    더_할_수_있는_양=limit - plan) for (w, i), (limit, plan) in headroom(data).items()])
    table("check_separable", check_separable(data))


def cases():
    """표 5와 그림 5에 쓰는 대응안."""
    out = [("무대응", 0, no_action)]
    for label, name in (("순위 변경만", "reverse_only"), ("추가 조업만", "overtime_only"),
                        ("사전 증산만", "prebuild_only"), ("최종안", "final")):
        r = replay(data, shocked=True, action=to_action(found[name]))
        out.append((label, r["cost"], r))
    return out


def measures_table():
    """표 5. 개별 조치의 최대 효과."""
    table("table05_single_measures", [dict(대응안=n, 비용=c, 남는_추가_미납=total(r), 순만회량=BASE - total(r),
                                           만회율=f"{(BASE - total(r)) / BASE:.1%}") for n, c, r in cases()])


def mechanism_table():
    """표 6. 최종안의 생산과 재고."""
    steps = [("15주차 A03의 X006 생산", lambda r: r["made"][15, "A03", X6]),
             ("15주차 A03의 X007 생산", lambda r: r["made"][15, "A03", X7]),
             ("15주차 말 B03의 X006 재고", lambda r: r["closing"][15, "B03", X6]),
             ("16주차 B03 중간재 생산 (M006, M007)", lambda r: r["made"][16, "B03", "M006"] + r["made"][16, "B03", "M007"]),
             ("17주차 B04 중간재 생산 (M008, M009)", lambda r: r["made"][17, "B04", "M008"] + r["made"][17, "B04", "M009"]),
             ("추가 미납", total)]
    table("table06_mechanism", [dict(항목=t, 정상=f(normal), 무대응=f(no_action), 최종안=f(final)) for t, f in steps])


def selection_table():
    """표 7. 대응안을 좁힌 과정."""
    table("table07_selection", [
        dict(선택_기준="예산과 생산·운송 한도를 만족", 남은_대응안=found["total"]),
        dict(선택_기준=f"순만회량이 가장 큼 ({BASE - final_plan['annual']}개)", 남은_대응안=found["best_count"]),
        dict(선택_기준=f"16~18주차 추가 미납({final_plan['urgent']}개)과 비용({final_plan['cost']})이 가장 적음", 남은_대응안=len(found["tied"])),
        dict(선택_기준=f"12주차 증산량이 가장 많음 ({final_plan['a12'] + final_plan['b12']}개)", 남은_대응안=1)])


def split_table():
    """표 8. X006 115개를 두 주에 나누는 방법별 결과."""
    room13 = data["capacity"]["A03"] - headroom(data)[13, "A03"][1]     # 13주차에 더 만들 수 있는 양
    rows = []
    for a, b in ((32, 83), (46, 69), (final_plan["a12"], final_plan["a13"])):
        catch_up = min(20, room13 - b)                                  # 12주차에 20개 부족, 13주차에 보충
        rows.append(dict(X006_12주차=a, X006_13주차=b, 계획대로_실행=left(a12=a, a13=b, b12=2, reverse=(15,)),
                         **{"12주차에_20개_부족": left(a12=a - 20, a13=b + catch_up, b12=2, reverse=(15,)),
                            "13주차_증산을_못_함": left(a12=a, b12=2, reverse=(15,))}))
    table("table08_split", rows)


def plan_table():
    """표 9. 최종 대응안."""
    p = final_plan
    assert p["b13"] == p["o14"] == p["o15"] == 0
    table("table09_final_plan", [
        dict(시점="12주차", 조치=f"X006 {p['a12']}개, X007 {p['b12']}개 추가 생산·출하", 비용=p["a12"] + p["b12"]),
        dict(시점="13주차", 조치=f"X006 {p['a13']}개 추가 생산·출하", 비용=p["a13"]),
        dict(시점="15주차", 조치="X007을 X006보다 먼저 생산", 비용=0)])


# ---------------------------------------------------------------- 5장 실행과 남는 위험
def risk_table():
    """표 10. 계획이 어긋났을 때의 결과."""
    p = dict(a12=final_plan["a12"], a13=final_plan["a13"], b12=final_plan["b12"], reverse=(15,))
    delay = (14, 15, 16)                                                # A03 복구가 한 주 늦어짐
    a = act(**p)
    late_none = total(simulate(data, shock=delay))
    late_final = total(simulate(data, a.prebuild, a.overtime, a.reverse, shock=delay))
    rows = [("계획대로 실행", BASE, left(**p)),
            ("12주차 증산을 하지 않음", BASE, left(**{**p, "a12": 0, "b12": 0})),
            ("13주차 증산을 하지 않음", BASE, left(**{**p, "a13": 0})),
            ("15주차 순위 변경을 하지 않음", BASE, left(**{**p, "reverse": ()})),
            ("A03 복구가 한 주 지연", late_none, late_final)]
    table("table10_risks", [dict(조건=n, 무대응_추가_미납=z, 남는_추가_미납=r, 순만회량=z - r, 만회율=f"{(z - r) / z:.1%}")
                            for n, z, r in rows])


def stock_table():
    """5.1절. 14주차 말 B03의 X006 재고가 계획보다 적을 때, 순위를 바꾸는 경우와 바꾸지 않는 경우."""
    rows = []
    for x006 in range(0, final_plan["a12"] + final_plan["a13"] + 1, 5):
        a12 = min(x006, final_plan["a12"])
        plan = dict(a12=a12, a13=x006 - a12, b12=final_plan["b12"])
        result = replay(data, shocked=True, action=act(**plan, reverse=(15,)))
        rows.append(dict(B03_X006_재고_14주차_말=result["closing"][14, "B03", X6], 순위를_바꿈=total(result), 바꾸지_않음=left(**plan)))
    assert all(r["순위를_바꿈"] < r["바꾸지_않음"] for r in rows)
    table("check_b03_stock", rows)


def split_total(x006, x007):
    """증산 합계를 12주차에 가능한 한 많이 배분합니다."""
    room = {k: limit - plan for k, (limit, plan) in headroom(data).items()}
    for b12 in range(min(x007, room[12, X7]), -1, -1):
        a12 = min(x006, room[12, X6], room[12, "A03"] - b12)
        if x007 - b12 <= room[13, X7] and (x006 - a12) + (x007 - b12) <= room[13, "A03"]:
            return dict(a12=a12, a13=x006 - a12, b12=b12, b13=x007 - b12)
    raise ValueError("두 주에 나눌 수 없는 증산량")


def cost_curve():
    """그림 6의 자료와 표 11. 예산 제한을 없앴을 때 비용별 최선의 결과."""
    curve = frontier(data, normal)
    budget, engine.BUDGET = engine.BUDGET, 10**6                        # 참고 계산이므로 예산 검사만 해제
    for p in curve:                                                     # 모든 점을 engine.py로 다시 확인
        plan = dict(split_total(p["x006"], p["x007"]), o14=p["o14"], o15=p["o15"], reverse=p["reverse"])
        assert left(**plan) == p["annual"]
    engine.BUDGET = budget
    table("figure06_cost_curve", [dict(비용=p["cost"], 남는_추가_미납=p["annual"], X006_증산=p["x006"], X007_증산=p["x007"],
                                       추가_조업_14주차=p["o14"], 추가_조업_15주차=p["o15"],
                                       순위_변경="·".join(map(str, p["reverse"]))) for p in curve])
    by_cost, rows, before = {p["cost"]: p for p in curve}, [], (0, BASE)
    for cost in (final_plan["cost"], 167, curve[-1]["cost"]):
        p = by_cost[cost]
        rows.append(dict(비용=cost, X006_증산=p["x006"], X007_증산=p["x007"], 추가_조업_14주차=p["o14"], 추가_조업_15주차=p["o15"],
                         순위_변경="·".join(map(str, p["reverse"])), 남는_추가_미납=p["annual"],
                         한_개_더_만회하는_비용=round((cost - before[0]) / (before[1] - p["annual"]), 1)))
        before = cost, p["annual"]
    table("table11_extra_budget", rows)
    return curve


def numbers():
    """본문에 나오는 나머지 숫자."""
    lost, rest = loss(no_action), loss(final)
    missed = lambda r: sum(max(data["orders"][k] - r["delivered"][k], 0) for k in ORDERS)
    week, site, item = Counter(), Counter(), Counter()
    for (w, s, i), q in lost.items():
        week[w] += q; site[s] += q; item[i] += q
    x007 = sum(q for k, q in lost.items() if root[k[2]] == X7)
    supply = sum(c for s, c in data["capacity"].items() if s.startswith("A"))
    top = item.most_common(1)[0]
    extra = 185 - final_plan["cost"]
    rows = [("1장", "A03이 원재료 거점 전체 생산 한도에서 차지하는 비율", f"{data['capacity']['A03'] / supply:.0%}"),
            ("3.1절", "12~52주차 주문 미납: 정상", missed(normal)), ("3.1절", "12~52주차 주문 미납: 무대응", missed(no_action)),
            ("3.1절", "추가 미납", BASE), *(("3.1절", f"{w}주차 추가 미납", q) for w, q in sorted(week.items())),
            ("3.2절", "영향을 받은 주문", len(lost)), ("3.2절", "영향을 받은 완제품 종류", len(item)),
            *(("3.2절", f"{s} 추가 미납", f"{q} ({q / BASE:.0%})") for s, q in sorted(site.items())),
            ("3.2절", f"가장 큰 품목 {top[0]}", f"{top[1]} ({top[1] / BASE:.0%})"),
            ("3장", "X007을 쓰는 완제품의 추가 미납", f"{x007} ({x007 / BASE:.0%})"),
            ("3.4절", "13주차 말 X007 재고 (A03, B04)", f"{no_action['closing'][13, 'A03', X7]}, {no_action['closing'][13, 'B04', X7]}"),
            ("부록 B", "비교한 12~52주차 주문", len(ORDERS)),
            ("부록 B", "22건 외에 납품량이 달라진 주문", sum(k not in lost and len({r["delivered"][k] for r in (normal, no_action, final)}) > 1 for k in ORDERS)),
            ("4.1절", "12주차 증산 방법", found["count12"]), ("4.1절", "13주차 증산 방법", found["count13"]),
            ("4.1절", "추가 조업 방법", 31 * 31), ("4.1절", "예산 확인 전 조합", found["count12"] * found["count13"] * 961),
            ("4.1절", "예산을 지키는 조합 (생산 순위 제외)", found["pairs"]), ("2.4절", "비교한 대응안", found["total"]),
            ("알고리즘 2", "추가 조업량과 생산 순위의 경우", found["settings"]),
            ("4.3절", "무대응보다 납품이 줄어드는 주문", sum(final["delivered"][k] < no_action["delivered"][k] for k in ORDERS)),
            ("4.5절", "남는 추가 미납", sum(rest.values())), ("4.5절", "남는 주문", ", ".join(f"{w}주차 {s} {i} {q}개" for (w, s, i), q in sorted(rest.items()))),
            ("5.3절", "비용 185: 늘어나는 비용", f"{extra} ({extra / final_plan['cost']:.0%})"),
            ("5.3절", "비용 185: 추가로 만회하는 한 개당 비용", round(extra / final_plan["annual"], 1))]
    table("report_numbers", [dict(위치=a, 항목=b, 값=c) for a, b, c in rows])


# ---------------------------------------------------------------- 그림
RED, PINK, GRAY, DARK, BLACK = "#b00016", "#eba9ae", "#c4c4c4", "#4a4a4a", "#1a1a1a"


def setup_font():
    installed = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("Apple SD Gothic Neo", "AppleGothic", "Malgun Gothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans CJK JP"):
        if name in installed:
            plt.rcParams["font.family"] = name
            break
    else:
        print("한글 글꼴을 찾지 못했습니다. 그림의 한글이 깨질 수 있습니다.")
    plt.rcParams.update({"font.size": 10, "axes.unicode_minus": False, "axes.spines.top": False, "axes.spines.right": False})


def save_figure(fig, name):
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / (name + ".png"), dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("저장", name)


def figure_weekly():
    """그림 2. 주차별 기존 미납과 추가 미납."""
    weeks, lost = range(12, 53), Counter()
    base = [sum(data["orders"][k] - normal["delivered"][k] for k in ORDERS if k[0] == w) for w in weeks]
    for (w, s, i), q in loss(no_action).items():
        lost[w] += q
    extra = [lost[w] for w in weeks]
    fig, ax = plt.subplots(figsize=(8, 2.9))
    ax.axvspan(13.5, 15.5, color="#ececec", lw=0)
    ax.text(13.2, 40, "A03 차질\n14~15주차", ha="right", va="top", color="#555", fontsize=9)
    ax.bar(weeks, base, color=GRAY, label=f"기존 미납 ({sum(base)}개)")
    ax.bar(weeks, extra, bottom=base, color=RED, label=f"추가 미납 ({sum(extra)}개)")
    for w, b, q in zip(weeks, base, extra):
        if q:
            ax.text(w + {17: -.6, 19: .6}.get(w, 0), b + q + .8, f"+{q}", ha={17: "right", 19: "left"}.get(w, "center"), color=RED, fontweight="bold")
    ax.set(ylim=(0, 47), xlim=(9, 53), xticks=[12, 14, 16, 18, 20, *range(24, 53, 4)], xlabel="납기 주차", ylabel="미납 수량(개)")
    ax.legend(frameon=False, loc="upper right")
    save_figure(fig, "figure02_weekly")


def figure_site_item():
    """그림 3. 거점별·완제품별 추가 미납."""
    site, item, weeks = Counter(), Counter(), (17, 18, 19)
    for (w, s, i), q in loss(no_action).items():
        site[s, w] += q
        item[i, s] += q
    fig, (left_ax, right_ax) = plt.subplots(1, 2, figsize=(8.4, 4), gridspec_kw={"width_ratios": [1, 1.35], "wspace": .38})
    bottom = [0, 0, 0]
    for s, color in (("C01", PINK), ("C02", RED)):
        q = [site[s, w] for w in weeks]
        left_ax.bar(weeks, q, bottom=bottom, color=color, width=.62, label=f"{s} ({sum(q)}개)")
        for w, v, b in zip(weeks, q, bottom):
            if v:
                left_ax.text(w, b + v / 2, v, ha="center", va="center", color="white" if s == "C02" else BLACK)
        bottom = [b + v for b, v in zip(bottom, q)]
    left_ax.set(xticks=weeks, xticklabels=[f"{w}주차" for w in weeks], ylabel="추가 미납(개)", ylim=(0, 52))
    left_ax.set_title("거점별", loc="left", fontsize=11, fontweight="bold")
    left_ax.legend(frameon=False, loc="upper left", ncol=2, fontsize=9, columnspacing=1)
    rank = sorted(item.items(), key=lambda t: (-t[1], t[0]))
    for y, ((i, s), q) in enumerate(rank):
        right_ax.barh(y, q, color=RED if s == "C02" else PINK, height=.68)
        right_ax.text(q + .12, y, q, va="center")
    right_ax.set_yticks(range(len(rank)), [f"{i} ({s})" for (i, s), q in rank], fontsize=9)
    right_ax.invert_yaxis()
    right_ax.set_xticks([])
    right_ax.spines["bottom"].set_visible(False)
    right_ax.tick_params(axis="y", length=0)
    right_ax.set_title("완제품별", loc="left", fontsize=11, fontweight="bold")
    save_figure(fig, "figure03_site_item")


def figure_trace():
    """그림 4. F046의 단계별 변화."""
    weeks = range(12, 21)
    steps = [("A03 → B04, X007 출하", 14, lambda r, w: r["sent"][w, "A03", "B04", X7]),
             ("B04, M009 생산", 16, lambda r, w: r["made"][w, "B04", "M009"]),
             ("C02, F046 납품", 17, lambda r, w: r["delivered"][w, "C02", "F046"])]
    fig, axes = plt.subplots(3, 1, figsize=(8, 5.2), sharex=True, gridspec_kw={"hspace": .5})
    for ax, (title, hit, f) in zip(axes, steps):
        n, z = [f(normal, w) for w in weeks], [f(no_action, w) for w in weeks]
        ax.plot(weeks, n, color="#777", marker="o", ms=4, label="정상")
        ax.plot(weeks, z, color=RED, marker="o", ms=4, lw=2, label="무대응")
        ax.set_title(title, loc="left", fontsize=10.5, fontweight="bold")
        ax.set_ylim(-.06 * max(n), max(n) * 1.25)
        ax.axvline(hit, color=RED, lw=.8, ls=":", ymax=.9)
        ax.text(hit + .12, max(n) * .42, f"{hit}주차 {n[hit - 12]} → {z[hit - 12]}", color=RED, fontsize=9.5, fontweight="bold")
    axes[0].legend(frameon=False, ncol=2, loc="upper right", bbox_to_anchor=(1, 1.4))
    axes[2].set_xticks(list(weeks))
    axes[2].set_xlabel("주차")
    save_figure(fig, "figure04_f046_trace")


def figure_cases():
    """그림 5. 대응안별로 남는 추가 미납을, 부족이 시작된 주차와 원재료로 나눈 그림."""
    groups, colors = ((14, X7), (15, X7), (15, X6)), (DARK, RED, GRAY)
    fig, ax = plt.subplots(figsize=(8, 3.3))
    names, rows = [], []
    for y, (name, cost, result) in enumerate(cases()):
        by_origin, x = Counter(), 0
        for (w, item, *_), q in origin(result).items():
            by_origin[w, item] += q
        assert set(by_origin) <= set(groups)
        for g, color in zip(groups, colors):
            if by_origin[g]:
                ax.barh(y, by_origin[g], left=x, color=color, height=.6, edgecolor="white", lw=1.5)
                ax.text(x + by_origin[g] / 2, y, by_origin[g], ha="center", va="center", color=BLACK if color == GRAY else "white")
                x += by_origin[g]
        ax.text(x + 1, y, f"{x}개", va="center", fontsize=11.5, fontweight="bold")
        ax.text(x + 7.4, y, f"비용 {cost}", va="center", fontsize=9, color="#777")
        names.append(name)
        rows.append(dict(대응안=name, 비용=cost, **{f"{w}주차_{i}_부족": by_origin[w, i] for w, i in groups}, 남는_추가_미납=x))
    ax.set_yticks(range(len(names)), names, fontsize=10.5)
    ax.invert_yaxis()
    ax.set_xlim(0, 82)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.legend([plt.Rectangle((0, 0), 1, 1, fc=c) for c in colors], [f"{w}주차 {i} 부족" for w, i in groups], loc="lower left",
              bbox_to_anchor=(0, 1), ncol=3, frameon=False, handlelength=1, handleheight=1)
    save_figure(fig, "figure05_cases")
    table("figure05_cases", rows)


def figure_cost(curve):
    """그림 6. 비용별로 남는 추가 미납의 최솟값."""
    at = {p["cost"]: p["annual"] for p in curve}
    fig, ax = plt.subplots(figsize=(8, 3.4))
    ax.step(list(at), list(at.values()), where="post", color=DARK, lw=1.8)
    ax.axvline(engine.BUDGET, color="#999", lw=1, ls="--")
    ax.text(engine.BUDGET + 1.5, 55, f"예산 {engine.BUDGET}", color="#666", fontsize=9.5, va="center")
    for cost, label, x, y, ha in ((0, "순위 변경만", 3, 58, "left"), (final_plan["cost"], "최종안", 114, 11, "right"),
                                  (167, "비용 167", 169, 8, "left"), (185, "비용 185", 188, 2, "left")):
        main = cost == final_plan["cost"]
        ax.plot(cost, at[cost], "o", color=RED if main else BLACK, ms=6, clip_on=False, zorder=5)
        ax.text(x, y, f"{label}, {at[cost]}개", color=RED if main else BLACK, fontweight="bold" if main else "normal", ha=ha)
    ax.set(xlim=(0, 212), ylim=(0, 63), xlabel="비용", ylabel="남는 추가 미납(개)")
    save_figure(fig, "figure06_cost_curve")


if __name__ == "__main__":
    setup_font()
    for f in (trace_f046, ledger_f046, origin_table, a03_table, map_table, orders_table, headroom_table, measures_table, mechanism_table,
              selection_table, split_table, plan_table, risk_table, stock_table, numbers,
              figure_weekly, figure_site_item, figure_trace, figure_cases):
        f()
    figure_cost(cost_curve())
