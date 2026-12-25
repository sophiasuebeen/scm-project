"""공통 실행기. 세 함수의 결과를 받아 같은 기준으로 재계산하고 표를 저장합니다."""
import re
import sys
from engine import Action, load, replay, save

RESERVED = {"site", "week", "item", "order", "normal", "no_action"}


def action_key(action):
    def positive(d):
        return tuple(sorted((k, q) for k, q in d.items() if q))
    return positive(action.prebuild), positive(action.overtime), tuple(sorted(set(action.reverse)))


def run(impact, response, recommend, check=False):
    data = load()
    normal = replay(data)
    no_action = replay(data, shocked=True)
    print("weeks", data["weeks"], "sites", len(data["site"]), "items", len(data["item"]),
          "active", len(data["bom"]), "final_rows", len(data["orders"]))
    if check:
        return
    runs = {"normal":normal, "no_action":no_action}
    seen = {action_key(Action())}
    candidates = response(data, normal, no_action)
    if not isinstance(candidates, dict):
        raise TypeError("response는 {후보명: Action} 형식의 딕셔너리를 반환하세요.")
    for name, action in candidates.items():
        if not isinstance(name, str) or not re.fullmatch("[a-z][a-z0-9_]*", name) or name in RESERVED:
            raise ValueError(f"후보명 확인: {name}")
        if not isinstance(action, Action):
            raise TypeError(f"{name}의 값은 Action 객체여야 합니다.")
        try:
            trial = replay(data, shocked=True, action=action)
        except ValueError as exc:
            print("실행 불가로 제외:", name, exc)
            continue
        key = action_key(action)
        if key in seen:
            print("중복으로 제외:", name)
            continue
        seen.add(key)
        # 평가에는 비용과 납품 내역만 유지합니다.
        runs[name] = {"cost":trial["cost"], "delivered":trial["delivered"]}
    if len(runs) < 4:
        raise ValueError("무대응 외에 서로 다른 실행 가능 후보가 두 개 이상 필요합니다.")
    summary = []
    for name, result in runs.items():
        values = impact(data, normal, result)
        for field in ("missed","urgent","annual"):
            if type(values[field]) is not int or values[field]<0:
                raise ValueError(f"{name}의 {field}는 0 이상의 정수여야 합니다.")
        summary.append(dict(case=name, missed=values["missed"], urgent=values["urgent"],
                            annual=values["annual"], recovered="", cost=result["cost"]))
    for row in summary[1:]:
        row["recovered"] = summary[1]["annual"] - row["annual"]
    chosen = recommend([r.copy() for r in summary[1:]])
    if chosen == "normal" or chosen not in runs:
        raise ValueError("무대응 또는 실행 가능 후보명 하나를 반환하세요.")
    for row in summary:
        row["recommended"] = int(row["case"] == chosen)
    weekly = []
    for k, q in data["orders"].items():
        w,s,i = k
        weekly.append(dict(week=w, site=s, item=i, order=q,
                           **{name:r["delivered"][k] for name,r in runs.items()}))
    save("weekly.csv",weekly)
    save("summary.csv",summary)
    print("선택",chosen,"/ out/weekly.csv, out/summary.csv 저장 완료")
    return summary, weekly


def main(impact, response, recommend):
    run(impact, response, recommend, "--check" in sys.argv)
