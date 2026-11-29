CREATE TABLE IF NOT EXISTS loose_finds (
    code VARCHAR(30) PRIMARY KEY,
    site VARCHAR(100) NOT NULL,
    jaw VARCHAR(1) NOT NULL CHECK (jaw IN ('L','R')),
    span_mm DOUBLE NULL,
    depth_mm DOUBLE NULL,
    crown_mm DOUBLE NULL,
    heel_mm DOUBLE NULL,
    measured_count INTEGER GENERATED ALWAYS AS (
        (CASE WHEN span_mm IS NOT NULL THEN 1 ELSE 0 END) +
        (CASE WHEN depth_mm IS NOT NULL THEN 1 ELSE 0 END) +
        (CASE WHEN crown_mm IS NOT NULL THEN 1 ELSE 0 END) +
        (CASE WHEN heel_mm IS NOT NULL THEN 1 ELSE 0 END)
    ) STORED,
    state VARCHAR(9) NOT NULL CHECK (state IN ('pending','claimed','confirmed','withdrawn')),
    claimed_cast VARCHAR(30) NULL,
    nearest_cast VARCHAR(30) NULL,
    nearest_distance DOUBLE NULL,
    lead_gap DOUBLE NULL,
    pending_reason VARCHAR(200) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (measured_count >= 3),
    CHECK ((claimed_cast IS NULL AND state IN ('pending','withdrawn')) OR
           (claimed_cast IS NOT NULL AND state IN ('claimed','confirmed'))),
    FOREIGN KEY (claimed_cast) REFERENCES teaching_casts(code),
    FOREIGN KEY (nearest_cast) REFERENCES teaching_casts(code)
);
CREATE UNIQUE INDEX ux_loose_site_cast ON loose_finds (site, claimed_cast);
