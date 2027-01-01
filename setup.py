"""회사 전용 작업 폴더에서만 실행하는 위키 설치와 인계 도구입니다."""
import json
import re
import subprocess
import sys
import shutil
import os
import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import guided  # noqa: E402
import slack_setup

BASE = Path.cwd()
os.chdir(ROOT)
if not (ROOT / "START.txt").is_file():
    sys.exit("전체 설치 폴더에서 실행하세요.")
guided.console()
STATE = Path("progress.json")
MODULES = {
    "회사 프로필": "사업부와 브랜드 관계, 고객, 수익원, 목표와 금지 사항",
    "사람과 권한": "담당자, 승인자, 읽기와 쓰기, 발송과 회수 범위",
    "기준 문서": "계약, 업무 지침과 예외, 버전과 적용 기간",
    "데이터 지도": "원본 위치, 식별 번호, 지표 정의, 담당자와 최신 시각",
    "반복 업무": "시작 조건, 입력, 순서, 자동화 범위, 사람의 판단, 예외와 완료 기준",
    "결정과 선택": "비교한 안, 채택과 보류 이유, 결정자, 추정과 반례",
    "기회와 시험": "수요 근거, 최소 시험, 예산 한도와 중지 조건",
    "결과와 변경 이력": "비교 기준, 실제 수치, 부작용, 정정과 철회, 재검토일",
}
NOTES = {
    "소개": "[[회사 프로필]] · [[사람과 권한]] · [[브랜드]] · [[말투]]",
    "진행 중": "[[반복 업무]] · [[기회와 시험]] · [[홍보 운영]]",
    "결정 기록": "[[결정과 선택]] · [[기준 문서]] · [[자료 지도]]",
    "다음 작업에 쓸 기준": "[[결정 기록]]에서 승인한 기준과 예외를 남기세요.",
    "적용 결과": "[[결과와 변경 이력]] · [[다음 작업에 쓸 기준]]",
    "자료 지도": "[[데이터 지도]] · [[기준 문서]]",
    "브랜드": "[[회사 프로필]]", "말투": "[[기준 문서]]", "홍보 운영": "[[반복 업무]]",
    "log": "작업일, 출처, 승인 상태, 변경과 복구 방법을 남기세요.",
}
FLOW = " → ".join("[["+n+"]]" for n in list(NOTES)[:5])
NOTES["00 시작하기"] = FLOW+"\n\n[[자료 지도]] · [[log]]\n\n"+" · ".join("[["+n+"]]" for n in MODULES)
NOTES["index"] = "[[00 시작하기]]"
NOTES.update(MODULES)
QUESTIONS = {
    "goal":"지금 회사에서 가장 먼저 해결하고 싶은 일은 무엇인가요?",
    "work":"그 일을 시작해서 끝낼 때까지 지금은 어떤 순서로 진행하나요?",
    "pain":"어느 과정에서 시간이 가장 많이 들거나 일이 자주 누락되나요?",
    "auto":"반복되는 일 중 무엇을 자동화하고 싶으세요?",
    "system":"담당자가 바뀌어도 같은 방식으로 돌아가게 만들 일은 무엇인가요?",
    "review":"어떤 판단이나 실행은 반드시 사람이 승인해야 하나요?",
    "measure":"어떤 결과를 보면 개선됐다고 판단할 수 있을까요?",
    "scope":"어느 회사, 사업부 또는 프로젝트까지 다루나요?",
    "owner":"이 업무의 운영 담당 역할은 무엇인가요?",
    "source":"지금 쓰는 원본 자료를 어디에서 관리하나요?",
    "access":"이번에 읽어도 되는 자료의 범위는 어디까지인가요?",
    "roles":"누가 어떤 자료를 볼 수 있고 누가 제외되나요?",
    "ai":"회사에서 이미 사용하는 AI는 무엇인가요?",
    "cost":"추가 비용은 어디까지 승인됐나요?",
    "channel":"직원이 어디에서 질문하거나 결과를 받아야 하나요?",
    "tools":"이 업무에 연결할 기존 앱은 무엇인가요?",
}
CHECKS = {
    "plan":"답과 승인된 자료로 현재 업무 순서와 바꿀 순서를 정리하고 업무 범위와 담당자를 확인하세요.",
    "kit":"작업 폴더의 스킬과 설치 파일을 확인하세요. doctor로 기존 프로그램을 확인하세요.",
    "install":"회사 폴더에 기본 노트 20개와 공통 모듈을 준비할까요?",
    "superpowers":"회사 폴더에 Superpowers 전체 스킬을 설치할까요?",
    "gstack":"업무 진단과 개발 검수에 쓸 gstack 전체 스킬을 설치할까요?",
    "gbrain":"이 회사만 쓰는 GBrain 로컬 데이터베이스를 준비할까요?",
    "crow":"승인한 위키 자료를 검색할 Crow를 별도로 설치할까요?",
    "graphify":"대표 전용 공간에서 Graphify를 사용하시겠어요?",
    "account":"선택한 AI와 저장소가 올바른 회사 계정인지 확인하세요.",
    "read":"허용한 원문을 읽고 제외 자료가 검색되지 않는지 확인하세요.",
    "map":"자료 지도에 원문 위치와 버전을 연결하고 열리는지 확인하세요.",
    "workflow":"반복 업무에 시작 조건, 자동화할 행동, 승인자, 예외와 중지 경로를 연결하세요.",
    "memory":"검색을 허용한 사본을 따로 정하고 GBrain과 선택한 Crow에서 출처를 대조하세요.",
    "find":"새 대화에서 파일명을 주지 않고 업무 질문으로 원문 구절을 다시 찾으세요.",
    "decision":"실제 선택과 보류 이유를 근거와 연결하고 승인 후 별도 사본에 기록하세요.",
    "publish":"승인된 자료만 열람 범위별로 분리하세요. 원본과 동기화 시각을 대조하세요.",
    "deny":"실제 허용 계정과 제외 계정에서 답과 출처, 제목 차단을 확인하세요.",
    "change":"사본에서 수정·재승인·철회 후 같은 질문으로 이전 답과 링크가 남는지 확인하세요.",
    "result":"실제 결과와 처음 정한 지표를 비교하고 다음 업무에서 승인한 기준을 다시 찾으세요.",
    "recovery":"동기화 중단, 재시작, 비용 중지와 복원을 시험하세요.",
    "mobile":"처음 쓰는 담당자가 실제 휴대폰에서 혼자 질문하고 출처를 여는지 확인하세요.",
    "handover":"담당자가 권한 회수, 수정, 중지와 복구를 해 보고 남은 항목을 인계하세요.",
}
STATUS = ("확인", "대기", "보류", "해당없음")
if STATE.is_symlink():
    sys.exit("다른 위치의 기록은 열지 않습니다.")
state = json.loads(STATE.read_text(encoding="utf8")) if STATE.exists() else {}
def steps():
    items = dict(QUESTIONS)
    chosen = " ".join(state.get(k,{}).get("note","") for k in ("channel","tools","source","ai") if state.get(k,{}).get("status")=="확인").lower()
    google_text = re.sub(r"one\s*drive|원\s*드라이브","",chosen)
    for key, question in CHECKS.items():
        if key == "account":
            for name, words in {"Drive":("drive","드라이브"), "OneDrive":("onedrive","원드라이브","one drive","원 드라이브"), "Notion":("notion","노션"), "Obsidian":("obsidian","옵시디언"), "Slack":("slack","슬랙")}.items():
                if any(w in (google_text if name=="Drive" else chosen) for w in words):
                    if name=="Slack":
                        items.update(slack_setup.QUESTIONS)
                    for suffix, label in (("install","기존 설치와 실행"),("account","회사 계정 연결"),("scope","최소 읽기 권한"),("test","실제 동작과 연결 해제")):
                        items[name+"-"+suffix] = name+" · "+label+"을 확인하세요."
        items[key] = question
    return items

def save():
    guided.write_json(ROOT/STATE,state)
    lines = ["# 회사 위키 설치 점검표", "", "회사 관리자 전용입니다. 확인과 건너뛴 항목을 구분합니다.", ""]
    for key, question in steps().items():
        row=state.get(key,{})
        status=row.get("status","미진행")
        lines.append("- ["+("x" if status=="확인" else " ")+"] "+key+" · "+question+" · "+status+" · "+row.get("owner","")+" · "+row.get("time",""))
    lines.extend(["","## 나중에 연결할 자료",""])
    for mid,row in guided.pending().items():
        lines.append(f"- {mid} · {row['name']} · {row['owner']} · {row['status']} → {', '.join(row['tasks'])}")
    target=Path("CHECKLIST.md")
    if not target.is_symlink() and (not target.exists() or target.read_text(encoding="utf8").startswith("# 회사 위키 설치 점검표")):
        guided.write_text(ROOT/target,"\n".join(lines)+"\n")

def check_existing_wiki():
    path = ROOT / ".ax" / "existing.json"
    error = "기존 위키 설정을 확인할 수 없습니다. .ax/existing.json을 확인하세요."
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError(error)
    try:
        data = json.loads(path.read_text(encoding="utf8"))
    except FileNotFoundError:
        return
    except (OSError, ValueError) as exc:
        raise ValueError(error) from exc
    if not isinstance(data, dict) or not isinstance(data.get("notes"), list):
        raise ValueError(error)
    if data["notes"]:
        raise ValueError("기존 위키를 사용하므로 기본 노트를 새로 만들지 않습니다.")


def install():
    check_existing_wiki()
    for name in ("wiki","raw","memory-approved"):
        if (ROOT/name).resolve()!=ROOT/name:
            sys.exit("연결된 폴더에 설치하지 않습니다.")
        Path(name).mkdir(exist_ok=True)
    for name, body in NOTES.items():
        path = Path("wiki",name+".md")
        if path.is_symlink():
            sys.exit("외부 링크를 확인하세요.")
        if not path.exists():
            with path.open("x",encoding="utf8") as out:
                out.write("# "+name+"\n\n"+body+"\n")
    print("기본 노트와 공통 모듈을 준비했습니다. 계정과 권한은 따로 확인하세요.")

def show_task(key,items):
    group = "업무 상담" if key in QUESTIONS else "설치" if key in INSTALLS or key.endswith("-install") else "연결과 검증"
    print(f"[{list(items).index(key)+1}/{len(items)} · {group}]",flush=True)
    print(key, items[key],flush=True)


# 처음 만난 날에는 이 일곱 가지만 묻습니다. 나머지는 지우지 않고 미진행으로 둡니다.
QUICK = ("goal","work","pain","scope","owner","review","measure")


def quick_left():
    return [k for k in QUICK if k not in state]


def quick_end(items):
    left=sum(state.get(k,{}).get("status") not in ("확인","해당없음") for k in items)
    print("짧은 상담을 마쳤습니다. 전체 점검에는",left,"개가 남았습니다. 이어갈 때는 --quick 없이 진행하세요.")


def show(all_rows=False, quick=False):
    items=steps()
    remaining=[]
    new=[]
    for key, text in items.items():
        row=state.get(key,{})
        status=row.get("status","미진행")
        if not row:
            new.append(key)
        if status not in ("확인","해당없음"):
            remaining.append(key)
        if all_rows:
            print(key,status,text,row.get("note",""),row.get("owner",""),row.get("time",""))
    print("확인",sum(state.get(k,{}).get("status")=="확인" for k in items),"전체",len(items),"남은 항목",len(remaining))
    material=next(guided.priority(state),None)
    waiting=[(mid,r) for mid,r in guided.pending().items() if r["status"]!="완료"]
    if waiting and not all_rows:
        print("나중에 연결할 자료",len(waiting),"건 ·",waiting[0][0],waiting[0][1]["name"])
    if all_rows:
        for mid,row in waiting:
            print(mid,row["name"],row["owner"],row["status"],"→",", ".join(row["tasks"]))
    if material:
        print(material[0],"자료가 준비되어 연결을 확인합니다.")
        show_task(material[1],items)
    elif quick:
        left=quick_left()
        if left:
            print(f"짧은 상담 {len(QUICK)-len(left)}/{len(QUICK)}")
            print(left[0],items[left[0]])
        else:
            quick_end(items)
    elif new:
        show_task(new[0],items)
    elif remaining:
        print("첫 점검을 마쳤습니다. 남은 항목부터 이어갈 수 있습니다.",remaining[0],items[remaining[0]])
    elif waiting:
        print("현재 작업을 마쳤습니다. 다음에 확인할 자료",waiting[0][0],waiting[0][1]["name"])
    else:
        print("점검을 마쳤습니다. 실제 검증 범위를 인계하세요.")

def record(key,status,owner,note=None,display=True):
    if key not in steps() or status not in STATUS:
        sys.exit("항목 번호 또는 상태를 확인하세요.")
    if note is None:
        note=guided.read_input()
    if key in slack_setup.QUESTIONS and status=="확인" and note:
        try:
            note=slack_setup.validate(key,note)
        except ValueError as exc:
            print(str(exc))
            status,note="대기","입력을 다시 확인하세요."
    if key in INSTALLS and status=="확인":
        if key=="install":
            if any(not (ROOT/"wiki"/(n+".md")).is_file() for n in NOTES):
                status="대기"
        else:
            import engines
            try:
                engines.verify(key)
            except (OSError,ValueError,subprocess.SubprocessError):
                status="대기"
    if key.endswith("-install") and status=="확인" and not guided.app_present(key[:-8]):
        status="대기"
    if not note and status=="확인":
        status="대기"
    if key in QUESTIONS and key in state and (state[key]["note"],state[key]["status"])!=(note,status):
        for k,r in state.items():
            if k not in QUESTIONS and k not in INSTALLS and not k.endswith("-install") and r["status"]=="확인":
                r["status"]="재확인"
    state[key]=dict(status=status,owner=owner,note=note,time=datetime.datetime.now().astimezone().isoformat(timespec="seconds"))
    save()
    if key in slack_setup.QUESTIONS and slack_setup.profile(state):
        slack_setup.prepare(state)
    if display:
        show()

INSTALLS = {"install","superpowers","gstack","gbrain","crow","graphify"}

def perform_install(key):
    import engines
    if key=="install":
        install()
        if not all(Path("wiki",name+".md").is_file() for name in NOTES):
            raise ValueError("기본 노트를 확인하세요.")
        return "기본 노트 20개와 공통 업무 항목 8개 확인"
    if key.endswith("-install"):
        return guided.app_install(key[:-8])
    with engines.setup_log():
        try:
            return "기존 설치 확인 · "+engines.verify(key)
        except (OSError,ValueError,subprocess.SubprocessError):
            guided.dependencies(key)
        engines.install_tools([key])
        return engines.verify(key)


def advance(retry=False, apps_only=False, verify_existing=False):
    allowed=guided.allowed()
    if not allowed:
        return
    items=steps()
    targets=[k for k in items if (k in allowed or
             (k.endswith("-install") and guided.APPS.get(k[:-8]) in allowed))]
    for position,key in enumerate(targets,1):
        app=key[:-8] if key.endswith("-install") else ""
        if apps_only and not app:
            continue
        if guided.APPS.get(app,key) not in allowed:
            continue
        previous=state.get(key,{})
        if not retry and previous.get("status") in ("보류","해당없음"):
            continue
        if previous.get("status")=="확인" and not (retry or verify_existing):
            continue
        print(f"[자동 설치 {position}/{len(targets)}] {key} · 기존 설치 확인 중",flush=True)
        try:
            note=perform_install(key)
            status="확인"
        except (OSError, ValueError, KeyError, subprocess.SubprocessError, SystemExit) as exc:
            print("설치 보류",str(exc)[:180],"· .tools/install.log를 확인하세요.",flush=True)
            status="보류"
            # 경로와 명령이 들어갈 수 있는 오류는 로그에만 두고 직접 쓴 안내만 기록합니다.
            note=str(exc)[:180] if type(exc) is ValueError else "설치 환경 재확인 후 다시 시도"
        if previous.get("status")!=status or previous.get("note")!=note:
            record(key,status,"설치 도구",note,False)
        print(key,status,note,flush=True)
    if (retry or verify_existing) and "modules" in allowed and not apps_only:
        import modules
        try:
            modules.sync()
        except (OSError,ValueError) as exc:
            print("모듈 보류",str(exc)[:180],flush=True)


def refresh_apps():
    import guided
    print("이 회사의 자동 설치 범위",", ".join(sorted(guided.allowed())) or "미설정")
    if guided.expired():
        print("설치 코드가 바뀌어 이전 승인이 끝났습니다. 다시 승인받을 범위",", ".join(guided.expired()))
    for app in guided.APPS:
        if app+"-install" in steps():
            print(guided.app_present(app) or app+" 설치 확인 대기")


def interview(quick=False):
    advance(verify_existing=True)
    print("이 회사 폴더의 진행 기록에 답을 저장합니다. 비밀과 실명은 입력하지 마세요.")
    print("건너뛰려면 엔터, 현재 기록으로 마치려면 /끝, 답을 바꾸려면 /수정 항목ID를 입력하세요.")
    print("자동 설치를 이미 허용했다면 해당 도구를 다시 묻지 않습니다. /자료로 보류한 목록을 확인하세요.")
    waiting=[(mid,row) for mid,row in guided.pending().items() if row["status"]=="자료 대기"]
    for mid,row in waiting:
        print(mid,row["name"],"자료가 준비됐나요? 준비됐다면 ‘준비’, 나중에 확인하려면 엔터를 누르세요.")
        try:
            reply=input("> ").strip()
        except (KeyboardInterrupt, EOFError):
            return
        if reply=="/끝":
            show(True)
            return
        if reply=="준비":
            guided.material("ready",[mid],state)
            save()
            break
    override=None
    revisit = not quick and all(key in state for key in steps())
    seen = set()
    while True:
        items=steps()
        ready=next((k for _,k in guided.priority(state) if k not in seen),None)
        key=override or ready or next((k for k in (QUICK if quick else items) if k not in state),None)
        override=None
        if not key and revisit:
            key=next((k for k in items if k not in seen and
                      state[k]["status"] not in ("확인","해당없음")),None)
        if not key:
            if quick:
                quick_end(items)
            else:
                show(True)
            return
        show_task(key,items)
        if key in state:
            print("이전 상태",state[key]["status"],"· 엔터를 누르면 이전 기록을 그대로 둡니다.")
        if key=="map":
            print("memory-approved에 승인한 사본만 있다면 ‘연결’을 입력하세요. 관리자용 자료 지도에 이 컴퓨터의 파일 경로를 기록합니다.")
        if key=="install":
            print("기본 프로그램까지 한 번에 허용하려면 ‘기본 설치’를 입력하세요. 노트와 Superpowers, gstack, GBrain을 준비하고 이 컴퓨터의 같은 회사 폴더에서만 기억합니다. 설치에 필요한 Bun을 포함합니다. /해제로 자동 설치를 중지합니다.")
        if key in guided.TASKS:
            print("자료가 부족하면 ‘/나중에 자료명’을 입력하세요. 다른 작업은 계속할 수 있습니다.")
        if key.endswith("-install"):
            print("앱이 이미 있으면 ‘설치’로 확인하세요. 없으면 허용된 프로그램만 설치합니다.")
        if key in INSTALLS:
            print("승인하면 설치합니다. 이 회사 폴더만 사용합니다. 기본 노트 외에는 외부 다운로드가 필요합니다.")
            print("대표 전용 도구는 ‘대표 승인’, 그 외는 ‘설치’라고 입력하세요.")
        elif key not in QUESTIONS and key not in slack_setup.QUESTIONS:
            print("확인했으면 ‘확인’ 뒤에 근거를 적고, 미확인은 엔터로 넘기세요.")
        try:
            answer=input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if answer=="/끝":
            show(True)
            return
        if answer.startswith("/준비 "):
            mid=answer.split(" ",1)[1].strip()
            if mid in guided.pending():
                guided.material("ready",[mid],state)
                save()
                seen.difference_update(guided.pending()[mid]["tasks"])
            else:
                print("등록된 자료 번호를 확인하세요.")
            continue
        if answer=="/자료":
            show(True)
            continue
        if answer=="/해제":
            guided.revoke()
            print("이 회사의 자동 설치 허용을 해제했습니다.")
            continue
        if answer.startswith("/나중에 ") and key in guided.TASKS:
            guided.material("add",["담당자",key],state,label=answer.split(" ",1)[1])
            answer="보류 · 자료 대기"
        if key=="install" and answer=="기본 설치":
            guided.grant("core")
            advance(retry=True)
            seen.update(guided.CORE)
            continue
        if answer.startswith("/수정 "):
            requested=answer[4:].strip()
            if requested in items:
                override=requested
            else:
                print("점검표에서 항목ID를 확인하세요.")
            continue
        seen.add(key)
        if not answer and key in state:
            continue
        status="보류"
        note=answer or "나중에 확인"
        if answer=="해당없음":
            status=answer
        elif key in INSTALLS or key.endswith("-install"):
            if answer==("대표 승인" if key=="graphify" else "설치"):
                try:
                    note=perform_install(key)
                    status="확인"
                except (OSError,ValueError,subprocess.SubprocessError,SystemExit) as exc:
                    print(str(exc)[:180])
                    note="설치 환경과 실행 결과 재확인"
        elif key=="map" and answer=="연결":
            try:
                count=link_sources()
                note=f"관리자용 자료 지도에 사본 {count}개 연결"
                status="확인" if count else "대기"
            except (OSError,ValueError,SystemExit) as exc:
                print(str(exc)[:180])
                note="자료 지도와 승인한 사본 재확인"
        elif answer and not answer.startswith("보류"):
            if key in QUESTIONS or key in slack_setup.QUESTIONS:
                status="확인"
            elif answer.startswith("확인 ") and answer[3:].strip():
                status="확인"
            else:
                status="대기"
        record(key,status,"담당자",note,False)
        print(key,status)
        for mid,row in guided.pending().items():
            if (row["status"]=="연결 대기" and key in row["tasks"]
                    and all(state.get(t,{}).get("status") in ("확인","해당없음") for t in row["tasks"])):
                guided.material("done",[mid],state)
                save()
        if key in ("channel","tools","source","ai"):
            advance_apps_if_selected()


def advance_apps_if_selected():
    if set(guided.APPS.values()).intersection(guided.allowed()):
        advance(apps_only=True)

def link_sources():
    """관리자가 허용한 사본만 연결하고 본문과 기존 기록은 보존합니다."""
    import engines
    import hashlib
    import html

    directory=engines.local(ROOT/"memory-approved")
    if not directory.is_dir():
        sys.exit("먼저 회사 기본 위키를 준비하세요.")
    listing=engines.local(ROOT/"wiki/자료 지도.md")
    if not listing.is_file():
        sys.exit("자료 지도 노트를 확인하세요.")
    import drive
    drive.verify_sources()
    originals=drive.selected()
    if any(directory.iterdir()):
        directory,stamp=engines.approved_source()
    else:
        stamp="empty"
    begin="<!-- soluta-sources:"
    end="<!-- /soluta-sources -->"
    original=listing.read_text(encoding="utf8")
    prefix=original
    suffix=""
    if begin in original or end in original:
        if original.count(begin)!=1 or original.count(end)!=1:
            sys.exit("자료 지도의 중복 표시를 확인하세요. 원본을 유지했습니다.")
        prefix,block=original.split(begin)
        checksum,_,rest=block.partition(" -->")
        old,_,suffix=rest.partition(end)
        if hashlib.sha256(old.encode()).hexdigest()!=checksum:
            sys.exit("직접 수정한 자료 목록을 보존했습니다. 편집한 내용을 목록 밖에 옮긴 뒤 다시 연결하세요.")
    else:
        prefix=original.rstrip()+"\n\n"
    files=sorted(directory.glob("*.md"))
    rows=["","## 승인한 원문 사본","", "이 컴퓨터의 관리자 전용 링크입니다. 외부에 공유하지 마세요.",""]
    for number,path in enumerate(files,1):
        label=html.escape(path.name).replace("[","&#91;").replace("]","&#93;").replace("\n"," ")
        row=originals.get(path.stem)
        if row:
            source=Path(row["folder"])/row["file"]
            label=html.escape(source.name).replace("[","&#91;").replace("]","&#93;").replace("\n"," ")
            rows.append(f"- [{number:02} · {label}]({source.as_uri()}) · [확인한 사본]({path.as_uri()})")
        else:
            rows.append(f"- [{number:02} · {label}]({path.as_uri()})")
    if not files:
        rows.append("현재 승인한 사본이 없습니다.")
    body="\n".join(rows)+"\n"
    checksum=hashlib.sha256(body.encode()).hexdigest()
    updated=prefix+begin+checksum+" -->"+body+end+(suffix or "\n")
    if updated!=original:
        guided.write_text(listing,updated)
    marker=engines.local(ROOT/".sources-index")
    marker.write_text(stamp,encoding="utf8")
    print("자료 지도에 연결한 사본",len(files))
    return len(files)

def find(query):
    import engines
    wiki=engines.local(ROOT/"wiki")
    paths=sorted(wiki.glob("*.md"))
    marker=engines.local(ROOT/".sources-index")
    previous=marker.read_text(encoding="utf8") if marker.is_file() else "empty"
    if previous!="empty":
        directory,stamp=engines.approved_source()
        if stamp!=previous:
            sys.exit("승인 사본이 바뀌었습니다. 범위를 재확인하고 자료 지도를 다시 연결하세요.")
        paths+=sorted(directory.glob("*.md"))
    matches=[]
    for path in paths:
        if path.is_symlink() or not path.is_file():
            continue
        for i,line in enumerate(path.read_text(encoding="utf8").splitlines(),1):
            if query.casefold() in line.casefold() and "](file://" not in line:
                matches.append((path.relative_to(ROOT).as_posix(),i,line[:200]))
    if previous!="empty" and (marker.read_text(encoding="utf8")!=previous or engines.approved_source()[1]!=previous):
        sys.exit("검색 중 승인 사본이 바뀌었습니다. 결과를 보류합니다.")
    for row in matches:
        print(*row)
    if not matches:
        print("회사 폴더에서는 찾지 못했습니다.")
    if (ROOT/".ax/existing.json").is_file():
        print("기존 위키는 이 검색에 포함되지 않습니다. .ax/existing.json에 적힌 위치를 직접 확인하세요.")

if __name__=="__main__":
    args=sys.argv[1:] or ["next"]
    cmd=args[0]
    quick=args[-1]=="--quick" and cmd in ("next","record","interview")
    if quick:
        args.pop()
    if cmd=="init" and len(args)==2:
        target=(BASE / args[1]).resolve()
        if target==ROOT or ROOT in target.parents or any((p/".git").exists() for p in (target,*target.parents)):
            sys.exit("Git 저장소 밖에 회사 전용 폴더를 지정하세요.")
        if target.exists() and (not target.is_dir() or any(target.iterdir())):
            sys.exit("기존 자료를 보존합니다. 빈 폴더를 선택하세요.")
        target.mkdir(mode=0o700,parents=True,exist_ok=True)
        paths=["verify_slack.py","slack_setup.py","README.md","AGENTS.md","CLAUDE.md","START.txt","GUIDE.txt","setup.py","engines.py","relations.py","guided.py","drive.py","distill.py","modules.py","modules.json","SKILL.md",
               ".agents/skills/soluta-wiki/SKILL.md",".claude/skills/soluta-wiki/SKILL.md"]
        paths += ["skills/"+name+"/SKILL.md" for name in guided.EXTRA_SKILLS]
        paths+=["Company-Wiki/"+n for n in ("START.md","COURSE.md","assistant.mjs","hybrid.mjs","semantic.mjs","decisions.mjs","worker.mjs","drive.mjs","mac.mjs","manifest.json")]
        for name in paths:
            src=ROOT/name
            if src.resolve()!=src or not src.is_file():
                sys.exit("배포 파일을 확인하세요.")
            (target/name).parent.mkdir(parents=True,exist_ok=True)
            with (target/name).open("xb") as out:
                out.write(src.read_bytes())
        for app in (".agents",".claude"):
            for name in guided.EXTRA_SKILLS:
                src=target/"skills"/name/"SKILL.md"
                dest=target/app/"skills"/name/"SKILL.md"
                dest.parent.mkdir(parents=True,exist_ok=True)
                with dest.open("xb") as out:
                    out.write(src.read_bytes())
        (target/"Company-Wiki/access.json").write_text('{"team":"","app":"","members":[]}',encoding="utf8")
        (target/"SCOPE.md").write_text("# 자료 사용 범위\n\n별도 승인 전에는 자료를 읽거나 공유하지 않습니다.\n",encoding="utf8")
        (target/".gitignore").write_text("*\n",encoding="utf8")
        print("회사 전용 폴더를 준비했습니다. 그 폴더에서 이어가세요.")
    elif cmd in ("install","record","interview","sources","auto","connect","materials","lint","drive") and ((ROOT/".git").exists() or not (ROOT/"SCOPE.md").is_file() or (ROOT/"SCOPE.md").is_symlink()):
        sys.exit("init으로 준비한 회사 전용 폴더에서 진행하세요.")
    elif cmd=="slack":
        guided.company()
        try:
            if "assistant-name" not in steps() and args[1:]==["setup"]:
                if "channel" not in state or state["channel"]["status"]!="확인":
                    record("channel","확인","관리자","Slack",False)
                else:
                    record("channel","확인","관리자",state["channel"]["note"]+" · Slack",False)
            slack_setup.run(args[1:],state,record)
        except (ValueError,OSError,KeyError) as exc:
            sys.exit(str(exc))
    elif cmd=="auto":
        import argparse
        parser=argparse.ArgumentParser()
        parser.add_argument("--approved")
        parser.add_argument("--owner",action="store_true")
        parser.add_argument("--retry",action="store_true")
        parser.add_argument("--revoke",action="store_true")
        opts=parser.parse_args(args[1:])
        if opts.revoke:
            guided.revoke()
        else:
            if opts.approved:
                guided.grant(opts.approved,opts.owner)
            refresh_apps()
            advance(opts.retry or bool(opts.approved),verify_existing=True)
        show()
    elif cmd=="drive":
        import drive
        guided.company()
        try:
            outcome=drive.run(args[1:])
            if outcome is not None:
                changed,failures=outcome
                if changed or failures:
                    for key in ("map","memory","find","publish","deny","change"):
                        if key in state and state[key]["status"]=="확인":
                            state[key]["status"]="재확인"
                    save()
                if failures:
                    sys.exit("원문을 다시 확인할 때까지 검색을 보류합니다. 연결을 해제하거나 동기화를 확인하세요.")
                print("자료 지도와 검색 목록은 허용한 범위만 다시 연결하세요.")
        except (OSError,ValueError) as exc:
            sys.exit(str(exc))
    elif cmd=="connect":
        import argparse
        import engines
        guided.company()
        parser=argparse.ArgumentParser()
        parser.add_argument("--approved",required=True)
        parser.add_argument("--owner",action="store_true")
        opts=parser.parse_args(args[1:])
        names=set(opts.approved.split(","))
        if not names.issubset({"map","crow","gbrain","graphify"}) or ("graphify" in names and not opts.owner):
            sys.exit("승인한 자료 연결 범위와 대표 전용 여부를 확인하세요.")
        waiting=[]
        for name in ("map","crow","gbrain","graphify"):
            if name not in names:
                continue
            print("연결 검사",name,flush=True)
            try:
                if name=="map":
                    count=link_sources()
                    record("map","확인" if count else "대기","설치 도구",f"원문 사본 {count}개",False)
                    if not count:
                        waiting.append(name)
                elif name=="graphify":
                    engines.inspect_vault()
                else:
                    engines.index(name)
                if name not in waiting:
                    print(name,"처리 확인",flush=True)
            except (OSError,ValueError,subprocess.SubprocessError,SystemExit) as exc:
                waiting.append(name)
                print(name,"대기",str(exc)[:140])
                if name=="map":
                    record("map","대기","설치 도구","자료 지도 연결 재확인",False)
        if names.intersection({"crow","gbrain","graphify"}):
            note="연결 대기 · "+", ".join(waiting) if waiting else "처리한 도구 · "+", ".join(sorted(names))+" · 실제 질문과 원문 대조 필요"
            record("memory","대기","설치 도구",note,False)
        show()
        if waiting:
            sys.exit("보류한 연결이 있습니다. 다른 작업은 계속할 수 있습니다.")
    elif cmd=="materials":
        guided.company()
        if len(args)>1 and args[1]!="list":
            guided.material(args[1],args[2:],state)
            save()
        show(len(args)==1 or args[1]=="list")
    elif cmd=="interview":
        interview(quick)
    elif cmd=="install":
        try:
            install()
        except ValueError as exc:
            sys.exit(str(exc))
    elif cmd=="doctor":
        if (ROOT/"SCOPE.md").is_file():
            refresh_apps()
        for name in ("codex","claude","node","bun","uv","git","obsidian"):
            print(name,"실행 파일 발견" if shutil.which(name) else "직접 확인 대기")
        for app in ("Obsidian","Google Drive","OneDrive","Notion","Slack"):
            if (guided.app_present("Drive" if app=="Google Drive" else app) if guided.WINDOWS
                    else Path("/Applications",app+".app").is_dir()):
                print(app,"앱 발견 · 계정과 권한 별도 확인")
        for name in (".agents",".claude"):
            print(name,Path(name,"skills/soluta-wiki/SKILL.md").is_file())
    elif cmd=="record" and len(args)==4:
        guided.company()
        record(*args[1:],display=False)
        advance()
        show(quick=quick)
    elif cmd in ("next","list"):
        if cmd=="next" and (ROOT/"SCOPE.md").is_file():
            advance()
        show(cmd=="list",quick)
    elif cmd=="lint":
        guided.company()
        if not (ROOT/"wiki").is_dir():
            sys.exit("회사 폴더에 기본 노트가 없어 검사하지 않았습니다. 기존 위키를 쓰고 있다면 그 위키에서 직접 확인하세요.")
        from relations import scan
        notes,paths,broken,isolated=scan(ROOT/"wiki")
        missing=sorted(set(NOTES)-set(notes))
        print(f"노트 {len(notes)} · 직접 연결 {len(paths)} · 누락 {len(missing)} · 끊어진 링크 {len(broken)}")
        for name in missing:
            print("빠진 기본 노트",name)
        for name,number,target in broken:
            print(f"{name}.md {number}행 → {target}")
        for name in isolated:
            print("단독 노트",name)
        if missing or broken or not paths:
            sys.exit("구조를 확인하세요. 기존 노트는 변경하지 않았습니다.")
    elif cmd=="sources" and args[1:]==["--approved"]:
        link_sources()
    elif cmd=="find" and len(args)==2 and args[1].strip():
        try:
            find(args[1])
        except (OSError,ValueError) as exc:
            sys.exit(str(exc))
    else:
        sys.exit("next, list, record, interview, auto, materials, install, connect, doctor, lint, sources --approved, find 중 하나를 사용하세요.")
