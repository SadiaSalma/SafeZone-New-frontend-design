"""
import_news_figures.py - fills the Crime statistics page from our Dhaka newspaper crime dataset.

Run it from the api folder, with the database running:

    # count the dataset again (only needed when the CSV changed) and load it:
    .venv\\Scripts\\python.exe -m scripts.import_news_figures "..\\datasets\\SafeZone_Dhaka_crimes_MERGED_real_and_synthetic_time.csv"

    # just load the saved counts (data/news_crime_figures.json) - also done by init_db:
    .venv\\Scripts\\python.exe -m scripts.import_news_figures

It also removes the old made-up sample figures, so only real counts are shown. Safe to run again.
"""
import sys

from app.db import database_status, get_db
from app.demo import DEMO_SOURCE
from app.modules.crime import news_figures
from app.modules.crime.admin import seed_categories


def main() -> None:
    if not database_status()["ok"]:
        sys.exit("The database is not running. Start it first: Run Task -> 'SafeZone: start database'.")
    db = get_db()
    if len(sys.argv) > 1:
        data = news_figures.build(sys.argv[1])
        print(f"Counted {data['reports_counted']} of {data['rows_in_dataset']} reports into "
              f"{len(data['figures'])} monthly figures -> {news_figures.FIGURES_FILE}")
        print("  left out:", data["left_out"])
    print(f"  crime categories added: {seed_categories(db)}")
    print(f"  sample figures removed: {db.crime_stats.delete_many({'source': DEMO_SOURCE}).deleted_count}")
    result = news_figures.load(db)
    print(f"  loaded: {result}")


if __name__ == "__main__":
    main()
