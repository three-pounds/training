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
    for step in ("design_gate", "validate_program", "scripts/write_program.py", "--apply"):
        assert step in text
    assert "does not write to wger" not in text
    assert "never call the wger tools that create or change routines" in text.lower()


@pytest.mark.anyio
async def test_the_interview_records_equipment_with_wger_names():
    async with Client(build_server()) as client:
        result = await client.get_prompt("nuevo-programa")
    text = " ".join(result.messages[0].content.text.split())
    assert "exact equipment names wger uses" in text
