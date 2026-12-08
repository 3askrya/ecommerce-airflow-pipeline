
import json
import logging
import os
from pathlib import Path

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
PRODUCTS_FILE = BASE_DIR / "data/raw/products.json"


def load_products():
    try:
        with open(PRODUCTS_FILE, "r", encoding="utf-8") as file:
            products = json.load(file)

        with engine.begin() as connection:

            # Get existing ProductIDs
            existing_ids = set(
                connection.execute(
                    text("SELECT ProductID FROM dbo.Dim_Product")
                ).scalars().all()
            )

            # Keep only new products
            new_products = [
                product for product in products
                if int(product["id"]) not in existing_ids
            ]

            records = [
                {
                    "ProductID": int(product["id"]),
                    "ProductName": product["title"][:150],
                    "Category": product["category"][:100],
                    "Price": product["price"]
                }
                for product in new_products
            ]

            # Insert only new products
            if records:
                connection.execute(
                    text("""
                        INSERT INTO dbo.Dim_Product
                        (ProductID, ProductName, Category, Price)
                        VALUES
                        (:ProductID, :ProductName, :Category, :Price)
                    """),
                    records
                )

        skipped = len(products) - len(records)

        print(f"Successfully loaded new products: {len(records)}")
        print(f"Skipped existing products: {skipped}")

        logger.info(
            "Loaded %s new products; skipped %s existing products",
            len(records),
            skipped
        )

    except Exception:
        print("Product loading failed!")
        logger.exception("Product loading failed")
        raise


if __name__ == "__main__":
    load_products()
