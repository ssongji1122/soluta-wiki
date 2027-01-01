#!/usr/bin/env python3
"""개발 프로젝트의 보안 점검, 커밋 차단, 데이터베이스 보안 단계 기록. Python 표준 라이브러리만 씁니다."""
import argparse
import base64
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

RISK, CLEAR, UNKNOWN = "위험 발견", "점검 범위 내 이상 없음", "판정 불가"
STEPS = ("모을 정보 정하기", "접근 규칙", "키와 비밀", "API와 관리 화면",
         "비밀번호와 개인정보 저장", "백업과 복구", "개인정보처리방침과 동의", "유출 대응")
STATES = ("확인", "대기", "보류")
MARK = "# ax-security pre-commit"


def console():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if (stream is not None and hasattr(stream, "reconfigure")
                and (stream.encoding or "").lower().replace("-", "") != "utf8"):
            stream.reconfigure(encoding="utf-8")


def run(args, cwd, **more):
    """셸 없이 실행합니다. 윈도우의 .cmd도 찾도록 전체 경로로 바꿉니다."""
    program = shutil.which(args[0])
    if not program:
        raise FileNotFoundError(args[0])
    return subprocess.run([program, *args[1:]], cwd=cwd, capture_output=True, stdin=subprocess.DEVNULL, **more)


def git(cwd, *args, check=True):
    result = run(["git", "-c", "core.quotePath=false", *args], cwd)
    if check and result.returncode:
        raise RuntimeError("Git 명령을 실행하지 못했습니다. " + args[0])
    return result.stdout


def project(cwd):
    result = run(["git", "rev-parse", "--show-toplevel"], cwd)
    if result.returncode:
        raise SystemExit("Git으로 관리하는 개발 프로젝트 폴더에서 실행하세요.")
    return Path(result.stdout.decode("utf8").strip())


def names(raw):
    return [x.decode("utf8", "surrogateescape") for x in raw.split(b"\0") if x]


# ── 키와 비밀 ────────────────────────────────────────────────

PATTERNS = [(name, re.compile(pattern)) for name, pattern in (
    ("개인 키 파일 내용", r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    ("AWS 액세스 키", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("GitHub 토큰", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})"),
    ("Anthropic 키", r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    ("OpenAI 키", r"\bsk-(?!ant-)(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{32,}"),
    ("Google API 키", r"\bAIza[0-9A-Za-z_-]{35}"),
    ("Slack 토큰", r"\bxox[abeoprs]-[A-Za-z0-9-]{20,}"),
    ("Slack 웹훅 주소", r"hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]{16,}"),
    ("Stripe 비밀 키", r"\b[rs]k_live_[A-Za-z0-9]{16,}"),
    ("Supabase 비밀 키", r"\bsb_secret_[A-Za-z0-9_-]{16,}"),
    ("npm 토큰", r"\bnpm_[A-Za-z0-9]{36}\b"),
    ("텔레그램 봇 토큰", r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b"),
)]
JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.(eyJ[A-Za-z0-9_-]{8,})\.[A-Za-z0-9_-]{16,}")
DB_URL = re.compile(r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|rediss?|amqps?)(?:\+\w+)?://"
                    r"[^\s:/@'\"]*:([^\s@'\"]+)@([^\s:/'\"?]+)", re.I)
ASSIGN = re.compile(r"(?i)([\w.-]*(?:secret|passw(?:or)?d|token|api_?key|service_role|private_?key|credential)[\w.-]*)"
                    r"[\"']?\s*(?::=|=>|[:=])\s*([\"'`]?)([^\s\"'`,;]{16,})")
PUBLIC_NAME = re.compile(r"\b(?:NEXT_PUBLIC|VITE|EXPO_PUBLIC|REACT_APP|NUXT_PUBLIC)_\w*"
                         r"(?:SECRET|SERVICE_ROLE|PRIVATE|PASSWORD)\w*")
SAMPLE = re.compile(r"(?i)example|sample|placeholder|change[-_]?me|your[-_]|dummy|xxxx|\*\*\*|<[^>]*>|\.\.\.|"
                    r"\$\{|\{\{|process\.env|os\.environ|getenv|import\.meta|secrets\.|여기에|입력")
ENV_SAMPLE = (".example", ".sample", ".template", ".dist", ".defaults")
KEY_FILES = (".p12", ".pfx", ".jks", ".keystore", ".kdbx")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]", "db", "postgres", "host.docker.internal")


def entropy(text):
    return -sum(n / len(text) * math.log2(n / len(text)) for n in Counter(text).values())


def name_rule(path):
    name = path.rsplit("/", 1)[-1].lower()
    if (name == ".env" or name.startswith(".env.") or name.endswith(".env")) and not name.endswith(ENV_SAMPLE):
        if name.endswith(".env") and name != ".env" and SAMPLE.search(name):
            return None
        return "환경 변수 파일"
    if name.endswith(KEY_FILES) or re.fullmatch(r"id_(?:rsa|dsa|ecdsa|ed25519)", name):
        return "키 보관 파일"
    return None


def line_rules(line):
    """한 줄에서 찾은 규칙 이름만 돌려줍니다. 값은 밖으로 내보내지 않습니다."""
    found = []
    for name, pattern in PATTERNS:
        match = pattern.search(line)
        if match and not SAMPLE.search(match.group()):
            found.append(name)
    for match in JWT.finditer(line):
        body = match.group(1)
        try:
            claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        except ValueError:
            continue
        if isinstance(claims, dict) and claims.get("role") == "service_role":
            found.append("Supabase service_role 키")
    for match in DB_URL.finditer(line):
        if (match.group(2).lower() not in LOCAL_HOSTS and not SAMPLE.search(match.group())
                and not match.group(1).startswith(("$", "%", "{", "["))
                and match.group(1).lower() not in ("password", "pass", "pw", "postgres")):
            found.append("비밀번호가 든 데이터베이스 주소")
    if PUBLIC_NAME.search(line):
        found.append("화면에 공개되는 환경 변수에 비밀 이름")
    if not found:
        for match in ASSIGN.finditer(line):
            name, quote, value = match.groups()
            # 따옴표 없는 값은 코드 표현식일 수 있어 KEY=값 형식만 봅니다.
            if not quote and not re.match(r"^\s*(?:export\s+)?[A-Z][A-Z0-9_]*\s*=", line):
                continue
            if (SAMPLE.search(value) or value.startswith(("http://", "https://", "/", "./", "$", "eyJ"))
                    or not re.search(r"\d", value) or not re.search(r"[A-Za-z]", value)
                    or re.search(r"(?i)public|publishable|anon|sitekey|site_key", name)):
                continue
            if entropy(value) >= 3.5:
                found.append("코드에 적힌 비밀 값")
                break
    return found


def decode(data):
    """본문과 읽을 수 있었는지를 돌려줍니다. PowerShell이 만든 UTF-16 파일도 읽습니다."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace"), True
    if b"\0" in data[:8192]:
        return "", False
    return data.decode("utf8", "replace"), True


def scan_file(path, data):
    found = []
    rule = name_rule(path)
    if rule:
        found.append({"file": path, "line": 0, "rule": rule})
    text, readable = decode(data)
    for number, line in enumerate(text.splitlines(), 1):
        for rule in dict.fromkeys(line_rules(line)):
            found.append({"file": path, "line": number, "rule": rule})
    return found, readable


def staged(root):
    """커밋에 들어갈 내용 그대로 검사합니다. 작업 폴더의 파일은 보지 않습니다."""
    paths = names(git(root, "diff", "--cached", "--name-only", "-z", "--diff-filter=ACMRT", "--no-ext-diff"))
    found, unread = [], []
    for path in paths:
        entry = git(root, "ls-files", "-s", "-z", "--", ":(literal)" + path)
        if entry.startswith(b"160000"):
            continue
        # 병합 충돌이 남은 항목은 Git이 커밋을 막습니다.
        more, readable = scan_file(path, git(root, "show", ":0:" + path))
        found += more
        if not readable:
            unread.append(path)
    return found, unread, len(paths)


def worktree(root):
    found, unread, count = [], [], 0
    for path in dict.fromkeys(names(git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))):
        full = root / path
        if full.is_symlink() or not full.is_file():
            continue
        count += 1
        try:
            more, readable = scan_file(path, full.read_bytes())
        except OSError:
            more, readable = [], False
        found += more
        if not readable:
            unread.append(path)
    return found, unread, count


def history(root):
    """지웠지만 이력에 남은 키를 찾습니다."""
    found, seen, commit, path, commits = [], set(), "", "", 0
    with subprocess.Popen([shutil.which("git"), "-c", "core.quotePath=false", "log", "--all", "-p", "-m",
                           "--unified=0", "--no-color", "--no-ext-diff", "--no-textconv", "--format=%x00%h"],
                          cwd=root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        for raw in process.stdout:
            line = raw.decode("utf8", "replace").rstrip("\r\n")
            if line.startswith("\0"):
                commit, commits = line[1:], commits + 1
                continue
            if line.startswith("+++ "):
                line = line.rstrip("	")  # 공백이 든 이름 뒤에는 Git이 탭을 붙입니다.
                path = line[6:] if line.startswith("+++ b/") else line[7:-1] if line.startswith('+++ "b/') else ""
                rules = [name_rule(path)] if path and name_rule(path) else []
            elif line.startswith("+") and path:
                rules = line_rules(line[1:])
            else:
                continue
            for rule in rules:
                if (path, rule) not in seen:
                    seen.add((path, rule))
                    found.append({"file": path, "line": 0, "rule": rule, "commit": commit})
    if process.returncode:
        raise RuntimeError("Git 이력을 끝까지 읽지 못했습니다.")
    return found, commits


# ── 데이터베이스 마이그레이션 ─────────────────────────────────

TOKEN = re.compile(r"""--[^\n]*|/\*.*?\*/|(?P<dollar>\$(?:[A-Za-z_]\w*)?\$)|[eE]?'(?:[^'\\]|''|\\.)*'|"(?:[^"]|"")*"|;|[^-/$'";eE]+|.""", re.S)


def statements(text):
    """(줄 번호, 본문을 뺀 문장, 함수 본문)으로 나눕니다."""
    out, parts, bodies, start, pos = [], [], [], None, 0

    def finish():
        nonlocal parts, bodies, start
        sql = re.sub(r"\s+", " ", "".join(parts)).strip()
        if sql:
            out.append((start, sql, " ".join(bodies)))
        parts, bodies, start = [], [], None
    while pos < len(text):
        match = TOKEN.match(text, pos)
        token, begin, pos = match.group(), pos, match.end()
        if token.startswith(("--", "/*")):
            parts.append(" ")
            continue
        if match.group("dollar"):
            end = text.find(token, pos)
            if end < 0:
                raise ValueError("닫히지 않은 본문")
            bodies.append(text[pos:end])
            pos = end + len(token)
            parts.append(" $$ ")
        elif token == ";":
            finish()
            continue
        else:
            parts.append(token)
        if start is None and token.strip():
            start = text.count("\n", 0, begin + len(token) - len(token.lstrip())) + 1
    finish()
    return out


NAME = r'((?:"[^"]+"|[\w]+)(?:\s*\.\s*(?:"[^"]+"|[\w]+))?)'


def table_name(raw):
    parts = [p[1:-1] if p.startswith('"') else p.lower() for p in re.findall(r'"[^"]+"|\w+', raw)]
    return ".".join(parts if len(parts) == 2 else ["public", *parts])


def migration_files(root):
    paths = [Path(p) for p in names(git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))
             if p.lower().endswith(".sql") and (root / p).is_file()]
    down = [p for p in paths if re.search(r"(^|[._-])down\.sql$", p.name.lower())]
    paths = [p for p in paths if p not in down]
    chosen = [p for p in paths if any("migration" in part.lower() for part in p.parts[:-1])]
    groups = {}
    for path in sorted(chosen or paths, key=lambda p: p.as_posix()):
        # prisma/migrations/날짜/migration.sql처럼 한 단계 더 들어간 구조도 같은 묶음으로 봅니다.
        index = next((i for i, part in enumerate(path.parts[:-1]) if "migration" in part.lower()), None)
        key = Path(*path.parts[:index + 1]).as_posix() if index is not None else path.parent.as_posix()
        groups.setdefault(key, []).append(path)
    return groups, len(paths) - len(chosen or paths)


def check_sql(root):
    groups, skipped = migration_files(root)
    risks, asks, blocked, count = [], [], [], 0
    for paths in groups.values():
        tables, policies, definers, revoked, views = {}, {}, {}, set(), {}
        for path in paths:
            file = path.as_posix()
            count += 1
            text, readable = decode((root / path).read_bytes())
            try:
                if not readable:
                    raise ValueError("읽을 수 없는 파일")
                items = statements(text)
            except ValueError:
                blocked.append({"file": file, "line": 0, "rule": "SQL을 끝까지 해석하지 못함"})
                continue
            for line, sql, body in items:
                here = {"file": file, "line": line}
                low = sql.lower()
                m = re.match(rf"create\s+(?:unlogged\s+|foreign\s+)?table\s+(?:if\s+not\s+exists\s+)?{NAME}", sql, re.I)
                if m:
                    tables.setdefault(table_name(m[1]), {**here, "rls": False})
                    continue
                m = re.match(rf"drop\s+table\s+(?:if\s+exists\s+)?(.+?)(?:\s+cascade|\s+restrict)?$", sql, re.I)
                if m:
                    for raw in m[1].split(","):
                        name = table_name(raw)
                        tables.pop(name, None)
                        for key in [k for k in policies if k[0] == name]:
                            del policies[key]
                    continue
                m = re.match(rf"alter\s+table\s+(?:if\s+exists\s+)?(?:only\s+)?{NAME}\s+(.*)$", sql, re.I)
                if m:
                    name, action = table_name(m[1]), m[2].lower()
                    if re.search(r"(?:^|,)\s*enable\s+row\s+level\s+security", action):
                        tables.setdefault(name, {**here, "rls": True})["rls"] = True
                    elif re.search(r"(?:^|,)\s*disable\s+row\s+level\s+security", action):
                        tables.setdefault(name, dict(here)).update(here, rls=False)
                    renamed = re.match(rf"rename\s+to\s+{NAME}", m[2], re.I)
                    moved = re.match(rf"set\s+schema\s+{NAME}", m[2], re.I)
                    if (renamed or moved) and name in tables:
                        schema, plain = name.split(".", 1)
                        new = (schema + "." + table_name(renamed[1]).split(".", 1)[1] if renamed
                               else table_name(moved[1]).split(".", 1)[1] + "." + plain)
                        tables[new] = tables.pop(name)
                        for key in [k for k in policies if k[0] == name]:
                            policies[(new, key[1])] = policies.pop(key)
                    continue
                m = re.match(rf"(create|alter|drop)\s+policy\s+(?:if\s+exists\s+)?(\"[^\"]+\"|\w+)\s+on\s+{NAME}(.*)$", sql, re.I)
                if m:
                    key = (table_name(m[3]), m[2].strip('"'))
                    if m[1].lower() == "drop":
                        policies.pop(key, None)
                        continue
                    rest = m[4].lower()
                    open_rule = re.search(r"(?:using|with\s+check)\s*\(\s*\(?\s*(?:true|1\s*=\s*1)\s*\)?\s*\)", rest)
                    role = re.search(r"\bto\s+(.+?)(?=\s+using|\s+with\s+check|$)", rest)
                    server = bool(role) and {r.strip() for r in role[1].split(",")} <= {"service_role", "postgres"}
                    policies[key] = here if open_rule and not server else None
                    continue
                m = re.match(rf"create\s+(?:or\s+replace\s+)?(?:function|procedure)\s+{NAME}", sql, re.I)
                if m:
                    name = table_name(m[1])
                    definers.pop(name, None)
                    if re.search(r"\bsecurity\s+definer\b", low):
                        definers[name] = {**here, "path": bool(re.search(r"\bset\s+search_path\b", low))}
                    revoked.discard(name)
                    continue
                m = re.match(rf"alter\s+(?:function|procedure)\s+{NAME}(.*)$", sql, re.I)
                if m:
                    name = table_name(m[1])
                    if re.search(r"\bsecurity\s+definer\b", m[2], re.I):
                        definers.setdefault(name, {**here, "path": False})
                    if re.search(r"\bsecurity\s+invoker\b", m[2], re.I):
                        definers.pop(name, None)
                    if name in definers and re.search(r"\bset\s+search_path\b", m[2], re.I):
                        definers[name]["path"] = True
                    continue
                m = re.match(rf"drop\s+(?:function|procedure)\s+(?:if\s+exists\s+)?{NAME}", sql, re.I)
                if m:
                    definers.pop(table_name(m[1]), None)
                    continue
                if re.match(r"revoke\s", low) and re.search(r"\bfrom\b.*\bpublic\b", low):
                    m = re.search(rf"\bon\s+(?:function|procedure)\s+{NAME}", sql, re.I)
                    if m:
                        revoked.add(table_name(m[1]))
                    continue
                m = re.match(rf"create\s+(?:or\s+replace\s+)?view\s+{NAME}(.*?)\bas\b", sql, re.I)
                if m:
                    views[table_name(m[1])] = None if re.search(r"security_invoker\s*(?:=\s*(?:true|on|1))?\s*[,)]", m[2], re.I) else here
                    continue
                m = re.match(rf"drop\s+view\s+(?:if\s+exists\s+)?{NAME}", sql, re.I)
                if m:
                    views.pop(table_name(m[1]), None)
                    continue
                if (re.match(r"do\b", low) and re.search(r"(?i)\b(?:table|policy|row\s+level\s+security|security\s+definer)\b",
                                                         body + sql)):
                    blocked.append({**here, "rule": "실행할 때 만들어지는 SQL은 해석하지 못함"})
        for name, item in tables.items():
            if not item["rls"]:
                place = {"file": item["file"], "line": item["line"]}
                if name.startswith("public."):
                    risks.append({**place, "rule": f"RLS를 켜지 않은 테이블 {name}"})
                else:
                    asks.append({**place, "rule": f"RLS 없는 내부 스키마 테이블 {name} · API로 공개되는 스키마인지 확인"})
        risks += [{**at, "rule": f"모두에게 열린 접근 정책 {table} / {policy}"}
                  for (table, policy), at in policies.items() if at]
        for name, item in definers.items():
            place = {"file": item["file"], "line": item["line"]}
            if not item["path"]:
                risks.append({**place, "rule": f"search_path를 고정하지 않은 높은 권한 함수 {name}"})
            if name not in revoked:
                asks.append({**place, "rule": f"높은 권한 함수 {name} · 로그인하지 않은 사용자가 부를 수 있는지 확인"})
        asks += [{**at, "rule": f"뷰 {name} · 원본 테이블의 RLS를 우회하지 않는지 확인"} for name, at in views.items() if at]
    notes = [f"SQL 파일 {count}개를 읽었습니다. 실제 운영 데이터베이스의 상태는 확인하지 않았습니다."]
    if skipped:
        notes.append(f"마이그레이션 폴더 밖의 SQL 파일 {skipped}개는 점검하지 않았습니다.")
    if not count:
        notes = ["점검할 SQL 파일이 없습니다. 대시보드나 ORM으로 만든 테이블은 이 점검으로 알 수 없습니다."]
    status = RISK if risks else UNKNOWN if asks or blocked or not count else CLEAR
    return {"name": "데이터베이스 접근 규칙", "status": status, "count": count, "risks": risks, "asks": asks + blocked, "notes": notes}


def check_keys(root, with_history=False):
    found, unread, count = worktree(root)
    notes = [f"파일 {count}개를 점검했습니다. Git에서 제외한 파일은 보지 않았습니다."]
    if unread:
        notes.append(f"이미지 같은 이진 파일 {len(unread)}개는 이름만 점검했습니다.")
    if with_history:
        try:
            old, commits = history(root)
            found += old
            notes.append(f"Git 이력 {commits}개 커밋을 점검했습니다.")
        except RuntimeError as error:
            return {"name": "키와 비밀", "status": RISK if found else UNKNOWN, "count": count, "risks": found, "asks": [], "notes": [*notes, str(error)]}
        if git(root, "rev-parse", "--is-shallow-repository").strip() == b"true":
            notes.append("최근 이력만 받은 저장소라 이전 이력은 점검하지 못했습니다.")
            if not found:
                return {"name": "키와 비밀", "status": UNKNOWN, "count": count, "risks": [], "asks": [], "notes": notes}
    else:
        notes.append("Git 이력은 점검하지 않았습니다.")
    return {"name": "키와 비밀", "status": RISK if found else CLEAR if count else UNKNOWN, "count": count, "risks": found, "asks": [], "notes": notes}


# ── 부품과 GitHub 알림 ────────────────────────────────────────

LEVELS = {"critical": "심각", "high": "높음", "moderate": "보통", "low": "낮음", "info": "참고"}


def part(name, count, risks, notes, known=True):
    risks = list({r["rule"]: r for r in risks}.values())
    status = RISK if risks else CLEAR if known and count else UNKNOWN
    if known and not count:
        notes = [*notes, "점검한 부품이 0개라 통과로 볼 수 없습니다."]
    return {"name": name, "status": status, "count": count, "risks": risks, "asks": [], "notes": notes}


def unknown(name, reason):
    return {"name": name, "status": UNKNOWN, "count": 0, "risks": [], "asks": [], "notes": [reason]}


def total(meta):
    """도구마다 다른 부품 개수 표기를 읽습니다. 모르면 None입니다."""
    for key in ("totalDependencies", "dependencies"):
        value = meta.get(key)
        if isinstance(value, dict):
            value = value.get("total")
        if isinstance(value, int):
            return value
    return None


def locked_pnpm(text):
    section, count = "", 0
    for line in text.splitlines():
        if re.match(r"\S", line):
            section = line.split(":")[0]
        elif section == "packages" and re.match(r"  \S.*:\s*$", line):
            count += 1
    return count


def audit_node(folder, tool, lock):
    name = f"부품 취약점 ({lock})"
    try:
        result = run([tool, "audit", "--json"], folder, timeout=300)
        data = json.loads(result.stdout.decode("utf8"))
        meta = data["metadata"]
        count = total(meta)
        if count and tool == "pnpm":
            # pnpm은 프로젝트 자신도 세므로 잠금 파일에 적힌 부품만 셉니다.
            count = locked_pnpm((folder / lock).read_text(encoding="utf8"))
    except FileNotFoundError:
        return unknown(name, f"{tool}이 설치되어 있지 않습니다.")
    except (ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return unknown(name, f"{tool} audit 결과를 받지 못했습니다. 인터넷 연결과 잠금 파일을 확인하세요.")
    risks = []
    if "advisories" in data:
        for item in data["advisories"].values():
            risks.append({"file": lock, "line": 0, "rule": f"{item.get('module_name')} · {LEVELS.get(item.get('severity'), '등급 모름')} · "
                          f"수정 버전 {item.get('patched_versions') or '확인 필요'} · {item.get('github_advisory_id') or item.get('url') or ''}".rstrip(" ·")})
    else:
        for package, item in data.get("vulnerabilities", {}).items():
            links = [v["url"].rsplit("/", 1)[-1] for v in item.get("via", []) if isinstance(v, dict) and v.get("url")]
            if links:
                risks.append({"file": lock, "line": 0, "rule": f"{package} · {LEVELS.get(item.get('severity'), '등급 모름')} · {', '.join(links[:3])}"})
    reported = sum(v for v in meta.get("vulnerabilities", {}).values() if isinstance(v, int)) if not risks else 0
    if reported:
        return unknown(name, "취약점이 있다고 나왔지만 내용을 읽지 못했습니다. 직접 실행해 확인하세요.")
    if count is None:
        return part(name, 0, risks, ["점검한 부품 개수를 알 수 없습니다."], known=False)
    return part(name, count, risks, [f"부품 {count}개를 점검했습니다."])


def audit_python(folder, source):
    name = f"부품 취약점 ({source})"
    if not shutil.which("pip-audit"):
        return unknown(name, "pip-audit이 설치되어 있지 않습니다.")
    with tempfile.TemporaryDirectory() as tmp:
        pinned = Path(tmp, "requirements.txt")
        text = (folder / source).read_text(encoding="utf8", errors="replace") if source != "uv.lock" else ""
        lines = [re.sub(r"\s+#.*", "", x).strip() for x in text.replace("\\\n", " ").splitlines()]
        lines = [x for x in lines if x and not x.startswith("#")]
        ranged = False
        try:
            if source == "uv.lock":
                made = run(["uv", "export", "--frozen", "--all-groups", "--no-emit-project", "--no-hashes",
                            "--format", "requirements-txt", "--output-file", str(pinned)], folder, timeout=300)
            elif lines and all(re.match(r"^[\w.\[\],-]+\s*==\s*[^*\s;]+(?:\s*;.*|\s+--hash.*)?$", x) for x in lines):
                pinned.write_text("\n".join(re.sub(r"\s+--hash.*", "", x) for x in lines), encoding="utf8")
                made = None
            else:
                ranged = True
                # 범위로 적힌 버전은 사본에서만 고정합니다. 설치 코드를 실행하지 않도록 완성된 패키지만 봅니다.
                made = run(["uv", "pip", "compile", source, "--only-binary", ":all:", "--no-header",
                            "--output-file", str(pinned)], folder, timeout=300)
        except FileNotFoundError:
            return unknown(name, "버전이 범위로 적혀 있어 uv가 있어야 점검할 수 있습니다.")
        except subprocess.TimeoutExpired:
            return unknown(name, "버전을 고정하는 데 시간이 너무 오래 걸렸습니다.")
        if made is not None and made.returncode:
            return unknown(name, "점검용 버전을 고정하지 못했습니다.")
        try:
            result = run(["pip-audit", "--no-deps", "--disable-pip", "--progress-spinner", "off", "-f", "json", "-r", str(pinned)],
                         tmp, timeout=300)
            items = json.loads(result.stdout.decode("utf8"))["dependencies"]
        except (ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
            return unknown(name, "pip-audit 결과를 받지 못했습니다.")
    checked = [x for x in items if "skip_reason" not in x]
    skipped = len(items) - len(checked)
    risks = [{"file": source, "line": 0, "rule": f"{x['name']} {x['version']} · {v['id']} · 수정 버전 "
              f"{', '.join(v.get('fix_versions') or []) or '확인 필요'}"} for x in checked for v in x.get("vulns", [])]
    notes = [f"부품 {len(checked)}개를 점검했습니다."]
    if ranged:
        notes.append("버전이 범위로 적혀 있어 지금 새로 설치할 때 받는 버전을 점검했습니다. 서버에 이미 설치된 버전은 다를 수 있습니다.")
    if skipped:
        notes.append(f"{skipped}개는 점검하지 못했습니다.")
    return part(name, len(checked), risks, notes, known=not skipped)


LOCKS = ("pnpm-lock.yaml", "package-lock.json", "uv.lock", "yarn.lock", "bun.lock", "bun.lockb", "poetry.lock", "Pipfile.lock")


def offline_notes(root):
    """외부로 보내기 전에 점검할 대상이 있는지부터 알려 줍니다."""
    paths = names(git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))
    files = [p for p in paths if p.rsplit("/", 1)[-1] in LOCKS or re.fullmatch(r"requirements[\w.-]*\.txt", p.rsplit("/", 1)[-1])]
    linked = b"github.com" in run(["git", "remote", "-v"], root).stdout
    parts = (unknown("부품 취약점", f"점검하지 않았습니다. 대상 파일 {len(files)}개({', '.join(files[:3])}). 부품 이름을 외부 점검 서버로 보내도 되는지 확인한 뒤 --online으로 실행하세요.")
             if files else unknown("부품 취약점", "부품 버전을 적은 잠금 파일이 없어 --online을 붙여도 점검할 수 없습니다."))
    alerts = unknown("GitHub 취약점 알림", "확인하지 않았습니다. --online으로 실행하면 확인합니다." if linked
                     else "GitHub 저장소가 연결되어 있지 않아 확인할 수 없습니다.")
    return [parts, alerts]


def check_parts(root):
    tracked = names(git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))
    results = []
    for path in tracked:
        folder, name = (root / path).parent, path.rsplit("/", 1)[-1]
        if not (root / path).is_file():
            continue
        if name in ("pnpm-lock.yaml", "package-lock.json"):
            results.append(audit_node(folder, "pnpm" if name.startswith("pnpm") else "npm", name))
        elif name == "uv.lock" or re.fullmatch(r"requirements[\w.-]*\.txt", name):
            results.append(audit_python(folder, name))
        elif name in ("yarn.lock", "bun.lock", "bun.lockb", "poetry.lock", "Pipfile.lock"):
            results.append(unknown(f"부품 취약점 ({name})", "이 잠금 파일은 아직 점검하지 않습니다."))
        else:
            continue
        results[-1]["name"] = f"부품 취약점 ({path})"
        for item in results[-1]["risks"]:
            item["file"] = path
    if not results:
        results.append(unknown("부품 취약점", "부품 버전을 적은 잠금 파일을 찾지 못했습니다."))
    return results


def check_alerts(root):
    name = "GitHub 취약점 알림"
    address = run(["git", "remote", "get-url", "origin"], root).stdout.decode("utf8").strip()
    match = re.search(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", address)
    if not match:
        return unknown(name, "GitHub 저장소가 연결되어 있지 않습니다.")
    repo = f"repos/{match[1]}/{match[2]}"
    try:
        admin = run(["gh", "api", repo, "--jq", ".permissions.admin"], root, timeout=60)
        alerts = run(["gh", "api", "-i", repo + "/vulnerability-alerts"], root, timeout=60)
    except FileNotFoundError:
        return unknown(name, "GitHub CLI(gh)가 설치되어 있지 않습니다.")
    except subprocess.TimeoutExpired:
        return unknown(name, "GitHub 응답을 받지 못했습니다.")
    first = alerts.stdout.decode("utf8", "replace").splitlines()[:1]
    code = first[0].split()[1] if first and len(first[0].split()) > 1 else ""
    if code == "204":
        return {"name": name, "status": CLEAR, "count": 1, "risks": [], "asks": [], "notes": ["알림이 켜져 있습니다."]}
    if code == "404" and admin.stdout.strip() == b"true":
        return {"name": name, "status": RISK, "count": 1, "risks": [{"file": "GitHub 저장소 설정", "line": 0, "rule": "취약점 알림이 꺼져 있음"}],
                "asks": [], "notes": ["설정은 바꾸지 않았습니다. 저장소 관리자가 직접 켜세요."]}
    return unknown(name, "알림 상태를 볼 권한이 없습니다. 저장소 관리자가 확인하세요.")


# ── 보고서와 기록 ─────────────────────────────────────────────

def private(root):
    """점검 기록이 Git에 올라가지 않게 폴더 안에서 스스로 제외합니다."""
    folder = root / ".ax"
    if folder.is_symlink():
        raise SystemExit(".ax 폴더가 다른 곳으로 연결되어 있어 기록하지 않았습니다.")
    folder.mkdir(exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf8")
    if git(root, "ls-files", "--", ".ax").strip():
        print("주의 · .ax 폴더가 이미 Git에 올라가 있습니다. 담당자가 확인하세요.")
    return folder


def save(path, text):
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf8", newline="\n")
    os.replace(temp, path)


def place(item):
    return item["file"] + (f":{item['line']}" if item["line"] else "") + (f" (커밋 {item['commit']})" if item.get("commit") else "")


def overall(results):
    states = [r["status"] for r in results]
    return RISK if RISK in states else UNKNOWN if UNKNOWN in states else CLEAR


def report(results):
    lines = ["# 보안 점검 보고서", "", f"점검 시각 {datetime.now().astimezone().isoformat(timespec='minutes')}", "",
             f"전체 결과: **{overall(results)}**", "", "이 결과는 아래에 적은 범위만 뜻합니다. 키 값은 적지 않습니다.", ""]
    for r in results:
        lines += [f"## {r['name']}: {r['status']}", ""]
        lines += [f"- {n}" for n in r["notes"]]
        lines += [f"- 위험 · {place(i)} · {i['rule']}" for i in r["risks"]]
        lines += [f"- 확인 필요 · {place(i)} · {i['rule']}" for i in r["asks"]]
        lines.append("")
    if any(r["name"].startswith("부품") and r["risks"] for r in results):
        lines += ["## 부품 취약점을 볼 때 확인할 것", "", "- 우리 서비스가 문제가 된 기능을 실제로 쓰나요?",
                  "- 서버 운영체제가 보안 공지의 대상인가요?", "- 수정 버전으로 올린 뒤 시험할 담당자는 누구인가요?", ""]
    return "\n".join(lines)


def command_check(args):
    root = project(Path.cwd())
    results = [check_keys(root, args.history), check_sql(root)]
    if args.online:
        results += [*check_parts(root), check_alerts(root)]
    else:
        results += offline_notes(root)
    text = report(results)
    save(private(root) / "security-report.md", text)
    print(text)
    print("보고서 위치 .ax/security-report.md")
    # 자동화에서 판정 불가를 통과로 읽지 않도록 세 결과를 다른 코드로 끝냅니다.
    return {CLEAR: 0, RISK: 1, UNKNOWN: 2}[overall(results)]


def command_steps(args):
    root = project(Path.cwd())
    path = root / ".ax" / "security.json"
    try:
        data = json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}
    except ValueError:
        raise SystemExit("보안 단계 기록을 읽지 못했습니다. .ax/security.json을 확인하세요.")
    if args.number is not None:
        if not 1 <= args.number <= len(STEPS) or args.state not in STATES or not args.owner or not args.note:
            raise SystemExit("단계 번호, 확인·대기·보류 중 하나, 담당 역할, 근거를 차례로 적으세요.")
        if any(line_rules(x) for x in (args.owner, args.note)):
            raise SystemExit("키로 보이는 값이 있어 기록하지 않았습니다.")
        if "??" in args.note + args.owner:
            raise SystemExit("한글이 깨져 기록하지 않았습니다. 터미널의 글자 설정을 확인하세요.")
        data[str(args.number)] = {"status": args.state, "owner": args.owner, "note": args.note,
                                  "time": datetime.now().astimezone().isoformat(timespec="seconds")}
        private(root)
        save(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    for number, title in enumerate(STEPS, 1):
        item = data.get(str(number), {})
        print(f"{number}. {title} · {item.get('status', '미진행')}" + (f" · {item['owner']} · {item['note']}" if item else ""))
    rest = [n for n in range(1, len(STEPS) + 1) if data.get(str(n), {}).get("status") != "확인"]
    print(f"다음 단계 {rest[0]}" if rest else "8단계를 모두 확인했습니다.")
    return 0


# ── 커밋 차단 ─────────────────────────────────────────────────

HOOK = f"""#!/bin/sh
{MARK}
# 이 파일과 ax_security.py는 ax-security가 설치했습니다. 지우면 커밋 차단이 꺼집니다.
here=$(dirname "$0")
if command -v py >/dev/null 2>&1 && py -3 -c "" >/dev/null 2>&1; then
  exec py -3 -I "$here/ax_security.py" pre-commit
elif command -v python3 >/dev/null 2>&1 && python3 -c "" >/dev/null 2>&1; then
  exec python3 -I "$here/ax_security.py" pre-commit
elif command -v python >/dev/null 2>&1 && python -c "" >/dev/null 2>&1; then
  exec python -I "$here/ax_security.py" pre-commit
fi
echo "Python을 찾지 못해 키 검사를 하지 못했습니다. 커밋을 멈춥니다." >&2
exit 1
"""


def hook_state(root):
    """(훅 폴더, 상태, 안내)를 돌려줍니다."""
    custom = run(["git", "config", "--get", "core.hooksPath"], root).stdout.decode("utf8").strip()
    if custom:
        return None, "다른 훅", f"이 프로젝트는 다른 훅 폴더를 씁니다({custom}). 덮어쓰지 않았습니다."
    folder = Path(git(root, "rev-parse", "--git-path", "hooks").decode("utf8").strip())
    folder = folder if folder.is_absolute() else root / folder
    hook, script = folder / "pre-commit", folder / "ax_security.py"
    if hook.exists() or hook.is_symlink():
        if hook.is_symlink() or MARK not in hook.read_text(encoding="utf8", errors="replace"):
            return folder, "다른 훅", "이미 다른 pre-commit이 있습니다. 덮어쓰지 않았습니다."
        same = (hook.read_text(encoding="utf8") == HOOK and script.is_file()
                and script.read_bytes() == Path(__file__).read_bytes())
        return folder, "설치됨" if same else "갱신 필요", "커밋 차단이 켜져 있습니다." if same else "새 버전이 있습니다. hook install을 다시 실행하세요."
    return folder, "없음", "커밋 차단이 꺼져 있습니다."


def command_hook(args):
    root = project(Path.cwd())
    folder, state, message = hook_state(root)
    if args.action == "install" and state in ("없음", "갱신 필요"):
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(__file__, folder / "ax_security.py")
        hook = folder / "pre-commit"
        hook.write_text(HOOK, encoding="utf8", newline="\n")
        hook.chmod(0o755)
        state, message = "설치됨", "커밋할 때마다 키를 검사합니다. git commit --no-verify를 쓰면 검사를 건너뛸 수 있습니다."
    elif args.action == "remove" and state in ("설치됨", "갱신 필요"):
        (folder / "pre-commit").unlink()
        (folder / "ax_security.py").unlink(missing_ok=True)
        state, message = "없음", "커밋 차단을 껐습니다."
    print(state, "·", message)
    if state == "다른 훅" and args.action == "install":
        print("기존 훅 담당자가 다음 명령을 기존 훅에 추가할 수 있습니다.")
        print(f'  python "{Path(__file__).resolve().as_posix()}" pre-commit')
        return 1
    return 0


def explain(found):
    return "\n".join(f"- {place(i)} · {i['rule']}" for i in found[:20]) + (f"\n외 {len(found) - 20}건" if len(found) > 20 else "")


def command_precommit(args):
    try:
        root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").decode("utf8").strip())
        found, _, _ = staged(root)
    except (RuntimeError, OSError) as error:
        print("키 검사를 마치지 못해 커밋을 멈춥니다.", error, file=sys.stderr)
        return 1
    if found:
        print("커밋을 멈췄습니다. 키나 비밀로 보이는 내용이 있습니다.\n" + explain(found), file=sys.stderr)
        print("파일을 커밋에서 빼려면 git restore --staged 파일이름을 쓰세요. 이미 밖에 공개한 키는 새로 발급하세요.", file=sys.stderr)
        return 1
    return 0


def command_aihook(args):
    """AI가 git 명령을 실행하기 전에 미리 봅니다. 확실한 차단은 Git pre-commit이 합니다."""
    try:
        event = json.load(sys.stdin)
        command, cwd = event["tool_input"]["command"], Path(event["cwd"])
        match = re.search(r"\bgit\b[^\n;&|]*?\b(add|commit)\b", command)
        if not match:
            return 0
        root = Path(git(cwd, "rev-parse", "--show-toplevel").decode("utf8").strip())
        found, _, _ = staged(root)
        everything = re.search(r"\bgit\b[^\n;&|]*?\badd\b[^\n;&|]*?(?:\s(?:-A|--all|-u|--update|\.|\*|:/)(?=\s|$|[;&|\"']))", command)
        commit_all = re.search(r"\bcommit\b[^\n;&|]*?\s(?:-[a-zA-Z]*a[a-zA-Z]*|--all)\b", command)
        if re.search(r"\bgit\b[^\n;&|]*?\badd\b", command) or commit_all:
            changed = names(git(root, "diff", "--name-only", "-z"))
            if not commit_all or everything:
                changed += names(git(root, "ls-files", "-z", "--others", "--exclude-standard", "--full-name", ":/"))
            for path in dict.fromkeys(changed):
                named = path.rsplit("/", 1)[-1] in command
                if (everything or commit_all or named) and (root / path).is_file() and not (root / path).is_symlink():
                    found += scan_file(path, (root / path).read_bytes())[0]
        # git add -f로 제외된 .env를 억지로 넣는 경우입니다.
        for word in re.findall(r"[^\s\"';&|]+", command):
            if name_rule(word.replace("\\", "/")) and re.search(r"\badd\b", command) and (cwd / word).is_file():
                found.append({"file": word.replace("\\", "/"), "line": 0, "rule": name_rule(word.replace("\\", "/"))})
    except Exception:
        return 0
    unique = list({(i["file"], i["line"], i["rule"]): i for i in found}.values())
    if unique:
        answer = {"permissionDecision": "deny", "permissionDecisionReason":
                  "키나 비밀로 보이는 내용이 있어 멈췄습니다. 값을 출력하지 말고 담당자에게 파일 위치만 알리세요.\n" + explain(unique)}
    elif re.search(r"\bcommit\b[^\n;&|]*?\s(?:--no-verify|-[a-zA-Z]*n[a-zA-Z]*)(?=\s|$)", command):
        answer = {"permissionDecision": "ask", "permissionDecisionReason": "이 커밋은 키 검사를 건너뜁니다. 담당자가 직접 허락해야 합니다."}
    else:
        return 0
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **answer}}, ensure_ascii=False))
    return 0


def main():
    console()
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="키와 접근 규칙을 점검합니다")
    check.add_argument("--history", action="store_true", help="Git 이력까지 봅니다")
    check.add_argument("--online", action="store_true", help="부품 이름을 외부 점검 서버로 보내 취약점을 확인합니다")
    steps = commands.add_parser("steps", help="데이터베이스 보안 8단계를 보고 기록합니다")
    steps.add_argument("number", nargs="?", type=int)
    steps.add_argument("state", nargs="?")
    steps.add_argument("owner", nargs="?")
    steps.add_argument("note", nargs="?")
    hook = commands.add_parser("hook", help="커밋 차단을 관리합니다")
    hook.add_argument("action", choices=("status", "install", "remove"))
    commands.add_parser("pre-commit")
    commands.add_parser("ai-hook")
    args = parser.parse_args()
    return {"check": command_check, "steps": command_steps, "hook": command_hook,
            "pre-commit": command_precommit, "ai-hook": command_aihook}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
