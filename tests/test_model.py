import importlib.util, math, pathlib, sys
from datetime import datetime, timedelta, timezone

path = pathlib.Path(__file__).parents[1] / "custom_components/thermmind/model.py"
spec = importlib.util.spec_from_file_location("model", path)
m = importlib.util.module_from_spec(spec)
sys.modules["model"] = m
spec.loader.exec_module(m)


def test_setback_recovery_with_stepped_sensor():
    """15.5 overnight, 21 at 07:00, sensor in 0.1 steps: must arrive on time."""
    p, learner, latch = m.RoomParams(), m.RunLearner(), m.StartLatch()
    now = datetime(2026, 1, 1, 17, tzinfo=timezone.utc)
    temp, setpoint, on, results = 21.0, 21.0, False, []
    for i in range(5 * 1440):
        now += timedelta(minutes=1)
        if (now.hour, now.minute) == (22, 0):
            setpoint = 15.5
        if (now.hour, now.minute) == (8, 30):
            setpoint = 21.0
        on = True if temp < setpoint - 0.3 else False if temp > setpoint + 0.2 else on
        temp += ((3.0 if on else 0) - 0.03 * (temp + 5)) / 60
        room, action = round(temp, 1), "heating" if on else "idle"
        learner.add(p, m.RoomSample(i * 60.0, room, -5.0, action))
        end = now.replace(hour=7, minute=0)
        if end <= now:
            end += timedelta(days=1)
        res = m.plan(p, room, -5.0, action, 21.0, end, now)
        start, status = latch.update(res, action, room, 21.0, setpoint, now)
        if status == "too_late" or (start and now >= start):
            setpoint = 21.0
        if (now.hour, now.minute) == (7, 0):
            results.append(room)
    assert all(abs(t - 21.0) <= 0.4 for t in results[1:]), results
    assert math.isclose(p.b_heat, 3.0, rel_tol=0.1)


def test_start_time_only_below_target():
    now = datetime(2026, 12, 22, 22, tzinfo=timezone.utc)
    end = now + timedelta(hours=9)
    for warm in (21.0, 21.5):
        out = m.plan(m.RoomParams(), warm, -5.0, "idle", 21.0, end, now)
        assert out["recommended_start"] is None
        assert out["start_status"] == "at_target"
    out = m.plan(m.RoomParams(), 20.8, -5.0, "idle", 21.0, end, now)
    assert now < out["recommended_start"] < end


def test_suggested_setpoint():
    rooms = [("bed", 21.0, -1.2, 20), ("office", 21.0, 0.5, 20), ("new", 21.0, -5, 1)]
    assert m.suggest_setpoint(rooms, 2.0, 24.0) == (22.5, "bed")
    assert m.suggest_setpoint([("cold", 21.0, -6.0, 20)], 2.0, 24.0)[0] == 23.0
    assert m.suggest_setpoint([("new", 21.0, 0, 0)], 2.0, 24.0) == (None, None)


def test_start_latch():
    now = datetime(2026, 12, 22, 22, tzinfo=timezone.utc)
    minute = timedelta(minutes=1)
    latch = m.StartLatch()

    def step(i, start_in, setpoint, action="idle", temp=19.0):
        t = now + i * minute
        res = {"recommended_start": t + start_in * minute, "start_status": "ok",
               "mins_to_target": 540 - i if i < 1000 else 500}
        return latch.update(res, action, temp, 21.0, setpoint, t)

    assert step(0, 300, 21.0) == (None, "no_setback")   # daytime
    first, status = step(1, 300, 15.5)
    assert status == "ok"
    assert step(100, 999, 15.5, "heating") == (first, "ok")  # holding 15.5
    held, status = step(300, 0, 15.5, "heating")        # time arrives anyway
    assert status == "started"
    assert step(305, 90, 15.5) == (held, "started")     # no recalculation
    assert step(306, 90, 21.0, "heating") == (None, "no_setback")
    assert step(1400, 400, 15.5)[1] == "ok"             # next setback


def test_prediction_holds_setpoint():
    p = m.RoomParams(a_pool=0.04)
    assert m.predict_with_thermostat(p, 19.7, 0.0, 19.0, 0.0, 9) == 19.0
    assert m.predict_with_thermostat(p, 18.3, 0.4, 18.5, 0.0, 20) == 18.5


def test_one_start_per_setback():
    now = datetime(2026, 12, 30, 22, tzinfo=timezone.utc)
    latch = m.StartLatch()

    def step(hours, mins_to_target, setpoint=15.5):
        t = now + timedelta(hours=hours)
        res = {"recommended_start": t + timedelta(hours=3), "start_status": "ok",
               "mins_to_target": mins_to_target}
        return latch.update(res, "idle", 17.0, 18.5, setpoint, t)

    assert step(0, 540)[1] == "ok"
    assert step(9.1, 1430) == (None, "waiting_for_setback")
    assert step(10, 1380, 18.5)[1] == "no_setback"
    assert step(24, 540)[1] == "ok"


if __name__ == "__main__":
    test_setback_recovery_with_stepped_sensor()
    test_start_time_only_below_target()
    test_suggested_setpoint()
    test_prediction_holds_setpoint()
    test_one_start_per_setback()
    test_start_latch()
    print("tests passed")
