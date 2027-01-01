"""회사별 설정과 승인 철회 경로를 Slack 발송 없이 검사합니다."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def command(folder, *args, data="", ok=True):
    result = subprocess.run([sys.executable, str(folder / "setup.py"), *args],
                            input=data, capture_output=True, encoding="utf8",cwd=folder)
    if (result.returncode==0)!=ok:
        raise RuntimeError(result.stderr)
    return result.stdout


def ask(folder,user,question):
    script="""
import {policy,lookup} from './Company-Wiki/assistant.mjs';
import {resolve} from 'node:path';
const base=resolve('Company-Wiki'), config=await policy(base);
const actor={id:process.argv[1],team_id:config.team,deleted:false,is_bot:false,is_restricted:false,is_ultra_restricted:false};
console.log(await lookup(base,config,actor,process.argv[2]));
"""
    return subprocess.check_output(["node","--input-type=module","-e",script,user,question],cwd=folder,encoding="utf8")


def exercise(folder,name,role,question,answer,team,app):
    owner,staff="U00000001","U00000002"
    command(ROOT,"init",str(folder))
    command(folder,"install")
    first=command(folder,"slack","setup",data=name+"\n")
    assert "어떤 이름" in first and "가장 먼저" in first and "누구에게" not in first
    second=command(folder,"slack","setup",data=role+"\n직원 포함\n")
    assert "어떤 이름" not in second and "누구에게" in second
    actual=json.loads((folder/"Company-Wiki/company-manifest.json").read_text(encoding="utf8"))
    assert actual["display_information"]==dict(name=name,description=role)
    command(folder,"slack","account",data=team+"\n",ok=False)
    command(folder,"slack","account","--approved",data=team+"\n"+app+"\n"+owner+"\n")
    command(folder,"slack","member","--approved",data=staff)
    assert role in ask(folder,owner,"역할")
    path=folder/"wiki/결정 기록.md"
    with path.open("a",encoding="utf8") as handle:
        handle.write("\n"+answer+"\n")
    line=str(len(path.read_text(encoding="utf8").splitlines()))
    link=("slack","link","--group","owner","--note",path.name,"--line",line)
    command(folder,*link,data=question,ok=False)
    command(folder,*link,"--approved",data=question)
    source = f"{path.name} · {line}행"
    denied = "이 질문에 제공할 수 있는 자료가 없습니다. 회사 위키 관리자에게 확인해 주세요."
    expected = f"{answer}\n\n출처 · {source}"
    assert ask(folder, owner, question).strip() == expected
    assert ask(folder, staff, question).strip() == denied
    assert ask(folder, "U00000003", question).strip() == denied
    subprocess.run(["node","Company-Wiki/assistant.mjs","check"],cwd=folder,check=True)
    command(folder,"slack","withdraw","--group","owner","--approved",data=question)
    assert ask(folder, owner, question).strip() == denied
    command(folder,"slack","link","--group","staff","--note",path.name,"--line",line,"--approved",data=question)
    assert ask(folder, staff, question).strip() == expected
    assert ask(folder, owner, question).strip() == expected
    command(folder,"slack","remove","--approved",data=staff)
    assert ask(folder, staff, question).strip() == denied
    assert ask(folder, owner, question).strip() == expected
    with path.open("a",encoding="utf8") as handle:
        handle.write("\n")
    assert ask(folder, owner, question).strip() == denied
    print("PASS 이름·역할 재개, 승인이 없는 연결 거절, 대표와 직원 분리, 권한 회수, 원문 변경 차단")


if __name__=="__main__":
    if not __debug__:
        sys.exit("검사를 실행하려면 Python 최적화 옵션을 끄세요.")
    with tempfile.TemporaryDirectory() as temp:
        exercise(Path(temp).resolve()/"company","솔루타 회사 위키","업무 기준 안내",
                 "기본 노트의 이름과 연결 순서는 어떻게 하나요?",
                 "기본 노트의 이름과 연결 순서를 유지합니다.","T00000001","A00000001")
