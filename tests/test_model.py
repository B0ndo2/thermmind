import importlib.util, math, pathlib, sys
from datetime import datetime, timedelta, timezone

path = pathlib.Path(__file__).parents[1] / "custom_components/thermmind/model.py"
spec = importlib.util.spec_from_file_location("model", path)
m = importlib.util.module_from_spec(spec)
sys.modules["model"] = m
spec.loader.exec_module(m)


def test_learns_known_room():
    p, prev, temp, on = m.RoomParams(), None, 20.0, False
    for i in range(14 * 1440):
        temp += ((4.0 if on else 0) - 0.03 * (temp + 5)) / 60
        on = True if temp < 19.7 else False if temp > 20.3 else on
        cur = m.RoomSample(i * 60.0, temp, -5.0, "heating" if on else "idle")
        if prev is None or prev.action != cur.action:
            prev = cur
        elif m.learn(p, prev, cur, 0.05):
            prev = cur
    assert math.isclose(p.a_pool, 0.03, rel_tol=0.05)
    assert math.isclose(p.b_heat, 4.0, rel_tol=0.05)


def test_start_time_for_warm_room():
    now = datetime(2026, 12, 22, 22, tzinfo=timezone.utc)
    out = m.plan(m.RoomParams(), 21.5, -5.0, "idle", 21.0,
                 now + timedelta(hours=9), now)
    assert out["start_status"] == "ok"
    assert 7.5 < (out["recommended_start"] - now).total_seconds() / 3600 < 7.9


if __name__ == "__main__":
    test_learns_known_room()
    test_start_time_for_warm_room()
    print("tests passed")
