"""ax-security 시험. 가짜 키는 이 파일이 검사에 걸리지 않도록 실행할 때 이어 붙입니다."""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/ax-security/scripts/ax_security.py"
sys.path.insert(0, str(SCRIPT.parent))
sys.dont_write_bytecode = True
import ax_security as ax

AWS = "AKIA" + "Q7ZP2LM9XK4WB3TD"
GITHUB = "ghp_" + "a8Kd93jSl20fQmZx71PwEr5TyUi46oBnVc0H"


def jwt(role):
    part = lambda x: base64.urlsafe_b64encode(json.dumps(x).encode()).decode().rstrip("=")
    return ".".join((part({"alg": "HS256"}), part({"role": role, "iss": "supabase"}), "Zk3" * 12))


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name, "개발 폴더")
        self.root.mkdir()
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": str(Path(temp.name, "gitconfig")), "GIT_CONFIG_NOSYSTEM": "1"}
        patch = mock.patch.dict(os.environ, self.env)
        patch.start()
        self.addCleanup(patch.stop)
        self.git("init", "-q")
        self.git("config", "user.name", "시험")
        self.git("config", "user.email", "test@example.com")

    def git(self, *args, ok=True):
        result = subprocess.run(["git", *args], cwd=self.root, capture_output=True, encoding="utf8", env=self.env)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf8"))

    def tool(self, *args, text="", cwd=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.root, input=text,
                              capture_output=True, encoding="utf8", env=self.env)

    def sql(self, *texts):
        for number, text in enumerate(texts):
            self.write(f"supabase/migrations/{number:03}.sql", text)
        return ax.check_sql(self.root)


class Keys(Case):
    def test_finds(self):
        for line, rule in ((f'key = "{AWS}"', "AWS 액세스 키"), (f"TOKEN={GITHUB}", "GitHub 토큰"),
                           (f'const k = "{jwt("service_role")}"', "Supabase service_role 키"),
                           ("-----BEGIN RSA " + "PRIVATE KEY-----", "개인 키 파일 내용"),
                           ("DATABASE_URL=postgresql://app:" + "Zx81kQpw@db.abcd.supabase.co:5432/postgres", "비밀번호가 든 데이터베이스 주소"),
                           ("NEXT_PUBLIC_" + "SUPABASE_SERVICE_ROLE_KEY=", "화면에 공개되는 환경 변수에 비밀 이름"),
                           ('client_secret: "' + 'k3Jx9Qm2Zt7Lw5Rb8Vn1"', "코드에 적힌 비밀 값"),
                           ("ADMIN_PASSWORD=" + "k3Jx9Qm2Zt7Lw5Rb8Vn1", "코드에 적힌 비밀 값")):
            with self.subTest(rule):
                self.assertIn(rule, ax.line_rules(line))

    def test_ignores(self):
        for line in ("API_KEY=your-api-key-goes-here-1234", "password = os.environ['DB_PASSWORD_2024']",
                     f'anon = "{jwt("anon")}"', "postgresql://postgres:postgres@localhost:5432/app",
                     "DATABASE_URL=postgres://user:${DB_PASSWORD}@host.example.com/app",
                     "token = await getToken(request.headers.authorization1)", "const tokenLimit = 200000",
                     'integrity: "sha512-Ab3dEf6hIj9lMn2pQr5tUv8x"', "고객 비밀번호는 해시해서 저장합니다",
                     '"password": "비밀번호를 여기에 입력하세요12345"'):
            with self.subTest(line):
                self.assertEqual(ax.line_rules(line), [])

    def test_names(self):
        for name in (".env", "web/.env.local", "prod.env", "certs/a.p12", "id_rsa"):
            self.assertTrue(ax.name_rule(name), name)
        for name in (".env.example", ".env.sample", "environment.ts", "id_rsa.pub"):
            self.assertFalse(ax.name_rule(name), name)

    def test_utf16_and_binary(self):
        found, readable = ax.scan_file("a.txt", f"key={AWS}".encode("utf-16"))
        self.assertTrue(found and readable)
        self.assertEqual(ax.scan_file("a.png", b"\x89PNG\0\0"), ([], False))

    def test_report_hides_value_and_stays_out_of_git(self):
        self.write("설정 파일.py", f'KEY = "{AWS}"\n')
        result = self.tool("check")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("설정 파일.py:1", result.stdout)
        report = (self.root / ".ax/security-report.md").read_text(encoding="utf8")
        self.assertNotIn(AWS, result.stdout + report)
        self.assertNotIn(".ax", self.git("status", "--porcelain").stdout)

    def test_exit_codes_and_empty_history(self):
        result = self.tool("check", "--history")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Git 이력 0개", result.stdout)
        self.assertIn("잠금 파일이 없어", result.stdout)
        self.write("package-lock.json", "{}")
        self.assertIn("대상 파일 1개(package-lock.json)", self.tool("check").stdout)

    def test_history(self):
        self.write("옛 설정.py", f'KEY = "{AWS}"\n')
        self.git("add", "-A")
        self.git("commit", "-qm", "처음")
        self.write("옛 설정.py", "KEY = None\n")
        self.git("commit", "-qam", "삭제")
        self.assertEqual(ax.check_keys(self.root)["status"], ax.CLEAR)
        result = ax.check_keys(self.root, True)
        self.assertEqual(result["status"], ax.RISK)
        self.assertEqual(result["risks"][0]["file"], "옛 설정.py")


class Sql(Case):
    GOOD = "create table public.orders (id int, memo text default 'a;b');\nalter table public.orders enable row level security;\n"

    def rules(self, result, kind="risks"):
        return " / ".join(x["rule"] for x in result[kind])

    def test_clear(self):
        result = self.sql(self.GOOD + "create policy own on orders for select to authenticated using (auth.uid() = user_id);")
        self.assertEqual(result["status"], ax.CLEAR, result)

    def test_rls_missing(self):
        result = self.sql("-- alter table customers enable row level security;\nCREATE TABLE IF NOT EXISTS customers (id int);")
        self.assertEqual(result["status"], ax.RISK)
        self.assertIn("public.customers", self.rules(result))
        self.assertEqual(result["risks"][0]["line"], 2)

    def test_later_file_fixes_or_breaks(self):
        self.assertEqual(self.sql("create table a (id int);", "alter table a enable row level security;")["status"], ax.CLEAR)
        self.assertEqual(self.sql(self.GOOD, "alter table orders disable row level security;")["status"], ax.RISK)

    def test_drop_and_rename(self):
        self.assertEqual(self.sql("create table a (id int);", "drop table if exists a cascade;")["status"], ax.CLEAR)
        result = self.sql("create table a (id int);", "alter table a rename to b;", "alter table b enable row level security;")
        self.assertEqual(result["status"], ax.CLEAR, result)

    def test_open_policy(self):
        self.assertIn("열린 접근 정책", self.rules(self.sql(self.GOOD + "create policy p on orders for all using (true);")))
        self.assertEqual(self.sql(self.GOOD + "create policy p on orders to service_role using (true);")["status"], ax.CLEAR)
        self.assertEqual(self.sql(self.GOOD + "create policy p on orders using (true);", "drop policy p on orders;")["status"], ax.CLEAR)

    def test_definer(self):
        body = "create function f() returns int language sql security definer {} as $$ select 1; create table x(id int); $$;"
        result = self.sql(body.format(""))
        self.assertIn("search_path", self.rules(result))
        self.assertNotIn("public.x", self.rules(result))
        self.assertEqual(self.sql(body.format("set search_path = ''"))["status"], ax.UNKNOWN)
        self.assertEqual(self.sql(body.format("set search_path = ''") + "revoke execute on function f() from public, anon;")["status"], ax.CLEAR)

    def test_unknown(self):
        self.assertEqual(ax.check_sql(self.root)["status"], ax.UNKNOWN)
        self.assertEqual(self.sql(self.GOOD + "do $$ begin execute 'create table z(id int)'; end $$;")["status"], ax.UNKNOWN)
        self.assertEqual(self.sql("create function f() as $$ 닫지 않음")["status"], ax.UNKNOWN)


class Parts(Case):
    def fake(self, output, code=0):
        return mock.patch.object(ax, "run", return_value=subprocess.CompletedProcess([], code, json.dumps(output).encode()))

    def test_zero_is_not_pass(self):
        for count in (0, None):
            meta = {"vulnerabilities": {}} if count is None else {"vulnerabilities": {}, "dependencies": {"total": count}}
            with self.fake({"vulnerabilities": {}, "metadata": meta}):
                self.assertEqual(ax.audit_node(self.root, "npm", "package-lock.json")["status"], ax.UNKNOWN)
        with self.fake({"vulnerabilities": {}, "metadata": {"dependencies": {"total": 3}}}):
            result = ax.audit_node(self.root, "npm", "package-lock.json")
            self.assertEqual((result["status"], result["count"]), (ax.CLEAR, 3))

    def test_pnpm_counts_only_parts(self):
        meta = {"vulnerabilities": {}, "metadata": {"totalDependencies": 1}}
        head = "importers:\n\n  .: {}\n"
        one = "\npackages:\n\n  lodash@4.17.21:\n    resolution: {}\n\nsnapshots:\n\n  lodash@4.17.21: {}\n"
        for body, status, count in (("", ax.UNKNOWN, 0), (one, ax.CLEAR, 1)):
            self.write("pnpm-lock.yaml", head + body)
            with self.fake(meta):
                result = ax.audit_node(self.root, "pnpm", "pnpm-lock.yaml")
                self.assertEqual((result["status"], result["count"]), (status, count))

    def test_error_and_missing(self):
        with self.fake({"error": {"code": "ENOAUDIT"}}, 1):
            self.assertEqual(ax.audit_node(self.root, "npm", "package-lock.json")["status"], ax.UNKNOWN)
        with mock.patch.object(ax, "run", side_effect=FileNotFoundError):
            self.assertEqual(ax.audit_node(self.root, "npm", "package-lock.json")["status"], ax.UNKNOWN)
        self.assertEqual(ax.check_parts(self.root)[0]["status"], ax.UNKNOWN)

    def test_found(self):
        with self.fake({"vulnerabilities": {"a": {"severity": "high", "via": [{"url": "https://x/GHSA-1"}]}},
                        "metadata": {"dependencies": {"total": 3}}}, 1):
            result = ax.audit_node(self.root, "npm", "package-lock.json")
            self.assertEqual(result["status"], ax.RISK)
            self.assertIn("높음", result["risks"][0]["rule"])

    def test_pip(self):
        self.write("requirements.txt", "flask==3.0.0\n")
        with mock.patch.object(shutil, "which", return_value="pip-audit"):
            for items, status in (([], ax.UNKNOWN), ([{"name": "flask", "version": "3.0.0", "vulns": []}], ax.CLEAR),
                                  ([{"name": "flask", "skip_reason": "모름"}], ax.UNKNOWN),
                                  ([{"name": "flask", "version": "3.0.0", "vulns": [{"id": "PYSEC-1", "fix_versions": ["3.1"]}]}], ax.RISK)):
                with self.fake({"dependencies": items}):
                    self.assertEqual(ax.audit_python(self.root, "requirements.txt")["status"], status)
        self.assertEqual((self.root / "requirements.txt").read_bytes(), b"flask==3.0.0\n")

    def test_alerts(self):
        self.git("remote", "add", "origin", "https://github.com/a/b.git")
        real = ax.run
        for admin, code, status in (("true", "404", ax.RISK), ("false", "404", ax.UNKNOWN), ("true", "204", ax.CLEAR), ("", "401", ax.UNKNOWN)):
            def fake(args, cwd, **more):
                if args[0] == "git":
                    return real(args, cwd, **more)
                out = f"HTTP/2.0 {code} X\n" if "-i" in args else admin + "\n"
                return subprocess.CompletedProcess(args, 0, out.encode())
            with mock.patch.object(ax, "run", fake):
                self.assertEqual(ax.check_alerts(self.root)["status"], status, (admin, code))


class Commit(Case):
    def test_blocks_staged_content(self):
        self.assertEqual(self.tool("hook", "install").returncode, 0)
        self.write("정상.py", "print('안녕')\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "정상")
        # 스테이징한 뒤 작업 폴더에서만 지운 키도 잡아야 합니다.
        self.write("설정.py", f'KEY = "{AWS}"\n')
        self.git("add", "-A")
        self.write("설정.py", "KEY = None\n")
        result = self.git("commit", "-qm", "키", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("설정.py:1", result.stderr)
        self.assertNotIn(AWS, result.stderr)
        self.git("add", "-A")
        self.git("commit", "-qm", "고침")
        # 스테이징하지 않은 키는 막지 않습니다.
        self.write("설정.py", f'KEY = "{AWS}"\n')
        self.write("정상.py", "print('둘')\n")
        self.git("add", "정상.py")
        self.git("commit", "-qm", "따로")
        self.assertNotEqual(self.git("commit", "-qam", "전부", ok=False).returncode, 0)

    def test_blocks_env(self):
        self.tool("hook", "install")
        self.write(".env", "A=1\n")
        self.write(".env.example", "A=\n")
        self.git("add", ".env.example")
        self.git("commit", "-qm", "견본")
        self.git("add", ".env")
        self.assertNotEqual(self.git("commit", "-qm", "환경", ok=False).returncode, 0)

    def test_keeps_other_hooks(self):
        hook = self.root / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho 기존\n", encoding="utf8")
        before = hook.read_bytes()
        self.assertEqual(self.tool("hook", "install").returncode, 1)
        self.tool("hook", "remove")
        self.assertEqual(hook.read_bytes(), before)
        hook.unlink()
        self.git("config", "core.hooksPath", ".husky")
        self.assertEqual(self.tool("hook", "install").returncode, 1)
        self.assertFalse((self.root / ".husky").exists())

    def test_install_update_remove(self):
        self.tool("hook", "install")
        script = self.root / ".git/hooks/ax_security.py"
        script.write_text("# 옛 버전", encoding="utf8")
        self.assertIn("갱신 필요", self.tool("hook", "status").stdout)
        self.assertIn("설치됨", self.tool("hook", "install").stdout)
        self.assertIn("없음", self.tool("hook", "remove").stdout)
        self.assertFalse(script.exists())


class AiHook(Case):
    def ask(self, command):
        result = self.tool("ai-hook", text=json.dumps({"tool_input": {"command": command}, "cwd": str(self.root)}))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] if result.stdout.strip() else None

    def test_decisions(self):
        self.write("설정.py", f'KEY = "{AWS}"\n')
        self.write("정상.py", "print(1)\n")
        self.write(".gitignore", ".env\n")
        self.write(".env", "A=1\n")
        for command, answer in (("git add -A", "deny"), ("git add . && git commit -m 'x'", "deny"), ("git add 설정.py", "deny"),
                                ("git add -f .env", "deny"), ("git add 정상.py", None), ("git status", None), ("ls", None),
                                ("git commit -m '안녕'", None), ("git commit --no-verify -m x", "ask"), ("git commit -nm x", "ask")):
            with self.subTest(command):
                self.assertEqual(self.ask(command), answer)
        self.git("add", "설정.py")
        self.assertEqual(self.ask("git commit -m x"), "deny")

    def test_bad_input_does_not_block(self):
        self.assertEqual(self.tool("ai-hook", text="아님").returncode, 0)
        self.assertEqual(self.tool("ai-hook", text="아님").stdout, "")


class Steps(Case):
    def test_record(self):
        self.assertIn("다음 단계 1", self.tool("steps").stdout)
        self.assertEqual(self.tool("steps", "1", "확인", "운영 담당", "수집 항목표 작성").returncode, 0)
        self.assertIn("다음 단계 2", self.tool("steps").stdout)
        self.assertNotEqual(self.tool("steps", "3", "확인", "담당", f"키는 {AWS}").returncode, 0)
        self.assertNotEqual(self.tool("steps", "9", "확인", "담당", "근거").returncode, 0)
        self.assertNotEqual(self.tool("steps", "2", "완료", "담당", "근거").returncode, 0)
        self.assertNotIn(AWS, (self.root / ".ax/security.json").read_text(encoding="utf8"))
        self.assertNotIn(".ax", self.git("status", "--porcelain").stdout)


if __name__ == "__main__":
    unittest.main()
