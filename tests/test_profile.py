import stat

import pytest
from mcp.client.client import Client

from threepounds_training.server import build_server

PROFILE = """# Training profile

Prefers machines for legs. Swims on separate days.

## Equipment

- Barbell
- Dumbbell
-   Gym mat

## Conditions

Left shoulder: no overhead pressing above shoulder height.
"""


@pytest.fixture
def profile_path(tmp_path, monkeypatch):
    path = tmp_path / "three-pounds" / "profile.md"
    monkeypatch.setenv("THREEPOUNDS_PROFILE", str(path))
    return path


async def call(name, args):
    async with Client(build_server()) as client:
        result = await client.call_tool(name, args)
    return result.structured_content


@pytest.mark.anyio
async def test_read_profile_without_a_file_says_it_does_not_exist(profile_path):
    out = await call("read_profile", {})
    assert out == {"exists": False, "path": str(profile_path), "equipment": [], "text": ""}


@pytest.mark.anyio
async def test_read_profile_lists_the_equipment_section_and_keeps_the_text(profile_path):
    profile_path.parent.mkdir()
    profile_path.write_text(PROFILE)
    out = await call("read_profile", {})
    assert out["exists"] is True
    assert out["equipment"] == ["Barbell", "Dumbbell", "Gym mat"]
    assert out["text"] == PROFILE


@pytest.mark.anyio
async def test_save_profile_writes_a_private_file_and_returns_what_it_reads(profile_path):
    out = await call("save_profile", {"text": PROFILE})
    assert profile_path.read_text() == PROFILE
    assert stat.S_IMODE(profile_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(profile_path.parent.stat().st_mode) == 0o700
    assert out == await call("read_profile", {})
    assert out["equipment"] == ["Barbell", "Dumbbell", "Gym mat"]


@pytest.mark.anyio
async def test_save_profile_replaces_the_whole_file_and_leaves_no_temp_file(profile_path):
    await call("save_profile", {"text": PROFILE})
    await call("save_profile", {"text": "No equipment yet.\n"})
    assert profile_path.read_text() == "No equipment yet.\n"
    assert [p.name for p in profile_path.parent.iterdir()] == ["profile.md"]
    assert (await call("read_profile", {}))["equipment"] == []
