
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
SALES_FILE = BASE_DIR / "data/warehouse/fact_sales.csv"
REJECTED_FILE = BASE_DIR / "data/rejected/fact_sales_unknown_product.csv"


def load_sales():

    try:
        # Read sales data
        df = pd.read_csv(SALES_FILE)

        # Check duplicate OrderIDs in source
        if df["order_id"].duplicated().any():
            raise ValueError("Duplicate OrderIDs found in source file.")

        with engine.begin() as connection:

            # Get existing orders from database
            existing_orders = set(
                connection.execute(
                    text("SELECT OrderID FROM dbo.Fact_Sales")
                ).scalars().all()
            )

            # Keep only new orders
            new_sales = df[
                ~df["order_id"].isin(existing_orders)
            ].copy()

            skipped = len(df) - len(new_sales)

            # Read product mapping
            products = pd.read_sql(
                text("""
                    SELECT ProductID, ProductKey, Price
                    FROM dbo.Dim_Product
                """),
                connection
            )

            # Read valid customer and date keys
            customers = pd.read_sql(
                text("SELECT CustomerKey FROM dbo.Dim_Customer"),
                connection
            )

            dates = pd.read_sql(
                text("SELECT DateKey FROM dbo.Dim_Date"),
                connection
            )

            # Separate unknown products
            known_product_ids = set(products["ProductID"])

            rejected = new_sales[
                ~new_sales["product_id"].isin(known_product_ids)
            ].copy()

            valid = new_sales[
                new_sales["product_id"].isin(known_product_ids)
            ].copy()

            # Save rejected records without losing old records
            if not rejected.empty:

                rejected["reject_reason"] = "unknown_product"

                REJECTED_FILE.parent.mkdir(
                    parents=True,
                    exist_ok=True
                )

                if REJECTED_FILE.exists():
                    old_rejected = pd.read_csv(REJECTED_FILE)

                    rejected = pd.concat(
                        [old_rejected, rejected],
                        ignore_index=True
                    ).drop_duplicates(subset=["order_id"])

                rejected.to_csv(
                    REJECTED_FILE,
                    index=False,
                    encoding="utf-8-sig"
                )

            # Validate customer keys
            known_customer_keys = set(customers["CustomerKey"])

            if not valid["customer_key"].isin(
                known_customer_keys
            ).all():
                raise ValueError("Some customer keys do not exist.")

            # Validate date keys
            known_date_keys = set(dates["DateKey"])

            if not valid["date_key"].isin(
                known_date_keys
            ).all():
                raise ValueError("Some date keys do not exist.")

            # Map ProductID to ProductKey and UnitPrice
            valid = valid.merge(
                products,
                left_on="product_id",
                right_on="ProductID",
                how="left",
                validate="many_to_one"
            )

            # Calculate TotalAmount
            valid["TotalAmount"] = (
                valid["quantity"] * valid["Price"]
                * (1 - valid["discount_pct"] / 100)
                + valid["shipping_cost"]
            )

            # Prepare records
            records = []

            for _, row in valid.iterrows():

                records.append({
                    "OrderID": row["order_id"],
                    "CustomerKey": int(row["customer_key"]),
                    "ProductKey": int(row["ProductKey"]),
                    "DateKey": int(row["date_key"]),
                    "Quantity": int(row["quantity"]),
                    "UnitPrice": float(row["Price"]),
                    "TotalAmount": round(
                        float(row["TotalAmount"]), 2
                    ),
                    "OrderStatus": row["order_status"],
                    "ShippingCost": float(row["shipping_cost"]),
                    "DiscountPct": float(row["discount_pct"])
                })

            # Insert only new sales
            if records:

                connection.execute(
                    text("""
                        INSERT INTO dbo.Fact_Sales
                        (
                            OrderID,
                            CustomerKey,
                            ProductKey,
                            DateKey,
                            Quantity,
                            UnitPrice,
                            TotalAmount,
                            OrderStatus,
                            ShippingCost,
                            DiscountPct
                        )
                        VALUES
                        (
                            :OrderID,
                            :CustomerKey,
                            :ProductKey,
                            :DateKey,
                            :Quantity,
                            :UnitPrice,
                            :TotalAmount,
                            :OrderStatus,
                            :ShippingCost,
                            :DiscountPct
                        )
                    """),
                    records
                )

        print(f"Successfully loaded new sales: {len(records)}")
        print(f"Skipped existing sales: {skipped}")
        print(f"Rejected unknown products: {len(rejected)}")

        logger.info(
            "Incremental load: %s new sales, %s existing sales skipped, %s rejected",
            len(records),
            skipped,
            len(rejected)
        )

    except Exception:
        print("Sales loading failed!")
        logger.exception("Sales loading failed")
        raise


if __name__ == "__main__":
    load_sales()
