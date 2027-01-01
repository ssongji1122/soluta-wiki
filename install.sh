#!/bin/sh
# 압축을 푼 폴더 밖에서도 실행할 수 있습니다.
set -eu
here=$(CDPATH='' cd -P "$(dirname "$0")" && pwd)
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.bun/bin:$HOME/.local/bin"
case "${1:-}" in ""|--check|--prepare|--documents|--semantic|--update) ;; *) echo "지원하지 않는 옵션입니다." >&2; exit 2;; esac
find_python() {
  for p in python3 python3.13 python3.12 python3.11 python; do
    if command -v "$p" >/dev/null && "$p" -I -c 'import sys;sys.exit(sys.version_info < (3,11))' 2>/dev/null; then
      echo "$p"
      return 0
    fi
  done
  return 1
}
if ! python=$(find_python); then
  echo "Python 3.11 이상이 필요합니다."
  if [ "${1:-}" = --check ]; then exit 1; fi
  if ! command -v brew >/dev/null; then echo "Homebrew를 먼저 준비하세요. https://brew.sh/"; exit 1; fi
  printf '이 Mac에 brew install python@3.13 을 실행할까요? [y/N] '
  read -r answer
  case "$answer" in y|Y) brew install python@3.13 ;; *) exit 1;; esac
  python=$(find_python) || { echo 'Python 설치 후 새 터미널에서 다시 시작하세요.'; exit 1; }
fi
exec "$python" -I "$here/bootstrap.py" "$@"
