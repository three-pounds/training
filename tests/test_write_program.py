import importlib.util
import json
import sys
from pathlib import Path

from threepounds_training.basis import BasisEntry
from threepounds_training.program import design_gate

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location("write_program", SCRIPTS / "write_program.py")
wp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wp)

BASIS = [{"name": "goal", "value": "hypertrophy"}]
FACTS = {
    1: {"equipment": ["Barbell"], "muscles": ["Chest"], "muscles_secondary": ["Triceps"]},
    2: {"equipment": ["Cable machine"], "muscles": ["Lats"], "muscles_secondary": []},
}
PROGRESSION = {"operation": "+", "step": "abs", "value": 5, "requirements": ["repetitions"]}


def exercise(exercise_id, **over):
    base = {
        "exercise_id": exercise_id,
        "sets": 3,
        "rep_low": 8,
        "rep_high": 12,
        "rir": 2,
        "rest_s": 90,
        "load": 100,
        "unit": "lb",
        "progression": PROGRESSION,
    }
    return {**base, **over}


def payload(**over):
    token = design_gate([BasisEntry(**e) for e in BASIS]).token
    program = {
        "name": "Bloque 1",
        "basis": BASIS,
        "design_gate": token,
        "days": [
            {"name": "Jue · B", "weekday": 4, "blocks": [{"exercises": [exercise(2)]}]},
            {"name": "Mar", "weekday": 2, "is_rest": True},
            {
                "name": "Lun · A",
                "weekday": 1,
                "blocks": [
                    {"exercises": [exercise(1)]},
                    {"exercises": [exercise(1, sets=2), exercise(2, sets=2)]},
                ],
            },
        ],
        "deload": {"every_weeks": 6, "type": "intensity"},
    }
    program.update(over)
    return {
        "program": program,
        "base": {
            "experience": "intermediate",
            "equipment": ["Barbell", "Cable machine"],
            "resistance_days_per_week": 2,
            "minutes_per_session": 60,
            "goal": "hypertrophy",
            "unit": "lb",
            "in_caloric_deficit": False,
            "last_session_date": "2026-11-28",
        },
        "screening": {"leaf": "cleared", "on": "2026-06-01"},
        "today": "2026-12-02",
    }


class FakeWger:
    def __init__(self):
        self.calls = []

    def __call__(self, path, body):
        self.calls.append((path, body))
        return {"id": len(self.calls)}


def test_a_program_the_engine_refuses_is_not_written():
    wger = FakeWger()
    code, report = wp.run(payload(name="x" * 26), FACTS, post=wger)
    assert code == 1
    assert [v["rule"] for v in report["violations"]] == ["H7"]
    assert wger.calls == []


def test_a_dry_run_writes_nothing_and_reports_the_plan():
    code, report = wp.run(payload(), FACTS, post=None)
    assert code == 0
    assert report["routine"]["start"] == "2026-12-07"
    assert report["routine"]["end"] == "2027-03-01"
    assert report["days"] == 7
    assert report["entries"] == 4


def test_the_week_has_seven_days_from_monday_with_rest_where_nothing_trains():
    plan = wp.plan_routine(wp.parse(payload()), start=wp.next_monday("2026-12-02"), weeks=12)
    names = [(d["body"]["order"], d["body"]["name"], d["body"]["is_rest"]) for d in plan["days"]]
    assert names == [
        (1, "Lun · A", False),
        (2, "Mar", True),
        (3, "Descanso", True),
        (4, "Jue · B", False),
        (5, "Descanso", True),
        (6, "Descanso", True),
        (7, "Descanso", True),
    ]


def test_each_exercise_gets_its_configs_and_its_gated_progression():
    plan = wp.plan_routine(wp.parse(payload()), start=wp.next_monday("2026-12-02"), weeks=12)
    entry = plan["days"][0]["slots"][0]["entries"][0]
    assert entry["body"] == {"exercise": 1, "order": 1, "weight_unit": 2, "repetition_unit": 1}
    configs = {(path, body["iteration"]): body for path, body in entry["configs"]}
    assert configs[("sets-config/", 1)]["value"] == 3
    assert configs[("repetitions-config/", 1)]["value"] == 8
    assert configs[("max-repetitions-config/", 1)]["value"] == 12
    assert configs[("rir-config/", 1)]["value"] == 2
    assert configs[("rest-config/", 1)]["value"] == 90
    assert configs[("weight-config/", 1)] == {
        "iteration": 1,
        "value": 100,
        "operation": "r",
        "step": "na",
        "repeat": False,
        "requirements": None,
    }
    assert configs[("weight-config/", 2)] == {
        "iteration": 2,
        "value": 5,
        "operation": "+",
        "step": "abs",
        "repeat": True,
        "requirements": {"rules": ["repetitions"], "all_sets": True},
    }


def test_a_superset_is_one_slot_with_its_exercises_in_order():
    plan = wp.plan_routine(wp.parse(payload()), start=wp.next_monday("2026-12-02"), weeks=12)
    slot = plan["days"][0]["slots"][1]
    assert slot["body"] == {"order": 2}
    assert [e["body"]["exercise"] for e in slot["entries"]] == [1, 2]
    assert [e["body"]["order"] for e in slot["entries"]] == [1, 2]


def test_applying_wires_each_created_id_into_the_next_request():
    wger = FakeWger()
    code, report = wp.run(payload(), FACTS, post=wger)
    assert code == 0
    paths = [p for p, _ in wger.calls]
    assert paths[0] == "routine/"
    routine_id = 1
    days = [(p, b) for p, b in wger.calls if p == "day/"]
    assert len(days) == 7 and all(b["routine"] == routine_id for _, b in days)
    first_slot_index = paths.index("slot/")
    assert wger.calls[first_slot_index][1]["day"] == paths.index("day/") + 1
    entry_index = paths.index("slot-entry/")
    assert wger.calls[entry_index][1]["slot"] == first_slot_index + 1
    assert wger.calls[entry_index + 1][1]["slot_entry"] == entry_index + 1
    assert report["routine_id"] == routine_id


def test_an_equal_rep_range_and_no_rir_or_load_skip_those_configs():
    days = [
        {"name": "Lun", "weekday": 1, "blocks": [{"exercises": [exercise(1)]}]},
        {
            "name": "Jue",
            "weekday": 4,
            "blocks": [{"exercises": [exercise(2, rep_low=10, rep_high=10, rir=None, load=None)]}],
        },
    ]
    plan = wp.plan_routine(
        wp.parse(payload(days=days)), start=wp.next_monday("2026-12-02"), weeks=12
    )
    entry = plan["days"][3]["slots"][0]["entries"][0]
    paths = [p for p, _ in entry["configs"]]
    assert "max-repetitions-config/" not in paths
    assert "rir-config/" not in paths
    assert "weight-config/" not in [p for p, b in entry["configs"] if b["iteration"] == 1]


def test_wger_exercise_info_becomes_facts():
    info = {
        "equipment": [{"name": "Barbell"}],
        "muscles": [{"name": "Pectoralis major", "name_en": "Chest"}],
        "muscles_secondary": [{"name": "Triceps brachii", "name_en": ""}],
    }
    assert wp.facts_from_info(info) == {
        "equipment": ["Barbell"],
        "muscles": ["Chest"],
        "muscles_secondary": ["Triceps brachii"],
    }


def test_a_rest_day_on_a_training_weekday_is_refused_not_dropped():
    days = payload()["program"]["days"] + [{"name": "Lun", "weekday": 1, "is_rest": True}]
    wger = FakeWger()
    code, report = wp.run(payload(days=days), FACTS, post=wger)
    assert code == 1
    assert [v["rule"] for v in report["violations"]] == ["H6"]
    assert wger.calls == []


class FailingWger(FakeWger):
    def __init__(self, fail_at):
        super().__init__()
        self.fail_at = fail_at
        self.deleted = []

    def __call__(self, path, body):
        if len(self.calls) + 1 == self.fail_at:
            raise RuntimeError("wger went away")
        return super().__call__(path, body)

    def delete(self, path):
        self.deleted.append(path)


def test_a_write_that_fails_halfway_deletes_the_partial_routine():
    wger = FailingWger(fail_at=5)
    try:
        wp.run(payload(), FACTS, post=wger, delete=wger.delete)
    except RuntimeError:
        pass
    else:
        raise AssertionError("the failure was swallowed")
    assert wger.deleted == ["routine/1/"]


def run_main(tmp_path, monkeypatch, *extra, base="https://wger.example"):
    program = tmp_path / "program.json"
    program.write_text(json.dumps(payload()), encoding="utf-8")
    env = tmp_path / "account.env"
    env.write_text(f"WGER_BASE_URL={base}\nWGER_API_KEY=k\n", encoding="utf-8")
    writes = []

    def fake_request(base, key, method, path, body=None):
        if method == "GET" and path == "userprofile/":
            return {"username": "athlete"}
        if method == "GET":
            facts = FACTS[int(path.split("/")[1])]
            return {
                "equipment": [{"name": n} for n in facts["equipment"]],
                "muscles": [{"name": n, "name_en": n} for n in facts["muscles"]],
                "muscles_secondary": [
                    {"name": n, "name_en": n} for n in facts["muscles_secondary"]
                ],
            }
        writes.append((method, path))
        return {"id": len(writes)}

    monkeypatch.setattr(wp, "request", fake_request)
    return wp.main(["--program", str(program), "--env", str(env), *extra]), writes


def test_the_dry_run_names_the_account_it_would_write_to(tmp_path, monkeypatch, capsys):
    code, writes = run_main(tmp_path, monkeypatch)
    assert code == 0
    assert writes == []
    assert "Target: athlete@wger.example" in capsys.readouterr().out


def test_apply_without_a_target_writes_nothing(tmp_path, monkeypatch, capsys):
    code, writes = run_main(tmp_path, monkeypatch, "--apply")
    assert code == 2
    assert writes == []
    assert "--target athlete@wger.example" in capsys.readouterr().out


def test_apply_to_another_account_writes_nothing(tmp_path, monkeypatch, capsys):
    code, writes = run_main(tmp_path, monkeypatch, "--apply", "--target", "admin@localhost")
    assert code == 2
    assert writes == []
    assert "admin@localhost" in capsys.readouterr().out


def test_apply_to_the_confirmed_account_writes(tmp_path, monkeypatch):
    code, writes = run_main(tmp_path, monkeypatch, "--apply", "--target", "athlete@wger.example")
    assert code == 0
    assert ("POST", "routine/") in writes


def test_the_target_keeps_the_port_so_two_local_instances_differ(tmp_path, monkeypatch, capsys):
    code, writes = run_main(
        tmp_path,
        monkeypatch,
        "--apply",
        "--target",
        "athlete@127.0.0.1",
        base="http://127.0.0.1:8081",
    )
    assert code == 2
    assert writes == []
    assert "Target: athlete@127.0.0.1:8081" in capsys.readouterr().out
