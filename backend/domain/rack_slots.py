"""Compatibility alias: rack slot ledger operations live in ``rack_positions``."""
from domain.rack_positions import (  # noqa: F401
    active_batch_for_bench,
    backfill_position,
    backfill_position_on_bench,
    check_position,
    get_bench,
    handoff_position,
    handoff_position_on_bench,
    lock_bench,
    readback,
    readback_for_batch,
    record_position_card,
    record_position_card_on_bench,
    release_batch_occupancies,
    seed_occupancies,
)
