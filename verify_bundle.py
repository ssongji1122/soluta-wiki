"""계정 연결이나 네트워크 없이 배포 파일과 설치 상태 전환을 검사합니다."""
import json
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
    print("설치, 회사 분리, 보류, 재개, 도구 변경, 재설치 보존을 확인했습니다.")

if __name__=="__main__":
    verify()
