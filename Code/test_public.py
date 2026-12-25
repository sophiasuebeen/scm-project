"""impact 계산을 확인하는 공개 예시입니다. 추가 테스트 작성은 선택 사항입니다."""
import unittest
from starter import impact


class PublicExample(unittest.TestCase):
    def test_example(self):
        a, b = (16,"P","U"), (19,"Q","V")
        data = {"orders":{a:10,b:9}}
        normal = {"delivered":{a:8,b:7}}
        actual = {"delivered":{a:5,b:8}}
        self.assertEqual(impact(data,normal,actual),dict(missed=6, urgent=3, annual=3))


if __name__ == "__main__":
    unittest.main()
