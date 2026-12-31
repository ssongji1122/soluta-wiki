"""계정 연결이나 네트워크 없이 배포 파일과 설치 상태 전환을 검사합니다."""
import json
import os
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
    source.write_text(source.read_text()+"\n",encoding="utf8")
    run("apply","--approved",key,data=item,ok=False)
    assert rule.read_bytes()==original
    key=run("preview",data=item).splitlines()[0].split()[-1]
    for _ in range(2):
        run("apply","--approved",key,data=item)
    assert rule.read_text().count(key)==1
    result="설치 검사를 다시 실행했습니다."
    run("outcome",key,"--approved",data=result)
    assert result in run("recall","노트 이름")


def verify():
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
        spec=json.loads((BASE/("."+app+"-plugin")/"plugin.json").read_text())
        assert (BASE/spec["skills"]/spec["name"]/"SKILL.md").is_file()
    with TemporaryDirectory() as tmp:
        os.environ["HOME"]=str(Path(tmp,"isolated-home"))
        a,b=[Path(tmp,n) for n in ("one","two")]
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
        assert approved.resolve().as_uri() in (a/"wiki/자료 지도.md").read_text()
        assert "memory-approved/START.md" in invoke(a,"find","회사 위키 이어가기")
        approved.write_bytes((a/"GUIDE.txt").read_bytes())
        invoke(a,"find","회사 위키 이어가기",success=False)
        approved.rename(a/"raw"/"START.md")
        invoke(a,"sources","--approved")
        assert approved.resolve().as_uri() not in (a/"wiki/자료 지도.md").read_text()
        assert not (a/".tools").exists()
        invoke(b,"interview",text="\n"*60)
        assert "첫 점검을 마쳤습니다" in invoke(b,"next")
        saved = (b/"progress.json").read_bytes()
        assert "goal 지금" in invoke(b,"interview",text="\n/끝\n")
        assert (b/"progress.json").read_bytes()==saved
        invoke(b,"interview",text="해당없음\n/끝\n")
        assert json.loads((b/"progress.json").read_text())["goal"]["status"]=="해당없음"
        assert not (b/".tools").exists()
        for tool in ("soluta-llm-wiki","soluta-crow","soluta-graphify","work-footer"):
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
        assert "재확인" == json.loads((c/"progress.json").read_text())["find"]["status"]
        assert "확인" == json.loads((c/"progress.json").read_text())["workflow"]["status"]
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
        assert doc.as_uri() in (d/"wiki/자료 지도.md").read_text()
        assert "onedrive-" in invoke(d,"find","회사 위키 이어가기")
        doc.write_bytes((d/"GUIDE.txt").read_bytes())
        invoke(d,"find","회사 위키 이어가기",success=False)
        invoke(d,"drive","sync")
        invoke(d,"connect","--approved","map")
        key=next((d/"memory-approved").glob("onedrive-*.md")).stem
        invoke(d,"drive","detach",key,"--approved")
        assert doc.read_bytes()==(d/"GUIDE.txt").read_bytes()
        invoke(d,"connect","--approved","map",success=False)
        assert doc.as_uri() not in (d/"wiki/자료 지도.md").read_text()
        verify_distillation(d)
        empty=Path(tmp,"start")
        empty.mkdir()
        def start(text):
            return subprocess.run([sys.executable,str(BASE/"start.py")],cwd=empty,
                                  input=text,capture_output=True,text=True,check=True).stdout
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
    verify()
