"""Record the spot beneath each rack position and keep the latest rinse verdict."""
from core.errors import DomainError
from domain.bench_batches import edit
from domain.contracts import WashResult

# 复测判定：以原斑四分之一和 0.08 两者中较严（较小）的阈值为准。
def verdict(scan_density, residual_density) -> WashResult:
    threshold = min(.08, float(scan_density) * .25)
    return WashResult.CLEAR if float(residual_density) <= threshold else WashResult.REDO


def threshold_for(scan_density) -> float:
    return min(.08, float(scan_density) * .25)


def check(conn, batch, speckle, proof, actor):
    edit(conn, batch)
    member = conn.execute(
        """
        SELECT s.density FROM rinse_members m JOIN ink_speckles s ON s.code=m.speckle
        WHERE m.speckle=%s AND m.batch=%s
        """, (speckle, batch),
    ).fetchone()
    if not member:
        raise DomainError(409, "Specimen must match a rack member of this rinse batch")
    outcome = verdict(member["density"], proof.residual_density)
    return conn.execute(
        """
        INSERT INTO rinse_specimens(speckle,card_ref,density,result,checked_by)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """, (speckle, proof.card_ref, proof.residual_density, outcome, actor),
    ).fetchone()


def latest(conn, batch):
    return conn.execute(
        """
        SELECT m.*,s.card_ref,s.density,s.result,s.checked_by FROM rinse_members m LEFT JOIN LATERAL (
            SELECT card_ref,density,result,checked_by FROM rinse_specimens
            WHERE speckle=m.speckle ORDER BY id DESC LIMIT 1
        ) s ON true WHERE m.batch=%s ORDER BY m.rack_position
        """, (batch,),
    ).fetchall()


def latest_for_speckles(conn, speckles):
    """最新复测卡按实物斑迹绑定，绝不按架位号关联。"""
    if not speckles:
        return {}
    rows = conn.execute(
        """
        SELECT DISTINCT ON (speckle) id, speckle, card_ref, density, result, checked_by
        FROM rinse_specimens
        WHERE speckle = ANY(%s)
        ORDER BY speckle, id DESC
        """, (list(speckles),),
    ).fetchall()
    return {row["speckle"]: row for row in rows}
