#!/usr/bin/env python3
"""빈 작업 폴더에서 처음 시작하거나 설치한 회사의 상담을 이어갑니다."""
import hashlib
import json
import tempfile
import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
sys.path.insert(0, str(SOURCE))
import guided  # noqa: E402
TARGET = Path.cwd().resolve()


def ask(prompt):
    try:
        return input(prompt + "\n> ").strip()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit(0)


# 나중에 추가되어 이전 설치본에는 없을 수 있는 파일입니다.
ADDED = {"verify_slack.py","slack_setup.py","Company-Wiki/hybrid.mjs","Company-Wiki/semantic.mjs","Company-Wiki/decisions.mjs","Company-Wiki/worker.mjs","guided.py","drive.py","distill.py","modules.py","modules.json","engines.py","relations.py",*((Path(host)/"skills"/name/"SKILL.md").as_posix()
         for host in ("",".agents",".claude") for name in guided.EXTRA_SKILLS)}


def known(data, hashes):
    """공개했던 파일과 같은지 봅니다. 윈도우에서 줄바꿈만 CRLF로 바뀐 사본도 같은 파일로 봅니다."""
    return any(hashlib.sha256(x).hexdigest() in hashes for x in (data,data.replace(b"\r\n",b"\n")))


def update():
    previous=json.loads((SOURCE/"previous.json").read_text(encoding="utf8"))
    if not (TARGET/"SCOPE.md").is_file() or (TARGET/"SCOPE.md").is_symlink():
        sys.exit("기존 회사 폴더를 확인하세요.")
    files={key:SOURCE/key for key in [*previous,"verify_slack.py","slack_setup.py","Company-Wiki/hybrid.mjs","Company-Wiki/semantic.mjs","Company-Wiki/decisions.mjs","Company-Wiki/worker.mjs","guided.py","drive.py","distill.py","modules.py","modules.json"]}
    for name in guided.EXTRA_SKILLS:
        for host in ("",".agents",".claude"):
            files[(Path(host)/"skills"/name/"SKILL.md").as_posix()]=SOURCE/"skills"/name/"SKILL.md"
    changes={}
    for key,source in files.items():
        dest=TARGET/key
        if dest.resolve()!=dest or dest.is_symlink():
            sys.exit("연결된 경로는 갱신하지 않습니다.")
        if not dest.exists() and key in previous and key not in ADDED:
            sys.exit(f"기존 설치 파일을 찾지 못했습니다. {key}")
        current=dest.read_bytes() if dest.exists() else None
        if current==source.read_bytes():
            continue
        # .agents와 .claude의 스킬은 skills 원본과 같은 사본이므로 원본의 이전 기록도 함께 봅니다.
        original=key.removeprefix(".agents/").removeprefix(".claude/")
        if current is not None and not known(current,[*previous.get(key,[]),*previous.get(original,[]),hashlib.sha256(source.read_bytes()).hexdigest()]):
            sys.exit(f"직접 바꾼 파일을 보존하기 위해 갱신하지 않았습니다. {key}")
        changes[key]=current
    if not changes:
        return
    backup=Path(tempfile.mkdtemp(prefix=".soluta-backup-",dir=TARGET))
    for key,current in changes.items():
        if current is not None:
            original=backup/key
            original.parent.mkdir(parents=True,exist_ok=True)
            original.write_bytes(current)
    for key,current in changes.items():
        dest=TARGET/key
        dest.parent.mkdir(parents=True,exist_ok=True)
        if (dest.read_bytes() if dest.exists() else None)!=current:
            sys.exit(f"업데이트 중 변경된 파일을 보존했습니다. 백업 위치 {backup}")
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as tmp:
            tmp.write(files[key].read_bytes())
        guided.replace(tmp.name,dest)
    print("도구와 스킬 갱신을 마쳤습니다. 원본 보관 위치",backup)
    print("설치 코드가 바뀌면 이전 설치 승인은 이어지지 않습니다. 필요한 범위를 다시 승인하세요.")


def launch():
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11 이상을 준비하세요.")
    if any((folder/".git").exists() for folder in (TARGET,*TARGET.parents)):
        sys.exit("Git 저장소 밖의 회사 전용 폴더에서 시작하세요.")
    if sys.argv[1:]==["--update"]:
        update()
        return
    if sys.argv[1:]:
        sys.exit("처음에는 옵션 없이 시작하고 기존 폴더를 갱신할 때만 --update를 쓰세요.")
    first = None
    mode = None
    if not any(TARGET.iterdir()):
        first = ask("지금 회사에서 가장 먼저 해결하고 싶은 일은 무엇인가요?")
        if first == "/끝":
            return
        print("‘시작’은 질문과 파일 저장만 진행합니다. ‘기본 설치’는 노트와 Superpowers, gstack, GBrain, 디자인·서류 모듈을 설치합니다.")
        print("‘검색 포함’은 Crow도 설치합니다. 필요한 Bun과 uv를 회사 폴더에 내려받을 수 있습니다.")
        print("이 컴퓨터의 해당 폴더에만 설치 허용을 기억합니다. 자료 열람, 로그인과 외부 발송은 포함하지 않습니다.")
        mode = ask("어느 범위로 시작할까요? 시작 / 기본 설치 / 검색 포함")
        if mode not in ("시작","기본 설치","검색 포함"):
            print("기록을 남기지 않고 마쳤습니다.")
            return
        subprocess.run([sys.executable,"-I",str(SOURCE/"setup.py"),"init",str(TARGET)],check=True)
    else:
        for name in ("setup.py","verify_slack.py","slack_setup.py","engines.py","relations.py","guided.py","drive.py","distill.py","modules.py","modules.json","START.txt"):
            local = TARGET/name
            if local.is_symlink() or not local.is_file() or local.read_bytes() != (SOURCE/name).read_bytes():
                sys.exit("빈 폴더에서 시작하거나 기존 설치본인지 확인한 뒤 --update로 갱신하세요. 기존 파일은 그대로 두었습니다.")
        if not (TARGET/"SCOPE.md").is_file() or (TARGET/"SCOPE.md").is_symlink():
            sys.exit("회사 범위 파일을 먼저 확인하세요.")
    # 전달받은 입력을 놓치지 않도록 상담은 같은 표준 입력을 계속 사용합니다.
    sys.path.insert(0, str(TARGET))
    sys.modules.pop("guided",None)
    import setup
    if first is not None:
        status = "보류" if not first or first.startswith("보류") else "확인"
        setup.record("goal",status,"담당자",first or "나중에 확인",False)
    if mode in ("기본 설치","검색 포함"):
        setup.guided.grant("core,crow" if mode=="검색 포함" else "core")
    setup.interview()


if __name__=="__main__":
    guided.console()
    launch()
