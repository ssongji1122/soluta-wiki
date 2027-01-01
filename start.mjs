#!/usr/bin/env node
// 윈도우에는 python3 명령이 없을 수 있어 운영체제에 맞는 Python 3.11 이상을 찾아 시작합니다.
import {spawnSync} from "node:child_process";
import {dirname, join} from "node:path";
import {fileURLToPath} from "node:url";

const script = join(dirname(fileURLToPath(import.meta.url)), "start.py");
const choices = process.platform === "win32"
  ? [["py", "-3"], ["python"], ["python3"]]
  : [["python3"], ["python"]];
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
