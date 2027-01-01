"""계정 연결이나 네트워크 없이 배포 파일과 설치 상태 전환을 검사합니다."""
import json
import io
import os
import tarfile
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

BASE = Path(__file__).resolve().parent

def invoke(root, *args, text="", success=True):
    result = subprocess.run([sys.executable, str(root/"setup.py"), *args],
                            input=text, capture_output=True, encoding="utf8")
    if (result.returncode == 0) != success:
        raise RuntimeError(result.stderr)
    return result.stdout

RELEASED = "7bbc3ac411ad93e76b986cf0eac4c72aa5b76513"
# main에 공개했던 나머지 버전입니다. 새로 공개할 때마다 추가합니다.
OLDER = ("5d89d00795651e640140479781883dfb4afe6d5a","4fc1182765a2d1a46933e0f24610460f3dbcd0ce","b4e1fcc5ad9a2ba9412f4b5a296af149fd8d378f","e738db211c3d75bb5158e160d1db859d1df0b20f","95c3bb8d65729bba9f96fab91629a1fdb4941915","10a28c95e4e094de4f79646f5c237c59878be4b6","7447de69deba68b7d4e9d4bbf20ef20a2514ec50","932617ef20f401fafdb418344a0a084a2dd9ad32","6ca9d97b70fa286899523e04f35a0786ccfd7a75","e744a6f69bea95d1338f30f10ab63b094c95c2db","121fb636286d18422fd47136abfd731794d0136a","9e002cca6d19a33af98c5d05aa85063bda54ba21","483b4d6bec16e99dfa1d56b7e3333270188d1033","aff934834f0ec68f27840d2d6f6d8f53effd5c5b","5bfcd48b3a059fa37fe81c54e2567a8f6bcba40b","f261e2f0b4293c8f94ee4388bcc94042b5826ec2","50843f121bdb0b86da27ac0670aaa1b2f14e821a","fdee3c19a8c8036899c57505d72ee5e419cc1fa4")


def verify_update(tmp):
    """공개했던 1.1.0 설치본을 실제로 만들고 지금 버전으로 갱신합니다."""
    archive=subprocess.run(["git","archive",RELEASED],cwd=BASE,capture_output=True)
    if archive.returncode:
        print("건너뜀 · Git 이력이 없어 이전 설치본 갱신은 확인하지 않았습니다.")
        return
    old=Path(tmp,"released")
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as files:
        files.extractall(old,filter="data")
    def update(root):
        return subprocess.run([sys.executable,str(BASE/"start.py"),"--update"],cwd=root,
                              capture_output=True,encoding="utf8")
    for ending in (b"\n",b"\r\n"):
        root=Path(tmp,"이전 회사 "+str(len(ending)))
        invoke(old,"init",str(root))
        invoke(root,"auto","--approved","install")
        for path in root.rglob("*"):
            if path.suffix in (".py",".md",".txt") and "wiki" not in path.relative_to(root).parts[:1]:
                path.write_bytes(path.read_bytes().replace(b"\r\n",b"\n").replace(b"\n",ending))
        progress=(root/"progress.json").read_bytes()
        result=update(root)
        assert result.returncode==0,result.stderr
        for name in ("verify_slack.py","setup.py","engines.py","guided.py","drive.py","distill.py","modules.py","modules.json","Company-Wiki/assistant.mjs","Company-Wiki/hybrid.mjs","Company-Wiki/semantic.mjs","Company-Wiki/decisions.mjs","Company-Wiki/worker.mjs","Company-Wiki/mac.mjs"):
            assert (root/name).read_bytes()==(BASE/name).read_bytes(),name
        assert (root/"progress.json").read_bytes()==progress
        assert "이전 승인이 끝났습니다" in invoke(root,"doctor")
        assert "미설정" in invoke(root,"doctor")
        invoke(root,"auto","--approved","install")
        assert "이전 승인이 끝났습니다" not in invoke(root,"doctor")
    for version in OLDER:
        source,root=Path(tmp,"source-"+version[:7]),Path(tmp,"회사 "+version[:7])
        archive=subprocess.run(["git","archive",version],cwd=BASE,capture_output=True,check=True)
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as files:
            files.extractall(source,filter="data")
        # 첫 버전은 윈도우 한글 출력이 UTF-8이 아니어서 UTF-8 모드로 실행합니다.
        subprocess.run([sys.executable,"-X","utf8","setup.py","init",str(root)],cwd=source,check=True,capture_output=True)
        (root/"progress.json").write_bytes(b"{}")
        result=update(root)
        assert result.returncode==0,(version,result.stderr)
        assert (root/"setup.py").read_bytes()==(BASE/"setup.py").read_bytes()
        assert (root/"progress.json").read_bytes()==b"{}"
        invoke(root,"doctor")
    edited=root/"guided.py"
    edited.write_bytes(edited.read_bytes()+b"# edited\n")
    assert update(root).returncode!=0 and edited.read_bytes().endswith(b"# edited\n")


def verify_quick(root):
    """짧은 상담은 일곱 가지만 묻고, 나머지를 기록하지 않은 채 전체 점검에서 이어져야 합니다."""
    asked=("goal","work","pain","scope","owner","review","measure")
    shown=invoke(root,"next","--quick")
    for number,key in enumerate(asked):
        assert f"짧은 상담 {number}/7" in shown and f"\n{key} " in shown,(key,shown)
        shown=invoke(root,"record",key,"보류" if key=="pain" else "확인","담당","--quick",text="답")
    assert "짧은 상담을 마쳤습니다" in shown
    progress=json.loads((root/"progress.json").read_text(encoding="utf8"))
    assert set(progress)==set(asked) and progress["pain"]["status"]=="보류"
    assert "\nauto " in invoke(root,"next")
    assert "짧은 상담을 마쳤습니다" in invoke(root,"interview","--quick")
    assert json.loads((root/"progress.json").read_text(encoding="utf8"))==progress


def verify_skills(root):
    """스킬 연결 방식이 바뀌어도 직접 고친 파일과 회사 폴더 경계를 지키는지 봅니다."""
    code="""
import guided, engines
guided.console()
source=engines.TOOLS/"sample"/"skills"/"demo"
(source/"references").mkdir(parents=True)
(source/"SKILL.md").write_text("예시",encoding="utf8")
(source/"references"/"a.md").write_text("참고",encoding="utf8")
target=engines.ROOT/".claude"/"skills"/"demo"
try:
    engines.place(source,target)
    raise SystemExit("만들지 않은 연결을 통과시켰습니다.")
except engines.Conflict:
    raise SystemExit("미설치를 충돌로 판단했습니다.")
except ValueError:
    assert not target.exists()
engines.place(source,target,True)
engines.place(source,target)
assert (target/"references"/"a.md").read_text(encoding="utf8")=="참고"
if guided.WINDOWS:
    (target/"references"/"a.md").write_text("직접 수정",encoding="utf8")
    try:
        engines.place(source,target,True)
        raise SystemExit("직접 고친 스킬을 지나쳤습니다.")
    except engines.Conflict:
        assert (target/"references"/"a.md").read_text(encoding="utf8")=="직접 수정"
other=engines.ROOT/".claude"/"skills"/"mine"
other.mkdir()
(other/"SKILL.md").write_text("회사 스킬",encoding="utf8")
try:
    engines.place(source,other,True)
    raise SystemExit("기존 스킬을 지나쳤습니다.")
except engines.Conflict:
    assert (other/"SKILL.md").read_text(encoding="utf8")=="회사 스킬"
names=set(engines.env())
assert not names & {"GITHUB_TOKEN","ANTHROPIC_API_KEY","OPENAI_API_KEY"}
assert not guided.WINDOWS or ("SystemRoot" in names and engines.env()["USERPROFILE"]==str(engines.HOME))
print("확인")
"""
    result=subprocess.run([sys.executable,"-c",code],cwd=root,capture_output=True,encoding="utf8",
                          env={**os.environ,"GITHUB_TOKEN":"fake"})
    assert result.returncode==0,result.stderr


def verify_modules(root):
    """내려받지 않고 모듈의 승인, 켜기, 끄기, 교체와 직접 고친 스킬의 보존을 봅니다."""
    code="""
import copy, json, guided, modules
guided.console()
def fake(name,spec):
    for paths in spec["skills"].values():
        for path in paths:
            folder=modules.source(name,spec,path)
            folder.mkdir(parents=True,exist_ok=True)
            (folder/"SKILL.md").write_text(spec["version"],encoding="utf8")
def refuse(name,spec):
    raise ValueError("시험용 실패")
modules.checkout=fake
modules.binary=modules.packages=lambda name,spec:None
original=modules.CATALOG.read_bytes()
spec=modules.catalog()["design"]
skill=modules.ROOT/".claude"/"skills"/"impeccable"/"SKILL.md"
# 승인 전에는 설치하지 않고, 고른 모듈만 승인합니다.
assert modules.sync()==[] and not skill.exists()
guided.grant_modules({"design":modules.digest(spec)})
assert modules.sync()==[] and skill.read_text(encoding="utf8")==spec["version"]
assert set(modules.links())=={"design"}
# 버전이 바뀌면 다시 승인받을 때까지 이전 연결을 유지합니다.
new=copy.deepcopy(spec)
new["version"]="9.9.9"
def choose(off,rows):
    guided.write_json(modules.CHOICE,dict(off=off,modules=rows))
choose([],{"design":new})
modules.sync()
assert skill.read_text(encoding="utf8")==spec["version"]
guided.grant_modules({"design":modules.digest(new)})
modules.checkout=refuse
assert modules.sync()==["design"] and skill.read_text(encoding="utf8")==spec["version"]
modules.checkout=fake
assert modules.sync()==[] and skill.read_text(encoding="utf8")=="9.9.9"
choose(["design"],{})
modules.sync()
assert not skill.exists() and not modules.links()
# 직접 만든 같은 이름의 스킬은 덮어쓰지 않습니다.
skill.parent.mkdir()
skill.write_text("회사 스킬",encoding="utf8")
choose([],{})
guided.grant_modules({"design":modules.digest(spec)})
assert modules.sync()==["design"] and skill.read_text(encoding="utf8")=="회사 스킬"
assert modules.CATALOG.read_bytes()==original
for url in ("https://github.com/pbakaus/impeccable/releases/download/v1/\\x1b[2K","https://github.com/pbakaus/impeccable/releases/download/../x/"):
    bad=copy.deepcopy(spec)
    bad["binary"]["url"]=url
    try:
        modules.check("design",bad)
    except ValueError:
        continue
    raise SystemExit("잘못된 실행 파일 주소를 통과시켰습니다.")
for key,value in (("repo","https://example.com/x"),("commit","main"),("npm",["docx"]),("pip",["lxml>=1"]),
                  ("skills",{".claude":["../x"]}),("run","x"),("license","")):
    bad=copy.deepcopy(spec)
    bad[key]=value
    try:
        modules.check("design",bad)
    except ValueError:
        continue
    raise SystemExit(key+" 항목의 잘못된 값을 통과시켰습니다.")
# 묶음 승인에는 회사가 바꾼 모듈이 들어가지 않습니다.
choose([],{"design":new})
guided.revoke()
guided.grant("modules")
assert set(guided.modules_allowed())=={"korean-docs","office-docs"}
# 현재 폴더에 있는 같은 이름의 파일은 실행하지 않습니다.
import os
from pathlib import Path
trap=Path("kordoc.cmd" if guided.WINDOWS else "kordoc")
trap.write_text("exit 1",encoding="utf8")
trap.chmod(0o755)
assert modules.engines.program("kordoc",os.pathsep.join(["",".",str(modules.ROOT/"raw-none")])) is None
assert modules.engines.program("kordoc",str(modules.ROOT))
trap.unlink()
guided.grant("install")
assert guided.modules_allowed() and "modules" not in guided.allowed()
guided.revoke()
assert not guided.modules_allowed()
print("확인")
"""
    result=subprocess.run([sys.executable,"-c",code],cwd=root,capture_output=True,encoding="utf8")
    assert result.returncode==0,result.stdout+result.stderr


def verify_korean_search(root):
    """Crow가 색인하지 않는 두 글자 낱말과 조사가 다른 문장으로도 승인 사본을 찾는지 봅니다."""
    code="""
import guided, engines
guided.console()
source=engines.ROOT/"memory-approved"
source.mkdir(exist_ok=True)
assert not list(source.glob("*.md"))
rows={"반품 기준.md":"# 반품 기준\\n\\n고객 반품은 수령 후 7일 안에 접수합니다.\\n",
      "휴무 안내.md":"# 휴무 안내\\n\\n매장은 매주 월요일에 쉽니다.\\n"}
try:
    for name,text in rows.items():
        (source/name).write_text(text,encoding="utf8")
    for query,name in (("반품","반품 기준.md 1행"),("고객 반품","반품 기준.md 3행"),
                       ("반품을 며칠 안에 접수하나요","반품 기준.md 3행"),("월요일 휴무","휴무 안내.md")):
        found=engines.korean_matches(query).splitlines()
        assert len(found)>1 and found[1].startswith(name),(query,found)
    assert engines.korean_matches("계약금")==""
finally:
    for name in rows:
        (source/name).unlink(missing_ok=True)
print("확인")
"""
    result=subprocess.run([sys.executable,"-c",code],cwd=root,capture_output=True,encoding="utf8")
    assert result.returncode==0,result.stderr


def verify_distillation(root):
    def run(*args,data="",ok=True):
        p=subprocess.run([sys.executable,"distill.py",*args],cwd=root,text=True,
                         input=data,encoding="utf8",capture_output=True)
        assert (p.returncode==0)==ok,p.stderr
        return p.stdout
    source=root/"wiki"/"결정 기록.md"
    rule=root/"wiki"/"다음 작업에 쓸 기준.md"
    original=rule.read_bytes()
    item=json.dumps(dict(source=source.name,line=3,scope="회사 위키 설치",
                         finding="공통 노트의 연결을 검사했습니다.",applied="기본 노트 20개를 확인했습니다.",
                         rule="설치 뒤 노트 이름과 연결을 확인합니다."),ensure_ascii=False)
    key=run("preview",data=item).splitlines()[0].split()[-1]
    assert rule.read_bytes()==original
    run("apply","--approved","",data=item,ok=False)
    source.write_text(source.read_text(encoding="utf8")+"\n",encoding="utf8")
    run("apply","--approved",key,data=item,ok=False)
    assert rule.read_bytes()==original
    key=run("preview",data=item).splitlines()[0].split()[-1]
    for _ in range(2):
        run("apply","--approved",key,data=item)
    assert rule.read_text(encoding="utf8").count(key)==1
    result="설치 검사를 다시 실행했습니다."
    run("outcome",key,"--approved",data=result)
    assert result in run("recall","노트 이름")


def verify():
    # 버전 번호가 같으면 플러그인으로 설치한 회사가 새 내용을 받지 못합니다.
    versions={json.loads((BASE/name).read_text(encoding="utf8"))["version"] for name in
              ("package.json",".claude-plugin/plugin.json",".codex-plugin/plugin.json")}
    assert len(versions)==1,versions
    market=json.loads((BASE/".claude-plugin/marketplace.json").read_text(encoding="utf8"))
    for item in market["plugins"]:
        spec=json.loads((BASE/item["source"]/".claude-plugin/plugin.json").read_text(encoding="utf8"))
        assert spec["name"]==item["name"],item
    readme=(BASE/"README.md").read_text(encoding="utf8")
    skill=(BASE/"SKILL.md").read_text(encoding="utf8")
    for heading in ("설치할 때 유지할 구조","회사 위키 구조도","구조도를 읽는 법","설치를 맡은 AI가 진행할 순서"):
        assert heading in readme and heading in skill,heading
    diagram=readme.split("```mermaid\n",1)[1].split("```",1)[0]
    for label in ("Superpowers","gstack","LLM Wiki","Obsidian","GBrain","Crow","Graphify","Slack","Notion","Google Drive","대표 전용"):
        assert label in diagram,label
    assert "https://studiosoluta.com/company-wiki/" in readme
    for path in [".agents/skills",".claude/skills","skills"]:
        assert (BASE/path/"soluta-wiki/SKILL.md").read_bytes()==(BASE/"SKILL.md").read_bytes()
    for app in ("claude","codex"):
        spec=json.loads((BASE/("."+app+"-plugin")/"plugin.json").read_text(encoding="utf8"))
        assert (BASE/spec["skills"]/spec["name"]/"SKILL.md").is_file()
    with TemporaryDirectory() as tmp:
        os.environ["HOME"]=str(Path(tmp,"isolated-home"))
        os.environ["USERPROFILE"]=os.environ["HOME"]
        a,b=[Path(tmp,n) for n in ("회사 하나","two")]
        for root in (a,b):
            invoke(BASE,"init",str(root))
            assert not (root/".git").exists()
            assert (root/"README.md").read_text(encoding="utf8")==readme
            assert (root/"SKILL.md").read_text(encoding="utf8")==skill
            assert "가장 먼저 해결하고 싶은 일" in invoke(root,"next")
        invoke(BASE,"init",str(a),success=False)
        invoke(a,"interview",text="\n/끝\n")
        assert "work " in invoke(a,"next")
        assert "goal " in invoke(b,"next")
        invoke(a,"record","tools","확인","담당",text="Slack Notion Google Drive Obsidian")
        for app in ("Slack","Drive","Notion","Obsidian"):
            assert app+"-test" in invoke(a,"list")
            assert app+"-test" not in invoke(b,"list")
        invoke(a,"record","tools","확인","담당",text="Obsidian")
        assert "Slack-test" not in invoke(a,"list")
        invoke(a,"install")
        notes=list((a/"wiki").glob("*.md"))
        modules = ["회사 프로필", "사람과 권한", "기준 문서", "데이터 지도",
                   "반복 업무", "결정과 선택", "기회와 시험", "결과와 변경 이력"]
        flow = ["소개", "진행 중", "결정 기록", "다음 작업에 쓸 기준", "적용 결과"]
        fixed = ["00 시작하기", "index", "log", "자료 지도", "브랜드", "말투", "홍보 운영"]
        assert {n.stem for n in notes} == set(modules + flow + fixed)
        assert not (b/"wiki").exists()
        start_note = (a/"wiki/00 시작하기.md").read_text(encoding="utf8")
        assert " → ".join(f"[[{name}]]" for name in flow) in start_note
        assert "00 시작하기 → " + " → ".join(flow) in readme
        assert "[[00 시작하기]]" in (a/"wiki/index.md").read_text(encoding="utf8")
        for name in modules:
            assert f"[[{name}]]" in start_note and f"| {name} |" in readme
        original=(a/"START.txt").read_bytes()
        notes[0].write_bytes(original)
        invoke(a,"install")
        assert notes[0].read_bytes()==original
        approved=a/"memory-approved"/"START.md"
        approved.write_bytes(original)
        invoke(a,"sources",success=False)
        invoke(a,"sources","--approved")
        assert approved.resolve().as_uri() in (a/"wiki/자료 지도.md").read_text(encoding="utf8")
        assert "memory-approved/START.md" in invoke(a,"find","회사 위키 이어가기")
        approved.write_bytes((a/"GUIDE.txt").read_bytes())
        invoke(a,"find","회사 위키 이어가기",success=False)
        approved.rename(a/"raw"/"START.md")
        invoke(a,"sources","--approved")
        assert approved.resolve().as_uri() not in (a/"wiki/자료 지도.md").read_text(encoding="utf8")
        assert not (a/".tools").exists()
        invoke(b,"interview",text="\n"*60)
        assert "첫 점검을 마쳤습니다" in invoke(b,"next")
        saved = (b/"progress.json").read_bytes()
        assert "goal 지금" in invoke(b,"interview",text="\n/끝\n")
        assert (b/"progress.json").read_bytes()==saved
        invoke(b,"interview",text="해당없음\n/끝\n")
        assert json.loads((b/"progress.json").read_text(encoding="utf8"))["goal"]["status"]=="해당없음"
        assert not (b/".tools").exists()
        for tool in ("soluta-llm-wiki","soluta-crow","soluta-graphify","soluta-brand","soluta-modules","soluta-slack","work-footer"):
            for host in (".agents",".claude"):
                assert (a/host/"skills"/tool/"SKILL.md").read_bytes()==(BASE/"skills"/tool/"SKILL.md").read_bytes()
        c=Path(tmp,"resume")
        invoke(BASE,"init",str(c))
        invoke(c,"auto","--approved","graphify",success=False)
        invoke(c,"auto","--approved","unknown",success=False)
        assert not (c/"wiki").exists()
        invoke(c,"auto","--approved","install")
        assert "끊어진 링크 0" in invoke(c,"lint")
        assert "기존" not in invoke(c,"next")
        assert "install" in invoke(c,"doctor")
        assert "미설정" in invoke(b,"doctor")
        invoke(c,"auto","--revoke")
        assert "미설정" in invoke(c,"doctor")
        invoke(c,"record","workflow","확인","담당",text="업무 순서")
        invoke(c,"record","find","확인","담당",text="원문 대조")
        invoke(c,"materials","add","담당","map","find",text="기준 문서")
        invoke(c,"materials","add","담당","memory",text="결정 기록")
        assert "M001" in invoke(c,"next")
        assert "map " in invoke(c,"materials","ready","M001")
        invoke(c,"materials","done","M001",success=False)
        assert "재확인" == json.loads((c/"progress.json").read_text(encoding="utf8"))["find"]["status"]
        assert "확인" == json.loads((c/"progress.json").read_text(encoding="utf8"))["workflow"]["status"]
        invoke(c,"record","map","확인","담당",text="자료 지도")
        invoke(c,"record","find","확인","담당",text="원문 확인")
        invoke(c,"materials","done","M001")
        assert "M002" in invoke(c,"next") and "M001" not in invoke(c,"next")
        assert "M002" in invoke(c,"interview",text="준비\n/끝\n")
        assert "memory " in invoke(c,"next")
        assert "M002" not in invoke(a,"next")
        assert not (c/".tools").exists()
        # 드라이브 어댑터는 기존 배포 문서를 사용해 원본 변경과 철회를 확인합니다.
        d=Path(tmp,"drive")
        invoke(BASE,"init",str(d))
        invoke(d,"install")
        invoke(d,"record","tools","확인","담당",text="OneDrive")
        assert "OneDrive-install" in invoke(d,"list")
        assert "\nDrive-install" not in invoke(d,"list")
        mount=Path(tmp,"mounted").resolve()
        mount.mkdir()
        doc=mount/"START.md"
        doc.write_bytes(original)
        bind=("drive","bind","onedrive","--folder",str(mount),"--file",doc.name)
        invoke(d,*bind,"--mounted",success=False)
        invoke(d,*bind,"--approved",success=False)
        invoke(d,*bind,"--approved","--mounted")
        invoke(d,"connect","--approved","map")
        assert doc.as_uri() in (d/"wiki/자료 지도.md").read_text(encoding="utf8")
        assert "onedrive-" in invoke(d,"find","회사 위키 이어가기")
        doc.write_bytes((d/"GUIDE.txt").read_bytes())
        invoke(d,"find","회사 위키 이어가기",success=False)
        invoke(d,"drive","sync")
        invoke(d,"connect","--approved","map")
        key=next((d/"memory-approved").glob("onedrive-*.md")).stem
        invoke(d,"drive","detach",key,"--approved")
        assert doc.read_bytes()==(d/"GUIDE.txt").read_bytes()
        invoke(d,"connect","--approved","map",success=False)
        assert doc.as_uri() not in (d/"wiki/자료 지도.md").read_text(encoding="utf8")
        verify_korean_search(d)
        verify_distillation(d)
        # 자료 연결 승인이 없으면 안내와 함께 멈춰야 합니다.
        refused=subprocess.run([sys.executable,"setup.py","drive","bind","onedrive"],cwd=d,capture_output=True,encoding="utf8")
        assert refused.returncode!=0 and "허가를 확인하세요" in refused.stderr,refused.stderr
        if os.name=="nt":
            before=(d/"progress.json").read_bytes()
            invoke(d,"record","goal","확인","담당",text="??? ??",success=False)
            assert (d/"progress.json").read_bytes()==before
        e=Path(tmp,"스킬 시험")
        invoke(BASE,"init",str(e))
        verify_skills(e)
        f=Path(tmp,"짧은 상담")
        invoke(BASE,"init",str(f))
        verify_quick(f)
        g=Path(tmp,"짧은 터미널 상담")
        invoke(BASE,"init",str(g))
        assert "짧은 상담을 마쳤습니다" in invoke(g,"interview","--quick",text="답\n"*7)
        assert len(json.loads((g/"progress.json").read_text(encoding="utf8")))==7
        verify_modules(e)
        verify_update(tmp)
        empty=Path(tmp,"start")
        empty.mkdir()
        def start(text):
            return subprocess.run([sys.executable,str(BASE/"start.py")],cwd=empty,
                                  input=text,capture_output=True,encoding="utf8",check=True).stdout
        assert "지금 회사에서" in start("\n\n")
        assert not list(empty.iterdir())
        assert "work " in start("\n시작\n/끝\n")
        assert "work " in start("/끝\n")
        assert not (empty/".tools").exists()
        # 새 설치와 이전 설치의 갱신 경로에서 같은 스킬을 제공해야 합니다.
        preserved=(empty/"progress.json").read_bytes()
        footer=empty/".agents/skills/work-footer/SKILL.md"
        footer.rename(Path(tmp)/"footer-before")
        subprocess.run([sys.executable,str(BASE/"start.py"),"--update"],cwd=empty,check=True)
        assert footer.read_bytes()==(BASE/"skills/work-footer/SKILL.md").read_bytes()
        assert preserved==(empty/"progress.json").read_bytes()
        previous=footer.read_bytes()
        footer.write_bytes(previous+b"\n")
        result=subprocess.run([sys.executable,str(BASE/"start.py"),"--update"],cwd=empty,capture_output=True)
        assert result.returncode!=0 and footer.read_bytes()==previous+b"\n"
    print("설치, 회사 분리, 보류, 재개, 도구 변경, 재설치 보존을 확인했습니다.")

if __name__=="__main__":
    for stream in (sys.stdout,sys.stderr):
        stream.reconfigure(encoding="utf-8")
    verify()
