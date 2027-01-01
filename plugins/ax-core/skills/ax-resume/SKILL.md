---
name: ax-resume
description: 이미 만든 회사 폴더에서 멈춘 상담과 설치를 이어 갑니다. "이어서 해줘", "AX 계속", "위키 업데이트", "새 버전으로 바꿔줘" 요청에 사용합니다.
---

# AX 이어 가기

윈도우는 `py -3`, 맥은 `python3`을 씁니다. 아래의 `PY`를 이 명령으로 바꿔 읽습니다.

## 이어 가기
1. `PY "${CLAUDE_PLUGIN_ROOT}/scripts/ax_core.py" info`로 운영체제를 다시 확인합니다. 지난번과 다른 컴퓨터일 수 있습니다.
2. `PY "${CLAUDE_PLUGIN_ROOT}/scripts/ax_core.py" status`로 어디까지 했는지 먼저 보여 줍니다.
3. 이어 가면 전에 승인한 도구가 설치될 수 있다고 알리고, 계속할지 묻습니다.
4. 승인받으면 회사 폴더의 `SKILL.md`를 읽고 `PY setup.py next`부터 진행합니다. 질문은 한 번에 하나만 합니다.

## 새 버전 받기
1. 회사 폴더를 백업했는지 묻습니다.
2. 회사 폴더에서 `npx --ignore-scripts https://github.com/ssongji1122/soluta-wiki --update`를 실행해도 되는지 승인받습니다.
3. 직접 고친 파일이 있어 멈추면 덮어쓰지 않습니다. 어떤 파일인지 알리고 담당자와 함께 차이를 확인합니다.
4. 갱신한 뒤에는 이전 설치 승인이 끝납니다. 필요한 범위를 다시 승인받습니다.
