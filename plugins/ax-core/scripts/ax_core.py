#!/usr/bin/env python3
"""회사 위키를 시작하고 상태를 모아 보여 줍니다. 위키 기능은 위키의 setup.py를 따로 실행해 씁니다."""
import argparse
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

WIKI_FILES = ("setup.py", "engines.py", "guided.py", "START.txt")


def console():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if (stream is not None and hasattr(stream, "reconfigure")
                and (stream.encoding or "").lower().replace("-", "") != "utf8"):
            stream.reconfigure(encoding="utf-8")


def system():
    """저장하지 않고 실행할 때마다 확인합니다. 회사 폴더를 여러 컴퓨터가 함께 쓸 수 있습니다."""
    return {"Windows": "윈도우", "Darwin": "맥"}.get(platform.system())


def wiki_source():
    """설치된 위키 플러그인을 찾습니다. 개발할 때는 AX_WIKI로 폴더를 지정합니다."""
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    places = [Path(os.environ["AX_WIKI"])] if os.environ.get("AX_WIKI") else []
    try:
        installed = json.loads((config / "plugins" / "installed_plugins.json").read_text(encoding="utf8"))["plugins"]
        places += [Path(item["installPath"]) for name, items in installed.items()
                   if name.split("@")[0] == "soluta-wiki" for item in items]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return next((p for p in places if all((p / name).is_file() for name in WIKI_FILES)), None)


def company(folder):
    return (folder / "SCOPE.md").is_file() and (folder / "setup.py").is_file()


def wiki(folder, *args):
    """회사 폴더에 들어 있는 위키 명령을 별도 프로세스로 실행합니다."""
    return subprocess.run([sys.executable, str(folder / "setup.py"), *args], cwd=folder, stdin=subprocess.DEVNULL,
                          capture_output=True, encoding="utf8", errors="replace",
                          env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"})


def links(folder):
    path = folder / ".ax" / "projects.json"
    try:
        data = json.loads(path.read_text(encoding="utf8")) if path.is_file() else []
    except ValueError:
        data = None
    if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
        raise SystemExit("프로젝트 연결 기록을 읽지 못했습니다. .ax/projects.json을 확인하세요.")
    return path, data


def command_info(args):
    name = system()
    if not name:
        print("지원하지 않는 운영체제입니다. 윈도우나 맥에서 진행하세요.")
        return 1
    source = wiki_source()
    print("운영체제", name)
    print("Python 명령", "py -3" if name == "윈도우" else "python3")
    print("프로그램 설치", "winget" if name == "윈도우" else "Homebrew")
    print("회사 위키", "준비됨" if source else "설치 필요")
    print("지금 폴더", "회사 폴더" if company(Path.cwd()) else "빈 폴더" if not any(Path.cwd().iterdir()) else "다른 파일이 있는 폴더")
    return 0


def command_init(args):
    if not system():
        raise SystemExit("지원하지 않는 운영체제입니다. 윈도우나 맥에서 진행하세요.")
    source = wiki_source()
    if not source:
        raise SystemExit("회사 위키 플러그인을 먼저 설치하세요. claude plugin install soluta-wiki@ax")
    target = Path(args.folder).expanduser().absolute()
    if company(target):
        raise SystemExit("이미 시작한 회사 폴더입니다. 이어 가기를 사용하세요.")
    if target.exists() and any(target.iterdir()):
        raise SystemExit("비어 있지 않은 폴더입니다. 새 폴더를 정하세요. 기존 파일은 그대로 두었습니다.")
    if any((folder / ".git").exists() for folder in (target, *target.parents)):
        raise SystemExit("Git 저장소 밖의 폴더를 정하세요. 회사 자료가 코드와 함께 올라가지 않게 하려는 것입니다.")
    result = wiki(source, "init", str(target))
    print((result.stdout + result.stderr).strip())
    return result.returncode


def command_link(args):
    folder, project = Path.cwd(), Path(args.project).expanduser().resolve()
    if not company(folder):
        raise SystemExit("회사 폴더에서 실행하세요.")
    if not (project / ".git").exists():
        raise SystemExit("Git으로 관리하는 개발 프로젝트 폴더를 적으세요.")
    path, data = links(folder)
    if path.parent.is_symlink() or path.is_symlink():
        raise SystemExit("연결된 경로에는 기록하지 않습니다.")
    if str(project) not in data:
        path.parent.mkdir(exist_ok=True)
        temp = path.with_name("projects.json.tmp")
        temp.write_text(json.dumps([*data, str(project)], ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")
        os.replace(temp, path)
    print("연결했습니다.", project.name)
    return 0


def command_status(args):
    """읽기만 합니다. next나 doctor는 도구 설치를 이어 갈 수 있어 부르지 않습니다."""
    folder = Path.cwd()
    if not company(folder):
        raise SystemExit("회사 폴더에서 실행하세요. 처음이면 시작하기를 사용하세요.")
    result = wiki(folder, "list")
    if result.returncode:
        raise SystemExit("위키 상태를 읽지 못했습니다.\n" + result.stderr.strip())
    print("[회사 위키]")
    print(result.stdout.strip())
    _, projects = links(folder)
    print("\n[개발 프로젝트 보안]")
    if not projects:
        print("연결한 프로젝트가 없습니다.")
    for raw in projects:
        project = Path(raw)
        if not project.is_dir():
            print(f"{project.name} · 이 컴퓨터에서 폴더를 찾지 못했습니다.")
            continue
        try:
            steps = json.loads((project / ".ax" / "security.json").read_text(encoding="utf8"))
            done = sum(1 for n in range(1, 9) if steps.get(str(n), {}).get("status") == "확인")
        except FileNotFoundError:
            done = 0
        except (ValueError, AttributeError):
            print(f"{project.name} · 보안 기록을 읽지 못했습니다.")
            continue
        report = project / ".ax" / "security-report.md"
        line = next((x for x in report.read_text(encoding="utf8").splitlines() if x.startswith("전체 결과")), "") if report.is_file() else ""
        print(f"{project.name} · 보안 단계 {done}/8 · {line.replace('*', '') or '점검 기록 없음'}")
    return 0


def main():
    console()
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("info", help="운영체제와 준비 상태를 봅니다")
    commands.add_parser("init", help="새 회사 폴더를 만듭니다").add_argument("folder")
    commands.add_parser("link", help="개발 프로젝트를 회사 폴더에 연결합니다").add_argument("project")
    commands.add_parser("status", help="위키와 보안 상태를 봅니다")
    args = parser.parse_args()
    return {"info": command_info, "init": command_init, "link": command_link, "status": command_status}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
