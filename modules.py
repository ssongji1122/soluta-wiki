"""기본 목록과 회사별 선택을 합쳐 디자인·서류 모듈을 켜고 끄고 바꿉니다."""
import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import engines
import guided

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT/"modules.json"
# 회사가 고른 내용은 배포 파일과 따로 두어 조합을 바꿔도 --update가 멈추지 않습니다.
CHOICE = ROOT/"my-modules.json"
FOLDER = ROOT/".tools"/"modules"
LINKS = FOLDER/"links.json"
REQUIRED = {"label","use","repo","version","commit","license","before","skills"}
OPTIONAL = {"npm","pip","programs","binary","offline"}
PATTERNS = {"repo":r"[A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*","commit":r"[0-9a-f]{40}","before":r"20\d\d-\d\d-\d\d"}
NPM = r"(@[a-z0-9][\w.-]*/)?[a-z0-9][\w.-]*@\d+\.\d+\.\d+"
PIP = r"[A-Za-z0-9][\w.-]*==\d[\w.]*"


def inside(text):
    """저장소 안의 상대 경로만 허용합니다."""
    return (isinstance(text,str) and re.fullmatch(r"[A-Za-z0-9_.@/-]+",text) is not None
            and not text.startswith(("/","-")) and ".." not in text.split("/"))


def check(name, spec):
    def need(ok, what):
        if not ok:
            raise ValueError(f"{name} 모듈의 {what} 항목을 확인하세요.")
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,39}",name):
        raise ValueError("모듈 이름은 영문 소문자, 숫자, 붙임표로 적으세요.")
    need(isinstance(spec,dict) and REQUIRED<=set(spec)<=REQUIRED|OPTIONAL,"필수")
    for key in REQUIRED-{"skills"}:
        need(isinstance(spec[key],str) and spec[key].strip() and spec[key].isprintable(),key)
    for key,pattern in PATTERNS.items():
        need(re.fullmatch(pattern,spec[key]),key)
    need(isinstance(spec["skills"],dict) and spec["skills"] and set(spec["skills"])<=set(engines.HOSTS),"skills")
    for paths in spec["skills"].values():
        need(isinstance(paths,list) and paths and all(inside(p) for p in paths),"skills")
        need(len({Path(p).name for p in paths})==len(paths),"skills")
    for key,pattern in (("npm",NPM),("pip",PIP)):
        need(isinstance(spec.get(key,[]),list) and all(isinstance(p,str) and re.fullmatch(pattern,p) for p in spec.get(key,[])),key)
    need(isinstance(spec.get("programs",{}),dict) and all(re.fullmatch(r"[\w.-]+",p) and isinstance(label,str) and label.isprintable()
                                                        for p,label in spec.get("programs",{}).items()),"programs")
    need(isinstance(spec.get("offline",False),bool),"offline")
    if "binary" in spec:
        row=spec["binary"]
        need(isinstance(row,dict) and set(row)=={"to","url","sha256"} and inside(row["to"]) and isinstance(row["sha256"],dict)
             and isinstance(row["url"],str) and ".." not in row["url"] and re.fullmatch(
                 "https://github\\.com/"+re.escape(spec["repo"])+r"/releases/download/[A-Za-z0-9._+-]+/",row["url"]),"binary")
        for target,value in row["sha256"].items():
            need(inside(target) and isinstance(value,list) and len(value)==2 and inside(value[0])
                 and re.fullmatch(r"[0-9a-f]{64}",str(value[1])),"binary")
    return spec


def choice():
    if CHOICE.is_symlink():
        raise ValueError("연결된 모듈 선택 파일은 열지 않습니다.")
    data=json.loads(CHOICE.read_text(encoding="utf8")) if CHOICE.exists() else {}
    if not isinstance(data,dict) or set(data)-{"off","modules"}:
        raise ValueError("my-modules.json 형식을 확인하세요.")
    return dict(off=list(data.get("off",[])),modules=dict(data.get("modules",{})))


def catalog():
    """기본 목록에 회사가 바꾸거나 더한 모듈을 덮어쓴 결과입니다."""
    rows=json.loads(CATALOG.read_text(encoding="utf8"))
    rows.update(choice()["modules"])
    return {name:check(name,spec) for name,spec in rows.items()}


def enabled():
    off=choice()["off"]
    return {name:spec for name,spec in catalog().items() if name not in off}


def bundled():
    """묶음 승인에 넣을 수 있는 모듈입니다. 회사가 바꾼 모듈은 이름과 확인값으로 따로 승인합니다."""
    own=choice()["modules"]
    return {name:spec for name,spec in enabled().items() if name not in own}


def digest(spec):
    return hashlib.sha256(json.dumps(spec,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def place_of(name, spec):
    return engines.local(FOLDER/name/digest(spec)[:12])


def source(name, spec, path):
    return place_of(name,spec)/"src"/path


def checkout(name, spec):
    src=place_of(name,spec)/"src"
    wanted=sorted({p for paths in spec["skills"].values() for p in paths})
    if not (src/".git").exists():
        src.mkdir(parents=True,exist_ok=True)
        engines.run(src,"git","init","-q")
    if not (src/".git/index").exists():
        # 중간에 끊긴 설치도 이어서 받도록 주소를 매번 같은 값으로 적습니다.
        engines.run(src,"git","config","remote.origin.url","https://github.com/"+spec["repo"]+".git")
        # 저장소 전체 대신 쓰는 스킬 폴더와 라이선스만 받습니다.
        engines.run(src,"git","sparse-checkout","set","--no-cone","/LICENSE*","/NOTICE*",*["/"+p+"/" for p in wanted])
        engines.run(src,"git","fetch","-q","--no-tags","--depth=1","--filter=blob:none","origin",spec["commit"])
        engines.run(src,"git","-c","core.autocrlf=false","checkout","-q","--detach","FETCH_HEAD")
    if engines.run(src,"git","rev-parse","HEAD",capture=True).strip()!=spec["commit"]:
        raise ValueError("검토한 버전과 다릅니다. 기존 설치를 보존합니다.")
    for path in wanted:
        if not (src/path/"SKILL.md").is_file():
            raise ValueError("스킬 파일을 찾지 못했습니다. "+path)
        engines.contents(src/path)


def machine():
    arch={"arm64":"arm64","aarch64":"arm64","x86_64":"x64","amd64":"x64"}.get(platform.machine().lower(),"")
    return ("windows" if guided.WINDOWS else sys.platform)+"-"+arch


def binary(name, spec):
    """스킬이 쓰는 실행 파일을 미리 받아 목록의 해시와 대조합니다."""
    row=spec.get("binary")
    if not row:
        return
    target=next((t for t in row["sha256"] if t.split("/")[0]==machine()),None)
    if not target:
        raise ValueError("이 컴퓨터에 맞는 실행 파일이 없습니다.")
    asset,expected=row["sha256"][target]
    data=None
    for path in sorted({p for paths in spec["skills"].values() for p in paths}):
        dest=engines.local(source(name,spec,path)/row["to"]/target)
        if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest()==expected:
            continue
        if data is None:
            with urllib.request.urlopen(row["url"]+asset,timeout=180) as stream:
                data=stream.read()
            if hashlib.sha256(data).hexdigest()!=expected:
                raise ValueError("내려받은 실행 파일이 검토한 파일과 다릅니다.")
        dest.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as tmp:
            tmp.write(data)
        os.chmod(tmp.name,0o755)
        guided.replace(tmp.name,dest)


def packages(name, spec):
    base=place_of(name,spec)
    if spec.get("npm") and not (base/"node.ok").is_file():
        if not engines.program("npm",engines.env()["PATH"]):
            raise ValueError("Node.js 20 이상과 npm이 필요합니다. 설치한 뒤 다시 시도하세요.")
        (base/"node").mkdir(exist_ok=True)
        # 설치 스크립트는 실행하지 않고 기준일 뒤에 나온 하위 꾸러미도 받지 않습니다.
        engines.run(base/"node","npm","install","--ignore-scripts","--no-audit","--no-fund","--no-save","--no-package-lock",
                    "--prefix",str(base/"node"),"--before",spec["before"],*spec["npm"])
        guided.write_text(base/"node.ok","\n".join(spec["npm"])+"\n")
    if spec.get("pip") and not (base/"python.ok").is_file():
        guided.dependencies("crow")  # 같은 uv를 회사 폴더에 준비합니다.
        if not engines.venv_python(base/"python").exists():
            engines.run(base,"uv","venv",str(base/"python"),"--python",sys.executable)
        engines.run(base,"uv","pip","install","--python",str(engines.venv_python(base/"python")),
                    "--only-binary",":all:","--exclude-newer",spec["before"],*spec["pip"])
        guided.write_text(base/"python.ok","\n".join(spec["pip"])+"\n")


def links():
    path=engines.local(LINKS)
    return json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}


def targets(name, spec):
    return {f"{host}/skills/{Path(path).name}":source(name,spec,path).relative_to(ROOT).as_posix()
            for host,paths in spec["skills"].items() for path in paths}


def ours(target, origin):
    """이 도구가 만든 뒤 바뀌지 않은 연결인지 봅니다. 이미 없으면 그대로 진행합니다."""
    path=ROOT/target
    if path.is_symlink():
        return path.resolve()==(ROOT/origin).resolve()
    if not path.exists():
        return True
    row=engines.copies().get(target) if guided.WINDOWS and path.is_dir() else None
    return bool(row) and row["source"]==origin and engines.contents(path)==row["files"]


def unlink(target, origin):
    """이 도구가 만든 연결만 해제합니다. 직접 고친 스킬은 그대로 둡니다."""
    path=ROOT/target
    if not ours(target,origin):
        print("직접 바꾼 스킬을 보존합니다.",target)
    elif path.is_symlink():
        path.unlink()
    elif path.exists():
        removed=engines.local(FOLDER/"removed")
        removed.mkdir(parents=True,exist_ok=True)
        guided.replace(path,Path(tempfile.mkdtemp(dir=removed))/path.name)
        rows=engines.copies()
        rows.pop(target)
        guided.write_json(engines.COPIES,rows)


def connect(name, spec):
    """새 버전을 모두 준비한 뒤에만 이전 연결을 바꿉니다."""
    wanted,record=targets(name,spec),links()
    for other,rows in record.items():
        if other!=name and set(rows)&set(wanted):
            raise ValueError(f"{other} 모듈과 스킬 이름이 겹칩니다. 한쪽을 먼저 끄세요.")
    old=record.get(name,{})
    for target in wanted:
        path=ROOT/target
        if target not in old and (path.exists() or path.is_symlink()) and path.resolve()!=(ROOT/wanted[target]).resolve():
            raise engines.Conflict("기존 스킬을 보존합니다. "+target)
        if target in old and not ours(target,old[target]):
            raise engines.Conflict("직접 바꾼 스킬이 있어 교체하지 않았습니다. "+target)
    for target,origin in old.items():
        if wanted.get(target)!=origin:
            unlink(target,origin)
    record[name]=wanted
    guided.write_json(LINKS,record)
    for target,origin in wanted.items():
        engines.place(ROOT/origin,ROOT/target,True)


def disconnect(name):
    record=links()
    for target,origin in record.pop(name,{}).items():
        unlink(target,origin)
    if engines.local(LINKS).exists():
        guided.write_json(LINKS,record)


def verify(name, spec):
    base=place_of(name,spec)
    if links().get(name)!=targets(name,spec):
        raise ValueError("설치 확인 대기")
    for target,origin in targets(name,spec).items():
        engines.place(ROOT/origin,ROOT/target)
        if not (ROOT/target/"SKILL.md").is_file():
            raise ValueError("스킬 연결을 확인하세요.")
    for key,marker in (("npm","node.ok"),("pip","python.ok")):
        if spec.get(key) and not (base/marker).is_file():
            raise ValueError("필요한 꾸러미를 확인하세요.")
    missing=[label for program,label in spec.get("programs",{}).items()
             if not engines.program(program,engines.env()["PATH"])]
    return "스킬 "+", ".join(sorted({Path(t).name for t in targets(name,spec)}))+(
        " · 일부 기능 보류, 없는 프로그램 "+", ".join(missing) if missing else "")


def sync(names=None):
    """승인한 모듈만 설치하고 끈 모듈의 연결을 해제합니다. 실패한 모듈 이름을 돌려줍니다."""
    guided.company()
    active,approved,failed=enabled(),guided.modules_allowed(),[]
    for name in set(links())-set(active):
        disconnect(name)
        print(name,"연결 해제",flush=True)
    for name,spec in active.items():
        if names is not None and name not in names:
            continue
        if approved.get(name)!=digest(spec):
            print(name,"승인 대기 ·",spec["label"],flush=True)
            continue
        try:
            try:
                proof="기존 설치 확인 · "+verify(name,spec)
            except engines.Conflict:
                raise
            except (OSError,ValueError,subprocess.SubprocessError):
                print(name,"준비 중 ·",spec["label"],flush=True)
                engines.local(engines.HOME).mkdir(mode=0o700,parents=True,exist_ok=True)
                place_of(name,spec).mkdir(mode=0o700,parents=True,exist_ok=True)
                if not shutil.which("git"):
                    raise ValueError("Git이 필요합니다. 먼저 준비하세요.")
                with engines.setup_log():
                    checkout(name,spec)
                    binary(name,spec)
                    packages(name,spec)
                connect(name,spec)
                proof="설치 확인 · "+verify(name,spec)
            print(name,proof,flush=True)
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            failed.append(name)
            reason=str(exc)[:200] if isinstance(exc,ValueError) else "설치 환경을 확인하세요. 기록은 .tools/install.log에 있습니다."
            print(name,"보류 ·",reason,flush=True)
    return failed


def show():
    picked=choice()
    approved=guided.modules_allowed()
    for name,spec in catalog().items():
        if name in picked["off"]:
            status="꺼짐"
        else:
            try:
                status="사용 중 · "+verify(name,spec)
            except (OSError,ValueError,subprocess.SubprocessError):
                status="설치 대기" if approved.get(name)==digest(spec) else "승인 대기"
        print(f"{name} · {spec['label']} · {spec['repo']} {spec['version']} · {spec['license']}"
              f"{' · 회사가 바꿈' if name in picked['modules'] else ''} · {status}")
        print("  "+spec["use"])
        print("  커밋",spec["commit"],"· 기준일",spec["before"],"· 확인값",digest(spec))
        for key in ("npm","pip"):
            if spec.get(key):
                print("  "+key,", ".join(spec[key]))
        if "binary" in spec:
            print("  실행 파일",spec["binary"]["url"])
            for target,(asset,expected) in spec["binary"]["sha256"].items():
                if target.split("/")[0]==machine():
                    print("   ",asset,expected)


def launch(name, command):
    """모듈 전용 꾸러미로 명령을 실행합니다. 문서는 지금 폴더를 기준으로 찾습니다."""
    spec=enabled().get(name)
    if not spec:
        raise ValueError("켜져 있는 모듈 이름을 확인하세요.")
    verify(name,spec)
    base=place_of(name,spec)
    values=engines.env()
    folders=[base/"node/node_modules/.bin",engines.venv_python(base/"python").parent]
    values.update(PATH=os.pathsep.join([str(f) for f in folders if f.is_dir()]+[values["PATH"]]),
                  NODE_PATH=str(base/"node/node_modules"))
    if spec.get("offline"):
        values.update(KORDOC_OFFLINE="1",npm_config_offline="true")
    program=engines.program(command[0],values["PATH"])
    if not program:
        raise ValueError(command[0]+" 실행 파일을 찾지 못했습니다.")
    command=[program,*command[1:]]
    if spec.get("offline") and sys.platform=="darwin" and Path("/usr/bin/sandbox-exec").exists():
        command=["/usr/bin/sandbox-exec","-p","(version 1)(allow default)(deny network*)",*command]
    return subprocess.run(command,env=values).returncode


def main():
    arguments=sys.argv[1:]
    if arguments[:1]==["run"]:
        if len(arguments)<3:
            sys.exit("run 모듈이름 프로그램 순서로 적으세요.")
        guided.company()
        sys.exit(launch(arguments[1],arguments[2:]))
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["list","install","on","off","set","reset"])
    parser.add_argument("name",nargs="?")
    parser.add_argument("--approved",action="store_true")
    parser.add_argument("--digest",default="")
    o=parser.parse_args(arguments)
    guided.company()
    if o.action=="list":
        show()
        return
    if o.action!="install" and not o.name:
        parser.error("모듈 이름을 적으세요.")
    if o.action!="off" and not o.approved:
        sys.exit("모듈의 출처와 버전, 라이선스를 보여 주고 허가를 받은 뒤 --approved를 붙이세요.")
    picked=choice()
    if o.action=="set":
        picked["modules"][o.name]=check(o.name,json.loads(guided.read_input()))
    elif o.name and o.name not in catalog():
        sys.exit("list로 모듈 이름을 확인하세요.")
    # 승인할 내용은 한 번만 읽어 확인값을 비교한 그대로 기록합니다.
    shown={name:digest(spec) for name,spec in catalog().items()}
    if o.action in ("on","install") and o.name in picked["modules"] and o.digest!=shown.get(o.name):
        sys.exit("회사가 바꾼 모듈입니다. list의 내용을 보여 주고 허가를 받은 뒤 --digest에 확인값을 붙이세요.")
    if o.action=="reset":
        picked["modules"].pop(o.name,None)
    if o.action=="off":
        picked["off"]=sorted({*picked["off"],o.name})
    elif o.name:
        picked["off"]=[name for name in picked["off"] if name!=o.name]
    if o.action!="install" or o.name:
        guided.write_json(CHOICE,picked)
    active=enabled()
    names=[o.name] if o.name else list(active)
    if o.action!="off":
        rows=active if o.name else bundled()
        agreed={name:digest(rows[name]) for name in names if name in rows}
        if o.action in ("on","install") and o.name:
            agreed={o.name:shown[o.name]}
        guided.grant_modules(agreed)
    failed=sync(names)
    if failed:
        sys.exit("재확인할 모듈 · "+", ".join(failed))


if __name__=="__main__":
    guided.console()
    try:
        main()
    except (OSError,ValueError) as error:
        sys.exit(str(error))
