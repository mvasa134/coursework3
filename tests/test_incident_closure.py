import asyncio
from datetime import datetime

import pytest

from app.models.incident import Incident
from app.models.work_order import WorkOrder
from app.services import incident_flow as flow
from app.services.diagnostics import _verdict_judgeable
from app.services.fault_rules import FaultConfig, LuminaireInfo, Sample, is_resolved

T0 = datetime(2026, 12, 1, 20, 0, 0)


class _Scalars:
    def __init__(self, items):
        self.items = items

    def all(self):
        return list(self.items)


class _Res:
    def __init__(self, items):
        self.items = items

    def scalars(self):
        return _Scalars(self.items)

    def scalar_one_or_none(self):
        return self.items[0] if self.items else None

    def first(self):
        return None


class FakeAsyncDB:
    """Мінімальна AsyncSession: один наряд і його аварії (будь-який select повертає аварії наряду)."""

    def __init__(self, wo=None, incidents=()):
        self.wo, self.incidents = wo, list(incidents)

    async def execute(self, *_a, **_k):
        return _Res([i for i in self.incidents if self.wo is not None and i.work_order_id == self.wo.work_order_id])

    async def get(self, _model, key):
        return self.wo if self.wo is not None and key == self.wo.work_order_id else None

    async def flush(self):
        pass


class FakeSyncDB:
    def __init__(self, wo=None, incidents=()):
        self.wo, self.incidents = wo, list(incidents)

    def get(self, _model, key):
        return self.wo if self.wo is not None and key == self.wo.work_order_id else None

    def query(self, *_a):
        return self

    def filter(self, *_a):
        return self

    def all(self):
        return [i for i in self.incidents if self.wo is not None and i.work_order_id == self.wo.work_order_id]

    def flush(self):
        pass


def run(coro):
    return asyncio.run(coro)


def inc_(iid=1, status="in_progress", wo_id=7, lum=5):
    return Incident(incident_id=iid, luminaire_id=lum, incident_type="short_circuit", severity="critical",
                    status=status, work_order_id=wo_id)


def make(status="in_progress", wo_status="in_progress"):
    wo = WorkOrder(work_order_id=7, status=wo_status) if wo_status else None
    inc = inc_(status=status, wo_id=7 if wo else None)
    return inc, wo


def test_request_closure_moves_incident_and_work_order_to_verifying():
    inc, wo = make()
    run(flow.request_closure(FakeAsyncDB(wo, [inc]), inc, user_id=3, note="Замінено драйвер"))
    assert inc.status == "verifying" and wo.status == "verifying"
    assert inc.closure_requested_by == 3 and inc.closure_requested_at is not None
    assert inc.resolved_at is None and wo.closed_at is None
    assert wo.resolution_note == "Замінено драйвер"


@pytest.mark.parametrize("status", ["verifying", "resolved"])
def test_request_closure_rejected_twice_or_after_resolve(status):
    inc, wo = make(status=status)
    with pytest.raises(flow.ClosureError):
        run(flow.request_closure(FakeAsyncDB(wo, [inc]), inc, 1, None))


def test_return_to_work_cancels_request():
    inc, wo = make()
    db = FakeAsyncDB(wo, [inc])
    run(flow.request_closure(db, inc, 1, None))
    run(flow.return_to_work(db, inc, "Ще не доїхали"))
    assert inc.status == "in_progress" and wo.status == "in_progress"
    assert inc.verification_note == "Ще не доїхали"
    with pytest.raises(flow.ClosureError):
        run(flow.return_to_work(db, inc, "ще раз"))


def test_force_resolve_closes_both_and_marks_note():
    inc, wo = make()
    run(flow.force_resolve(FakeAsyncDB(wo, [inc]), inc, "Демонтовано"))
    assert inc.status == "resolved" and wo.status == "closed" and wo.closed_at is not None
    assert "примусово" in inc.verification_note


def test_sync_confirm_and_reject():
    inc, wo = make("verifying", "verifying")
    db = FakeSyncDB(wo, [inc])
    flow.reject_closure_sync(db, inc, "досі КЗ")
    assert inc.status == "in_progress" and wo.status == "in_progress"
    inc.status, wo.status = "verifying", "verifying"
    assert flow.resolve_incident_sync(db, inc, "Підтверджено телеметрією") is wo
    assert inc.status == "resolved" and wo.status == "closed" and inc.verification_note.startswith("Підтверджено")


def group(n=3, wo_status="in_progress"):
    wo = WorkOrder(work_order_id=7, status=wo_status)
    return wo, [inc_(iid=i + 1, lum=10 + i) for i in range(n)]


def test_work_order_closes_only_after_all_incidents_confirmed():
    wo, incs = group(3, "verifying")
    for i in incs:
        i.status = "verifying"
    db = FakeSyncDB(wo, incs)
    flow.resolve_incident_sync(db, incs[0], "ok")
    flow.resolve_incident_sync(db, incs[1], "ok")
    assert wo.status == "verifying" and wo.closed_at is None
    flow.resolve_incident_sync(db, incs[2], "ok")
    assert wo.status == "closed" and wo.closed_at is not None


def test_auto_resolved_incidents_do_not_block_group_closure():
    wo, incs = group(3)
    db = FakeSyncDB(wo, incs)
    flow.resolve_incident_sync(db, incs[0], "фаза відновилась")
    assert wo.status == "in_progress"
    run(flow.request_work_order_closure(FakeAsyncDB(wo, incs), wo, 3, "Замінено автомат"))
    assert [i.status for i in incs] == ["resolved", "verifying", "verifying"] and wo.status == "verifying"
    flow.reject_closure_sync(db, incs[1], "досі КЗ")
    assert wo.status == "in_progress"


def test_request_work_order_closure_requests_every_open_incident():
    wo, incs = group(2, "assigned")
    incs[1].status = "open"
    n = run(flow.request_work_order_closure(FakeAsyncDB(wo, incs), wo, 4, "Готово"))
    assert n == 2 and all(i.status == "verifying" and i.closure_requested_by == 4 for i in incs)
    assert wo.status == "verifying" and wo.resolution_note == "Готово"


def test_cancel_work_order_verification_returns_all_to_work():
    wo, incs = group(2, "verifying")
    for i in incs:
        i.status = "verifying"
    run(flow.cancel_work_order_verification(FakeAsyncDB(wo, incs), wo, "Ще не всі"))
    assert wo.status == "in_progress" and all(i.status == "in_progress" for i in incs)


def test_attach_and_detach_incident():
    wo, incs = group(1, "in_progress")
    extra = inc_(iid=9, status="open", wo_id=None)
    db = FakeAsyncDB(wo, incs + [extra])
    run(flow.attach_incidents(db, wo, [extra]))
    assert extra.work_order_id == 7 and extra.status == "in_progress"
    run(flow.detach_incident(db, wo, extra))
    assert extra.work_order_id is None and extra.status == "open"


def test_rollup_pure():
    wo, incs = group(2, "in_progress")
    assert flow.rollup_work_order(wo, incs) is None
    incs[0].status = "verifying"
    assert flow.rollup_work_order(wo, incs) is None
    incs[1].status = "resolved"
    assert flow.rollup_work_order(wo, incs) == "verifying"
    incs[0].status = "resolved"
    assert flow.rollup_work_order(wo, incs, note="ok") == "closed" and wo.resolution_note == "ok"
    assert flow.rollup_work_order(wo, incs) is None


def test_work_order_primary_incident_and_counts():
    wo, incs = group(3)
    incs[0].status = "resolved"
    incs[2].severity = "high"
    wo.__dict__["incidents"] = incs
    assert wo.incident_ids == [1, 2, 3] and wo.incidents_open == 2 and wo.incidents_total == 3
    assert wo.incident_id == 2


def test_create_schema_merges_legacy_incident_id():
    from app.schemas.work_order import WorkOrderCreate
    assert WorkOrderCreate(incident_id=5, incident_ids=[3, 5, 3]).incident_ids == [3, 5]
    assert WorkOrderCreate(incident_id=5, incident_ids=[3]).incident_ids == [5, 3]
    with pytest.raises(ValueError):
        WorkOrderCreate()


def test_multi_stop_route():
    from types import SimpleNamespace as NS
    from app.services.notify import maps_route_multi
    lums = [NS(controller_id=1, position_no=p, latitude=50.4 + p / 1000, longitude=30.5) for p in (3, 1, 2)]
    url = maps_route_multi(lums)
    assert url.startswith("https://www.google.com/maps/dir/?api=1&destination=50.403000,30.500000")
    assert "waypoints=50.401000,30.500000%7C50.402000,30.500000" in url
    assert maps_route_multi([None]) is None


def test_open_statuses_include_verifying():
    assert "verifying" in flow.OPEN_INCIDENT
    assert "verifying" not in flow.OPEN_WORK_ORDER


def test_led_failure_not_judged_when_dimmed_off():
    cfg = FaultConfig()
    off = Sample(measured_at=T0, voltage_v=230, current_a=0.0, power_w=0.0, brightness_pct=0, temperature_c=None)
    on = Sample(measured_at=T0, voltage_v=230, current_a=0.43, power_w=100.0, brightness_pct=100, temperature_c=None)
    assert not _verdict_judgeable("led_failure", off, cfg)
    assert _verdict_judgeable("led_failure", on, cfg)
    assert is_resolved("led_failure", on, LuminaireInfo(rated_power_w=100.0, phase=1), cfg, set())


def test_ukrainian_plural():
    from app.services.notify import plural
    assert [plural(n, "аварія", "аварії", "аварій") for n in (1, 2, 5, 11, 12, 21, 24, 25)] == [
        "1 аварія", "2 аварії", "5 аварій", "11 аварій", "12 аварій", "21 аварія", "24 аварії", "25 аварій"]
