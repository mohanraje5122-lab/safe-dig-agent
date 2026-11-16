"""File access for local paths and credentialed network shares behind one interface."""
from __future__ import annotations

import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

CHUNK = 1024 * 1024


@dataclass
class RemoteFile:
    name: str
    size: int
    modified: float


class FileSource(ABC):
    @abstractmethod
    def list_files(self) -> list[RemoteFile]: ...
    @abstractmethod
    def download(self, name: str, target: Path) -> None: ...
    @abstractmethod
    def upload(self, source: Path, name: str, subdir: str | None = None) -> str: ...
    @abstractmethod
    def move(self, name: str, subdir: str) -> None: ...


class LocalFileSource(FileSource):
    def __init__(self, root: str):
        self.root = Path(root)

    def list_files(self) -> list[RemoteFile]:
        if not self.root.is_dir():
            raise FileNotFoundError(f"Folder not found: {self.root}")
        return [RemoteFile(p.name, p.stat().st_size, p.stat().st_mtime) for p in self.root.iterdir() if p.is_file()]

    def download(self, name: str, target: Path) -> None:
        shutil.copyfile(self.root / name, target)

    def upload(self, source: Path, name: str, subdir: str | None = None) -> str:
        directory = self.root / subdir if subdir else self.root
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / name
        shutil.copyfile(source, destination)
        return str(destination)

    def move(self, name: str, subdir: str) -> None:
        directory = self.root / subdir
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / name
        if destination.exists():
            destination.unlink()
        (self.root / name).replace(destination)


class SmbFileSource(FileSource):
    """UNC path that needs its own username and password."""

    def __init__(self, root: str, username: str, password: str | None):
        import smbclient

        self._smb = smbclient
        self.root = root.rstrip("\\/")
        server = self.root.lstrip("\\/").replace("/", "\\").split("\\")[0]
        smbclient.register_session(server, username=username, password=password)

    def _join(self, *parts: str) -> str:
        return "\\".join([self.root, *parts])

    def list_files(self) -> list[RemoteFile]:
        files = []
        for entry in self._smb.scandir(self.root):
            if entry.is_file():
                info = entry.stat()
                files.append(RemoteFile(entry.name, info.st_size, info.st_mtime))
        return files

    def download(self, name: str, target: Path) -> None:
        with self._smb.open_file(self._join(name), mode="rb") as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK)

    def upload(self, source: Path, name: str, subdir: str | None = None) -> str:
        directory = self._join(subdir) if subdir else self.root
        self._smb.makedirs(directory, exist_ok=True)
        destination = directory + "\\" + name
        with open(source, "rb") as src, self._smb.open_file(destination, mode="wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK)
        return destination

    def move(self, name: str, subdir: str) -> None:
        directory = self._join(subdir)
        self._smb.makedirs(directory, exist_ok=True)
        self._smb.replace(self._join(name), directory + "\\" + name)


def open_source(root: str, username: str | None, password: str | None) -> FileSource:
    """Credentials select the network client. Without them the OS handles the path."""
    if username:
        return SmbFileSource(root, username, password)
    return LocalFileSource(root)
