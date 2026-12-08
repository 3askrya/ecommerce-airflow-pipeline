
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
CUSTOMERS_FILE = BASE_DIR / "data/warehouse/dim_customer.csv"


def load_customers():
    try:
        df = pd.read_csv(CUSTOMERS_FILE)

        # Standardize CustomerID
        df["customer_id"] = df["customer_id"].astype(str)

        with engine.begin() as connection:

            # Get existing CustomerIDs
            existing_ids = set(
                connection.execute(
                    text("SELECT CustomerID FROM dbo.Dim_Customer")
                ).scalars().all()
            )

            # Keep only new customers
            new_df = df[
                ~df["customer_id"].isin(existing_ids)
            ].copy()

            records = [
                {
                    "CustomerKey": int(row.customer_key),
                    "CustomerID": str(row.customer_id),
                    "CustomerName": f"{row.first_name} {row.last_name}",
                    "Email": row.email,
                    "Country": row.country
                }
                for row in new_df.itertuples(index=False)
            ]

            # Insert only new customers
            if records:
                connection.execute(
                    text("SET IDENTITY_INSERT dbo.Dim_Customer ON")
                )

                try:
                    connection.execute(
                        text("""
                            INSERT INTO dbo.Dim_Customer
                            (
                                CustomerKey,
                                CustomerID,
                                CustomerName,
                                Email,
                                Country
                            )
                            VALUES
                            (
                                :CustomerKey,
                                :CustomerID,
                                :CustomerName,
                                :Email,
                                :Country
                            )
                        """),
                        records
                    )
                finally:
                    connection.execute(
                        text("SET IDENTITY_INSERT dbo.Dim_Customer OFF")
                    )

        skipped = len(df) - len(records)

        print(f"Successfully loaded new customers: {len(records)}")
        print(f"Skipped existing customers: {skipped}")

        logger.info(
            "Loaded %s new customers; skipped %s existing customers",
            len(records),
            skipped
        )

    except Exception:
        print("Customer loading failed!")
        logger.exception("Customer loading failed")
        raise


if __name__ == "__main__":
    load_customers()
