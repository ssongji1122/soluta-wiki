---
name: soluta-crow
description: 회사 위키의 Crow 설치를 확인하고 승인한 자료에서 노트를 검색하거나 자료가 바뀐 뒤 검색 결과를 다시 점검할 때 사용합니다.
---
# Crow로 승인 자료 검색하기

[Crow](https://github.com/crow-hq/llm-wiki-v2)는 문서와 출처를 연결하는 검색 도구입니다. 이 스킬은 솔루타의 관리자 전용 검색 절차입니다. 설치 지침과 실제 프로그램의 준비 상태를 나눠서 확인합니다.

1. 회사 폴더에서 `python3 setup.py next`로 기존 설치 허용 범위를 적용하고 `python3 engines.py status crow`로 확인합니다. Crow가 대기 중이면 기존 허가를 확인하세요. 별도 동의를 받은 경우에만 `python3 engines.py install crow --approved`를 실행합니다.
2. memory-approved는 관리자 검색에 허용한 사본만 넣는 폴더입니다. 자료가 없으면 자료 구분을 표준 입력으로 `python3 setup.py materials add 담당역할 map memory find`에 기록하고 다른 업무로 넘어갑니다.
3. 해당 폴더 전체의 자료 처리 허가가 있을 때만 `python3 engines.py index crow --approved`를 실행합니다. 반영 건수와 끊어진 링크를 확인하세요. 빈 보관함을 만든 것만으로 검색이 됐다고 표시하지 마세요.
4. `python3 engines.py search crow "검색어" --approved`로 실제 질문을 시험합니다. 문장으로 못 찾으면 핵심 낱말로 다시 찾고, 제목만으로 판단하지 말고 항목의 원문과 최신 상태를 대조합니다. 질문에 해당하는 근거가 없으면 답변을 보류하세요.
5. 자료가 변경되면 이전 검색 결과를 사용하지 않습니다. 범위를 다시 확인하고 목록을 갱신합니다. 직원에게는 승인된 별도 경로로만 답하세요. 외부 AI 연결과 유료 호출은 실행하지 않습니다.
