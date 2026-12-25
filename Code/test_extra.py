"""search.py의 빠른 계산이 제공된 engine.py와 같은지 확인합니다."""
import random
import unittest
from engine import Action, load, replay
from search import X6, X7, LossTable, simulate
from starter import impact, recommend

data = load()
normal, no_action = replay(data), replay(data, shocked=True)


def random_plan(rng):
    """예산과 한도를 지키는 대응안을 무작위로 만듭니다."""
    while True:
        a12, a13, b12, b13 = rng.randint(0, 61), rng.randint(0, 83), rng.randint(0, 68), rng.randint(0, 35)
        o14, o15 = rng.randint(0, 30), rng.randint(0, 30)
        if a12 + b12 <= 84 and a13 + b13 <= 83 and a12 + a13 + b12 + b13 + 3 * (o14 + o15) <= 120:
            return a12, a13, b12, b13, o14, o15, rng.choice([(), (14,), (15,), (14, 15)])


class MyTests(unittest.TestCase):
    def test_simulate_equals_engine(self):
        """정상·무대응에서 모든 생산량과 납품량이 engine.replay()와 같다."""
        for shock, expected in (((), normal), ((14, 15), no_action)):
            result = simulate(data, shock=shock)
            self.assertTrue(all(result["made"][k] == q for k, q in expected["made"].items()))
            self.assertTrue(all(result["delivered"][k] == q for k, q in expected["delivered"].items()))

    def test_sum_of_two_items_equals_engine(self):
        """무작위 대응안 300개에서, 품목별로 계산해 더한 추가 미납이 engine.replay()와 같다."""
        rng = random.Random(12)
        for _ in range(300):
            a12, a13, b12, b13, o14, o15, reverse = random_plan(rng)
            value = (LossTable(data, normal, X6, [a12], [a13]).get(o14, o15, reverse)[0]
                     + LossTable(data, normal, X7, [b12], [b13]).get(o14, o15, reverse)[0])
            action = Action({(12, X6): a12, (13, X6): a13, (12, X7): b12, (13, X7): b13}, {14: o14, 15: o15}, reverse)
            expected = impact(data, normal, replay(data, shocked=True, action=action))
            self.assertEqual((value // 1000, value % 1000), (expected["annual"], expected["urgent"]))

    def test_recommend_order(self):
        """순만회량, 16~18주차 추가 미납, 비용 순서로 고른다."""
        rows = [dict(case="a", recovered=5, urgent=1, cost=1), dict(case="b", recovered=9, urgent=3, cost=9),
                dict(case="c", recovered=9, urgent=2, cost=9), dict(case="d", recovered=9, urgent=2, cost=8)]
        self.assertEqual(recommend(rows), "d")


if __name__ == "__main__":
    unittest.main()
