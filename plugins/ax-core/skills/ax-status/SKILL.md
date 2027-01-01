---
name: ax-status
description: 회사 위키와 연결한 개발 프로젝트의 진행 상태를 읽기만 해서 보여 줍니다. "어디까지 했지", "AX 상태", "남은 일" 요청에 사용합니다.
---

# AX 상태

윈도우는 `py -3`, 맥은 `python3`을 씁니다. 아래의 `PY`를 이 명령으로 바꿔 읽습니다.

1. 회사 폴더에서 `PY "${CLAUDE_PLUGIN_ROOT}/scripts/ax_core.py" status`를 실행합니다.
2. 끝난 일, 남은 일, 막힌 일을 나눠 쉬운 말로 짧게 전하고 다음에 할 일 하나를 제안합니다.
3. 개발 프로젝트를 연결해 달라고 하면 `PY "${CLAUDE_PLUGIN_ROOT}/scripts/ax_core.py" link "프로젝트 폴더"`를 실행합니다.

상태를 볼 때는 위키의 `next`, `record`, `doctor`, `auto`를 실행하지 않습니다. 이미 승인한 도구 설치가 이어질 수 있습니다.
