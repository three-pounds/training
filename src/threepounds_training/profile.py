import os
import tempfile
from pathlib import Path

from pydantic import BaseModel

DEFAULT_PATH = "~/.config/three-pounds/profile.md"
EQUIPMENT_HEADING = "## Equipment"


class Profile(BaseModel):
    exists: bool
    path: str
    equipment: list[str]
    text: str


def profile_path() -> Path:
    return Path(os.environ.get("THREEPOUNDS_PROFILE", DEFAULT_PATH)).expanduser()


def parse_equipment(text: str) -> list[str]:
    equipment: list[str] = []
    inside = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            inside = stripped == EQUIPMENT_HEADING
        elif inside and stripped.startswith("- "):
            name = stripped[2:].strip()
            if name:
                equipment.append(name)
    return equipment


def read(path: Path) -> Profile:
    if not path.exists():
        return Profile(exists=False, path=str(path), equipment=[], text="")
    text = path.read_text()
    return Profile(exists=True, path=str(path), equipment=parse_equipment(text), text=text)


def save(path: Path, text: str) -> Profile:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".profile-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return read(path)
