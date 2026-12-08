"""Rack-position interface: readback, position sign-off, backfill and cards.

The primary contract follows the existing ``/rinse-batches/{code}/...`` style.
A few conventional aliases (``/racks``, ``/rack-slots``, ``/benches`` and
``sign``/``replenish``/``specimens``) point at the same ledger operations so the
rack interface is reachable under the vocabulary used by the scenario ticket.
"""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import rack_positions
from domain.contracts import (
    BackfillInput,
    HandoffInput,
    PositionCardInput,
)

router = APIRouter(tags=["古式架位交接与后补"])


# --- Readback ---------------------------------------------------------------

@router.get("/racks/{bench}")
@router.get("/rack-slots/{bench}")
@router.get("/benches/{bench}/rack")
def rack_readback(bench: str, _actor=Depends(allow())):
    """回读架位：已交接、返洗、后补成员及各自最新复测结论。"""
    with transaction() as conn:
        return rack_positions.readback(conn, bench)


@router.get("/racks/{bench}/positions")
def rack_positions_by_bench(bench: str, _actor=Depends(allow())):
    with transaction() as conn:
        return rack_positions.readback(conn, bench)


@router.get("/rack-positions/{bench}")
def rack_positions_readback(bench: str, _actor=Depends(allow())):
    with transaction() as conn:
        return rack_positions.readback(conn, bench)


@router.get("/rinse-batches/{code}/rack")
@router.get("/rinse-batches/{code}/slot-ledger")
def batch_rack_readback(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return rack_positions.readback_for_batch(conn, code)


@router.get("/rinse-batches/{code}/rack-positions")
def batch_rack_positions(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return rack_positions.readback_for_batch(conn, code)


@router.get("/rinse-batches/{code}/positions")
def batch_positions(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return rack_positions.readback_for_batch(conn, code)


# --- Batch-scoped writes ----------------------------------------------------

@router.post("/rinse-batches/{code}/positions/{position}/handoff", status_code=201)
@router.post("/rinse-batches/{code}/positions/{position}/sign", status_code=201)
@router.post("/rinse-batches/{code}/positions/{position}/sign-off", status_code=201)
def sign_position(code: str, position: int, body: HandoffInput,
                  actor=Depends(allow("admin"))):
    """主管对单个已清架位独立签交接；返洗位不在此列、保持原位。"""
    with transaction() as conn:
        return rack_positions.handoff_position(conn, code, position, body, actor["username"])


@router.post("/rinse-batches/{code}/positions/{position}/backfill", status_code=201)
@router.post("/rinse-batches/{code}/positions/{position}/replenish", status_code=201)
@router.post("/rinse-batches/{code}/positions/{position}/occupy", status_code=201)
@router.post("/rinse-batches/{code}/positions/{position}/replace", status_code=201)
def fill_position(code: str, position: int, body: BackfillInput,
                  actor=Depends(allow("operator", "admin"))):
    """把具备合架资格的后补笔放入已签交释放的空位。"""
    with transaction() as conn:
        return rack_positions.backfill_position(conn, code, position, body, actor["username"])


@router.post("/rinse-batches/{code}/positions/{position}/cards", status_code=201)
@router.post("/rinse-batches/{code}/positions/{position}/specimens", status_code=201)
def position_card(code: str, position: int, body: PositionCardInput,
                  actor=Depends(allow("operator", "admin"))):
    """提交架位复测卡；卡片按斑迹绑定该位的占位笔世代。"""
    with transaction() as conn:
        return rack_positions.record_position_card(conn, code, position, body, actor["username"])


# --- Bench-scoped writes: /racks/{bench}/positions/{position}/... -----------

@router.post("/racks/{bench}/positions/{position}/handoff", status_code=201)
@router.post("/rack-slots/{bench}/positions/{position}/handoff", status_code=201)
@router.post("/benches/{bench}/positions/{position}/handoff", status_code=201)
def sign_position_on_bench(bench: str, position: int, body: HandoffInput,
                           actor=Depends(allow("admin"))):
    with transaction() as conn:
        return rack_positions.handoff_position_on_bench(
            conn, bench, position, body, actor["username"])


@router.post("/racks/{bench}/positions/{position}/backfill", status_code=201)
@router.post("/rack-slots/{bench}/positions/{position}/backfill", status_code=201)
@router.post("/benches/{bench}/positions/{position}/backfill", status_code=201)
def fill_position_on_bench(bench: str, position: int, body: BackfillInput,
                          actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return rack_positions.backfill_position_on_bench(
            conn, bench, position, body, actor["username"])


@router.post("/racks/{bench}/positions/{position}/cards", status_code=201)
@router.post("/rack-slots/{bench}/positions/{position}/cards", status_code=201)
@router.post("/benches/{bench}/positions/{position}/cards", status_code=201)
def position_card_on_bench(bench: str, position: int, body: PositionCardInput,
                          actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return rack_positions.record_position_card_on_bench(
            conn, bench, position, body, actor["username"])
