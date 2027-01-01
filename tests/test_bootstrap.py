"""설치 관리자를 실행하지 않고 설치 동의와 실행 확인을 검사합니다."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bootstrap as b

class Bootstrap(unittest.TestCase):
    @patch.object(b, "ready", return_value=True)
    def test_reuse(self, ready):
        with patch.object(b.subprocess, "run") as run:
            self.assertTrue(b.prepare(b.TOOLS))
            self.assertEqual(ready.call_count, len(b.TOOLS))
            run.assert_not_called()

    @patch.object(b.shutil, "which", return_value="manager")
    @patch.object(b, "ready", return_value=False)
    def test_refuse(self, ready, which):
        with patch.object(b.subprocess, "run") as run, patch("builtins.input", return_value="n"):
            self.assertFalse(b.prepare(b.TOOLS))
            self.assertFalse(b.prepare(b.TOOLS, check=True))
            run.assert_not_called()

    def test_install_and_verify(self):
        for windows in [False, True]:
            for name, (mac, win) in (b.TOOLS | b.DOCUMENTS).items():
                with patch.object(b,"WINDOWS",windows), patch.object(b,"ready",side_effect=[False,True]), \
                     patch.object(b,"refresh_path"), patch.object(b.shutil,"which",return_value="manager"), \
                     patch("builtins.input",return_value="y"), patch.object(b.subprocess,"run") as run:
                    run.return_value.returncode=0
                    self.assertTrue(b.prepare({name:(mac,win)}))
                    expected=["winget","install","--id",win,"-e","--source","winget"] if windows else ["brew","install",*mac.split()]
                    run.assert_called_once_with(expected)

    @patch.object(b.shutil, "which", return_value="manager")
    @patch.object(b, "ready", return_value=False)
    def test_failed_or_unavailable(self, ready, which):
        with patch.object(b,"refresh_path"), patch("builtins.input",return_value="y"), patch.object(b.subprocess,"run") as run:
            for result in [0,1]:
                run.return_value.returncode=result
                self.assertFalse(b.prepare(b.TOOLS))

    @patch.object(b,"prepare",return_value=True)
    @patch.object(b.subprocess,"run")
    def test_optional_model(self, run, prepare):
        from subprocess import CompletedProcess
        ok = CompletedProcess([],0)
        missing = CompletedProcess([],1)
        run.side_effect = [ok,missing]
        with patch("builtins.input",return_value="n"):
            self.assertFalse(b.prepare_semantic())
        self.assertEqual(run.call_count,2)
        run.side_effect = [ok,missing,ok,ok]
        with patch("builtins.input",return_value="y"):
            self.assertTrue(b.prepare_semantic())
        self.assertEqual(run.call_args_list[-2].args[0],["ollama","pull","bge-m3"])
        self.assertEqual(run.call_args_list[-2].kwargs["env"]["OLLAMA_HOST"],"http://127.0.0.1:11434")

if __name__ == "__main__":
    unittest.main()
