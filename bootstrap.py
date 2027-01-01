"""기본 실행 도구를 하나씩 확인하고 동의한 설치만 진행합니다."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

WINDOWS = sys.platform == "win32"
TOOLS = {
    "git": ("git", "Git.Git"),
    "node": ("node", "OpenJS.NodeJS.LTS"),
    "npm": ("node", "OpenJS.NodeJS.LTS"),
    "npx": ("node", "OpenJS.NodeJS.LTS"),
    "bun": ("oven-sh/bun/bun", "Oven-sh.Bun"),
    "uv": ("uv", "astral-sh.uv"),
}
DOCUMENTS = {
    "pandoc": ("pandoc", "JohnMacFarlane.Pandoc"),
    "pdftotext": ("poppler", "oschwartz10612.Poppler"),
    "soffice": ("--cask libreoffice", "TheDocumentFoundation.LibreOffice"),
}


def refresh_path():
    if not WINDOWS:
        return
    import winreg
    paths = []
    for hive, key in [(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")]:
        try:
            with winreg.OpenKey(hive, key) as handle:
                paths.append(os.path.expandvars(winreg.QueryValueEx(handle, "Path")[0]))
        except OSError:
            continue
    os.environ["PATH"] = os.pathsep.join([*paths, os.environ["PATH"]])


def ready(name):
    exe = shutil.which(name)
    if not exe:
        return False
    args = ["-v"] if name == "pdftotext" else ["--version"]
    if name == "node":
        args = ["-e", "const [a,b]=process.versions.node.split('.').map(Number);process.exit(a>22||a===22&&b>=15?0:1)"]
    try:
        return subprocess.run([exe, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def prepare(tools, check=False):
    missing = []
    for name, (mac, win) in tools.items():
        if ready(name):
            print(name, "실행 확인")
            continue
        if not check:
            cmd = ["winget", "install", "--id", win, "-e", "--source", "winget"] if WINDOWS else ["brew", "install", *mac.split()]
            if not shutil.which(cmd[0]):
                print("먼저 설치 관리자를 준비하세요.", cmd[0])
                return False
            print("이 컴퓨터에서 실행할 명령", " ".join(cmd), flush=True)
            try:
                approved = input("설치할까요? [y/N] ").strip().lower() == "y"
            except EOFError:
                approved = False
            if not approved:
                print(name, "설치를 보류했습니다. 다시 실행하면 이어갑니다.")
                return False
            if subprocess.run(cmd).returncode:
                print(name, "설치에 실패했습니다. 설치 관리자의 안내를 확인하세요.")
                return False
            refresh_path()
            if ready(name):
                print(name, "설치 후 실행 확인")
                continue
        missing.append(name)
        print(name, "실행을 확인하지 못했습니다.", "Node.js 22.15 이상이 필요합니다." if name == "node" else "")
        if not check:
            print("새 터미널에서 경로와 버전을 확인한 뒤 다시 시작하세요.")
            return False
    return not missing


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    for name in ("check", "prepare", "documents", "update"):
        modes.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11 이상이 필요합니다.")
    print("Python", sys.version.split()[0], flush=True)
    tools = TOOLS | DOCUMENTS if args.documents else TOOLS
    if not prepare(tools, args.check):
        return 1
    if args.check or args.prepare or args.documents:
        return 0
    sys.stdout.flush()
    return subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("start.py")),
                           *(["--update"] if args.update else [])]).returncode


if __name__ == "__main__":
    sys.exit(main())
