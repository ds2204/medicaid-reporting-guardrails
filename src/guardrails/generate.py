"""Synthetic data generator for a state Medicaid monthly claims reporting pipeline.

EVERYTHING THIS MODULE PRODUCES IS FABRICATED. No real members, providers,
counties or agencies are represented. County codes (C001-C024) and aid codes
are invented.

What it writes (Parquet, one folder per table):
    members             one row per member, with a source-system aid code
    aid_code_crosswalk  monthly snapshots mapping aid code -> eligibility category
    provider_reference  monthly snapshots of the provider reference (county, type)
    source_claims       claim transactions from the source system (system of record)
    load_events         a log of which claim batches were loaded into the submission
    manifest.json       seed, row counts and the answer key of planted defects

Realistic noise (present in every month, defect or not):
    - seasonality in volume (more claims in winter)
    - late-arriving claims (service month up to 3 months before the report month)
    - adjustments: voids (negative full amount) and replacements (new version)
    - gradual drift in the eligibility mix (expansion slowly growing)

Planted defects (skipped with --no-defects):
    a) March:   the crosswalk snapshot maps 3 of 4 ADULT_EXPANSION aid codes to DISABLED
    b) July:    the provider reference snapshot is missing every provider in one county
    c) October: one load batch appears twice in the load log (a retried load)

The guardrail checks never read the manifest's answer key. Only the scoring
step uses it, to report honestly which defects each check caught.
"""

from __future__ import annotations

import argparse
import json
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

MONTHS = [f"2025-{m:02d}" for m in range(1, 13)]

AID_CODES: dict[str, list[str]] = {
    "CHILD": ["CH01", "CH02", "CH03", "CH04"],
    "ADULT_EXPANSION": ["AE01", "AE02", "AE03", "AE04"],
    "PREGNANT": ["PW01", "PW02", "PW03"],
    "AGED": ["AG01", "AG02", "AG03"],
    "DISABLED": ["DB01", "DB02", "DB03", "DB04"],
}
CATEGORIES = list(AID_CODES)

# Share of claims by eligibility category in January; expansion drifts up slowly.
BASE_CLAIM_MIX = np.array([0.30, 0.26, 0.06, 0.14, 0.24])
MONTHLY_MIX_DRIFT = np.array([-0.0015, 0.0020, 0.0, -0.0005, 0.0])

# Seasonal volume multiplier, January..December.
SEASONALITY = np.array([1.06, 1.04, 1.00, 0.97, 0.95, 0.93, 0.92, 0.94, 0.98, 1.00, 1.03, 1.08])

PROVIDER_TYPES = ["HOSPITAL", "PHYSICIAN", "PHARMACY", "CLINIC", "HOME_HEALTH"]
PROVIDER_TYPE_WEIGHTS = [0.08, 0.40, 0.25, 0.20, 0.07]
# (median, sigma) of the lognormal paid amount per provider type.
PAID_PROFILE = {"HOSPITAL": (1400, 0.9), "PHYSICIAN": (120, 0.6), "PHARMACY": (65, 0.8),
                "CLINIC": (180, 0.6), "HOME_HEALTH": (260, 0.5)}

N_COUNTIES = 24
DROPPED_COUNTY = "C017"           # the county missing from July's provider reference
LATE_ARRIVAL_LAGS = [0, 1, 2, 3]  # months between service and adjudication
LATE_ARRIVAL_PROBS = [0.80, 0.14, 0.04, 0.02]
ADJUSTMENT_RATE = 0.035           # share of each month's volume that adjusts an earlier claim
REPLACEMENT_SHARE = 0.5           # of adjustments, how many are void + replacement (vs void only)
BATCH_SIZE = 1000
RETRIED_BATCH = "B07"

SCALES = {"default": 1, "large": 38}  # large ~= 5M claim transactions


@dataclass(frozen=True)
class GeneratorSettings:
    """Inputs that fully determine the generated data (same settings -> same bytes)."""

    seed: int = 42
    scale: str = "default"
    plant_defects: bool = True
    base_monthly_volume: int = 11_000
    members: int = 80_000
    providers: int = 2_500


def _county_weights(rng: np.random.Generator) -> np.ndarray:
    """Uneven county sizes: a few large counties and a long tail of small ones."""
    weights = rng.pareto(1.6, N_COUNTIES) + 0.4
    dropped_idx = int(DROPPED_COUNTY[1:]) - 1
    # Pin the county that goes missing in July to ~2% of providers (a small rural
    # county) so the size of defect (b) does not depend on the random draw.
    weights[dropped_idx] = 0.0
    weights = weights / weights.sum() * 0.98
    weights[dropped_idx] = 0.02
    return weights


def build_members(rng: np.random.Generator, n_members: int) -> pd.DataFrame:
    """Members with a source-system aid code. Category is implied by the aid code."""
    category_idx = rng.choice(len(CATEGORIES), size=n_members, p=BASE_CLAIM_MIX)
    aid_codes = np.empty(n_members, dtype=object)
    for idx, category in enumerate(CATEGORIES):
        mask = category_idx == idx
        aid_codes[mask] = rng.choice(AID_CODES[category], size=int(mask.sum()))
    return pd.DataFrame({
        "member_id": [f"M{n:08d}" for n in range(1, n_members + 1)],
        "aid_code": aid_codes,
        "_category_idx": category_idx,
    })


def build_providers(rng: np.random.Generator, n_providers: int) -> pd.DataFrame:
    """Provider master: every provider has a county and a provider type."""
    county_idx = rng.choice(N_COUNTIES, size=n_providers, p=_county_weights(rng))
    return pd.DataFrame({
        "provider_id": [f"P{n:06d}" for n in range(1, n_providers + 1)],
        "county_code": [f"C{i + 1:03d}" for i in county_idx],
        "provider_type": rng.choice(PROVIDER_TYPES, size=n_providers, p=PROVIDER_TYPE_WEIGHTS),
    })


def build_crosswalk(plant_defects: bool) -> pd.DataFrame:
    """Monthly snapshots of the aid code -> eligibility category crosswalk.

    Defect (a): March's snapshot maps AE01-AE03 to DISABLED. Every row still
    joins, so counts and dollars are unchanged; only the meaning changes.
    """
    rows = []
    for month in MONTHS:
        for category, codes in AID_CODES.items():
            for code in codes:
                mapped = category
                if plant_defects and month == "2025-03" and code in ("AE01", "AE02", "AE03"):
                    mapped = "DISABLED"
                rows.append({"snapshot_month": month, "aid_code": code, "eligibility_category": mapped})
    return pd.DataFrame(rows)


def build_provider_reference(providers: pd.DataFrame, plant_defects: bool) -> pd.DataFrame:
    """Monthly snapshots of the provider reference used by the reporting pipeline.

    Defect (b): July's refresh is missing every provider in one county.
    """
    snapshots = []
    for month in MONTHS:
        snap = providers.copy()
        if plant_defects and month == "2025-07":
            snap = snap[snap["county_code"] != DROPPED_COUNTY]
        snap.insert(0, "snapshot_month", month)
        snapshots.append(snap)
    return pd.concat(snapshots, ignore_index=True)


def _shift_month(month: str, back: int) -> str:
    year, mon = int(month[:4]), int(month[5:])
    total = year * 12 + (mon - 1) - back
    return f"{total // 12}-{total % 12 + 1:02d}"


def _original_claims(rng: np.random.Generator, settings: GeneratorSettings, members: pd.DataFrame,
                     providers: pd.DataFrame, month_idx: int, n_claims: int, first_claim_no: int) -> pd.DataFrame:
    """Original (version 1) claims adjudicated in one month."""
    month = MONTHS[month_idx]
    mix = BASE_CLAIM_MIX + MONTHLY_MIX_DRIFT * month_idx
    mix = mix / mix.sum()
    category_idx = rng.choice(len(CATEGORIES), size=n_claims, p=mix)

    member_pool = members.groupby("_category_idx").indices  # category -> row positions
    member_rows = np.empty(n_claims, dtype=np.int64)
    for idx in range(len(CATEGORIES)):
        mask = category_idx == idx
        member_rows[mask] = rng.choice(member_pool[idx], size=int(mask.sum()))

    provider_rows = rng.integers(0, len(providers), size=n_claims)
    provider_types = providers["provider_type"].to_numpy()[provider_rows]
    paid = np.empty(n_claims)
    for ptype, (median, sigma) in PAID_PROFILE.items():
        mask = provider_types == ptype
        paid[mask] = rng.lognormal(np.log(median), sigma, int(mask.sum()))

    lags = rng.choice(LATE_ARRIVAL_LAGS, size=n_claims, p=LATE_ARRIVAL_PROBS)
    claim_ids = [f"CLM{n:010d}" for n in range(first_claim_no, first_claim_no + n_claims)]
    return pd.DataFrame({
        "claim_id": claim_ids,
        "claim_version": 1,
        "claim_type": "ORIGINAL",
        "member_id": members["member_id"].to_numpy()[member_rows],
        "provider_id": providers["provider_id"].to_numpy()[provider_rows],
        "report_month": month,
        "service_month": [_shift_month(month, int(lag)) for lag in lags],
        "paid_amount": np.round(paid, 2),
    })


def _adjustments(rng: np.random.Generator, originals: pd.DataFrame, month: str, n_adjust: int) -> pd.DataFrame:
    """Voids (and some replacements) of earlier, not-yet-adjusted claims."""
    chosen = originals.iloc[rng.choice(len(originals), size=min(n_adjust, len(originals)), replace=False)]
    voids = chosen.assign(claim_version=2, claim_type="VOID", report_month=month,
                          paid_amount=-chosen["paid_amount"])
    replace_mask = rng.random(len(chosen)) < REPLACEMENT_SHARE
    replaced = chosen[replace_mask]
    factors = rng.uniform(0.6, 1.2, len(replaced))
    replacements = replaced.assign(claim_version=3, claim_type="REPLACEMENT", report_month=month,
                                   paid_amount=np.round(replaced["paid_amount"].to_numpy() * factors, 2))
    return pd.concat([voids, replacements], ignore_index=True)


def build_claims(rng: np.random.Generator, settings: GeneratorSettings, members: pd.DataFrame,
                 providers: pd.DataFrame) -> pd.DataFrame:
    """Twelve months of claim transactions with seasonality, late arrivals and adjustments."""
    factor = SCALES[settings.scale]
    months_out: list[pd.DataFrame] = []
    adjustable = pd.DataFrame()
    next_claim_no = 1
    for month_idx, month in enumerate(MONTHS):
        volume = int(settings.base_monthly_volume * factor * SEASONALITY[month_idx] * rng.normal(1.0, 0.01))
        n_adjust = int(volume * ADJUSTMENT_RATE)
        n_original = volume - int(n_adjust * (1 + REPLACEMENT_SHARE))
        originals = _original_claims(rng, settings, members, providers, month_idx, n_original, next_claim_no)
        next_claim_no += n_original

        # Adjust claims from earlier months (or this month, for January).
        pool = adjustable if len(adjustable) else originals
        adjustments = _adjustments(rng, pool, month, n_adjust)
        adjustable = pd.concat([pool[~pool["claim_id"].isin(adjustments["claim_id"])], originals]) \
            if len(adjustable) else originals[~originals["claim_id"].isin(adjustments["claim_id"])]

        month_df = pd.concat([originals, adjustments], ignore_index=True)
        month_df = month_df.sample(frac=1.0, random_state=int(rng.integers(0, 2**31))).reset_index(drop=True)
        batch_no = month_df.index // (BATCH_SIZE * factor) + 1
        month_df["load_batch_id"] = [f"{month}-B{b:02d}" for b in batch_no]
        months_out.append(month_df)

    claims = pd.concat(months_out, ignore_index=True)
    claims.insert(0, "transaction_id", claims["claim_id"] + "-" + claims["claim_version"].astype(str))
    return claims


def build_load_events(claims: pd.DataFrame, plant_defects: bool) -> pd.DataFrame:
    """Log of batch loads into the submission. Defect (c): one October batch loaded twice."""
    batches = sorted(claims["load_batch_id"].unique())
    rows = [{"load_batch_id": b, "attempt": 1} for b in batches]
    if plant_defects:
        rows.append({"load_batch_id": f"2025-10-{RETRIED_BATCH}", "attempt": 2})
    return pd.DataFrame(rows)


def generate(settings: GeneratorSettings, out_dir: str | Path) -> dict:
    """Generate every table, write Parquet files and return the manifest."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(settings.seed)
    factor = SCALES[settings.scale]

    members = build_members(rng, settings.members * factor)
    providers = build_providers(rng, settings.providers)
    claims = build_claims(rng, settings, members, providers)

    tables = {
        "members": members.drop(columns="_category_idx"),
        "aid_code_crosswalk": build_crosswalk(settings.plant_defects),
        "provider_reference": build_provider_reference(providers, settings.plant_defects),
        "source_claims": claims,
        "load_events": build_load_events(claims, settings.plant_defects),
    }
    for name, df in tables.items():
        table_dir = out_dir / name
        table_dir.mkdir(exist_ok=True)
        df.to_parquet(table_dir / "part-0.parquet", index=False)

    manifest = {
        "synthetic": True,
        "seed": settings.seed,
        "scale": settings.scale,
        "plant_defects": settings.plant_defects,
        "row_counts": {name: int(len(df)) for name, df in tables.items()},
        # Answer key. Read only by scoring.py, never by the checks.
        "planted_defects": [
            {"id": "a", "month": "2025-03", "name": "Eligibility code-mapping change",
             "summary": "Most ADULT_EXPANSION members relabeled as DISABLED; counts and dollars unchanged."},
            {"id": "b", "month": "2025-07", "name": "Provider reference missing a county",
             "summary": f"Inner join silently drops county {DROPPED_COUNTY}'s claims."},
            {"id": "c", "month": "2025-10", "name": "Retried load appended twice",
             "summary": f"Batch {RETRIED_BATCH} loaded twice."},
        ] if settings.plant_defects else [],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    logger.info("Wrote %s claim transactions to %s", f"{len(claims):,}", out_dir)
    return manifest


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic Medicaid claims data (fabricated).")
    parser.add_argument("--out", default="data/demo", help="Output folder")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scale", choices=sorted(SCALES), default="default")
    parser.add_argument("--no-defects", action="store_true", help="Generate clean data with no planted defects")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    generate(GeneratorSettings(seed=args.seed, scale=args.scale, plant_defects=not args.no_defects), args.out)


if __name__ == "__main__":
    main()
