
import logging
import os
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text


# Project Directory
BASE_DIR = Path(__file__).resolve().parent.parent  # project root (this file is in etl/)


# Logging
logging.basicConfig(
    filename=BASE_DIR / "data" / "database.log",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)


# Database Configuration (connection string comes from the WAREHOUSE_URL environment variable)
engine = create_engine(os.environ["WAREHOUSE_URL"])


# Files
DATES_FILE = BASE_DIR / "data/warehouse/dim_date.csv"


def load_dates():
    try:
        df = pd.read_csv(DATES_FILE)

        # Convert dates to Python date objects
        df["full_date"] = pd.to_datetime(
            df["full_date"]
        ).dt.date

        records = []

        with engine.begin() as connection:

            # Get existing dates
            existing_dates = connection.execute(
                text("""
                    SELECT DateKey, FullDate
                    FROM dbo.Dim_Date
                """)
            ).fetchall()

            existing_keys = {
                row.DateKey for row in existing_dates
            }

            existing_full_dates = {
                row.FullDate for row in existing_dates
            }

            # Keep only new dates
            for row in df.itertuples(index=False):

                date_key = int(row.date_key)
                full_date = row.full_date

                if (
                    date_key in existing_keys
                    or full_date in existing_full_dates
                ):
                    continue

                records.append({
                    "DateKey": date_key,
                    "FullDate": full_date,
                    "Year": int(row.year),
                    "Month": int(row.month),
                    "Day": int(row.day)
                })

            # Insert only new dates
            if records:
                connection.execute(
                    text("""
                        INSERT INTO dbo.Dim_Date
                        (
                            DateKey,
                            FullDate,
                            Year,
                            Month,
                            Day
                        )
                        VALUES
                        (
                            :DateKey,
                            :FullDate,
                            :Year,
                            :Month,
                            :Day
                        )
                    """),
                    records
                )

        skipped = len(df) - len(records)

        print(f"Successfully loaded new dates: {len(records)}")
        print(f"Skipped existing dates: {skipped}")

        logger.info(
            "Loaded %s new dates; skipped %s existing dates",
            len(records),
            skipped
        )

    except Exception:
        print("Date loading failed!")
        logger.exception("Date loading failed")
        raise


if __name__ == "__main__":
    load_dates()
