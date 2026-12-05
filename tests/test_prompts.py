import pytest
from mcp.client.client import Client

from threepounds_training.server import build_server

FLOWS = ["nuevo-programa", "revisar-semana"]


@pytest.mark.anyio
@pytest.mark.parametrize("flow", FLOWS)
async def test_every_flow_opens_with_the_medical_notice(flow):
    async with Client(build_server()) as client:
        result = await client.get_prompt(flow)
    first = result.messages[0].content.text
    assert first.lower().startswith("this is not medical advice")


@pytest.mark.anyio
async def test_a_new_program_is_gated_validated_and_written_only_by_the_script():
    async with Client(build_server()) as client:
        result = await client.get_prompt("nuevo-programa")
    text = result.messages[0].content.text
    for step in (
        "design_gate",
        "validate_program",
        "scripts/write_program.py",
        "--apply",
        "--target",
    ):
        assert step in text
    assert "does not write to wger" not in text
    assert "never call the wger tools that create or change routines" in text.lower()


@pytest.mark.anyio
async def test_the_interview_records_equipment_with_wger_names():
    async with Client(build_server()) as client:
        result = await client.get_prompt("nuevo-programa")
    text = " ".join(result.messages[0].content.text.split())
    assert "exact equipment names wger uses" in text


@pytest.mark.anyio
async def test_a_new_program_reads_the_profile_first_and_saves_only_with_consent():
    async with Client(build_server()) as client:
        result = await client.get_prompt("nuevo-programa")
    text = " ".join(result.messages[0].content.text.split())
    assert text.index("read_profile") < text.index("Interview.")
    assert "save_profile" in text
    assert "only if the user agrees" in text


@pytest.mark.anyio
async def test_the_weekly_review_flags_exercises_logged_off_program():
    async with Client(build_server()) as client:
        result = await client.get_prompt("revisar-semana")
    assert "off_program_exercises" in result.messages[0].content.text


@pytest.mark.anyio
async def test_instructions_ask_to_check_off_program_logs():
    async with Client(build_server()) as client:
        assert "off_program_exercises" in client.instructions


@pytest.mark.anyio
async def test_instructions_check_off_program_logs_when_reporting_a_day():
    async with Client(build_server()) as client:
        assert "report how a date's training went" in client.instructions
        assert "even when you can compare them yourself" in client.instructions


@pytest.mark.anyio
async def test_durable_changes_are_offered_for_saving_before_the_design_summary():
    async with Client(build_server()) as client:
        result = await client.get_prompt("nuevo-programa")
    text = " ".join(result.messages[0].content.text.split())
    step = text.index("Profile changes.")
    assert step < text.index("save_profile") < text.index("Design gate.")
    assert "Do not skip this step" in text
