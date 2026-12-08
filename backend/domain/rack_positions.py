"""Rack-position ledger: partial sign-off, identity-bound backfill and readback.

The physical rack (``rinse_benches``) has numbered positions.  Every time a pen
is placed at a position a new *occupancy generation* is recorded in
``rack_occupancies``:

* the original batch members are ``kind='initial'`` and keep their original
  ``rack_position`` for life -- rewash pens are never moved or replaced;
* a position can be signed off independently (``rack_position_handoffs``) only
  when its current occupant has a ``clear`` latest card; that releases the slot;
* a released slot may accept a ``kind='backfill'`` pen that passes the same
  material/era/seal qualification as the rack cohort;
* retest cards live in ``rinse_specimens`` bound to the physical speckle
  (``ink_speckles``), so a late card for an earlier occupant is always attributed
  to that pen and can never be read onto the later pen occupying the same slot.
"""
from core.errors import DomainError
from domain import bench_batches
from domain.clearance_cards import latest_for_speckles, verdict
from domain.contracts import InkFamily, WashResult


def lock_bench(conn, bench_code):
    bench = conn.execute(
        "SELECT * FROM rinse_benches WHERE code=%s FOR UPDATE", (bench_code,)
    ).fetchone()
    if bench is None:
        raise DomainError(404, "Rinse bench not found")
    return bench


def get_bench(conn, bench_code):
    bench = conn.execute(
        "SELECT * FROM rinse_benches WHERE code=%s", (bench_code,)
    ).fetchone()
    if bench is None:
        raise DomainError(404, "Rinse bench not found")
    return bench


def check_position(bench, position):
    if not isinstance(position, int) or position < 1 or position > int(bench["rack_capacity"]):
        raise DomainError(404, f"Rack position {position} does not exist on {bench['code']}")


def active_batch_for_bench(conn, bench_code):
    """A bench has at most one unsealed batch (open_batch enforces this)."""
    return conn.execute(
        """
        SELECT b.* FROM rinse_batches b
        WHERE b.bench=%s
          AND NOT EXISTS (SELECT 1 FROM bench_handoffs h WHERE h.batch=b.code)
        ORDER BY b.code
        LIMIT 1
        """,
        (bench_code,),
    ).fetchone()


def seed_occupancies(conn, batch_code, bench_code, assignments, actor):
    """Create the initial occupancy generations right after a batch is opened.

    ``assignments`` is an iterable of ``(rack_position, speckle)`` in the same
    numbering used for ``rinse_members``.
    """
    rows = [
        (bench_code, position, batch_code, speckle, actor)
        for position, speckle in assignments
    ]
    if rows:
        conn.cursor().executemany(
            """
            INSERT INTO rack_occupancies
                (bench, rack_position, batch, speckle, kind, status, placed_by)
            VALUES (%s,%s,%s,%s,'initial','occupied',%s)
            ON CONFLICT (speckle) DO NOTHING
            """,
            rows,
        )


def _card_view(card):
    if card is None:
        return None
    return {
        "id": card["id"],
        "card_ref": card["card_ref"],
        "density": card["density"],
        "result": card["result"],
        "checked_by": card["checked_by"],
    }


def _handoff_view(handoff):
    if handoff is None:
        return None
    return {
        "id": handoff["id"],
        "occupancy_id": handoff["occupancy_id"],
        "batch": handoff["batch"],
        "rack_position": handoff["rack_position"],
        "speckle": handoff["speckle"],
        "card_ref": handoff["card_ref"],
        "signed_by": handoff["signed_by"],
        "witness_ref": handoff["witness_ref"],
        "signed_at": handoff["signed_at"],
    }


def _member_view(occ, card, handoff):
    return {
        "occupancy_id": occ["id"],
        "batch": occ["batch"],
        "bench": occ["bench"],
        "rack_position": occ["rack_position"],
        "speckle": occ["speckle"],
        "pen": occ["pen"],
        "owner_lot": occ["owner_lot"],
        "sac_era": occ["sac_era"],
        "ink_family": occ["ink_family"],
        "bag_ref": occ["bag_ref"],
        "scan_ref": occ["scan_ref"],
        "scan_density": occ["scan_density"],
        "member_kind": occ["kind"],
        "status": occ["status"],
        "placed_by": occ["placed_by"],
        "placed_at": occ["placed_at"],
        "handed_over_at": occ["handed_over_at"],
        "source_occupancy_id": occ["source_occupancy_id"],
        "qualification": {
            "sac_era": occ["qualified_era"] or occ["sac_era"],
            "ink_family": occ["qualified_family"] or occ["ink_family"],
            "bag_ref": occ["sealed_bag"] or occ["bag_ref"],
        },
        "card": _card_view(card),
        "result": card["result"] if card is not None else None,
        "card_ref": card["card_ref"] if card is not None else None,
        "checked_by": card["checked_by"] if card is not None else None,
        "handoff": _handoff_view(handoff),
    }


def _occupancy_rows(conn, bench_code):
    return conn.execute(
        """
        SELECT o.id, o.bench, o.rack_position, o.batch, o.speckle, o.kind, o.status,
               o.source_occupancy_id, o.qualified_era, o.qualified_family, o.sealed_bag,
               o.placed_by, o.placed_at, o.handed_over_at,
               p.code AS pen, p.owner_lot, p.sac_era, p.ink_family,
               r.bag_ref, s.scan_ref, s.density AS scan_density
        FROM rack_occupancies o
        JOIN ink_speckles s ON s.code = o.speckle
        JOIN repair_pens p ON p.code = s.pen
        LEFT JOIN residue_seals r ON r.pen = p.code
        WHERE o.bench = %s
        ORDER BY o.rack_position, o.id
        """,
        (bench_code,),
    ).fetchall()


def readback(conn, bench_code):
    """Read the rack interface: every position plus handed-over/rewash/backfill members."""
    bench = get_bench(conn, bench_code)
    occupancies = _occupancy_rows(conn, bench_code)
    cards = latest_for_speckles(conn, [o["speckle"] for o in occupancies])
    handoffs = {
        h["occupancy_id"]: h
        for h in conn.execute(
            "SELECT * FROM rack_position_handoffs WHERE bench=%s ORDER BY id", (bench_code,)
        ).fetchall()
    }

    views = [
        _member_view(o, cards.get(o["speckle"]), handoffs.get(o["id"]))
        for o in occupancies
    ]
    by_position: dict[int, list[dict]] = {}
    for view in views:
        by_position.setdefault(view["rack_position"], []).append(view)

    positions = []
    for position in range(1, int(bench["rack_capacity"]) + 1):
        generations = by_position.get(position, [])
        current = next((v for v in generations if v["status"] == "occupied"), None)
        latest_handoff = next(
            (v["handoff"] for v in reversed(generations) if v["handoff"] is not None),
            None,
        )
        if current is not None:
            if current["member_kind"] == "backfill":
                state = "backfill"
            elif current["result"] == WashResult.REDO:
                state = "rewash"
            elif current["result"] == WashResult.CLEAR:
                state = "clear_pending_handoff"
            else:
                state = "awaiting_review"
        elif latest_handoff is not None:
            state = "vacant_after_handoff"
        else:
            state = "vacant"
        positions.append(
            {
                "rack_position": position,
                "state": state,
                "current": current,
                "latest_handoff": latest_handoff,
                "history": generations,
                # Flat mirrors of the current occupant so callers can read a
                # position row as {rack_position, speckle, result, ...} directly.
                "speckle": current["speckle"] if current is not None else None,
                "pen": current["pen"] if current is not None else None,
                "member_kind": current["member_kind"] if current is not None else None,
                "occupancy_status": current["status"] if current is not None else None,
                "result": current["result"] if current is not None else None,
                "card_ref": current["card_ref"] if current is not None else None,
                "handoff": latest_handoff,
            }
        )

    handed_over = [v for v in views if v["status"] == "handed_over"]
    rewash = [
        v for v in views
        if v["status"] == "occupied" and v["result"] == WashResult.REDO
    ]
    backfill = [
        v for v in views
        if v["status"] == "occupied" and v["member_kind"] == "backfill"
    ]
    cleared = [
        v for v in views
        if v["status"] == "occupied" and v["result"] == WashResult.CLEAR
    ]
    on_rack = [v for v in views if v["status"] == "occupied"]
    position_handoffs = [
        _handoff_view(h)
        for h in conn.execute(
            "SELECT * FROM rack_position_handoffs WHERE bench=%s ORDER BY id", (bench_code,)
        ).fetchall()
    ]
    return {
        "bench": bench,
        "rack_capacity": bench["rack_capacity"],
        "positions": positions,
        "slots": positions,
        # Flat per-position current-member rows, same spirit as the batch
        # dossier's ``rack`` list: one row per live numbered position.
        "rack": on_rack,
        "members": views,
        "on_rack": on_rack,
        "handed_over": handed_over,
        "rewash": rewash,
        "backfill": backfill,
        "cleared": cleared,
        "position_handoffs": position_handoffs,
    }


def readback_for_batch(conn, batch_code):
    batch = bench_batches.get(conn, batch_code)
    return readback(conn, batch["bench"])


def _resolve_backfill_speckle(conn, body):
    if body.speckle:
        return body.speckle
    if body.pen:
        row = conn.execute(
            "SELECT code FROM ink_speckles WHERE pen=%s", (body.pen,)
        ).fetchone()
        if row is None:
            raise DomainError(404, f"Pen {body.pen} has no registered optical speckle")
        return row["code"]
    raise DomainError(422, "Backfill requires a speckle (or registered pen) identifier")


def handoff_position(conn, batch_code, position, proof, actor):
    """Independently sign off the clear occupant of one rack position."""
    batch = bench_batches.edit(conn, batch_code)
    bench = lock_bench(conn, batch["bench"])
    check_position(bench, position)
    if batch["enrolled_by"] == actor:
        raise DomainError(409, "A different conservation supervisor must sign the rack position handoff")

    occ = conn.execute(
        """
        SELECT * FROM rack_occupancies
        WHERE batch=%s AND rack_position=%s AND status='occupied'
        ORDER BY id DESC LIMIT 1 FOR UPDATE
        """,
        (batch_code, position),
    ).fetchone()
    if occ is None:
        raise DomainError(409, "Rack position has no live occupant to hand over")

    card = conn.execute(
        "SELECT * FROM rinse_specimens WHERE speckle=%s ORDER BY id DESC LIMIT 1",
        (occ["speckle"],),
    ).fetchone()
    if card is None:
        raise DomainError(409, "Each rack position needs a current witness card before handoff")
    if card["result"] != WashResult.CLEAR:
        raise DomainError(
            409,
            "Position latest retest is redo: the pen returns for rewash and keeps its position",
        )

    if conn.execute(
        "SELECT 1 FROM rack_position_handoffs WHERE occupancy_id=%s", (occ["id"],)
    ).fetchone():
        raise DomainError(409, "This rack occupancy is already signed off")

    handoff = conn.execute(
        """
        INSERT INTO rack_position_handoffs
            (occupancy_id, batch, bench, rack_position, speckle, card_ref, signed_by, witness_ref)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        RETURNING *
        """,
        (
            occ["id"], batch_code, bench["code"], position, occ["speckle"],
            card["card_ref"], actor, proof.witness_ref,
        ),
    ).fetchone()
    conn.execute(
        "UPDATE rack_occupancies SET status='handed_over', handed_over_at=now() WHERE id=%s",
        (occ["id"],),
    )
    return handoff


def backfill_position(conn, batch_code, position, body, actor):
    """Seat a qualified waiting pen into a slot released by a position handoff."""
    batch = bench_batches.edit(conn, batch_code)
    bench = lock_bench(conn, batch["bench"])
    check_position(bench, position)
    speckle_code = _resolve_backfill_speckle(conn, body)

    live = conn.execute(
        """
        SELECT id FROM rack_occupancies
        WHERE bench=%s AND rack_position=%s AND status='occupied'
        FOR UPDATE
        """,
        (bench["code"], position),
    ).fetchone()
    if live is not None:
        raise DomainError(409, "Rack position is still occupied: the rewash pen must not be moved or replaced")

    vacated = conn.execute(
        """
        SELECT o.* FROM rack_occupancies o
        WHERE o.batch=%s AND o.rack_position=%s AND o.status='handed_over'
          AND EXISTS (SELECT 1 FROM rack_position_handoffs h WHERE h.occupancy_id = o.id)
        ORDER BY o.id DESC LIMIT 1
        FOR UPDATE OF o
        """,
        (batch_code, position),
    ).fetchone()
    if vacated is None:
        raise DomainError(
            409,
            "Only a position released by a signed handoff in this batch can accept a backfill pen",
        )

    target = conn.execute(
        """
        SELECT s.code AS speckle, p.code AS pen, p.sac_era, p.ink_family, r.bag_ref
        FROM ink_speckles s
        JOIN repair_pens p ON p.code = s.pen
        LEFT JOIN residue_seals r ON r.pen = p.code
        WHERE s.code = %s
        FOR UPDATE OF p
        """,
        (speckle_code,),
    ).fetchone()
    if target is None:
        raise DomainError(404, "Backfill speckle does not match a registered repair pen")
    if not target["bag_ref"]:
        raise DomainError(409, "Waiting pen must have its old ink sealed in a closed bag before racking")
    if target["sac_era"] != bench["sac_era"]:
        raise DomainError(409, "Backfill pen era does not match this antique rack")

    cohort_families = {
        row["ink_family"]
        for row in conn.execute(
            """
            SELECT DISTINCT p.ink_family
            FROM rinse_members m
            JOIN ink_speckles s ON s.code = m.speckle
            JOIN repair_pens p ON p.code = s.pen
            WHERE m.batch = %s
            """,
            (batch_code,),
        ).fetchall()
    }
    if not cohort_families:
        raise DomainError(409, "Rack batch has no enrolled cohort to match compatibility")
    if target["ink_family"] == InkFamily.UNKNOWN or target["ink_family"] not in cohort_families:
        raise DomainError(409, "Backfill pen must share the rack cohort ink family (same water compatibility)")

    if conn.execute(
        "SELECT 1 FROM rack_occupancies WHERE speckle=%s", (target["speckle"],)
    ).fetchone():
        raise DomainError(409, "This pen already occupies a rack position")
    if conn.execute(
        "SELECT 1 FROM rinse_members WHERE speckle=%s", (target["speckle"],)
    ).fetchone():
        raise DomainError(409, "This pen is already a member of a rinse batch")

    return conn.execute(
        """
        INSERT INTO rack_occupancies
            (bench, rack_position, batch, speckle, kind, status, source_occupancy_id,
             qualified_era, qualified_family, sealed_bag, placed_by)
        VALUES (%s,%s,%s,%s,'backfill','occupied',%s,%s,%s,%s,%s)
        RETURNING *
        """,
        (
            bench["code"], position, batch_code, target["speckle"], vacated["id"],
            target["sac_era"], target["ink_family"], target["bag_ref"], actor,
        ),
    ).fetchone()


def record_position_card(conn, batch_code, position, body, actor):
    """Record a retest card bound to the specific occupancy pen at a position."""
    batch = bench_batches.edit(conn, batch_code)
    bench = lock_bench(conn, batch["bench"])
    check_position(bench, position)

    generations = conn.execute(
        """
        SELECT * FROM rack_occupancies
        WHERE batch=%s AND rack_position=%s
        ORDER BY id FOR UPDATE
        """,
        (batch_code, position),
    ).fetchall()
    if not generations:
        raise DomainError(404, "Rack position has no occupancy record in this batch")

    if body.speckle is not None:
        occupant = next((o for o in generations if o["speckle"] == body.speckle), None)
        if occupant is None:
            raise DomainError(
                409,
                "Card speckle is not an occupying generation of this rack position; "
                "records stay bound to their own pen",
            )
    else:
        occupant = next((o for o in generations if o["status"] == "occupied"), None)
        if occupant is None:
            raise DomainError(409, "Rack position currently has no live occupying pen")

    scan = conn.execute(
        "SELECT density FROM ink_speckles WHERE code=%s", (occupant["speckle"],)
    ).fetchone()
    outcome = verdict(scan["density"], body.residual_density)
    return conn.execute(
        """
        INSERT INTO rinse_specimens(speckle, card_ref, density, result, checked_by)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """,
        (occupant["speckle"], body.card_ref, body.residual_density, outcome, actor),
    ).fetchone()


# --- Bench-scoped entry points used by /racks/{bench}/... aliases -------------

def handoff_position_on_bench(conn, bench_code, position, proof, actor):
    batch = active_batch_for_bench(conn, bench_code)
    if batch is None:
        raise DomainError(404, f"No open rinse batch on rack {bench_code}")
    return handoff_position(conn, batch["code"], position, proof, actor)


def backfill_position_on_bench(conn, bench_code, position, body, actor):
    batch = active_batch_for_bench(conn, bench_code)
    if batch is None:
        raise DomainError(404, f"No open rinse batch on rack {bench_code}")
    return backfill_position(conn, batch["code"], position, body, actor)


def record_position_card_on_bench(conn, bench_code, position, body, actor):
    batch = active_batch_for_bench(conn, bench_code)
    if batch is None:
        raise DomainError(404, f"No open rinse batch on rack {bench_code}")
    return record_position_card(conn, batch["code"], position, body, actor)


def release_batch_occupancies(conn, batch_code):
    """Mark every still-live occupancy of a fully signed batch as handed over.

    Called by the whole-batch handoff so the physical positions become available
    to the next batch while every generation history remains intact.
    """
    conn.execute(
        """
        UPDATE rack_occupancies
        SET status='handed_over', handed_over_at=COALESCE(handed_over_at, now())
        WHERE batch=%s AND status='occupied'
        """,
        (batch_code,),
    )
