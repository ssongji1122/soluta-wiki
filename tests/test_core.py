"""ax-core 시험. 실제 위키로 시작, 상태, 연결을 확인합니다. 다른 위키로 시험할 때만 AX_WIKI에 폴더를 지정하세요."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/ax-core/scripts/ax_core.py"
sys.path.insert(0, str(SCRIPT.parent))
sys.dont_write_bytecode = True
import ax_core as core

WIKI = Path(os.environ.get("AX_WIKI") or Path(__file__).resolve().parents[1])


def tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class Core(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def tool(self, *args, cwd=None, wiki=WIKI):
        env = {**os.environ, "AX_WIKI": str(wiki), "CLAUDE_CONFIG_DIR": str(self.base / "설정"), "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.base, capture_output=True, encoding="utf8", env=env)

    def test_os(self):
        for name, answer in (("Windows", "윈도우"), ("Darwin", "맥"), ("Linux", None)):
            with mock.patch.object(core.platform, "system", return_value=name):
                self.assertEqual(core.system(), answer)

    def test_finds_installed_wiki(self):
        (self.base / "plugins").mkdir()
        record = self.base / "plugins/installed_plugins.json"
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.base), "AX_WIKI": ""}):
            for text, answer in (('{"plugins": {"soluta-wiki@ax": [{"installPath": %s}]}}' % json.dumps(str(WIKI)), WIKI), ("{", None), ("[]", None)):
                record.write_text(text, encoding="utf8")
                self.assertEqual(core.wiki_source(), answer)

    def test_flow(self):
        folder = self.base / "우리 회사"
        result = self.tool("init", str(folder))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("윈도우", "".join(p.read_text(encoding="utf8") for p in folder.glob("*.json")))
        before = tree(folder)
        result = self.tool("status", cwd=folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("연결한 프로젝트가 없습니다", result.stdout)
        self.assertEqual(tree(folder), before, "상태 보기가 파일을 바꿨습니다.")
        project = self.base / "쇼핑몰 앱"
        (project / ".git").mkdir(parents=True)
        for _ in range(2):
            self.assertEqual(self.tool("link", str(project), cwd=folder).returncode, 0)
        self.assertEqual(json.loads((folder / ".ax/projects.json").read_text(encoding="utf8")), [str(project)])
        self.assertIn("쇼핑몰 앱 · 보안 단계 0/8 · 점검 기록 없음", self.tool("status", cwd=folder).stdout)
        (project / ".ax").mkdir()
        (project / ".ax/security.json").write_text(json.dumps({"1": {"status": "확인"}, "2": {"status": "대기"}}), encoding="utf8")
        self.assertIn("보안 단계 1/8", self.tool("status", cwd=folder).stdout)
        self.assertNotEqual(self.tool("init", str(folder)).returncode, 0)

    def test_existing_setup(self):
        old = self.base / "쓰던 업무"
        (old / "문서/노트").mkdir(parents=True)
        (old / ".claude/skills/발주").mkdir(parents=True)
        (old / "node_modules/x").mkdir(parents=True)
        for n in range(6):
            (old / f"문서/노트/{n}.md").write_text("고객 원문", encoding="utf8")
            (old / f"node_modules/x/{n}.md").write_text("", encoding="utf8")
        (old / "AGENTS.md").write_text("안내", encoding="utf8")
        (old / ".claude/skills/발주/SKILL.md").write_text("", encoding="utf8")
        (old / ".mcp.json").write_text(json.dumps({"mcpServers": {"slack": {"env": {"TOKEN": "비밀값"}}}}), encoding="utf8")
        (old / ".claude/settings.json").write_text("{", encoding="utf8")
        (self.base / "설정/plugins").mkdir(parents=True)
        (self.base / "설정/plugins/installed_plugins.json").write_text('{"plugins": {"superpowers@x": []}}', encoding="utf8")
        before = tree(old)
        for git in (False, True):
            if git:
                subprocess.run(["git", "init", "-q"], cwd=old, check=True)
                (old / ".gitignore").write_text("node_modules/\n", encoding="utf8")
            result = self.tool("scan", str(old))
            self.assertEqual(result.returncode, 0, result.stderr)
            for text in ("AGENTS.md", "1개 · 발주", "등록한 연결 slack", "기본 도구 superpowers", "노트 폴더 문서/노트 · 6개"):
                self.assertIn(text, result.stdout)
            for text in ("비밀값", "고객 원문", "node_modules"):
                self.assertNotIn(text, result.stdout)
        self.assertEqual({k: v for k, v in tree(old).items() if k in before}, before)
        self.assertNotEqual(self.tool("scan", str(Path.home())).returncode, 0)
        folder = self.base / "회사"
        self.assertEqual(self.tool("init", str(folder)).returncode, 0)
        result = self.tool("keep", str(old), "--notes", "문서/노트", "--tools", "Slack", "Google Sheets", cwd=folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        status = self.tool("status", cwd=folder).stdout
        self.assertIn("도구 Slack, Google Sheets", status)
        self.assertIn(str(old / "문서/노트"), status)
        for command, text in ((("find", "단가표"), "기존 위키는 이 검색에 포함되지 않습니다"), (("lint",), "기본 노트가 없어")):
            result = core.wiki(folder, *command)
            self.assertIn(text, result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        self.assertNotEqual(self.tool("keep", str(old), "--notes", "../회사", cwd=folder).returncode, 0)
        self.assertNotEqual(self.tool("keep", str(old)).returncode, 0)

    def test_keep_preserves_notes_and_tools(self):
        old, folder = self.base / "기존", self.base / "회사"
        (old / "wiki").mkdir(parents=True)
        self.assertEqual(self.tool("init", folder).returncode, 0)
        def keep(*args):
            result = self.tool("keep", old, *args, cwd=folder)
            self.assertEqual(result.returncode, 0, result.stderr)
        keep("--notes", "wiki", "--tools", "Slack")
        keep("--tools", "Google Drive", "Slack")
        path = folder / ".ax/existing.json"
        data = json.loads(path.read_text(encoding="utf8"))
        self.assertEqual(data["notes"], ["wiki"])
        self.assertEqual(data["tools"], ["Slack", "Google Drive"])
        keep("--notes", "wiki")
        self.assertEqual(json.loads(path.read_text(encoding="utf8")), data)
        self.assertNotEqual(self.tool("keep", self.base, "--tools", "Slack", cwd=folder).returncode, 0)
        self.assertEqual(json.loads(path.read_text(encoding="utf8")), data)

    def test_install_respects_existing_notes(self):
        old, folder = self.base / "기존", self.base / "회사"
        (old / "wiki").mkdir(parents=True)
        self.assertEqual(self.tool("init", folder).returncode, 0)
        self.assertEqual(self.tool("keep", old, "--notes", "wiki", cwd=folder).returncode, 0)
        def setup(*args):
            return subprocess.run([sys.executable, "setup.py", *args], cwd=folder,
                                  capture_output=True, encoding="utf8")
        direct = setup("install")
        self.assertNotEqual(direct.returncode, 0)
        self.assertIn("기존 위키", direct.stderr)
        for options in (("--approved", "install"), ("--retry",)):
            result = setup("auto", *options)
            self.assertEqual(result.returncode, 0, result.stderr)
            state = json.loads((folder / "progress.json").read_text(encoding="utf8"))
            self.assertEqual(state["install"]["status"], "보류")
            self.assertIn("기존 위키", state["install"]["note"])
            self.assertFalse((folder / "wiki").exists())
        path = folder / ".ax/existing.json"
        path.write_text("{", encoding="utf8")
        self.assertNotEqual(setup("install").returncode, 0)
        self.assertFalse((folder / "wiki").exists())

    def test_tools_only_allow_install(self):
        folder = self.base / "회사"
        self.assertEqual(self.tool("init", folder).returncode, 0)
        self.assertEqual(self.tool("keep", self.base, "--tools", "Slack", cwd=folder).returncode, 0)
        subprocess.run([sys.executable, "setup.py", "install"], cwd=folder, check=True)
        self.assertEqual(len(list((folder / "wiki").glob("*.md"))), 20)

    def test_survey(self):
        data = self.base / "공유 자료"
        (data / "옛날").mkdir(parents=True)
        for name in ("단가표.xlsx", "단가표_최종.xlsx", "옛날/단가표 (1).xlsx", "단가표_진짜최종_20250301.xlsx", "계약서.hwp", "사진.jpg", "~$단가표.xlsx"):
            (data / name).write_text("고객 원문", encoding="utf8")
        os.utime(data / "옛날/단가표 (1).xlsx", (1, 1))
        before = tree(data)
        result = self.tool("survey", str(data))
        self.assertEqual(result.returncode, 0, result.stderr)
        for text in ("파일 6 개", "수정하지 않은 파일 1 개", "표 4개", "비슷한 이름 1 묶음", "옛날/단가표 (1).xlsx"):
            self.assertIn(text, result.stdout)
        self.assertNotIn("고객 원문", result.stdout)
        self.assertEqual(tree(data), before)
        self.assertNotEqual(self.tool("survey", str(Path.home())).returncode, 0)

    def test_refuses(self):
        used = self.base / "쓰던 폴더"
        used.mkdir()
        (used / "문서.txt").write_text("원본", encoding="utf8")
        self.assertNotEqual(self.tool("init", str(used)).returncode, 0)
        self.assertEqual(tree(used), {"문서.txt": "원본".encode("utf8")})
        (self.base / "코드/.git").mkdir(parents=True)
        self.assertNotEqual(self.tool("init", str(self.base / "코드/회사")).returncode, 0)
        self.assertFalse((self.base / "코드/회사").exists())
        self.assertNotEqual(self.tool("init", str(self.base / "새 회사"), wiki=self.base / "없음").returncode, 0)
        self.assertNotEqual(self.tool("status").returncode, 0)


if __name__ == "__main__":
    unittest.main()
