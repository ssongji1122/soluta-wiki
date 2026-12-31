"""승인된 노트에서 명시한 내부 링크만 대표용 관계도로 기록합니다."""
import json
import re
import sys
from importlib.metadata import version
from pathlib import Path
from graphify.build import build

if sys.argv[1:] == ["--version"]:
    print("Graphify",version("graphifyy"))
    sys.exit()
folder,output = map(Path,sys.argv[1:])
notes = {p.stem:p for p in folder.glob("*.md")}
ids = {title:"note_"+str(i) for i,title in enumerate(sorted(notes))}
nodes = [{"id":ids[k],"label":k,"file_type":"document","source_file":p.name}
         for k,p in notes.items()]
edges=[]
for name,path in notes.items():
    for target in re.findall(r"\[\[([^\]|#]+)(?:[^\]]*)\]\]",path.read_text(encoding="utf8")):
        if target in ids:
            edges.append(dict(source=ids[name],target=ids[target],relation="references",
                              confidence="EXTRACTED",source_file=path.name,weight=1))
graph=build([dict(nodes=nodes,edges=edges)],directed=True,dedup=False)
if graph.number_of_nodes()!=len(nodes):
    sys.exit("노트 개수와 관계도를 대조하세요.")
output.write_text(json.dumps(dict(nodes=nodes,edges=edges),ensure_ascii=False,indent=2),encoding="utf8")
print("노트",len(nodes),"직접 연결",graph.number_of_edges())
