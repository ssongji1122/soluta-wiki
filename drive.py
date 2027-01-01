"""회사별로 선택한 데스크톱 동기화 파일만 읽습니다. 클라우드에는 쓰지 않습니다."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

import guided

ROOT=guided.ROOT
PROVIDERS=("google","onedrive")
MAX_BYTES=8*1024*1024


def google_drives():
    """윈도우용 Google Drive가 만든 가상 드라이브를 볼륨 이름으로 찾습니다."""
    import ctypes
    found=[]
    for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
        label=ctypes.create_unicode_buffer(261)
        if ctypes.windll.kernel32.GetVolumeInformationW(letter+":\\",label,261,None,None,None,None,0):
            if label.value.startswith("Google Drive"):
                found.append(Path(letter+":/"))
    return found


def roots():
    home=Path.home()
    locations=[]
    storage=home/"Library/CloudStorage"
    if storage.is_dir():
        for folder in storage.iterdir():
            for prefix,provider in (("GoogleDrive-","google"),("OneDrive","onedrive")):
                if folder.name.startswith(prefix) and folder.is_dir():
                    locations.append((provider,folder.resolve()))
    if guided.WINDOWS:
        locations.extend(("google",folder) for folder in google_drives())
    for name in ("OneDrive","OneDriveConsumer","OneDriveCommercial"):
        if os.environ.get(name) and Path(os.environ[name]).is_dir():
            locations.append(("onedrive",Path(os.environ[name]).resolve()))
    return sorted(set(locations))


def manifest():
    return guided.receipt().with_suffix(".drive.json")


def selected():
    guided.company()
    path=manifest()
    if path.is_symlink():
        raise ValueError("연결된 설정 파일은 사용하지 않습니다.")
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf8"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source(row):
    top=Path(row["folder"])
    file=top/row["file"]
    if top.resolve()!=top or file.resolve()!=file or file.parent!=top:
        raise ValueError("선택한 폴더와 다른 위치입니다.")
    info=top.stat()
    if (info.st_dev,info.st_ino)!=tuple(row["identity"]):
        raise ValueError("다른 폴더로 바뀌었습니다. 연결을 다시 확인하세요.")
    if not stat.S_ISREG(file.lstat().st_mode) or file.stat().st_size>MAX_BYTES:
        raise ValueError("일반 문서인지, 8MB 이내인지 확인하세요.")
    fd=os.open(file,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_BINARY",0))
    with os.fdopen(fd,"rb") as stream:
        before=os.fstat(fd)
        data=stream.read(MAX_BYTES+1)
        after=os.fstat(fd)
    if (not data or len(data)>MAX_BYTES or before.st_mtime_ns!=after.st_mtime_ns or
            (after.st_dev,after.st_ino)!=(file.stat().st_dev,file.stat().st_ino)):
        raise ValueError("다운로드 또는 저장 중인 파일입니다. 다시 확인하세요.")
    content=data.decode("utf-8-sig")
    if not content.strip() or "\x00" in content:
        raise ValueError("텍스트가 비어 있거나 읽을 수 없습니다.")
    if "format: second-brain-record-1" in content.splitlines():
        for field in ("scope: team","status: active","상태: 확정"):
            if content.splitlines().count(field)!=1:
                raise ValueError("승인 상태와 공개 범위를 확인하세요.")
    return data


def destination(key):
    path=ROOT/"memory-approved"/(key+".md")
    if path.resolve()!=path or path.is_symlink() or not path.parent.is_dir():
        raise ValueError("회사 폴더의 승인 자료 경로를 확인하세요.")
    return path


def verify_sources():
    registered=selected()
    for path in (ROOT/"memory-approved").glob("*.md"):
        if re.fullmatch(r"(?:google|onedrive)-[0-9a-f]{16}",path.stem) and path.stem not in registered:
            raise ValueError("이 컴퓨터에서 원문 연결을 재확인하세요.")
    for key,row in registered.items():
        dest=destination(key)
        if (not row.get("hash") or not dest.is_file() or digest(dest.read_bytes())!=row["hash"]
                or digest(source(row))!=row["hash"]):
            raise ValueError(f"{key} 원문 또는 연결이 바뀌었습니다. drive sync로 다시 확인하세요.")


def bind(provider,folder,files,mounted=False):
    top=Path(folder).expanduser().absolute()
    if top.resolve()!=top or not top.is_dir() or top.is_relative_to(ROOT) or ROOT.is_relative_to(top):
        raise ValueError("회사 폴더 밖에 있는 별도 동기화 폴더를 선택하세요.")
    if not mounted and not any(p==provider and top.is_relative_to(d) for p,d in roots()):
        raise ValueError("공식 동기화 경로를 확인할 수 없습니다. 관리자 지정 경로는 --mounted로 구분하세요.")
    info=top.stat()
    items=selected()
    for file in files:
        if (Path(file).name!=file or file.startswith(".") or
                Path(file).suffix.lower() not in (".md",".txt",".csv")):
            raise ValueError("선택 폴더 바로 아래의 md, txt, csv 파일명만 지정하세요. 온라인 전용 문서는 별도 확인하세요.")
        key=provider+"-"+digest(str(top/file).encode())[:16]
        row=dict(provider=provider,folder=str(top),file=file,identity=[info.st_dev,info.st_ino],mounted=mounted)
        if key in items and items[key].get("identity")!=row["identity"]:
            raise ValueError("기존 폴더와 다릅니다. 기존 항목부터 해제하세요.")
        destination(key)
        items.setdefault(key,row)
        print(key,"선택 등록",flush=True)
    guided.write_json(manifest(),items)


def detach(key):
    items=selected()
    if key not in items:
        raise ValueError("연결 번호를 확인하세요.")
    dest=destination(key)
    if dest.exists():
        if digest(dest.read_bytes())!=items[key].get("hash"):
            raise ValueError("직접 수정한 사본이 있어 보존합니다. 담당자 확인이 필요합니다.")
        archive=ROOT/".drive-history"
        if archive.resolve()!=archive:
            raise ValueError("보관 경로를 확인하세요.")
        archive.mkdir(mode=0o700,exist_ok=True)
        dest.rename(archive/(key+"-"+str(os.stat(dest).st_ino)+"-"+os.urandom(6).hex()+".md"))
    del items[key]
    guided.write_json(manifest(),items)
    print(key,"연결 해제 · 원본 유지")


def sync():
    items=selected()
    if not items:
        raise ValueError("지정된 동기화 파일이 없습니다.")
    failures=[]
    changed=False
    for key,row in items.items():
        try:
            data=source(row)
            dest=destination(key)
            if dest.exists() and digest(dest.read_bytes())!=row.get("hash"):
                raise ValueError("직접 수정한 사본은 유지합니다.")
            if dest.exists() and digest(data)==row.get("hash"):
                print(key,"변경 없음")
                continue
            with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as out:
                out.write(data)
            guided.replace(out.name,dest)
            row.update(hash=digest(data),checked=guided.timestamp())
            guided.write_json(manifest(),items)
            changed=True
            print(key,"연결 확인")
        except (OSError,ValueError) as exc:
            print(key,"자료 대기",type(exc).__name__)
            failures.append(key)
    return changed,failures


def run(args):
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["list","bind","sync","detach"])
    parser.add_argument("provider",nargs="?")
    parser.add_argument("--folder")
    parser.add_argument("--file",action="append")
    parser.add_argument("--approved",action="store_true")
    parser.add_argument("--mounted",action="store_true")
    opts=parser.parse_args(args)
    if opts.action=="list":
        for provider,folder in roots():
            print(provider,"동기화 폴더 발견")
        for key,row in selected().items():
            print(key,row["provider"],row["file"],row.get("checked","확인 대기"))
        return None
    if opts.action=="bind":
        if not (opts.approved and opts.provider in PROVIDERS and opts.folder and opts.file):
            sys.exit("회사와 파일별 읽기 및 로컬 사본 저장 허가를 확인하세요.")
        bind(opts.provider,opts.folder,opts.file,opts.mounted)
    if opts.action=="detach":
        if not opts.approved:
            sys.exit("연결 해제와 로컬 사본 보관을 먼저 확인하세요.")
        detach(opts.provider)
        return True,[]
    return sync()
