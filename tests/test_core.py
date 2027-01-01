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
