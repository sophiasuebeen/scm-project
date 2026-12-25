# A03 생산 차질 분석 코드

보고서에 나오는 표 1~11, 표 B, C, E, 그림 2~6과 본문 숫자를 다시 계산합니다.

## 실행 방법

Python 3.10 이상과 numpy, matplotlib이 필요합니다.

이 README가 있는 폴더에서 아래 명령을 한 줄씩 순서대로 실행합니다.

    pip install numpy matplotlib
    python starter.py
    python analysis.py
    python -m unittest -v test_public test_extra

- starter.py: 대응안 탐색과 추천 (약 2분)
- analysis.py: 표와 그림 (약 1분)
- unittest: 검증 (약 10초). 마지막에 OK가 나오면 정상입니다.

analysis.py는 starter.py가 저장한 out/search.json을 읽으므로 순서대로 실행합니다.
환경에 따라 python 대신 python3를 사용합니다.

## 파일

| 파일 | 내용 | 보고서 |
|---|---|---|
| engine.py | 제공된 시뮬레이션 엔진. 수정하지 않음 | 알고리즘 1 |
| runner.py | 제공된 실행기. 수정하지 않음 | |
| starter.py | 피해 계산(impact), 대응안 생성(response), 추천(recommend) | 식 1, 식 2, 4.4절 |
| search.py | 대응안 2,000,258,596개 비교, 비용별 최선안 | 식 5, 알고리즘 2, 그림 6 |
| analysis.py | 보고서의 표와 그림 | 3~5장 |
| test_extra.py | search.py의 계산이 engine.py와 같은지 확인 | |

## 결과

| 파일 (out/) | 내용 |
|---|---|
| summary.csv | 정상, 무대응, 후보 90개의 미납·순만회량·비용과 추천 |
| weekly.csv | 주문 5,304건의 정상, 무대응, 후보별 납품량 |
| search.json | 탐색 결과: 비교한 대응안 수, 동점 87개, 최종안 |
| tables/table01~11, tableB, tableE | 보고서의 표 1~11, 표 B, 표 E |
| tables/check_b03_stock.csv | 5.1절: 14주차 말 B03 재고가 계획보다 적을 때의 결과 |
| tables/report_numbers.csv | 표에 없는 본문 숫자와 위치 |
| tables/check_separable.csv | 표 C: X006과 X007의 피해를 따로 계산해도 되는 근거 (계획이 모든 한도보다 작음) |
| tables/figure05, figure06 | 그림 5, 그림 6의 자료 |
| tables/map_weekly_difference.csv | 3.3절 지도의 숫자 |
| figures/ | 그림 2~6 |

후보 90개는 개별 조치의 최선안 3개와, 과제의 세 기준이 모두 같은 동점안 87개입니다.
동점안 이름의 숫자는 증산량입니다. 예를 들어 w12_61_2_w13_54_0은 12주차 X006 61개와 X007 2개, 13주차 X006 54개입니다.

summary.csv의 missed는 제공된 실행기의 기준대로 1~52주차 전체의 주문 미납입니다(정상 58, 무대응 125).
보고서는 의사결정 대상인 12~52주차만 집계하므로 47, 114입니다. 추가 미납은 두 기준에서 모두 67입니다.
