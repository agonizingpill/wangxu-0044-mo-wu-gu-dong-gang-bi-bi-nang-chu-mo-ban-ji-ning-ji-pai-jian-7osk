-- 040_rack_positions.sql
-- 古式架逐位复测、签交与后补：
--   * rack_occupancies 记录每个架位的每一代占用笔（原批次成员为 initial，补位笔为 backfill）；
--   * rack_position_handoffs 是架位级独立签交，只签交指定占用，不影响同架返洗位；
--   * rinse_specimens 的斑迹外键改为指向 ink_speckles，使后补笔的复测卡也能统一留痕，
--     卡片始终按实物斑迹（笔）绑定，绝不按架位号串到后来占位的笔上。

ALTER TABLE rinse_specimens
    DROP CONSTRAINT IF EXISTS rinse_specimens_speckle_fkey;

ALTER TABLE rinse_specimens
    ADD CONSTRAINT rinse_specimens_speckle_fkey
    FOREIGN KEY (speckle) REFERENCES ink_speckles(code);

CREATE TABLE rack_occupancies (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    bench text NOT NULL REFERENCES rinse_benches(code),
    rack_position integer NOT NULL CHECK (rack_position BETWEEN 1 AND 8),
    batch text NOT NULL REFERENCES rinse_batches(code),
    speckle text NOT NULL UNIQUE REFERENCES ink_speckles(code),
    kind text NOT NULL DEFAULT 'initial' CHECK (kind IN ('initial','backfill')),
    status text NOT NULL DEFAULT 'occupied' CHECK (status IN ('occupied','handed_over')),
    source_occupancy_id bigint REFERENCES rack_occupancies(id),
    qualified_era text,
    qualified_family text,
    sealed_bag text,
    placed_by text NOT NULL REFERENCES users(username),
    placed_at timestamptz NOT NULL DEFAULT now(),
    handed_over_at timestamptz,
    CONSTRAINT rack_occupancies_position_generation_uniq UNIQUE (batch, rack_position, id)
);

-- 同一架位同一时刻只允许一代在架占用；签交释放后才允许后补笔占位。
CREATE UNIQUE INDEX rack_occupancies_live_slot_uidx
    ON rack_occupancies (bench, rack_position) WHERE status = 'occupied';
CREATE INDEX rack_occupancies_slot_history_idx
    ON rack_occupancies (bench, rack_position, id);
CREATE INDEX rack_occupancies_batch_idx ON rack_occupancies (batch);

CREATE TABLE rack_position_handoffs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occupancy_id bigint NOT NULL UNIQUE REFERENCES rack_occupancies(id),
    batch text NOT NULL REFERENCES rinse_batches(code),
    bench text NOT NULL REFERENCES rinse_benches(code),
    rack_position integer NOT NULL CHECK (rack_position BETWEEN 1 AND 8),
    speckle text NOT NULL REFERENCES ink_speckles(code),
    card_ref text NOT NULL UNIQUE,
    signed_by text NOT NULL REFERENCES users(username),
    witness_ref text NOT NULL UNIQUE,
    signed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX rack_position_handoffs_batch_idx ON rack_position_handoffs(batch);
CREATE INDEX rack_position_handoffs_bench_idx ON rack_position_handoffs(bench);

-- 既有冲洗批次的成员补登为初始占用；已整批签发释放的批次直接记为 handed_over。
INSERT INTO rack_occupancies
    (bench, rack_position, batch, speckle, kind, status, placed_by, placed_at, handed_over_at)
SELECT b.bench,
       m.rack_position,
       m.batch,
       m.speckle,
       'initial',
       CASE WHEN h.batch IS NOT NULL THEN 'handed_over' ELSE 'occupied' END,
       b.enrolled_by,
       now(),
       h.signed_at
FROM rinse_members m
JOIN rinse_batches b ON b.code = m.batch
LEFT JOIN bench_handoffs h ON h.batch = b.code
ON CONFLICT (speckle) DO NOTHING;
