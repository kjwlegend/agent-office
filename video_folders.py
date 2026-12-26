"""Choose a local destination in the OS, never from a path in an HTTP request."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading

from video_resolver import ResolveError

_MAC = """
on run argv
    set initialFolder to POSIX file (item 1 of argv) as alias
    try
        activate
        set dest to choose folder with prompt (item 2 of argv) default location initialFolder
        return POSIX path of dest
    on error number -128
        return ""
    end try
end run
"""
_TK = """
import sys, tkinter
from tkinter import filedialog
root = tkinter.Tk()
root.withdraw()
try:
    root.attributes('-topmost', True)
    path = filedialog.askdirectory(parent=root, initialdir=sys.argv[1], title=sys.argv[2], mustexist=True)
    sys.stdout.buffer.write((path or '').encode('utf-8'))
finally:
    root.destroy()
"""


def choose_directory(initial, english):
    title = "Choose where to save videos" if english else "选择视频保存目录"
    mac = sys.platform == "darwin"
    cmd = ["/usr/bin/osascript", "-e", _MAC] if mac else [sys.executable, "-I", "-c", _TK]
    try:
        output = subprocess.run([*cmd, str(initial), title], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                check=True, timeout=300).stdout.decode("utf-8")
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise ResolveError("picker") from exc
    if mac:
        output = output.removesuffix("\n")
    return Path(output) if output else None


def usable(folder):
    return (folder is not None and folder.is_absolute() and not folder.is_symlink()
            and folder.is_dir() and os.access(folder, os.W_OK | os.X_OK))


class VideoFolders:
    def __init__(self, file):
        self.file = file
        self.lock = threading.Lock()
        self.picker = threading.Lock()
        self.folder = None
        self.key = ""
        try:
            previous = Path(json.loads(file.read_text(encoding="utf-8"))["directory"])
            if usable(previous):
                self.folder = previous
                self.key = secrets.token_urlsafe(18)
        except (OSError, KeyError, ValueError, TypeError):
            pass

    def current(self):
        with self.lock:
            if not usable(self.folder):
                return None
            return {"path": str(self.folder), "id": self.key}

    def destination(self, key):
        with self.lock:
            if not key or key != self.key or not usable(self.folder):
                raise ResolveError("folder_changed")
            return self.folder

    def choose(self, english=False):
        if not self.picker.acquire(blocking=False):
            raise ResolveError("busy")
        try:
            initial = self.current()
            start = Path(initial["path"]) if initial else Path.home() / "Downloads"
            directory = choose_directory(start if start.is_dir() else Path.home(), english)
            if directory is None:
                return {"cancelled": True}
            if not usable(directory):
                raise ResolveError("disk")
            self.file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with tempfile.TemporaryDirectory(dir=self.file.parent) as temp:
                path = Path(temp) / "choice"
                path.write_text(json.dumps({"directory": str(directory)}), encoding="utf-8")
                path.chmod(0o600)
                path.replace(self.file)
            with self.lock:
                self.folder = directory
                self.key = secrets.token_urlsafe(18)
            return {"destination": self.current()}
        except OSError as exc:
            raise ResolveError("disk") from exc
        finally:
            self.picker.release()
