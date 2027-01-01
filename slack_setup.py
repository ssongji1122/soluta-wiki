"""회사 폴더에서 비서 설정을 만들고 승인한 노트의 지정 구절만 연결합니다."""
import argparse
import subprocess
import hashlib
import json
from pathlib import Path
import re
import sys

import guided

ROOT = guided.ROOT
BASE = ROOT / "Company-Wiki"
QUESTIONS = {
    "assistant-name": "슬랙에서 이 회사 비서를 어떤 이름으로 부를까요?",
    "assistant-role": "이 비서가 가장 먼저 도울 업무는 무엇인가요?",
    "assistant-access": "누구에게 답할까요? 대표만 사용하면 ‘대표’, 직원도 쓰면 ‘직원 포함’을 입력하세요.",
}
FIELDS = [
    ("team", "이 회사의 Slack 워크스페이스 ID는 무엇인가요?", r"T[A-Z0-9]{8,}"),
    ("app", "설치한 회사 전용 Slack 앱 ID는 무엇인가요?", r"A[A-Z0-9]{8,}"),
    ("owner", "대표의 Slack 회원 ID는 무엇인가요?", r"[UW][A-Z0-9]{8,}"),
]


def local(path):
    if path.resolve() != path or not path.is_relative_to(ROOT):
        raise ValueError("회사 전용 폴더 안의 실제 파일만 사용하세요.")
    return path


def read(path):
    return json.loads(local(path).read_text(encoding="utf8"))


def clean(text, length=140):
    if (not isinstance(text, str) or not 1 <= len(text.strip()) <= length or
            re.search(r"[\r\n\x00<>]|xox[a-z]-|xapp-|https?://", text, re.I)):
        raise ValueError("주소나 인증 정보 없이 짧은 문장으로 작성하세요.")
    return text.strip()


def profile(state):
    if any(state.get(k, {}).get("status") != "확인" for k in QUESTIONS):
        return None
    name = clean(state["assistant-name"]["note"], 35)
    role = clean(state["assistant-role"]["note"], 100)
    scope = state["assistant-access"]["note"]
    if scope not in ("대표","직원 포함"):
        raise ValueError("권한 범위는 대표 또는 직원 포함으로 지정하세요.")
    return dict(name=name, role=role, employees=scope=="직원 포함")


def prepare(state):
    company=profile(state)
    if not company:
        return
    manifest=read(BASE/"manifest.json")
    manifest["display_information"].update(name=company["name"],description=company["role"])
    manifest["features"]["bot_user"]["display_name"]=company["name"]
    guided.write_json(local(BASE/"company-manifest.json"),manifest)
    print("회사 전용 앱 설정을 준비했습니다. Slack 관리자 설치와 회원 등록은 별도입니다.")


def configure(state):
    company=profile(state)
    if not company:
        raise ValueError("비서 이름, 역할과 열람 범위를 먼저 확인하세요.")
    local(BASE)
    cfg=read(BASE/"access.json")
    work=BASE/"setup-draft.json"
    draft=read(work) if local(work).exists() else {}
    for key,prompt,pattern in FIELDS:
        if key in draft and re.fullmatch(pattern,draft[key]):
            continue
        print(prompt,flush=True)
        value=sys.stdin.readline().strip()
        if not value:
            print("확인 대기 · 같은 명령으로 이어갈 수 있습니다.")
            return
        if not re.fullmatch(pattern,value):
            raise ValueError("ID 형식을 확인하세요. 토큰은 입력하지 마세요.")
        draft[key]=value
        guided.write_json(work,draft)
    if cfg.get("team") or cfg.get("app") or cfg.get("members"):
        if (cfg["team"],cfg["app"],cfg.get("owner"))!=(draft["team"],draft["app"],draft["owner"]):
            raise ValueError("기존 명단을 보존했습니다. 기존 관리자와 계정을 확인하세요.")
    else:
        cfg=dict(team=draft["team"],app=draft["app"],owner=draft["owner"],
                 members=[dict(id=draft["owner"],groups=["owner","staff"])])
    if company["employees"] and cfg.get("assistant",{}).get("employees") is False and len(cfg["members"])>1:
        raise ValueError("이전에 등록한 직원 명단을 먼저 확인하고 권한을 회수하세요.")
    cfg["assistant"]=company
    guided.write_json(local(BASE/"access.json"),cfg)
    for group in ("owner","staff"):
        path=local(BASE/"approved"/(group+".json"))
        if not path.exists():
            guided.write_json(path,dict(team=cfg["team"],group=group,records=[]))
    print("로컬 설정을 저장했습니다. Slack 연결과 답변은 따로 시험하세요.")


def run(args,state,record):
    guided.company()
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["setup","account","member","remove","link","withdraw","status","semantic-on","semantic-off","hybrid-on","hybrid-off"])
    parser.add_argument("--approved",action="store_true")
    parser.add_argument("--allow-claude",action="store_true")
    parser.add_argument("--group",choices=["owner","staff"])
    parser.add_argument("--note")
    parser.add_argument("--line",type=int)
    parser.add_argument("--requires-term")
    options=parser.parse_args(args)
    if options.action=="setup":
        for key,prompt in QUESTIONS.items():
            if state.get(key,{}).get("status")=="확인":
                continue
            print(prompt,flush=True)
            value=sys.stdin.readline().strip()
            if not value:
                print("상담을 보류했습니다. 같은 명령으로 이어가세요.")
                return
            record(key,"확인","관리자",validate(key,value),False)
        if not (BASE/"company-manifest.json").exists():
            prepare(state)
        return
    if options.action=="status":
        cfg=read(BASE/"access.json")
        print("Claude 후보 선택 그룹", cfg.get("hybridGroup") or "꺼짐")
        print("의미 검색", "켜짐" if cfg.get("semanticSearch") is True else "꺼짐")
        print("비서 설정", "준비" if profile(state) else "대기","· 등록 인원",len(cfg["members"]),"· Slack 실계정 검증은 별도입니다.")
        return
    if not options.approved:
        raise ValueError("대상과 권한을 확인한 뒤 관리자 승인 범위만 적용하세요.")
    if options.action=="account":
        configure(state)
        return
    cfg=read(BASE/"access.json")
    if not cfg.get("owner") or (options.action!="remove" and cfg.get("assistant")!=profile(state)):
        raise ValueError("설정이 달라졌습니다. 관리자와 계정 연결을 확인하세요.")
    if options.action=="hybrid-off":
        cfg.pop("hybridGroup",None)
        guided.write_json(local(BASE/"access.json"),cfg)
        print("Claude 후보 선택을 껐습니다.")
        return
    if options.action in ("semantic-on","semantic-off","hybrid-on"):
        hybrid = options.action=="hybrid-on"
        if hybrid and (not options.allow_claude or not options.group):
            raise ValueError("질문과 후보를 Claude에 보내려면 자료 그룹과 별도 전송 승인이 필요합니다.")
        if hybrid and options.group=="staff" and not cfg.get("assistant",{}).get("employees"):
            raise ValueError("직원용 자료가 허용되지 않았습니다.")
        enabled = hybrid or options.action=="semantic-on"
        if enabled:
            result = subprocess.run(["node",str(local(BASE/"semantic.mjs"))],stdin=subprocess.DEVNULL)
            if result.returncode:
                raise ValueError("기존 검색 설정을 유지했습니다.")
        if hybrid:
            result = subprocess.run(["node",str(local(BASE/"hybrid.mjs"))],stdin=subprocess.DEVNULL)
            if result.returncode:
                raise ValueError("기존 검색 설정을 유지했습니다.")
            cfg["hybridGroup"] = options.group
        else:
            cfg.pop("hybridGroup",None)
        cfg["semanticSearch"] = enabled
        guided.write_json(local(BASE/"access.json"),cfg)
        print("Claude 후보 선택을 켰습니다." if hybrid else "의미 검색을 켰습니다." if enabled else "기본 검색으로 돌아갔습니다.")
        return
    if options.action in ("member","remove"):
        member=sys.stdin.readline().strip()
        if member==cfg["owner"] or not re.fullmatch("[UW][A-Z0-9]{8,}",member):
            raise ValueError("직원 회원 ID를 확인하세요.")
        if options.action=="member" and not cfg["assistant"]["employees"]:
            raise ValueError("현재는 대표만 사용할 수 있습니다.")
        cfg["members"]=[m for m in cfg["members"] if m["id"]!=member]
        if options.action=="member":
            cfg["members"].append(dict(id=member,groups=["staff"]))
        guided.write_json(BASE/"access.json",cfg)
        print("직원 명단을 갱신했습니다.")
        return
    if not options.group:
        raise ValueError("자료를 읽을 그룹을 지정하세요.")
    if options.action=="link" and options.group=="staff" and not cfg["assistant"]["employees"]:
        raise ValueError("직원 자료 공개가 허용되지 않았습니다.")
    question=clean(sys.stdin.readline(),400)
    path=local(BASE/"approved"/(options.group+".json"))
    data=read(path) if path.exists() else dict(team=cfg["team"],group=options.group,records=[])
    if (data["team"],data["group"])!=(cfg["team"],options.group):
        raise ValueError("다른 회사나 그룹의 자료입니다.")
    matches=[x for x in data["records"] if x["question"]==question]
    if options.action=="withdraw":
        if not matches:
            raise ValueError("등록된 질문이 아닙니다.")
        for item in matches:
            item["status"]="withdrawn"
    else:
        if any(x.get("status")=="active" for x in matches):
            raise ValueError("기존 답변을 철회한 뒤 변경한 문장을 다시 승인하세요.")
        name=clean(options.note,160)
        if Path(name).name!=name or not name.endswith(".md") or any(c in name for c in "/\\:"):
            raise ValueError("회사 wiki 폴더의 노트 이름을 확인하세요.")
        note=local(ROOT/"wiki"/name)
        if not note.is_file() or note.stat().st_nlink!=1 or note.stat().st_size>1048576:
            raise ValueError("일반 노트인지 확인하세요.")
        raw=note.read_bytes()
        lines=raw.decode("utf8").splitlines()
        n=options.line
        if not n or not 1<=n<=len(lines):
            raise ValueError("공유할 문장의 행 번호를 확인하세요.")
        answer=clean(lines[n-1],1700)
        if answer.startswith(("#","---")) or "[[" in answer or "file:" in answer:
            raise ValueError("내부 링크나 제목을 제외한 승인 문장을 지정하세요.")
        required = clean(options.requires_term,60) if options.requires_term is not None else None
        data["records"].append(dict(question=question,answer=answer,requiredTerm=required,source=f"{name} · {n}행",
            approved=True,status="active",wikiNote=name,wikiLine=n,wikiDigest=hashlib.sha256(raw).hexdigest()))
    guided.write_json(path,data)
    print("승인 목록을 갱신했습니다. 변경한 원문은 재승인 전까지 답변에서 제외합니다.")


def validate(key,value):
    if key=="assistant-access" and value not in ("대표","직원 포함"):
        raise ValueError("대표 또는 직원 포함을 입력하세요.")
    return clean(value,35 if key=="assistant-name" else 100)
