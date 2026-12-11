import json
import os
import stat
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from ginus.paths import ConfigDirectoryError, user_config_dir


class CredentialStoreError(Exception):
    pass


def credentials_path() -> Path:
    override = os.environ.get("GINUS_CREDENTIALS_FILE")
    if override is not None:
        path = Path(override)
        if not path.is_absolute():
            raise CredentialStoreError("credential_store_unavailable")
        return path
    try:
        return user_config_dir() / "credentials.json"
    except ConfigDirectoryError as error:
        raise CredentialStoreError("credential_store_unavailable") from error


_thread_lock = threading.RLock()


class CredentialStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def locked(self):
        try:
            with _thread_lock:
                directory = self.path.parent
                directory.mkdir(parents=True, exist_ok=True, mode=0o700)
                self._check_directory(directory)
                lock_path = directory / (self.path.name + ".lock")
                if lock_path.is_symlink():
                    raise CredentialStoreError("credential_store_permissions")
                flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
                fd = os.open(lock_path, flags, 0o600)
                try:
                    self._check_file(fd)
                    if os.name == "nt":
                        import msvcrt

                        if os.fstat(fd).st_size == 0:
                            os.write(fd, b"\0")
                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(fd, fcntl.LOCK_EX)
                    yield self
                finally:
                    os.close(fd)
        except CredentialStoreError:
            raise
        except PermissionError as error:
            raise CredentialStoreError("credential_store_permissions") from error
        except OSError as error:
            raise CredentialStoreError("credential_store_unavailable") from error

    @staticmethod
    def _check_directory(path: Path):
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise CredentialStoreError("credential_store_permissions")
        if os.name != "nt":
            if info.st_uid != os.geteuid():
                raise CredentialStoreError("credential_store_permissions")
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                current = os.fstat(fd)
                if current.st_uid != os.geteuid() or (
                    current.st_dev,
                    current.st_ino,
                ) != (
                    info.st_dev,
                    info.st_ino,
                ):
                    raise CredentialStoreError("credential_store_permissions")
                if stat.S_IMODE(current.st_mode) != 0o700:
                    os.fchmod(fd, 0o700)
            finally:
                os.close(fd)

    @staticmethod
    def _check_file(fd: int):
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise CredentialStoreError("credential_store_permissions")
        if os.name != "nt":
            if info.st_uid != os.geteuid():
                raise CredentialStoreError("credential_store_permissions")
            if stat.S_IMODE(info.st_mode) != 0o600:
                os.fchmod(fd, 0o600)

    def read(self) -> dict:
        if self.path.is_symlink():
            raise CredentialStoreError("credential_store_permissions")
        try:
            fd = os.open(self.path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        except FileNotFoundError:
            return {"providers": {}}
        try:
            self._check_file(fd)
            with os.fdopen(fd, encoding="utf-8") as stream:
                fd = -1
                data = json.load(stream)
        except (ValueError, UnicodeError) as error:
            raise CredentialStoreError("credential_store_corrupt") from error
        finally:
            if fd != -1:
                os.close(fd)
        if not isinstance(data, dict) or not isinstance(data.get("providers"), dict):
            raise CredentialStoreError("credential_store_corrupt")
        if any(
            not isinstance(name, str)
            or not name
            or name != name.strip()
            or not isinstance(key, str)
            for name, key in data["providers"].items()
        ):
            raise CredentialStoreError("credential_store_corrupt")
        return data

    def write(self, data: dict):
        fd, temporary = tempfile.mkstemp(prefix=".credentials-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            if os.name != "nt":
                directory_fd = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
