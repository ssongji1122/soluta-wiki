"""회사 전용 설치 경로와 승인된 도구의 실행 범위를 관리합니다."""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import tempfile
import re
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unicodedata

import guided

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / ".tools"
HOME = TOOLS / "home"
PINS = {
    "superpowers": ("obra/superpowers", "22f0b463e7a5e579904dd6211a520321035526f7"),
    "gstack": ("garrytan/gstack", "b244e6d11a6466650c5147cd7dc023859968c4b5"),
    "gbrain": ("garrytan/gbrain", "a6be012a3bcfac42e279630aedec5cda4a450e29"),
    "crow": ("crow-hq/llm-wiki-v2", "6bd6a27cf05cf9abebdc9cfed311eb4b58b31fb5"),
}

def local(path):
    if not path.is_relative_to(ROOT) or path.resolve() != path:
        raise ValueError("회사 폴더 밖이나 연결된 경로는 사용할 수 없습니다.")
    return path

class Conflict(ValueError):
    """직접 바꾼 스킬을 보존해야 해서 다시 설치하지 않는 상태입니다."""


def venv_python(folder):
    return Path(folder)/("Scripts/python.exe" if guided.WINDOWS else "bin/python")


def bash():
    """gstack 설치에 쓸 Bash를 찾습니다. 윈도우에서는 WSL 대신 Git for Windows만 사용합니다."""
    if not guided.WINDOWS:
        found=shutil.which("bash",path=env()["PATH"])
        if not found:
            raise ValueError("gstack 설치에는 Bash가 필요합니다.")
        return found
    git=shutil.which("git")
    for folder in Path(git).resolve().parents if git else ():
        for name in ("bin/bash.exe","usr/bin/bash.exe"):
            if (folder/name).is_file() and (folder/"usr/bin").is_dir():
                return str(folder/name)
    raise ValueError("gstack에는 Git for Windows의 Bash가 필요합니다. 설치한 뒤 다시 시도하세요.")


def store(name):
    pointer=local(TOOLS/(name+".indexed"))
    if not pointer.exists():
        return None
    key=pointer.read_text(encoding="utf8")
    if len(key)!=64 or any(x not in "0123456789abcdef" for x in key):
        raise ValueError("색인 식별자를 확인하세요.")
    return local(TOOLS/"stores"/key)

def env(brain_home=None):
    bins=[TOOLS/"runtime/bin",venv_python(TOOLS/"runtime/python").parent]
    path=os.pathsep.join([str(folder) for folder in bins if folder.is_dir()]+[os.environ["PATH"]])
    system={}
    if guided.WINDOWS:
        # 사용자 계정의 설정은 넘기지 않고 실행에 필요한 시스템 값만 전달합니다.
        for name in ("SystemRoot","SystemDrive","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","ProgramData","ProgramFiles",
                     "ProgramFiles(x86)","ProgramW6432","NUMBER_OF_PROCESSORS","PROCESSOR_ARCHITECTURE","OS"):
            if os.environ.get(name):
                system[name]=os.environ[name]
        # 배치 파일이 다시 부르는 프로그램도 현재 폴더에서 찾지 않게 합니다.
        system.update(NoDefaultCurrentDirectoryInExePath="1",USERPROFILE=str(HOME),APPDATA=str(HOME/"AppData/Roaming"),LOCALAPPDATA=str(HOME/"AppData/Local"))
    return dict(system, PATH=path, HOME=str(HOME), LANG="en_US.UTF-8",
                LC_ALL="en_US.UTF-8", GBRAIN_HOME=str(brain_home or HOME), GBRAIN_NO_BANNER="1",
                GIT_TERMINAL_PROMPT="0", CI="1", GSTACK_SKIP_COREUTILS="1",
                GSTACK_SETUP_SKIP_CSO_BUILD="1", GSTACK_SKIP_ASIDE="1",
                GBRAIN_SELF_UPGRADE_MODE="off",
                GSTACK_TELEMETRY="off", DO_NOT_TRACK="1", BUN_CONFIG_NO_INSTALL="1",
                CODEX_HOME=str(HOME/".codex"), CLAUDE_CONFIG_DIR=str(HOME/".claude"),
                UV_NO_PROGRESS="1", PYTHONUTF8="1", PYTHONNOUSERSITE="1")

_install_log = None


@contextmanager
def setup_log():
    global _install_log
    local(TOOLS).mkdir(mode=0o700,exist_ok=True)
    path=local(TOOLS/"install.log")
    with path.open("a",encoding="utf8") as logfile:
        _install_log=logfile
        try:
            yield
        finally:
            _install_log=None


def program(name, path):
    """PATH에 적힌 절대 경로에서만 찾습니다. 윈도우가 먼저 보는 현재 폴더의 파일은 쓰지 않습니다."""
    endings=[""]
    if guided.WINDOWS:
        known=[x.lower() for x in os.environ.get("PATHEXT",".COM;.EXE;.BAT;.CMD").split(";") if x]
        endings=[""] if Path(name).suffix.lower() in known else known
    for folder in path.split(os.pathsep):
        if folder and Path(folder).is_absolute():
            for ending in endings:
                found=Path(folder)/(str(name)+ending)
                if found.is_file() and os.access(found,os.X_OK):
                    return str(found)
    return None


def run(folder, *args, data=None, capture=False, brain_home=None):
    values = env(brain_home)
    if guided.WINDOWS:
        # 윈도우는 npm.cmd 같은 실행 파일을 전달한 PATH에서 찾지 않으므로 경로를 먼저 확정합니다.
        found=program(args[0],values["PATH"])
        if not found:
            raise ValueError(f"{Path(args[0]).name} 실행 파일을 찾지 못했습니다.")
        args=(found,*args[1:])
    outcome = subprocess.run(args, cwd=folder, env=values, check=True, timeout=720,
                             stdin=subprocess.DEVNULL if data is None else None,
                             input=data, text=True, encoding="utf8",
                             stdout=subprocess.PIPE if capture else _install_log, stderr=_install_log)
    return outcome.stdout

def checkout(name):
    repo, sha = PINS[name]
    src = local(TOOLS/name)
    if not (src/".git").exists():
        run(TOOLS, "git","init","-q",str(src))
    url = "https://github.com/"+repo+".git"
    if not (src/".git/refs/heads").is_dir():
        raise ValueError("도구 저장소를 확인하세요.")
    if not (src/".git/index").exists():
        run(src,"git","fetch","--no-tags","--depth=1",url,sha)
        run(src,"git","checkout","--detach","-q","FETCH_HEAD")
    if run(src,"git","rev-parse","HEAD",capture=True).strip() != sha:
        raise ValueError("검토한 버전과 다릅니다. 기존 설치를 보존합니다.")
    return src

def provision(name):
    local(HOME).mkdir(mode=0o700,parents=True,exist_ok=True)
    if name=="graphify":
        folder=local(TOOLS/"graphify")
        if not folder.exists():
            run(ROOT,"uv","venv",str(folder),"--python","3.11")
        run(ROOT,"uv","pip","install","--python",str(venv_python(folder)),
            "--exclude-newer","2026-12-24","graphifyy==0.9.51")
        return
    src=checkout(name)
    if name in ("gstack","gbrain"):
        run(src,"bun","install","--frozen-lockfile","--ignore-scripts")
    if name=="gbrain":
        if not (HOME/".gbrain/config.json").exists():
            run(src,"bun","src/cli.ts","init","--pglite","--no-embedding")
        run(src,"bun","src/cli.ts","stats")
    if name=="crow":
        run(src,"uv","sync","--frozen","--no-dev","--no-editable","--exclude-newer","2026-12-24")
        if not (TOOLS/"library").exists():
            run(src,str(venv_python(src/".venv")),"-m","llmw2","--bundle",str(TOOLS/"library"),"init")
    if name=="gstack":
        for host in ("claude","codex"):
            run(src,bash(),"setup","--host",host,"--no-browser","--prefix","--no-team","--no-harness-auto")
    print(name, "준비", PINS[name][1])

def contents(folder):
    """스킬 폴더의 실제 파일과 해시입니다. 회사 도구 폴더 밖을 가리키는 파일은 거부합니다."""
    rows={}
    for path in sorted(Path(folder).rglob("*")):
        if not path.resolve().is_relative_to(ROOT):
            raise ValueError("회사 폴더 밖을 가리키는 스킬 파일이 있습니다.")
        if path.is_file():
            rows[path.relative_to(folder).as_posix()]=hashlib.sha256(path.read_bytes()).hexdigest()
    return rows


COPIES = TOOLS/"skill-copies.json"


def copies():
    if not local(COPIES).is_file():
        return {}
    return json.loads(COPIES.read_text(encoding="utf8"))


def place(source, target, create=False):
    """스킬을 연결합니다. 링크를 만들 수 없는 윈도우에서는 기록을 남긴 사본을 둡니다."""
    if create and not target.exists() and not target.is_symlink():
        target.parent.mkdir(parents=True,exist_ok=True)
        if not guided.WINDOWS:
            target.symlink_to(os.path.relpath(source,target.parent),target_is_directory=True)
        else:
            expected=contents(source)
            with tempfile.TemporaryDirectory(dir=TOOLS) as tmp:
                staged=Path(tmp)/"skill"
                shutil.copytree(source,staged)
                if contents(staged)!=expected:
                    raise ValueError("스킬 사본을 원본과 대조하지 못했습니다.")
                guided.replace(staged,target)
            rows=copies()
            rows[target.relative_to(ROOT).as_posix()]=dict(source=source.relative_to(ROOT).as_posix(),files=expected)
            guided.write_json(COPIES,rows)
    if target.resolve()==source.resolve():
        return
    if not target.exists():
        raise ValueError("스킬 연결이 없습니다.")
    row=copies().get(target.relative_to(ROOT).as_posix()) if guided.WINDOWS else None
    if not row or target.resolve()!=target:
        raise Conflict("기존 스킬을 보존합니다. 연결 상태를 확인하세요. "+target.name)
    if contents(target)!=row["files"]:
        raise Conflict("직접 바꾼 스킬을 보존합니다. "+target.name)
    if row["source"]!=source.relative_to(ROOT).as_posix() or contents(source)!=row["files"]:
        raise Conflict("스킬 원본이 설치할 때와 다릅니다. "+target.name)


HOSTS = {".agents":".codex", ".claude":".claude"}
DEFAULTS = ["superpowers","gstack","gbrain"]
EXTRAS = ["crow","graphify"]

def skills(name, host, create=False):
    base = TOOLS/"superpowers/skills" if name=="superpowers" else HOME/HOSTS[host]/"skills"
    pattern = "*/SKILL.md" if name=="superpowers" else "gstack*/SKILL.md"
    files = {p.parent.name:p.parent for p in base.glob(pattern) if p.is_file()}
    required = {"brainstorming","writing-plans","test-driven-development"} if name=="superpowers" else {
        "gstack","gstack-office-hours","gstack-plan-ceo-review","gstack-review","gstack-qa","gstack-retro"}
    if len(files)<(15 if name=="superpowers" else 64) or not required.issubset(files):
        raise ValueError("스킬 설치가 끝나지 않았습니다.")
    if name=="gstack":
        # 최상위 스킬 아래에 중복된 세부 스킬이 있어 시작 지침만 별도 경로로 연결합니다.
        entry=local(TOOLS/"entry"/host/"gstack")
        if create:
            entry.mkdir(parents=True,exist_ok=True)
        original=(files["gstack"]/"SKILL.md").resolve()
        if not original.is_relative_to(TOOLS):
            raise ValueError("gstack 경로를 확인하세요.")
        pointer=entry/"SKILL.md"
        if create and not pointer.is_symlink() and not pointer.exists():
            with pointer.open("xb") as target:
                target.write(original.read_bytes())
        if pointer.is_symlink() or pointer.read_bytes()!=original.read_bytes():
            raise ValueError("기존 지침을 보존합니다.")
        files["gstack"]=entry
    return files

def link_skills(name, create=False):
    counts=[]
    for host in HOSTS:
        folder=local(ROOT/host/"skills")
        sources=skills(name,host,create)
        for label,source in sources.items():
            if not source.resolve().is_relative_to(TOOLS):
                raise ValueError("설치 경로를 확인하세요.")
            target=folder/label
            place(source,target,create)
            if not (target/"SKILL.md").is_file():
                raise ValueError("기존 스킬을 보존합니다. 연결 상태를 확인하세요.")
        if name=="gstack" and host==".claude":
            # 검토 지침에서 참조하는 짧은 경로와 접두사가 붙은 경로를 함께 지원합니다.
            qa=sources["gstack-qa"]/"sections"
            for base in (folder,HOME/".claude/skills"):
                alias=local(base/"qa")/"sections"
                place(qa,alias,create)
                if not (alias/"exploratory.md").is_file():
                    raise ValueError("검토 지침의 검사 절차를 연결할 수 없습니다.")
        counts.append(str(len(sources)))
    return "Codex / Claude Code "+" / ".join(counts)

def brain_config(home):
    conf=local(home/".gbrain/config.json")
    config=json.loads(conf.read_text(encoding="utf8"))
    db=Path(config.get("database_path",""))
    if (config.get("engine")!="pglite" or config.get("embedding_disabled") is not True
            or not db.resolve().is_relative_to(home.resolve()) or not db.is_dir()):
        raise ValueError("이 회사의 로컬 데이터베이스만 허용합니다.")
    return db

def engine(name, *args, capture=False, root=None):
    root=root or store(name)
    home=root or HOME
    if name=="gbrain":
        if args[0]!="init":
            brain_config(home)
        command=["bun",str(TOOLS/"gbrain/src/cli.ts")]
    elif name=="crow":
        command=[str(venv_python(TOOLS/"crow/.venv")),"-m","llmw2","--bundle",str(local((root or TOOLS)/"library"))]
    else:
        command=[str(venv_python(TOOLS/"graphify")),str(ROOT/"relations.py")]
    if sys.platform=="darwin" and Path("/usr/bin/sandbox-exec").exists():
        command=["/usr/bin/sandbox-exec","-p","(version 1)(allow default)(deny network*)",*command]
    return run(TOOLS,*command,*args,capture=capture,brain_home=home)

def verify(name):
    local(HOME)
    if name=="graphify" and not venv_python(TOOLS/"graphify").is_file():
        raise ValueError("Graphify 실행 파일을 확인하세요.")
    if name in PINS:
        if not (local(TOOLS/name)/".git").is_dir():
            raise ValueError("설치 파일이 없습니다.")
        got=run(local(TOOLS/name),"git","rev-parse","HEAD",capture=True).strip()
        if got!=PINS[name][1]:
            raise ValueError("설치 버전을 확인하세요.")
    if name in ("superpowers","gstack"):
        proof=link_skills(name)
        if name=="gstack":
            run(TOOLS/name,bash(),"setup","--status",capture=True)
        return proof
    if name=="gbrain":
        engine(name,"stats",capture=True)
        return "회사 전용 PGlite · 외부 임베딩 꺼짐"
    if name=="crow":
        engine(name,"check",capture=True)
        return "회사 전용 검색 보관함"
    result=engine(name,"--version",capture=True).strip()
    if result!="Graphify 0.9.51":
        raise ValueError("검토한 Graphify 버전과 다릅니다.")
    return result

def install_tools(names):
    failures=[]
    for name in names:
        try:
            try:
                proof=verify(name)
                result="기존 설치 확인"
            except Conflict:
                raise
            except (OSError,ValueError,subprocess.SubprocessError):
                if name in ("superpowers","gstack") and (TOOLS/name/".git").is_dir():
                    try:
                        checkout(name)
                        link_skills(name,create=True)
                    except Conflict:
                        raise
                    except (OSError,ValueError):
                        provision(name)
                else:
                    provision(name)
                if name in ("superpowers","gstack"):
                    link_skills(name,create=True)
                proof=verify(name)
                result="설치 확인"
            print(name,result,proof,flush=True)
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            failures.append(name)
            print(name,"보류",str(exc)[:240],file=sys.stderr)
    if failures:
        sys.exit("재확인할 도구 · "+", ".join(failures))

def approved_source():
    import drive
    drive.verify_sources()
    source=local(ROOT/"memory-approved")
    if not source.is_dir() or not any(source.glob("*.md")):
        raise ValueError("관리자가 검색을 허용한 마크다운 사본을 memory-approved에 넣으세요.")
    for f in source.iterdir():
        if f.is_symlink() or not f.is_file() or f.suffix!=".md" or f.name.startswith("."):
            raise ValueError("승인 폴더에는 일반 마크다운 파일만 두세요.")
    digest=hashlib.sha256(b"source-map-v2")
    for f in sorted(source.iterdir()):
        digest.update(json.dumps([f.name,hashlib.sha256(f.read_bytes()).hexdigest()]).encode())
    return source,digest.hexdigest()

def index(name):
    verify(name)
    source,stamp=approved_source()
    marker=local(TOOLS/(name+".indexed"))
    snapshot=local(TOOLS/"stores"/stamp)
    snapshot.mkdir(mode=0o700,parents=True,exist_ok=True)
    if name=="gbrain":
        if not (snapshot/".gbrain/config.json").exists():
            engine(name,"init","--pglite","--no-embedding",root=snapshot)
        # GBrain에서 일부 기본 파일명을 생략하므로 원문을 보존하고 읽기용 사본에 고유 이름을 붙입니다.
        docs=sorted(source.glob("*.md"))
        with tempfile.TemporaryDirectory(dir=TOOLS) as tmp:
            names={}
            for i,path in enumerate(docs,1):
                alias=f"source-{i:05d}"
                (Path(tmp)/(alias+".md")).write_bytes(path.read_bytes())
                names[alias]=path.name
            result=engine(name,"import",tmp,"--no-embed","--workers","1","--json",root=snapshot,capture=True)
            info=json.loads(result)
            pages=engine(name,"stats",root=snapshot,capture=True)
            count=re.search(r"^Pages:\s+(\d+)",pages,re.M)
            if (info.get("status")!="success" or info.get("total_files")!=len(docs)
                    or info.get("imported",0)+info.get("unchanged",0)!=len(docs)
                    or not count or int(count[1])!=len(docs)):
                raise ValueError("GBrain에서 읽은 문서와 승인한 사본 수가 다릅니다.")
            local(snapshot/"source-names.json").write_text(json.dumps(names,ensure_ascii=False),encoding="utf8")
            print("GBrain 원문 대조",len(docs),"건")
    elif name=="crow":
        if not (snapshot/"library").exists():
            engine(name,"init",root=snapshot)
        engine(name,"sync",str(source),"--as-notes",root=snapshot)
        engine(name,"check",root=snapshot)
    else:
        engine(name,str(source),str(local(snapshot/"owner-graph.json")))

    if approved_source()[1]!=stamp:
        raise ValueError("색인을 만드는 동안 자료가 바뀌었습니다.")
    marker.write_text(stamp,encoding="utf8")

def inspect_vault():
    verify("graphify")
    engine("graphify",str(local(ROOT/"wiki")),str(local(TOOLS/"owner-graph.json")))


def korean_units(text):
    """한글은 두 글자씩, 영문과 숫자는 낱말로 나눕니다. 조사가 붙거나 띄어쓰기가 달라도 겹치는 부분을 찾습니다."""
    units=[]
    for word in re.findall(r"[가-힣]+|[a-z0-9]+",unicodedata.normalize("NFKC",text).lower()):
        if word[0]>="가" and len(word)>1:
            units+=[word[i:i+2] for i in range(len(word)-1)]
        else:
            units.append(word)
    return units


def korean_matches(query):
    """승인 사본을 한글 두 글자 단위의 BM25로 정렬합니다. Crow는 두 글자 낱말을 색인하지 않습니다."""
    source,_=approved_source()
    texts={path.name:path.read_text(encoding="utf-8-sig") for path in sorted(source.glob("*.md"))}
    docs={name:Counter(korean_units(text)) for name,text in texts.items()}
    sizes={name:sum(count.values()) for name,count in docs.items()}
    average=sum(sizes.values())/len(sizes) or 1
    spread=Counter(unit for count in docs.values() for unit in count)
    wanted={unit:math.log(1+(len(docs)-spread[unit]+0.5)/(spread[unit]+0.5))
            for unit in sorted(set(korean_units(query))) if spread[unit]}
    scores={name:sum(weight*count[unit]*2.2/(count[unit]+1.2*(0.25+0.75*sizes[name]/average))
                     for unit,weight in wanted.items()) for name,count in docs.items()}
    rows=[]
    for name in sorted((name for name in scores if scores[name]>0),key=lambda name:(-scores[name],name))[:5]:
        lines=[(sum(wanted.get(unit,0) for unit in set(korean_units(line))),-number,line)
               for number,line in enumerate(texts[name].splitlines(),1)]
        _,number,line=max(lines)
        rows.append(f"{name} {-number}행 · {line.strip()[:180]}")
    return "한글 검색 후보 · 질문에 맞는 내용인지 원문에서 확인\n"+"\n".join(rows)+"\n" if rows else ""


def direct_matches(query):
    source,_=approved_source()
    rows=[]
    for path in sorted(source.glob("*.md")):
        for number,text in enumerate(path.read_text(encoding="utf-8-sig").splitlines(),1):
            if query.strip().casefold() in text.casefold():
                rows.append(f"{path.name} {number}행 · {text[:180]}")
                break
        if len(rows)>=8:
            break
    if not rows:
        return "승인한 원문에서 일치하는 내용을 찾지 못했습니다.\n"
    return "Crow 후보 없음 · 승인 사본에서 문구 직접 확인\n"+"\n".join(rows)+"\n"


def main():
    if (ROOT/".git").exists() or not local(ROOT/"SCOPE.md").is_file():
        sys.exit("init으로 준비한 회사 폴더에서 실행하세요.")
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["install","status","index","search","inspect"])
    parser.add_argument("name",choices=["core",*DEFAULTS,*EXTRAS])
    parser.add_argument("query",nargs="?")
    parser.add_argument("--approved",action="store_true")
    parser.add_argument("--owner",action="store_true")
    o=parser.parse_args()
    names=DEFAULTS if o.name=="core" else [o.name]
    if o.action=="status":
        for name in names:
            try:
                print(name,verify(name))
            except (OSError,ValueError,subprocess.SubprocessError):
                print(name,"확인 대기")
        return
    if not o.approved or (o.name=="graphify" and not o.owner):
        sys.exit("먼저 범위와 승인을 확인하세요. Graphify는 대표 전용입니다.")
    if o.action=="install":
        install_tools(names)
    elif o.action=="inspect" and o.name=="graphify":
        inspect_vault()
    elif o.action=="index" and o.name in ("gbrain","crow","graphify"):
        index(o.name)
    elif o.action=="search" and o.name in ("gbrain","crow") and o.query and o.query.strip() and not o.query.startswith("-"):
        verify(o.name)
        if store(o.name) is None or store(o.name).name!=approved_source()[1]:
            sys.exit("원본이 바뀌어 이전 검색 결과를 보류합니다.")
        result=korean_matches(o.query) if o.name=="crow" and re.search("[가-힣]",o.query) else ""
        if not result:
            result=engine(o.name,"search",o.query,*(["--no-external"] if o.name=="crow" else []),capture=True)
        if o.name=="crow" and not result.strip():
            result=direct_matches(o.query)
        current=store(o.name)
        if not current or current.name!=approved_source()[1]:
            sys.exit("검색 중 자료가 변경되어 결과를 보류합니다.")
        if o.name=="gbrain":
            names=json.loads(local(current/"source-names.json").read_text(encoding="utf8"))
            result=re.sub(r"(?m)^(\[[0-9.]+\] )(source-[0-9]+)(?= --)",lambda m:m[1]+names.get(m[2],m[2]),result)
        import drive
        for key,row in drive.selected().items():
            result=result.replace(key+".md",row["file"])
        print(result,end="")
    else:
        parser.error("도구와 작업을 확인하세요.")

if __name__=="__main__":
    guided.console()
    main()
