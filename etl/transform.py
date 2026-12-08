"""Transform stage: the notebook code, unchanged, wrapped in clean_data().

Only these lines differ from the notebook: the file paths (RAW_DIR, WAREHOUSE_DIR,
REJECTED_DIR) and one raise after the quality checks so the Airflow task fails.
"""
from pathlib import Path

# project root: this file lives in <project>/etl/
BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
WAREHOUSE_DIR = BASE_DIR / "data" / "warehouse"
REJECTED_DIR = BASE_DIR / "data" / "rejected"

import os
import numpy as np
import pandas as pd
pd.set_option("display.max_columns", None)
pd.set_option("display.width", 150)

def fix_date(value):
    if pd.isna(value):
        return pd.NaT
    for date_format in ["%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m-%d-%Y"]:
        try:
            return pd.to_datetime(value, format=date_format)
        except ValueError:
            pass
    return pd.NaT


def clean_data():
    customers = pd.read_csv(RAW_DIR / "customers.csv", dtype={"phone": str, "postal_code": str})
    orders = pd.read_csv(RAW_DIR / "orders.csv")

    print("customers:", len(customers))
    print("orders:", len(orders))

    customers.head()

    orders.head()

    customers["customer_id"] = customers["customer_id"].str.strip().str.upper()
    customers["first_name"] = customers["first_name"].str.strip().str.title()
    customers["last_name"] = customers["last_name"].str.strip().str.title()
    customers["email"] = customers["email"].str.strip().str.lower()
    customers["phone"] = customers["phone"].str.strip().str.replace("+20", "0", regex=False)
    customers["signup_date"] = customers["signup_date"].apply(fix_date)
    customers["birth_date"] = customers["birth_date"].apply(fix_date)
    customers["last_login_date"] = customers["last_login_date"].apply(fix_date)

    # a valid Egyptian mobile number starts with 01, anything else is a wrong number
    customers.loc[~customers["phone"].str.startswith("01", na=False), "phone"] = np.nan

    customers[["email", "phone", "gender", "city", "address_line"]] = customers[["email", "phone", "gender", "city", "address_line"]].fillna("Unknown")

    customers.isna().sum()

    orders["order_id"] = orders["order_id"].str.strip().str.upper()
    orders["customer_id"] = orders["customer_id"].str.strip().str.upper()
    orders["payment_method"] = orders["payment_method"].str.strip().str.lower().str.replace(" ", "_")
    orders["status"] = orders["status"].str.strip().str.lower()
    orders["quantity"] = pd.to_numeric(orders["quantity"], errors="coerce")
    orders["order_date"] = orders["order_date"].apply(fix_date)
    orders["delivery_date"] = orders["delivery_date"].apply(fix_date)

    # no coupon / not returned are real values, not missing data
    orders[["coupon_code", "return_reason"]] = orders[["coupon_code", "return_reason"]].fillna("none")

    print("rows before:", len(orders))
    orders = orders.drop_duplicates().reset_index(drop=True)
    print("rows after removing duplicates:", len(orders))

    # some customers appear twice with different phone numbers, so we put the valid phone first and keep it
    dim_customer = customers.sort_values(["customer_id", "phone"]).drop_duplicates(subset="customer_id").copy()
    dim_customer = dim_customer.reset_index(drop=True)
    dim_customer["customer_key"] = np.arange(1, len(dim_customer) + 1)

    dim_customer = dim_customer[["customer_key", "customer_id", "first_name", "last_name",
                                 "email", "phone", "gender", "birth_date", "city", "governorate",
                                 "address_line", "postal_code", "country", "signup_date",
                                 "last_login_date", "customer_segment", "loyalty_points",
                                 "acquisition_channel", "preferred_language", "preferred_payment",
                                 "newsletter_subscribed", "email_verified", "device_type"]]
    dim_customer.head()

    first_year = orders["order_date"].min().year
    last_year = orders["order_date"].max().year
    print(first_year, "->", last_year)

    all_days = pd.date_range(start=f"{first_year}-01-01", end=f"{last_year}-12-31")

    dim_date = pd.DataFrame({"full_date": all_days})
    dim_date["date_key"] = dim_date["full_date"].dt.strftime("%Y%m%d").astype(int)
    dim_date["day"] = dim_date["full_date"].dt.day
    dim_date["month"] = dim_date["full_date"].dt.month
    dim_date["month_name"] = dim_date["full_date"].dt.month_name()
    dim_date["quarter"] = dim_date["full_date"].dt.quarter
    dim_date["year"] = dim_date["full_date"].dt.year
    dim_date["day_name"] = dim_date["full_date"].dt.day_name()
    dim_date["is_weekend"] = np.where(dim_date["full_date"].dt.dayofweek >= 5, 1, 0)

    dim_date.head()

    sales = orders.copy()

    sales = sales.merge(dim_customer[["customer_key", "customer_id"]],
                        on="customer_id", how="left")

    sales.head()

    sales["reject_reason"] = ""

    no_date = sales["order_date"].isna()
    bad_qty = sales["quantity"].isna() | (sales["quantity"] <= 0)
    no_customer = sales["customer_key"].isna()

    sales.loc[no_date & (sales["reject_reason"] == ""), "reject_reason"] = "invalid_date"
    sales.loc[bad_qty & (sales["reject_reason"] == ""), "reject_reason"] = "invalid_quantity"
    sales.loc[no_customer & (sales["reject_reason"] == ""), "reject_reason"] = "unknown_customer"

    sales["reject_reason"].value_counts()

    rejected_sales = sales[sales["reject_reason"] != ""]
    good_sales = sales[sales["reject_reason"] == ""].copy()

    print("good rows:", len(good_sales))
    print("rejected rows:", len(rejected_sales))
    rejected_sales

    good_sales["date_key"] = good_sales["order_date"].dt.strftime("%Y%m%d").astype(int)
    good_sales["customer_key"] = good_sales["customer_key"].astype(int)
    good_sales["quantity"] = good_sales["quantity"].astype(int)
    good_sales["delivery_days"] = good_sales["delivery_days"].astype("Int64")
    good_sales["customer_rating"] = good_sales["customer_rating"].astype("Int64")

    good_sales = good_sales.rename(columns={"status": "order_status"})
    good_sales = good_sales.drop_duplicates(subset=["order_id", "product_id"])

    fact_sales = good_sales[["order_id", "customer_key", "product_id", "date_key", "order_time", "quantity",
                             "payment_method", "order_status", "shipping_method", "shipping_cost",
                             "discount_pct", "coupon_code", "sales_channel", "device_type",
                             "delivery_date", "delivery_days", "is_returned", "return_reason",
                             "customer_rating", "gift_wrap", "currency"]]
    fact_sales = fact_sales.reset_index(drop=True)
    fact_sales.insert(0, "sales_key", np.arange(1, len(fact_sales) + 1))

    fact_sales.head()

    checks = {
        "fact_sales is not empty": len(fact_sales) > 0,
        "all customer_key exist in dim_customer": fact_sales["customer_key"].isin(dim_customer["customer_key"]).all(),
        "all date_key exist in dim_date": fact_sales["date_key"].isin(dim_date["date_key"]).all(),
        "no duplicate order lines": not fact_sales.duplicated(subset=["order_id", "product_id"]).any(),
        "no duplicate customers": not dim_customer["customer_id"].duplicated().any(),
        "all quantities are positive": (fact_sales["quantity"] > 0).all(),
    }

    for name, result in checks.items():
        print("PASS" if result else "FAIL", "-", name)
    failed = [name for name, result in checks.items() if not result]
    if failed:
        raise ValueError("Quality checks failed: " + "; ".join(failed))

    os.makedirs(WAREHOUSE_DIR, exist_ok=True)
    os.makedirs(REJECTED_DIR, exist_ok=True)

    files_to_save = {
        "dim_customer": dim_customer,
        "dim_date": dim_date,
        "fact_sales": fact_sales,
    }

    for name, table in files_to_save.items():
        table.to_csv(WAREHOUSE_DIR / f"{name}.csv", index=False)
        print("saved", name + ".csv", "-", len(table), "rows")

    if len(rejected_sales) > 0:
        rejected_sales.to_csv(REJECTED_DIR / "fact_sales_rejected.csv", index=False)
        print("saved fact_sales_rejected.csv -", len(rejected_sales), "rows")
