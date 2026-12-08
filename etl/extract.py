"""Extract stage of the E-Commerce Data Pipeline.

Responsibilities
----------------
1. Pull products from a REST API (FakeStore API) with retries.
2. Copy customers / orders files (CSV or JSON) into the raw zone.
3. Run basic validation on the raw files (not empty, required fields exist).
4. Write a small extraction report for the next stage.

Usage:  python extract.py
Exit codes: 0 = success, 1 = one or more steps failed.
"""
from __future__ import annotations

import csv
import json
import logging
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import requests

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
# project root: this file lives in <project>/etl/
BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DATA_DIR = BASE_DIR / "data" / "raw"
SOURCE_FILES_DIR = BASE_DIR / "data" / "source_files"

PRODUCTS_API_URL = "https://fakestoreapi.com/products"
PRODUCTS_FILENAME = "products.json"

# customers / orders can arrive as .csv or .json (first match wins)
SOURCE_STEMS = ("customers", "orders")
SUPPORTED_EXTENSIONS = (".csv", ".json")

REQUEST_TIMEOUT = 30
MAX_RETRIES = 3
RETRY_DELAY = 5

# Minimum columns the next stages rely on (lower-case). Adjust if your
# real files use different names.
REQUIRED_PRODUCT_FIELDS = {"id", "title", "price", "category"}
REQUIRED_COLUMNS = {
    "customers": {"customer_id", "email"},
    "orders": {"order_id", "customer_id", "product_id", "order_date"},
}

REPORT_FILENAME = "extraction_report.json"

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def setup_directories(raw_dir: Path = RAW_DATA_DIR) -> Path:
    try:
        raw_dir.mkdir(parents=True, exist_ok=True)
        logger.info("Directory is ready: %s", raw_dir)
    except OSError as exc:
        logger.error("Failed to create directory %s: %s", raw_dir, exc)
        raise
    return raw_dir


# --------------------------------------------------------------------------
# Extract: API
# --------------------------------------------------------------------------
def extract_api_data(
    url: str = PRODUCTS_API_URL,
    output_dir: Path = RAW_DATA_DIR,
    filename: str = PRODUCTS_FILENAME,
) -> Path:
    """Download products as JSON. Retries on failure, writes atomically."""
    output_dir = setup_directories(output_dir)
    output_path = output_dir / filename
    tmp_path = output_path.with_name(output_path.name + ".tmp")
    last_error: Exception | None = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info(
                "Fetching products from %s (attempt %d/%d)",
                url, attempt, MAX_RETRIES,
            )
            response = requests.get(url, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()

            records = response.json()
            if not isinstance(records, list):
                raise ValueError(
                    "Unexpected API payload: expected a JSON list, "
                    f"got {type(records).__name__}"
                )
            if not records:
                raise ValueError("API returned an empty list")

            tmp_path.write_bytes(response.content)
            tmp_path.replace(output_path)

            logger.info("Saved %d products to %s", len(records), output_path)
            return output_path

        except (requests.RequestException, ValueError, OSError) as exc:
            last_error = exc
            tmp_path.unlink(missing_ok=True)
            logger.warning(
                "API extraction attempt %d/%d failed: %s",
                attempt, MAX_RETRIES, exc,
            )
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY)

    sample_path = BASE_DIR / "data" / "sample" / filename
    if sample_path.is_file():
        logger.warning("API unavailable, using saved copy: %s", sample_path)
        shutil.copyfile(sample_path, output_path)
        return output_path

    logger.error("API extraction failed after %d attempts", MAX_RETRIES)
    raise RuntimeError(f"Could not extract data from {url}") from last_error


# --------------------------------------------------------------------------
# Extract: files (CSV / JSON)
# --------------------------------------------------------------------------
def _find_source_file(source_dir: Path, stem: str) -> Path | None:
    for ext in SUPPORTED_EXTENSIONS:
        candidate = source_dir / f"{stem}{ext}"
        if candidate.is_file():
            return candidate
    return None


def extract_file_data(
    source_dir: Path = SOURCE_FILES_DIR,
    output_dir: Path = RAW_DATA_DIR,
    stems: Iterable[str] = SOURCE_STEMS,
) -> list[Path]:
    """Copy customers/orders (CSV or JSON) into the raw zone."""
    output_dir = setup_directories(output_dir)
    copied: list[Path] = []
    failed: list[str] = []

    for stem in stems:
        try:
            source_path = _find_source_file(source_dir, stem)
            if source_path is None:
                raise FileNotFoundError(
                    f"No {stem}{{{','.join(SUPPORTED_EXTENSIONS)}}} "
                    f"found in {source_dir}"
                )
            target_path = output_dir / source_path.name
            shutil.copy2(source_path, target_path)
            logger.info("Copied %s -> %s", source_path, target_path)
            copied.append(target_path)
        except (OSError, shutil.Error) as exc:
            logger.error("Failed to copy %s: %s", stem, exc)
            failed.append(stem)

    if failed:
        raise RuntimeError(f"File extraction failed for: {', '.join(failed)}")
    return copied


# --------------------------------------------------------------------------
# Validation (basic checks on the raw zone)
# --------------------------------------------------------------------------
def _validate_products(path: Path) -> tuple[int, list[str]]:
    errors: list[str] = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return 0, [f"{path.name}: unreadable ({exc})"]

    if not isinstance(data, list) or not data:
        return 0, [f"{path.name}: expected a non-empty JSON list"]

    bad = [
        i for i, rec in enumerate(data)
        if not isinstance(rec, dict) or REQUIRED_PRODUCT_FIELDS - set(rec)
    ]
    if bad:
        errors.append(
            f"{path.name}: {len(bad)} record(s) missing required fields "
            f"{sorted(REQUIRED_PRODUCT_FIELDS)} (first bad index: {bad[0]})"
        )
    return len(data), errors


def _validate_csv(path: Path, required: set[str]) -> tuple[int, list[str]]:
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.reader(fh)
            header = next(reader, None)
            if not header:
                return 0, [f"{path.name}: empty file (no header)"]
            rows = sum(1 for row in reader if any(c.strip() for c in row))
    except (OSError, UnicodeDecodeError) as exc:
        return 0, [f"{path.name}: unreadable ({exc})"]

    errors: list[str] = []
    columns = {c.strip().lower() for c in header}
    missing = required - columns
    if missing:
        errors.append(f"{path.name}: missing columns {sorted(missing)}")
    if rows == 0:
        errors.append(f"{path.name}: header only, no data rows")
    return rows, errors


def _validate_json_records(path: Path, required: set[str]) -> tuple[int, list[str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return 0, [f"{path.name}: unreadable ({exc})"]

    if not isinstance(data, list) or not data:
        return 0, [f"{path.name}: expected a non-empty JSON list"]

    keys: set[str] = set()
    for rec in data:
        if isinstance(rec, dict):
            keys |= {k.lower() for k in rec}
    missing = required - keys
    errors = [f"{path.name}: missing fields {sorted(missing)}"] if missing else []
    return len(data), errors


def validate_raw_files(raw_dir: Path = RAW_DATA_DIR) -> dict[str, int]:
    """Check raw files are present, non-empty and have required fields.

    Returns {filename: row_count}. Raises ValueError listing all problems.
    """
    errors: list[str] = []
    counts: dict[str, int] = {}

    products_path = raw_dir / PRODUCTS_FILENAME
    if products_path.is_file():
        counts[products_path.name], errs = _validate_products(products_path)
        errors += errs
    else:
        errors.append(f"{PRODUCTS_FILENAME}: file not found in {raw_dir}")

    for stem in SOURCE_STEMS:
        path = _find_source_file(raw_dir, stem)
        if path is None:
            errors.append(f"{stem}: no csv/json file found in {raw_dir}")
            continue
        required = REQUIRED_COLUMNS.get(stem, set())
        if path.suffix == ".csv":
            counts[path.name], errs = _validate_csv(path, required)
        else:
            counts[path.name], errs = _validate_json_records(path, required)
        errors += errs

    if errors:
        for err in errors:
            logger.error("Validation failed: %s", err)
        raise ValueError("; ".join(errors))

    logger.info("Raw file validation passed: %s", counts)
    return counts


def write_report(counts: dict[str, int], raw_dir: Path = RAW_DATA_DIR) -> Path:
    """Small JSON summary for the next pipeline stage."""
    report_path = raw_dir / REPORT_FILENAME
    report = {
        "extracted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "row_counts": counts,
    }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info("Wrote extraction report: %s", report_path)
    return report_path


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
def run_extraction() -> dict[str, int]:
    """Run all steps; raises on failure (convenient for Airflow tasks)."""
    extract_api_data()
    extract_file_data()
    counts = validate_raw_files()
    write_report(counts)
    return counts


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(message)s",
    )
    logger.info("=== Extraction started ===")

    failed_steps: list[str] = []
    for label, step in (
        ("API (products)", extract_api_data),
        ("Files (customers, orders)", extract_file_data),
    ):
        try:
            step()
            logger.info("[SUCCESS] %s", label)
        except Exception:
            logger.exception("[FAILED] %s", label)
            failed_steps.append(label)

    # Validate only if extraction succeeded, so stale files never pass.
    if not failed_steps:
        try:
            counts = validate_raw_files()
            write_report(counts)
            logger.info("[SUCCESS] Validation")
        except Exception:
            logger.error("[FAILED] Validation")
            failed_steps.append("Validation")

    if failed_steps:
        logger.error(
            "=== Extraction finished with errors: %s ===",
            "; ".join(failed_steps),
        )
        return 1

    logger.info("=== Extraction finished successfully ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
