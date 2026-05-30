import shutil
from pathlib import Path

from core.logger import logger


EXCLUDES = {
    "Crashpad",
    "Crash Reports",
    "ShaderCache",
    "GrShaderCache",
    "GraphiteDawnCache",
    "cache",
    "Code Cache",
    "GPUCache",
    "DawnCache",
    "databases",
    "blob_storage",
    "File System",
    "Session Storage",
    "Sync Data",
    "data_reduction_proxy_leveldb",
    "Platform Notifications",
    "component_crx_cache",
    "optimization_guide_hint_cache_store",
    "widevinecdm",
    "Crowd Deny",
    "SafetyTips",
}


class ProfileManager:
    def __init__(self, source_root: str, source_profile: str, dest_root: str):
        self._source_root = Path(source_root)
        self._source_profile = self._source_root / source_profile
        self._dest_root = Path(dest_root)
        self._dest_profile = self._dest_root / "Default"

    @property
    def exists(self) -> bool:
        return self._dest_profile.is_dir()

    def ensure(self) -> bool:
        if self.exists:
            logger.info(f"ATLAS Chrome profile already exists at {self._dest_root}")
            return False

        logger.info(f"Copying Chrome profile once from {self._source_profile} to {self._dest_profile}")
        self._dest_root.mkdir(parents=True, exist_ok=True)

        local_state_src = self._source_root / "Local State"
        if local_state_src.is_file():
            shutil.copy2(str(local_state_src), str(self._dest_root / "Local State"))
            logger.info("Copied Local State")

        shutil.copytree(
            str(self._source_profile),
            str(self._dest_profile),
            dirs_exist_ok=True,
            ignore=lambda dir, names: {n for n in names if n in EXCLUDES},
        )
        logger.info(f"Profile copy complete: {self._dest_profile}")
        return True

    def remove(self):
        if self._dest_root.exists():
            shutil.rmtree(str(self._dest_root))
            logger.info(f"Removed ATLAS Chrome profile at {self._dest_root}")

    @property
    def user_data_dir(self) -> str:
        return str(self._dest_root)
