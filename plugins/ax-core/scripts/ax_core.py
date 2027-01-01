#!/usr/bin/env python3
"""회사 위키를 시작하고 상태를 모아 보여 줍니다. 위키 기능은 위키의 setup.py를 따로 실행해 씁니다."""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__"}
KINDS = {"표": (".xlsx", ".xls", ".csv", ".gsheet", ".numbers"), "문서": (".docx", ".doc", ".hwp", ".hwpx", ".gdoc", ".pages", ".txt", ".md"),
         "PDF": (".pdf",), "발표": (".pptx", ".ppt", ".gslides", ".key"),
         "사진": (".jpg", ".jpeg", ".png", ".heic", ".webp"), "영상과 소리": (".mp4", ".mov", ".m4a", ".mp3", ".wav")}
# 이름 끝에 붙는 사본과 버전 표시입니다. 기준 원본을 정해 주지 않고 후보를 묶는 데만 씁니다.
VERSION = re.compile(r"([\s_\-.]*(\(\d+\)|v\d+|ver\d+|\d{6,8}|진짜|최종본?|수정본?|복사본|사본|copy|final))+$", re.I)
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


def files(folder):
    """Git에서 제외한 파일은 보지 않습니다. Git 저장소가 아니면 폴더를 직접 훑습니다."""
    try:
        result = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                                cwd=folder, stdin=subprocess.DEVNULL, capture_output=True)
        if result.returncode == 0:
            return [Path(x) for x in result.stdout.decode("utf8", "replace").split("\0") if x]
    except OSError:
        pass
    found = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP]
        found += [(Path(root) / name).relative_to(folder) for name in names]
    return found


def named(path, key):
    """설정 파일에서 이름만 읽습니다. 값에는 키가 있을 수 있어 꺼내지 않습니다."""
    try:
        value = json.loads(path.read_text(encoding="utf8")).get(key)
    except (OSError, ValueError, AttributeError):
        return []
    return sorted(value) if isinstance(value, dict) else []


def workplace(raw):
    folder = Path(raw).expanduser().resolve()
    if not folder.is_dir():
        raise SystemExit("폴더를 찾지 못했습니다.")
    if folder == Path.home().resolve() or folder in Path.home().resolve().parents:
        raise SystemExit("개인 폴더 전체는 살펴보지 않습니다. 업무 폴더를 정하세요.")
    return folder


def command_survey(args):
    """파일을 열지 않고 이름, 크기, 날짜만 봅니다. 동기화 폴더의 파일을 내려받지 않습니다."""
    folder = workplace(args.folder)
    kinds, newest, groups, old, missed = Counter(), {}, defaultdict(list), 0, 0

    def skipped(error):
        nonlocal missed
        missed += 1

    for root, dirs, names in os.walk(folder, onerror=skipped):
        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")]
        for name in names:
            if name.startswith((".", "~$")):
                continue
            path = Path(root) / name
            try:
                info = path.lstat()
            except OSError:
                missed += 1
                continue
            kind = next((k for k, ends in KINDS.items() if path.suffix.lower() in ends), "기타")
            kinds[kind] += 1
            newest[kind] = max(newest.get(kind, 0), info.st_mtime)
            old += time.time() - info.st_mtime > 365 * 86400
            stem = VERSION.sub("", path.stem).strip().casefold()
            if kind != "기타" and len(stem) > 1:
                groups[stem, kind].append((info.st_mtime, path.relative_to(folder).as_posix()))
    print("살펴본 폴더", folder)
    print("파일", sum(kinds.values()), "개 · 1년 넘게 수정하지 않은 파일", old, "개")
    for kind, count in kinds.most_common():
        print(kind, f"{count}개 · 가장 최근 수정", time.strftime("%Y-%m-%d", time.localtime(newest[kind])))
    same = sorted((rows for (_, kind), rows in groups.items() if len(rows) > 1 and kind not in ("사진", "영상과 소리")), key=len, reverse=True)
    print("기준을 정해야 할 수 있는 비슷한 이름", len(same), "묶음")
    for rows in same[:10]:
        rows.sort(reverse=True)
        print("-", " | ".join(f"{name} ({time.strftime('%Y-%m-%d', time.localtime(when))})" for when, name in rows[:4]),
              f"외 {len(rows) - 4}개" if len(rows) > 4 else "")
    if missed:
        print("열람 권한이 없거나 읽지 못한 곳", missed)
    print("파일 내용은 열지 않았습니다. 어느 것이 기준인지는 담당자가 정합니다.")
    return 0


def command_scan(args):
    """이미 쓰는 구성을 찾습니다. 파일을 바꾸지 않고 문서 내용도 출력하지 않습니다."""
    folder = workplace(args.folder)
    listing = files(folder)
    guides = [name for name in ("CLAUDE.md", "AGENTS.md", ".claude/rules") if (folder / name).exists()]
    skills = sorted({p.parent.name for base in (".claude/skills", ".agents/skills") for p in (folder / base).glob("*/SKILL.md")})
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    plugins = sorted({x.split("@")[0] for x in named(config / "plugins" / "installed_plugins.json", "plugins")})
    personal = sorted(p.parent.name for p in (config / "skills").glob("*/SKILL.md"))
    have = {*plugins, *personal, *skills}
    ready = [x for x in ("superpowers", "gstack", "gbrain") if x in have or (x == "gbrain" and shutil.which(x))]
    servers = named(folder / ".mcp.json", "mcpServers")
    hooks = sorted({x for name in ("settings.json", "settings.local.json") for x in named(folder / ".claude" / name, "hooks")})
    flows = [p for p in listing if p.parent.as_posix() == ".github/workflows" and p.suffix in (".yml", ".yaml")]
    notes = Counter(p.parent.as_posix() for p in listing if p.suffix.lower() == ".md"
                    and not SKIP & set(p.parts) and p.parts[0] not in (".claude", ".agents", ".github"))
    notes = [(name, count) for name, count in notes.most_common() if count >= 5]
    print("살펴본 폴더", folder)
    print("AI 안내 파일", ", ".join(guides) or "없음")
    print("AI 스킬", f"{len(skills)}개 · {', '.join(skills[:10])}" if skills else "없음")
    print("Claude에 설치한 플러그인", ", ".join(plugins) or "없음")
    print("개인 스킬", f"{len(personal)}개" if personal else "없음")
    print("다시 설치하지 않을 기본 도구", ", ".join(ready) or "없음")
    print("폴더에 등록한 연결", ", ".join(servers) or "없음")
    print("자동 실행 규칙", ", ".join(hooks) or "없음")
    print("GitHub 자동 작업", f"{len(flows)}개" if flows else "없음")
    for name, count in notes[:5]:
        print("노트 폴더", name, f"· {count}개")
    if not notes:
        print("노트 폴더 없음")
    elif len(notes) > 5:
        print("그 밖의 노트 폴더", f"{len(notes) - 5}곳")
    print("Claude 계정에 연결한 앱과 컴퓨터의 예약 작업은 이 결과에 없습니다.")
    return 0


def existing(folder):
    path = folder / ".ax" / "existing.json"
    try:
        data = json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}
        if not data:
            return path, {}
        if (isinstance(data["folder"], str) and
                all(isinstance(data[k], list) and all(isinstance(x, str) for x in data[k])
                    for k in ("notes", "tools"))):
            return path, data
    except (ValueError, KeyError, TypeError):
        pass
    raise SystemExit("기존 구성 기록을 읽지 못했습니다. .ax/existing.json을 확인하세요.")


def write(path, value):
    if path.parent.is_symlink() or path.is_symlink():
        raise SystemExit("연결된 경로에는 기록하지 않습니다.")
    path.parent.mkdir(exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")
    os.replace(temp, path)


def command_keep(args):
    """기존 구성의 위치와 도구 이름만 적습니다. 파일을 옮기거나 복사하지 않습니다."""
    folder, source = Path.cwd(), Path(args.folder).expanduser().resolve()
    if not company(folder):
        raise SystemExit("회사 폴더에서 실행하세요.")
    path, previous = existing(folder)
    if previous.get("notes") and Path(previous["folder"]) != source:
        raise SystemExit("기존 위키 위치를 유지했습니다. 등록된 업무 폴더에서 도구를 추가하세요.")
    for name in args.notes:
        place = (source / name).resolve()
        if not place.is_dir() or (place != source and source not in place.parents):
            raise SystemExit(f"기존 폴더 안에서 노트 폴더를 찾지 못했습니다. {name}")
    notes = list(dict.fromkeys([*previous.get("notes", []), *args.notes]))
    tools = list(dict.fromkeys([*previous.get("tools", []), *args.tools]))
    write(path, {**previous, "folder": str(source), "notes": notes, "tools": tools})
    print("기존 구성을 그대로 쓰도록 기록했습니다. 원래 파일은 바꾸지 않았습니다.")
    return 0


def command_link(args):
    folder, project = Path.cwd(), Path(args.project).expanduser().resolve()
    if not company(folder):
        raise SystemExit("회사 폴더에서 실행하세요.")
    if not (project / ".git").exists():
        raise SystemExit("Git으로 관리하는 개발 프로젝트 폴더를 적으세요.")
    path, data = links(folder)
    if str(project) not in data:
        write(path, [*data, str(project)])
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
    _, kept = existing(folder)
    if kept:
        print("\n[그대로 쓰는 기존 구성]")
        print("도구", ", ".join(kept["tools"]) or "없음")
        for name in kept["notes"]:
            place = Path(kept["folder"]) / name
            print("노트", place, "" if place.is_dir() else "· 이 컴퓨터에서 폴더를 찾지 못했습니다.")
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
    commands.add_parser("scan", help="이미 쓰는 구성을 읽기만 해서 찾습니다").add_argument("folder", nargs="?", default=".")
    commands.add_parser("survey", help="자료 폴더를 열지 않고 종류와 사본 후보를 봅니다").add_argument("folder")
    keep = commands.add_parser("keep", help="그대로 쓸 기존 구성을 회사 폴더에 적습니다")
    keep.add_argument("folder")
    keep.add_argument("--notes", nargs="*", default=[])
    keep.add_argument("--tools", nargs="*", default=[])
    commands.add_parser("link", help="개발 프로젝트를 회사 폴더에 연결합니다").add_argument("project")
    commands.add_parser("status", help="위키와 보안 상태를 봅니다")
    args = parser.parse_args()
    return {"info": command_info, "init": command_init, "scan": command_scan, "survey": command_survey, "keep": command_keep, "link": command_link, "status": command_status}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
