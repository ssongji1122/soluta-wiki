#!/usr/bin/env python3
"""빈 작업 폴더에서 처음 시작하거나 설치한 회사의 상담을 이어갑니다."""
import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
TARGET = Path.cwd().resolve()


def ask(prompt):
    try:
        return input(prompt + "\n> ").strip()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit(0)


def launch():
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11 이상을 준비하세요.")
    if any((folder/".git").exists() for folder in (TARGET,*TARGET.parents)):
        sys.exit("Git 저장소 밖의 회사 전용 폴더에서 시작하세요.")
    first = None
    if not any(TARGET.iterdir()):
        first = ask("지금 회사에서 가장 먼저 해결하고 싶은 일은 무엇인가요?")
        if first == "/끝":
            return
        if ask("현재 빈 폴더에 설치 파일과 답을 저장할까요? 동의하면 ‘시작’을 입력하세요.") != "시작":
            print("기록을 남기지 않고 마쳤습니다.")
            return
        subprocess.run([sys.executable,"-I",str(SOURCE/"setup.py"),"init",str(TARGET)],check=True)
    else:
        for name in ("setup.py","engines.py","relations.py","START.txt"):
            local = TARGET/name
            if local.is_symlink() or not local.is_file() or local.read_bytes() != (SOURCE/name).read_bytes():
                sys.exit("빈 폴더 또는 같은 버전의 회사 폴더에서 시작하세요. 기존 파일은 그대로 두었습니다.")
        if not (TARGET/"SCOPE.md").is_file() or (TARGET/"SCOPE.md").is_symlink():
            sys.exit("회사 범위 파일을 먼저 확인하세요.")
    # 전달받은 입력을 놓치지 않도록 상담은 같은 표준 입력을 계속 사용합니다.
    sys.path.insert(0, str(TARGET))
    import setup
    if first is not None:
        status = "보류" if not first or first.startswith("보류") else "확인"
        setup.record("goal",status,"담당자",first or "나중에 확인",False)
    setup.interview()


if __name__=="__main__":
    launch()
