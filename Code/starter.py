"""피해 계산, 대응안 생성, 추천. 실행하면 out/summary.csv와 out/weekly.csv를 저장합니다."""
import json
from engine import ROOT, Action
from runner import main
from search import X6, X7, search

ACTIONS = {}    # 후보명 → Action. recommend에서 12주차 증산량을 확인할 때 씁니다.


def impact(data, normal, actual):
    """주문 미납, 16~18주차 추가 미납, 전체 추가 미납 (보고서 식 1)."""
    missed = urgent = annual = 0
    for k, order in data["orders"].items():
        missed += max(order - actual["delivered"][k], 0)
        lost = max(normal["delivered"][k] - actual["delivered"][k], 0)      # 다른 주문의 초과분과 상쇄하지 않음
        annual += lost
        if 16 <= k[0] <= 18:
            urgent += lost
    return {"missed": missed, "urgent": urgent, "annual": annual}


def to_action(plan):
    """탐색 결과 한 건을 engine.py의 Action으로 바꿉니다."""
    prebuild = {(12, X6): plan["a12"], (13, X6): plan["a13"], (12, X7): plan["b12"], (13, X7): plan["b13"]}
    overtime = {14: plan["o14"], 15: plan["o15"]}
    return Action({k: q for k, q in prebuild.items() if q}, {w: q for w, q in overtime.items() if q}, tuple(plan["reverse"]))


def response(data, normal, no_action):
    """모든 대응안을 탐색해 개별 조치의 최선안 3개와, 과제 기준이 모두 같은 동점안을 후보로 만듭니다."""
    print("대응안 탐색 중 (약 2분)")
    found = search(data, normal)
    print(f"비교한 대응안 {found['total']:,}개, 순만회량이 가장 큰 안 {found['best_count']:,}개, 동점 {len(found['tied'])}개")
    (ROOT / "out").mkdir(exist_ok=True)
    (ROOT / "out" / "search.json").write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    for name in ("reverse_only", "overtime_only", "prebuild_only"):
        ACTIONS[name] = to_action(found[name])
    for p in found["tied"]:
        ACTIONS[f"w12_{p['a12']}_{p['b12']}_w13_{p['a13']}_{p['b13']}"] = to_action(p)      # X006, X007 순서
    return dict(ACTIONS)


def recommend(rows):
    """순만회량 최대 → 16~18주차 추가 미납 최소 → 비용 최소 → 12주차 증산량 최대."""
    def key(row):
        action = ACTIONS.get(row["case"], Action())
        week12 = sum(q for (w, i), q in action.prebuild.items() if w == 12)
        return -row["recovered"], row["urgent"], row["cost"], -week12
    return min(rows, key=key)["case"]


if __name__ == "__main__":
    main(impact, response, recommend)
