import pytest
from mcp.client.client import Client

from threepounds_training.server import build_server


async def off_program(planned, logged):
    async with Client(build_server()) as client:
        result = await client.call_tool(
            "off_program_exercises",
            {"planned_exercise_ids": planned, "logged_exercise_ids": logged},
        )
    return result.structured_content["exercise_ids"]


@pytest.mark.anyio
async def test_lists_logged_exercises_the_day_does_not_plan_once_in_log_order():
    assert await off_program([538, 1414, 222], [538, 1950, 538, 77, 1950, 222]) == [1950, 77]


@pytest.mark.anyio
async def test_a_day_logged_as_planned_has_nothing_off_program():
    assert await off_program([538, 1414], [1414, 538, 538]) == []


@pytest.mark.anyio
async def test_on_a_rest_day_everything_logged_is_off_program():
    assert await off_program([], [538, 538, 77]) == [538, 77]
