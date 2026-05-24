import os
import shutil
from pathlib import Path

from core.logger import logger


SAFE_ROOTS = []


class FilesystemResult:
    def __init__(self, ok=True, message="", path="", error=""):
        self.ok = ok
        self.message = message
        self.path = path
        self.error = error

    def __repr__(self):
        return f"FilesystemResult(ok={self.ok}, message={self.message!r})"


class FilesystemAgent:
    def __init__(self, safe_roots=None):
        self._safe_roots = safe_roots or SAFE_ROOTS
        self._safe_roots = [Path(r).resolve() for r in self._safe_roots]

    def list_directory(self, path="."):
        try:
            p = Path(path).resolve()
            if not self._is_safe(p):
                return FilesystemResult(ok=False, error="Access denied: path outside safe roots")
            if not p.exists():
                return FilesystemResult(ok=False, error=f"Path not found: {p}")
            if not p.is_dir():
                return FilesystemResult(ok=False, error=f"Not a directory: {p}")

            entries = []
            for entry in sorted(p.iterdir()):
                suffix = "/" if entry.is_dir() else ""
                entries.append(f"{entry.name}{suffix}")
            return FilesystemResult(
                ok=True,
                message=f"Contents of {p}:\n" + "\n".join(entries),
                path=str(p),
            )
        except PermissionError:
            return FilesystemResult(ok=False, error="Permission denied")
        except Exception as e:
            return FilesystemResult(ok=False, error=str(e))

    def read_file(self, path):
        try:
            p = Path(path).resolve()
            if not self._is_safe(p):
                return FilesystemResult(ok=False, error="Access denied: path outside safe roots")
            if not p.exists():
                return FilesystemResult(ok=False, error=f"File not found: {p}")
            if not p.is_file():
                return FilesystemResult(ok=False, error=f"Not a file: {p}")

            size = p.stat().st_size
            if size > 1024 * 1024:
                return FilesystemResult(ok=False, error=f"File too large ({size // 1024} KB)")

            content = p.read_text(encoding="utf-8", errors="replace")
            return FilesystemResult(
                ok=True,
                message=f"Contents of {p.name}:\n{content[:2000]}",
                path=str(p),
            )
        except PermissionError:
            return FilesystemResult(ok=False, error="Permission denied")
        except Exception as e:
            return FilesystemResult(ok=False, error=str(e))

    def write_file(self, path, content):
        try:
            p = Path(path).resolve()
            if not self._is_safe(p):
                return FilesystemResult(ok=False, error="Access denied: path outside safe roots")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            logger.info(f"Wrote file: {p}")
            return FilesystemResult(ok=True, message=f"File saved: {p.name}", path=str(p))
        except PermissionError:
            return FilesystemResult(ok=False, error="Permission denied")
        except Exception as e:
            return FilesystemResult(ok=False, error=str(e))

    def create_folder(self, path):
        try:
            p = Path(path).resolve()
            if not self._is_safe(p):
                return FilesystemResult(ok=False, error="Access denied: path outside safe roots")
            p.mkdir(parents=True, exist_ok=True)
            logger.info(f"Created folder: {p}")
            return FilesystemResult(ok=True, message=f"Folder created: {p.name}", path=str(p))
        except PermissionError:
            return FilesystemResult(ok=False, error="Permission denied")
        except Exception as e:
            return FilesystemResult(ok=False, error=str(e))

    def delete(self, path):
        try:
            p = Path(path).resolve()
            if not self._is_safe(p):
                return FilesystemResult(ok=False, error="Access denied: path outside safe roots")
            if not p.exists():
                return FilesystemResult(ok=False, error=f"Not found: {p}")
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink()
            logger.info(f"Deleted: {p}")
            return FilesystemResult(ok=True, message=f"Deleted: {p.name}", path=str(p))
        except PermissionError:
            return FilesystemResult(ok=False, error="Permission denied")
        except Exception as e:
            return FilesystemResult(ok=False, error=str(e))

    def search_files(self, pattern, root="."):
        try:
            p = Path(root).resolve()
            if not self._is_safe(p):
                return FilesystemResult(ok=False, error="Access denied: path outside safe roots")
            matches = list(p.rglob(pattern))
            if not matches:
                return FilesystemResult(ok=True, message=f"No files matching '{pattern}' found in {p.name}")
            result = [str(m.relative_to(p)) for m in matches[:50]]
            return FilesystemResult(
                ok=True,
                message=f"Found {len(matches)} file(s) matching '{pattern}':\n" + "\n".join(result),
            )
        except PermissionError:
            return FilesystemResult(ok=False, error="Permission denied")
        except Exception as e:
            return FilesystemResult(ok=False, error=str(e))

    def file_info(self, path):
        try:
            p = Path(path).resolve()
            if not self._is_safe(p):
                return FilesystemResult(ok=False, error="Access denied: path outside safe roots")
            if not p.exists():
                return FilesystemResult(ok=False, error=f"Not found: {p}")
            stat = p.stat()
            kind = "directory" if p.is_dir() else "file"
            size = stat.st_size
            size_str = f"{size} bytes"
            if size > 1024:
                size_str = f"{size / 1024:.1f} KB"
            if size > 1024 * 1024:
                size_str = f"{size / (1024 * 1024):.1f} MB"
            return FilesystemResult(
                ok=True,
                message=f"{p.name} ({kind}, {size_str}, modified {stat.st_mtime})",
                path=str(p),
            )
        except PermissionError:
            return FilesystemResult(ok=False, error="Permission denied")
        except Exception as e:
            return FilesystemResult(ok=False, error=str(e))

    def _is_safe(self, resolved_path):
        if not self._safe_roots:
            return True
        for root in self._safe_roots:
            try:
                resolved_path.relative_to(root)
                return True
            except ValueError:
                continue
        return False
