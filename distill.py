"""근거가 있는 업무 기준과 후속 결과만 회사별 노트에 연결합니다."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import guided

ROOT=guided.ROOT
RULES="다음 작업에 쓸 기준.md"
RESULTS="적용 결과.md"
FIELDS=("source","line","scope","finding","applied","rule")


def note(name):
    folder=ROOT/"wiki"
    path=folder/name
    if (path.parent!=folder or path.resolve()!=path or not path.is_file()
            or path.suffix!=".md" or path.stat().st_nlink!=1):
        raise ValueError("회사 보관함의 일반 노트를 확인하세요.")
    return path


def clean(value):
    if (not isinstance(value,str) or not value.strip() or len(value)>500
            or any(c in value for c in "\n\r\x00<>[]")):
        raise ValueError("이름과 내용은 줄바꿈과 링크가 없는 짧은 문장으로 전달하세요.")
    return value.strip()


def candidate():
    row=json.loads(guided.read_input())
    if not isinstance(row,dict) or set(row)!=set(FIELDS) or type(row["line"]) is not int:
        raise ValueError("source, line, scope, finding, applied, rule을 확인하세요.")
    for key in FIELDS:
        if key!="line":
            row[key]=clean(row[key])
    src=note(row["source"])
    if src.name in (RULES,RESULTS):
        raise ValueError("마무리 기록 대신 원문을 확인한 업무 노트를 지정하세요.")
    content=src.read_text(encoding="utf8")
    n=row["line"]
    if not 1<=n<=len(content.splitlines()) or not content.splitlines()[n-1].strip().strip("# "):
        raise ValueError("근거 행이 없습니다.")
    data=json.dumps([str(ROOT),row,content],ensure_ascii=False,sort_keys=True)
    return row,hashlib.sha256(data.encode()).hexdigest()[:20]


def append(file,block):
    path=note(file)
    if block in path.read_text(encoding="utf8"):
        print("이미 기록했습니다.")
        return
    with path.open("a",encoding="utf8") as stream:
        stream.write("\n"+block+"\n")
    if block not in path.read_text(encoding="utf8"):
        raise ValueError("기록 확인에 실패했습니다.")


def main():
    guided.company()
    cmd=argparse.ArgumentParser()
    subs=cmd.add_subparsers(dest="action",required=True)
    subs.add_parser("preview")
    subs.add_parser("apply").add_argument("--approved",required=True)
    subs.add_parser("recall").add_argument("keyword")
    follow=subs.add_parser("outcome")
    follow.add_argument("id")
    follow.add_argument("--approved",action="store_true",required=True)
    args=cmd.parse_args()
    if args.action in ("preview","apply"):
        row,key=candidate()
        block=(f"## 기준 {key}\n\n- 범위 · {row['scope']}\n- 근거 · [[{Path(row['source']).stem}]] {row['line']}행"
               f"\n- 발견 · {row['finding']}\n- 적용 · {row['applied']}\n- 다음 기준 · {row['rule']}")
        if args.action=="preview":
            print(block)
            return
        if key!=args.approved:
            raise ValueError("회사, 근거 또는 제안이 바뀌었습니다. 다시 확인하세요.")
        append(RULES,block)
        print("반영 확인",key)
        return
    rules=note(RULES).read_text(encoding="utf8")
    if args.action=="recall":
        query=clean(args.keyword).casefold()
        count=0
        for entry in rules.split("\n## 기준 ")[1:]:
            if query in entry.casefold():
                print("기준",entry.strip())
                key=entry.splitlines()[0]
                for result in note(RESULTS).read_text(encoding="utf8").split("\n## 결과 ")[1:]:
                    if result.startswith(key+"\n"):
                        print("결과",result.strip())
                count+=1
        if not count:
            print("관련 기준을 찾지 못했습니다.")
        return
    if not re.fullmatch("[a-f0-9]{20}",args.id) or f"\n## 기준 {args.id}\n" not in rules:
        raise ValueError("이 회사에서 승인한 기준 번호가 아닙니다.")
    result=clean(guided.read_input())
    append(RESULTS,f"## 결과 {args.id}\n\n[[다음 작업에 쓸 기준]] · {result}")
    print("결과 확인",args.id)


if __name__=="__main__":
    guided.console()
    try:
        main()
    except (OSError,ValueError) as exc:
        sys.exit(str(exc))
