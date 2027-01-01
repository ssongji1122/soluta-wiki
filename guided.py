"""회사별 설치 허용 범위와 누락 자료의 다음 확인 지점을 관리합니다."""
import hashlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
PYTHON = "py -3" if WINDOWS else "python3"
APPS = {"Obsidian": "obsidian", "Notion": "notion", "Slack": "slack", "Drive": "google-drive", "OneDrive":"onedrive"}
CORE = ("install", "superpowers", "gstack", "gbrain", "modules")
TOOLS = (*CORE, "crow", "graphify")
EXTRA_SKILLS = ("soluta-llm-wiki", "soluta-crow", "soluta-graphify", "soluta-brand", "soluta-modules", "soluta-slack", "work-footer")
TASKS = ("source", "access", "read", "map", "workflow", "memory", "find", "decision", "publish", "deny", "change", "result", "handover")
PENDING = ROOT / "materials.json"
# 윈도우에서는 승인 뒤에도 앱을 일괄 설치하지 않고 이 이름으로 설치 명령을 안내합니다.
WINGET = {"Obsidian":"Obsidian.Obsidian", "Notion":"Notion.Notion", "Slack":"SlackTechnologies.Slack",
          "Drive":"Google.GoogleDrive", "OneDrive":"Microsoft.OneDrive"}
WINDOWS_APPS = {
    "Obsidian": (("LOCALAPPDATA","Programs/Obsidian/Obsidian.exe"),("LOCALAPPDATA","Obsidian/Obsidian.exe"),
                 ("PROGRAMFILES","Obsidian/Obsidian.exe")),
    "Notion": (("LOCALAPPDATA","Programs/Notion/Notion.exe"),("PROGRAMFILES","Notion/Notion.exe")),
    "Slack": (("LOCALAPPDATA","slack/slack.exe"),("PROGRAMFILES","Slack/slack.exe"),
              ("LOCALAPPDATA","Microsoft/WindowsApps/slack.exe")),
    "Drive": (("PROGRAMFILES","Google/Drive File Stream/*/GoogleDriveFS.exe"),),
    "OneDrive": (("LOCALAPPDATA","Microsoft/OneDrive/OneDrive.exe"),("PROGRAMFILES","Microsoft OneDrive/OneDrive.exe")),
}


def console():
    """윈도우의 기본 문자 집합과 관계없이 한글 입력과 출력을 UTF-8로 맞춥니다."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if (stream is not None and hasattr(stream,"reconfigure")
                and (stream.encoding or "").lower().replace("-","")!="utf8"):
            stream.reconfigure(encoding="utf-8")


def read_input():
    """표준 입력을 읽습니다. 윈도우 셸에서 한글이 사라진 입력은 기록하지 않습니다."""
    data=sys.stdin.buffer.read()
    try:
        text=data.decode("utf-8-sig")
    except UnicodeDecodeError:
        if not WINDOWS:
            raise
        text=data.decode("cp949")
    text=text.strip()
    if WINDOWS and "??" in text and text.isascii():
        sys.exit("한글이 물음표로 바뀌어 기록하지 않았습니다. PowerShell에서 "
                 "$OutputEncoding=[Text.UTF8Encoding]::new() 를 먼저 실행한 뒤 다시 전달하세요.")
    return text


def replace(source, target):
    """동기화나 백신이 파일을 잠시 잡고 있으면 짧게 기다린 뒤 교체합니다."""
    for wait in (0.1,0.3,1,None):
        try:
            Path(source).replace(target)
            return
        except PermissionError:
            if not WINDOWS or wait is None:
                raise
            time.sleep(wait)


def write_text(path, text):
    path=Path(path)
    if path.is_symlink():
        raise ValueError("연결된 파일은 변경하지 않습니다.")
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf8") as out:
        out.write(text)
    try:
        replace(out.name,path)
    except OSError:
        Path(out.name).unlink(missing_ok=True)
        raise


def company():
    if (ROOT/".git").exists() or not (ROOT/"SCOPE.md").is_file() or (ROOT/"SCOPE.md").is_symlink():
        raise ValueError("설치한 회사 폴더에서 실행하세요.")


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_json(path, value):
    if path.is_symlink():
        raise ValueError("연결된 파일은 변경하지 않습니다.")
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2))


def receipt():
    # 설치 파일과 함께 복제한 데이터는 권한으로 사용하지 않습니다.
    identity = f"{ROOT}:{ROOT.stat().st_dev}:{ROOT.stat().st_ino}"
    digest = hashlib.sha256(identity.encode()).hexdigest()
    return Path.home()/".config"/"soluta-wiki"/(digest+".json")


def revision():
    checksum=hashlib.sha256()
    for file in ("setup.py","engines.py","guided.py","drive.py","distill.py","relations.py","modules.py"):
        checksum.update((ROOT/file).read_bytes())
    return checksum.hexdigest()


def allowed():
    company()
    path=receipt()
    if not path.is_file() or path.is_symlink():
        return set()
    data=json.loads(path.read_text(encoding="utf8"))
    if data.get("version")!=revision():
        return set()
    return set(data["tools"])


def expired():
    """설치 코드가 바뀌어 다시 승인받아야 하는 이전 범위입니다. 권한으로 사용하지 않습니다."""
    company()
    path=receipt()
    if not path.is_file() or path.is_symlink():
        return []
    data=json.loads(path.read_text(encoding="utf8"))
    return sorted(data.get("tools",[])) if data.get("version")!=revision() else []


def grant(names, owner=False):
    company()
    tokens={x.strip().lower() for x in names.split(",")}
    if "core" in tokens:
        tokens.remove("core")
        tokens.update(CORE)
    if not tokens or tokens-set(TOOLS)-set(APPS.values()):
        raise ValueError("core, install, superpowers, gstack, gbrain, modules, crow, graphify 또는 선택한 앱 이름을 확인하세요.")
    if "graphify" in tokens and not owner:
        raise ValueError("Graphify 설치에는 대표 전용 승인이 필요합니다.")
    approved=modules_allowed()
    if "modules" in tokens:
        import modules
        approved.update({name:modules.digest(spec) for name,spec in modules.bundled().items()})
    write_json(receipt(), {"version":revision(),"tools":sorted(tokens),"modules":approved,"time":timestamp()})


def modules_allowed():
    """승인한 모듈과 그때의 내용입니다. 출처나 버전이 바뀌면 다시 승인받습니다."""
    company()
    path=receipt()
    if not path.is_file() or path.is_symlink():
        return {}
    data=json.loads(path.read_text(encoding="utf8"))
    return dict(data.get("modules",{})) if data.get("version")==revision() else {}


def grant_modules(rows):
    """다른 설치 범위는 그대로 두고 고른 모듈만 승인 범위에 더합니다."""
    write_json(receipt(), {"version":revision(),"tools":sorted(allowed()),
                           "modules":{**modules_allowed(),**rows},"time":timestamp()})


def revoke():
    company()
    write_json(receipt(), {"version":revision(),"tools":[],"time":timestamp()})


def windows_app(name):
    for variable,pattern in WINDOWS_APPS.get(name,()):
        base=os.environ.get(variable)
        if not base:
            continue
        found=sorted(Path(base).glob(pattern))
        if found:
            return f"{name} 실행 파일 확인 · 로그인과 동작은 별도 검증"
    return None


def app_present(name):
    if WINDOWS:
        return windows_app(name)
    for folder in (Path("/Applications"), Path.home()/"Applications"):
        bundle=folder/(("Google Drive" if name=="Drive" else name)+".app")/"Contents"
        if not (bundle/"Info.plist").is_file():
            continue
        with (bundle/"Info.plist").open("rb") as stream:
            info=plistlib.load(stream)
        executable=bundle/"MacOS"/info["CFBundleExecutable"]
        if executable.is_file() and os.access(executable, os.X_OK):
            return f"{name} {info.get('CFBundleShortVersionString','')} 실행 파일 확인 · 로그인과 동작은 별도 검증"
    return None


def app_install(name):
    proof=app_present(name)
    if proof:
        return proof
    if WINDOWS:
        raise ValueError(f"{name} 앱이 없습니다. 담당자가 winget install --id {WINGET[name]} -e --source winget 을 실행하거나 공식 사이트에서 설치한 뒤 다시 확인하세요.")
    if sys.platform!="darwin" or not shutil.which("brew"):
        raise ValueError("지원하는 설치 관리자가 없습니다. 공식 앱 설치를 확인하세요.")
    if name in ("Drive","OneDrive"):
        raise ValueError("시스템 드라이브 설치는 관리자 권한을 확인한 뒤 다시 시도하세요.")
    subprocess.run(["brew","install","--cask",APPS[name]],check=True,stdin=subprocess.DEVNULL,
                   env={**os.environ,"HOMEBREW_NO_AUTO_UPDATE":"1","HOMEBREW_NO_ANALYTICS":"1",
                        "HOMEBREW_NO_INSTALL_CLEANUP":"1"},timeout=720)
    proof=app_present(name)
    if not proof:
        raise ValueError("설치 후 앱 실행 파일을 확인하지 못했습니다.")
    return proof


def dependencies(name):
    import engines
    runtime=engines.local(engines.TOOLS/"runtime")
    engines.local(engines.HOME).mkdir(mode=0o700,parents=True,exist_ok=True)
    if name in engines.PINS and not shutil.which("git"):
        raise ValueError("Git이 필요합니다. 운영체제의 개발 도구를 먼저 준비하세요.")
    if name=="gstack":
        engines.bash()
    program={"gstack":"bun","gbrain":"bun","crow":"uv","graphify":"uv"}.get(name)
    if not program:
        return
    if not shutil.which(program,path=engines.env()["PATH"]):
        print(f"필수 실행 도구 {program}을 회사 폴더에 준비합니다.",flush=True)
        runtime.mkdir(mode=0o700,exist_ok=True)
        if program=="bun":
            arch={"arm64":"aarch64","aarch64":"aarch64","x86_64":"x64","amd64":"x64"}.get(platform.machine().lower())
            system="windows" if WINDOWS else sys.platform
            if WINDOWS and arch!="x64":
                raise ValueError("이 윈도우 기기에 맞는 Bun 배포본이 없습니다. 담당자가 Bun을 직접 준비하세요.")
            if not arch or system not in ("darwin","linux","windows") or not shutil.which("npm"):
                raise ValueError("Bun을 설치하려면 해당 플랫폼의 npm이 필요합니다.")
            package=f"@oven/bun-{system}-{arch}"
            engines.run(runtime,"npm","install","--ignore-scripts","--no-audit","--no-fund",
                        "--no-save","--prefix",str(runtime),package+"@1.3.11")
            binary=runtime/"node_modules"/package/"bin"/("bun.exe" if WINDOWS else "bun")
            dest=runtime/"bin"
            dest.mkdir(exist_ok=True)
            if binary.is_file() and not (dest/binary.name).exists():
                if WINDOWS:
                    shutil.copy2(binary,dest/binary.name)
                else:
                    (dest/binary.name).symlink_to(binary)
        else:
            venv=runtime/"python"
            if not engines.venv_python(venv).exists():
                engines.run(runtime,sys.executable,"-m","venv",str(venv))
            engines.run(runtime,str(engines.venv_python(venv)),"-m","pip","install","--only-binary=:all:","uv==0.10.6")
    engines.run(runtime if runtime.exists() else ROOT,program,"--version",capture=True)


def pending():
    if PENDING.is_symlink():
        raise ValueError("연결된 자료 목록은 열지 않습니다.")
    if not PENDING.exists():
        return {}
    return json.loads(PENDING.read_text(encoding="utf8"))


def material(action, fields, state, label=None):
    company()
    items=pending()
    if action=="add":
        if len(fields)<2 or any(k not in TASKS for k in fields[1:]):
            raise ValueError("담당 역할과 다시 확인할 업무 항목 ID가 필요합니다.")
        label=(read_input() if label is None else label).strip()
        if not label or len(label)>140 or "\n" in label:
            raise ValueError("민감한 정보를 제외한 자료 구분을 140자 이내로 적으세요.")
        key=next((k for k,x in items.items() if x["name"]==label and x["status"]!="완료"),None)
        key=key or f"M{len(items)+1:03d}"
        links=items.get(key,{}).get("tasks",[])
        items[key]={"name":label,"owner":fields[0],"tasks":list(dict.fromkeys(links+fields[1:])),
                    "status":"자료 대기","time":timestamp()}
    elif action in ("ready","done","later"):
        if len(fields)!=1 or fields[0] not in items:
            raise ValueError("등록된 자료 번호를 확인하세요.")
        key=fields[0]
        row=items[key]
        if action=="ready":
            for task in row["tasks"]:
                if task in state:
                    state[task]["status"]="재확인"
            row["status"]="연결 대기"
        elif action=="later":
            row["status"]="자료 대기"
        else:
            if row["status"]!="연결 대기" or any(state.get(k,{}).get("status") not in ("확인","해당없음") for k in row["tasks"]):
                raise ValueError("연결한 항목의 확인 근거가 남은 자료입니다. 다른 업무는 계속할 수 있습니다.")
            row["status"]="완료"
        row["time"]=timestamp()
    else:
        raise ValueError("자료 명령을 확인하세요.")
    write_json(PENDING,items)
    print(key,items[key]["status"],"·",items[key]["name"],"→",", ".join(items[key]["tasks"]))


def priority(state):
    for key,row in pending().items():
        if row["status"]=="연결 대기":
            for task in row["tasks"]:
                if task in TASKS and state.get(task,{}).get("status") not in ("확인","해당없음"):
                    yield key,task
