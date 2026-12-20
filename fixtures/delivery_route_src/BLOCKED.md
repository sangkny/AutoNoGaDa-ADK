# 참고 (부분 해소) — T-004 방문 순서 최적화 엔진

## 원인
실행 환경(`/root/.venvs/pct`, Python 3.10)에 `ortools`가 없고, 이 작업은 네트워크 설치를 허용하지 않는다. 그래서 이전에는 `import ortools` 실패로 테스트 수집이 에러였다.

## 조치
`delivery_route/optimizer.py`가 `ortools`를 선택적으로 import한다.
- `ortools`가 있으면 항상 OR-Tools 라우팅 솔버(GLS)를 쓴다.
- 없으면 순수 파이썬 대체 풀이를 쓴다: 배달지 12곳 이하는 Held-Karp 정확 해법, 그 이상은 최근접 이웃 초기해 + 2-opt/Or-opt (시간 제한 1초).

## NOT_RUN / 한계
- **OR-Tools 경로는 이 환경에서 실행하지 못했다 (NOT_RUN).** 현재 환경의 테스트는 대체 풀이로 돈다.
- 대체 풀이는 R-003의 "OR-Tools" 요건을 이 환경에서 대신 충족하는 것이 아니다. `pip install -r requirements.txt` 후 같은 테스트를 다시 돌려 OR-Tools 경로를 확인해야 한다.
- 실제 API, 실제 사진, 실사용 결과는 모두 `NOT_RUN`이다.
