"""보관함에 직접 표시한 링크를 대조합니다. 외부 모델을 호출하지 않습니다."""
import json
import re
import sys
import unicodedata
from importlib.metadata import version
from pathlib import Path


def scan(folder):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("실제 노트 폴더를 확인하세요.")
    notes = {}
    for path in sorted(folder.glob("*.md")):
        if path.is_symlink() or not path.is_file():
            raise ValueError("연결된 파일은 검사하지 않습니다.")
        name=unicodedata.normalize("NFC",path.stem)
        if name in notes:
            raise ValueError("중복된 노트 이름을 확인하세요.")
        notes[name]=path
    if not notes:
        raise ValueError("확인할 노트가 없습니다.")
    paths=set()
    problems=[]
    for name,path in notes.items():
        fenced=False
        for number,line in enumerate(path.read_text(encoding="utf8").splitlines(),1):
            if line.strip().startswith(('```','~~~')):
                fenced=not fenced
                continue
            if fenced:
                continue
            for link in re.findall(r"\[\[([^\]\n]+)\]\]",re.sub(r"`[^`]*`","",line)):
                raw=link.split("|",1)[0].split("#",1)[0].strip()
                target=unicodedata.normalize("NFC",raw.removesuffix(".md")) if raw else name
                if target in notes:
                    paths.add((name,target))
                else:
                    problems.append((name,number,target))
    connected={n for edge in paths if edge[0]!=edge[1] for n in edge}
    return notes,sorted(paths),problems,sorted(set(notes)-connected)


def report(folder,output):
    from graphify.build import build
    notes,paths,broken,isolated=scan(folder)
    ids={title:"note_"+str(i) for i,title in enumerate(notes)}
    nodes=[dict(id=ids[k],label=k,file_type="document",source_file=p.name)
           for k,p in notes.items()]
    edges=[dict(source=ids[a],target=ids[b],relation="references",confidence="EXTRACTED",
                source_file=notes[a].name,weight=1) for a,b in paths]
    graph=build([dict(nodes=nodes,edges=edges)],directed=True,dedup=False)
    if len(graph)!=len(nodes) or set(graph.edges())!={(ids[a],ids[b]) for a,b in paths}:
        raise ValueError("실제 링크와 Graphify 결과가 다릅니다.")
    if output.is_symlink() or output.with_suffix(".txt").is_symlink():
        raise ValueError("다른 위치를 가리키는 보고서를 덮어쓰지 않습니다.")
    summary=f"노트 {len(nodes)} · 직접 연결 {len(edges)} · 끊어진 링크 {len(broken)} · 단독 노트 {len(isolated)}"
    lines=[summary,"","확인할 링크"]
    lines.extend(f"{a}.md {line}행 → {b}" for a,line,b in broken)
    lines.extend("단독 노트 · "+name for name in isolated)
    lines.extend(["","직접 연결한 노트"])
    lines.extend(f"{a} → {b}" for a,b in paths)
    output.write_text(json.dumps(dict(nodes=nodes,edges=edges,broken=broken,isolated=isolated),
                                 ensure_ascii=False,indent=2),encoding="utf8")
    output.with_suffix(".txt").write_text("\n".join(lines)+"\n",encoding="utf8")
    print(summary,flush=True)
    print("대표용 검사 기록",output.with_suffix(".txt"),flush=True)
    if broken or not edges:
        raise SystemExit("끊어진 링크 또는 연결 누락을 확인하세요.")


if __name__=="__main__":
    if sys.argv[1:]==["--version"]:
        print("Graphify",version("graphifyy"))
    else:
        report(*map(Path,sys.argv[1:]))
