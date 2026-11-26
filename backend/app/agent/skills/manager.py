"""按需加载 Skill，并以内容摘要保存不可变版本快照。"""
import hashlib
import os
from pathlib import Path
import re
import tempfile
from collections import OrderedDict
from threading import RLock

from app.agent.skills.registry import SkillsRegistry

_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


class SkillManager:
    def __init__(self, skills_dir: Path, snapshot_dir: Path, registry: SkillsRegistry):
        self.skills_dir = Path(skills_dir).resolve()
        self.snapshot_dir = Path(snapshot_dir).resolve()
        self.registry = registry
        self._cache: OrderedDict[str, str] = OrderedDict()
        self._lock = RLock()

    def load(self, name: str) -> str:
        if self.registry.get(name) is None:
            raise ValueError("Skill 未注册")
        path = self.skills_dir / name / "SKILL.md"
        if path.is_symlink() or path.parent.is_symlink() or not path.resolve().is_relative_to(self.skills_dir):
            raise ValueError("Skill 路径无效")
        content = path.read_bytes()
        if len(content) > 1024 * 1024:
            raise ValueError("Skill 文件过大")
        content.decode("utf-8")
        digest = hashlib.sha256(content).hexdigest()
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        target = self.snapshot_dir / digest
        if not target.exists():
            fd, tmp = tempfile.mkstemp(prefix=".skill-", dir=self.snapshot_dir)
            try:
                with os.fdopen(fd, "wb") as file:
                    file.write(content)
                try:
                    os.link(tmp, target)
                except FileExistsError:
                    pass
            finally:
                os.unlink(tmp)
        self.get(digest)
        return digest

    def get(self, digest: str) -> str:
        if not _DIGEST.fullmatch(digest):
            raise ValueError("Skill 版本标识无效")
        with self._lock:
            cached = self._cache.get(digest)
            if cached is not None:
                self._cache.move_to_end(digest)
                return cached
        path = self.snapshot_dir / digest
        if path.is_symlink():
            raise ValueError("Skill 快照路径无效")
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError("Skill 快照校验失败")
        decoded = content.decode("utf-8")
        with self._lock:
            self._cache[digest] = decoded
            self._cache.move_to_end(digest)
            while len(self._cache) > 32:
                self._cache.popitem(last=False)
        return decoded
