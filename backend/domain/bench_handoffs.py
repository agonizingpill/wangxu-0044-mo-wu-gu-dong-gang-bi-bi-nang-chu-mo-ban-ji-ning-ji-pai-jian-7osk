"""Sign an independently cleared rack and return the physical bench to service."""
from core.errors import DomainError
from domain.bench_batches import edit
from domain.clearance_cards import latest
from domain.contracts import WashResult
from domain import rack_positions


def close(conn, batch, proof, actor):
    prepared = edit(conn, batch)
    if prepared["enrolled_by"] == actor:
        raise DomainError(409, "A different conservation supervisor must sign the rinse handoff")
    cards = latest(conn, batch)
    if not cards or any(row["result"] != WashResult.CLEAR for row in cards):
        raise DomainError(409, "Each rack position needs a current clear witness card")
    handoff = conn.execute(
        "INSERT INTO bench_handoffs(batch,signed_by,witness_ref) VALUES (%s,%s,%s) RETURNING *",
        (batch, actor, proof.witness_ref),
    ).fetchone()
    # Whole-batch sign-off releases every still-live position generation;
    # the per-position sign-off and retest history stay untouched.
    rack_positions.release_batch_occupancies(conn, batch)
    return handoff


def for_batch(conn, code):
    return conn.execute("SELECT * FROM bench_handoffs WHERE batch=%s", (code,)).fetchone()
