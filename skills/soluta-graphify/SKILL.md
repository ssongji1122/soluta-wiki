---
name: soluta-graphify
description: 대표가 허용한 솔루타 위키의 실제 노트 관계, 끊어진 내부 링크와 단독 노트를 Graphify로 점검할 때 사용합니다.
---
# 대표용 관계 검사

[Graphify](https://github.com/Graphify-Labs/graphify)의 그래프 구성 기능을 사용합니다. 대표 전용 컴퓨터에서 실제 노트에 적힌 연결만 확인합니다. 문서의 의미를 추론하거나 외부 모델에 보내지 않습니다.

1. 대표의 허가와 현재 회사 폴더를 확인합니다. 권한이 없으면 이 작업만 보류합니다. 폴더 이름이나 명령 옵션으로 사람의 권한을 판단하지 마세요.
2. `python3 setup.py next`로 기존 허용 범위를 적용하고 `python3 engines.py status graphify`로 설치를 확인합니다. 프로그램이 필요하면 대표가 승인한 범위에서만 `python3 engines.py install graphify --owner --approved`를 실행하세요.
3. 실제 wiki 보관함을 읽을 권한이 있으면 `python3 setup.py lint`로 기본 링크부터 확인한 뒤 `python3 engines.py inspect graphify --owner --approved`를 실행합니다. 별도로 승인한 검색 사본만 검사하려면 inspect 대신 index를 사용합니다. 두 범위를 혼동하지 마세요.
4. 실제 노트 수, 직접 연결 수, 끊어진 링크와 작성 위치, 단독 노트 이름을 대표에게만 알립니다. 결과 파일의 위치를 확인합니다. 연결이 없으면 정상이라고 보고하지 마세요. 단독 노트는 별도 검토 후 필요한 경우만 연결합니다.
5. 끊어진 항목이 있으면 원문을 확인하고 수정 승인을 받은 뒤 같은 검사를 반복합니다. 기록에는 마지막으로 검증한 범위와 보류 사유를 남기세요. 보고서와 관계 파일은 직원 폴더나 공개 GitHub에 올리지 않습니다.
