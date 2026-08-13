from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RuntimePaths:
    root: Path
    repos: Path
    incidents: Path
    tmp: Path

    @classmethod
    def from_root(cls, runtime_root: Path) -> "RuntimePaths":
        root = runtime_root.resolve()
        return cls(
            root=root,
            repos=root / "repos",
            incidents=root / "incidents",
            tmp=root / "tmp",
        )

    @property
    def required_directories(self) -> tuple[Path, Path, Path, Path]:
        return (self.root, self.repos, self.incidents, self.tmp)

    def ensure_directories(self) -> None:
        for directory in self.required_directories:
            directory.mkdir(parents=True, exist_ok=True)


def get_runtime_paths(runtime_root: Path) -> RuntimePaths:
    return RuntimePaths.from_root(runtime_root)
