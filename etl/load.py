import subprocess
import sys
import logging
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # project root (this file is in etl/)
SCRIPT_DIR = Path(__file__).resolve().parent

logging.basicConfig(
    filename=BASE_DIR / "data" / "database.log",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)

SCRIPTS = [
    "load_products.py",
    "load_customers.py",
    "load_dates.py",
    "load_sales.py"
]


def main():
    for script in SCRIPTS:
        script_path = SCRIPT_DIR / script

        if not script_path.exists():
            logger.error("File not found: %s", script)
            print(f"File not found: {script}")
            raise FileNotFoundError(f"File not found: {script}")

        print(f"Running {script}...")

        result = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=BASE_DIR,
            capture_output=True,
            text=True
        )
        print(result.stdout)

        if result.returncode != 0:
            logger.error("Failed to run %s", script)
            print(result.stderr)
            print(f"Failed: {script}")
            raise RuntimeError(f"Failed to run {script}")

        logger.info("Finished running %s", script)

    print("All loading scripts completed successfully!")
    logger.info("All loading scripts completed successfully")


def load_to_db():
    """Entry point for the Airflow task: raises if any loading script fails."""
    main()


if __name__ == "__main__":
    main()