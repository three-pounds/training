from pydantic import BaseModel


class OffProgram(BaseModel):
    exercise_ids: list[int]


def off_program(planned: list[int], logged: list[int]) -> OffProgram:
    planned_set = set(planned)
    return OffProgram(exercise_ids=[e for e in dict.fromkeys(logged) if e not in planned_set])
