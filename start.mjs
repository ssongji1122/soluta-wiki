#!/usr/bin/env node
// 윈도우에는 python3 명령이 없을 수 있어 운영체제에 맞는 Python 3.11 이상을 찾아 시작합니다.
import {spawnSync} from "node:child_process";
import {dirname, join} from "node:path";
import {fileURLToPath} from "node:url";

const folder = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
if (process.platform === "darwin" || process.platform === "win32") {
  const windows = process.platform === "win32";
  const modes = new Set(["--prepare", "--check", "--documents", "--semantic", "--update"]);
  if (args.length > 1 || (args.length && !modes.has(args[0]))) {
    console.error("지원하지 않는 시작 옵션입니다.");
    process.exit(2);
  }
  const command = windows ? "powershell.exe" : "/bin/sh";
  const options = windows
    ? ["-NoProfile", "-File", join(folder, "install.ps1"), args[0]?.slice(2) ?? "start"]
    : [join(folder, "install.sh"), ...args];
  const result = spawnSync(command, options, {stdio: "inherit"});
  if (result.error) console.error(result.error.message);
  process.exit(result.status ?? 1);
}

const script = join(folder, "start.py");
const choices = [["python3"], ["python"]];
const check = "import sys;sys.exit(0 if sys.version_info>=(3,11) else 1)";
const found = choices.find(([name, ...rest]) =>
  spawnSync(name, [...rest, "-c", check], {stdio: "ignore"}).status === 0);
if (!found) {
  console.error("Python 3.11 이상을 설치한 뒤 다시 시작하세요.");
  process.exit(1);
}
const [name, ...rest] = found;
const result = spawnSync(name, [...rest, script, ...process.argv.slice(2)], {stdio: "inherit"});
process.exit(result.status ?? 1);
