"""Load cities (population ≥ 15,000) from the GeoNames dump into taxonomy.places.

GeoNames is free under CC BY 4.0 (official download, no scraping); the UI credits it.
Run: uv run python -m app.modules.taxonomy.load_places
Upserts, never deletes, so places that members point at stay valid.
"""

import io
import urllib.request
import zipfile

from sqlalchemy import create_engine, text

from app.core.config import settings

URL = "https://download.geonames.org/export/dump/cities15000.zip"


def main() -> None:
    with urllib.request.urlopen(URL, timeout=120) as r:  # noqa: S310 (fixed https URL)
        data = r.read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        lines = z.read("cities15000.txt").decode("utf-8").splitlines()
    rows = [
        {"id": int(f[0]), "n": f[1], "a": f[2], "alt": [x for x in f[3].split(",") if x][:50],
         "cc": f[8], "a1": f[10] or None, "lat": float(f[4]), "lon": float(f[5]),
         "pop": int(f[14] or 0), "tz": f[17],
         "s": "|" + "|".join([f[1], f[2], *f[3].split(",")]).lower() + "|"}
        for f in (line.split("\t") for line in lines)
        if f[17] and len(f[8]) == 2
    ]
    # The app role can only read taxonomy; the loader writes as the owner.
    with create_engine(settings.migration_database_url).begin() as c:
        c.execute(
            text("INSERT INTO taxonomy.places (geonames_id, name, ascii_name, alt_names,"
                 " country_code, admin1, lat, lon, population, timezone, search_names)"
                 " VALUES (:id, :n, :a, :alt, :cc, :a1, :lat, :lon, :pop, :tz, :s)"
                 " ON CONFLICT (geonames_id) DO UPDATE SET name = EXCLUDED.name,"
                 " ascii_name = EXCLUDED.ascii_name, alt_names = EXCLUDED.alt_names,"
                 " country_code = EXCLUDED.country_code, admin1 = EXCLUDED.admin1,"
                 " lat = EXCLUDED.lat, lon = EXCLUDED.lon, population = EXCLUDED.population,"
                 " timezone = EXCLUDED.timezone, search_names = EXCLUDED.search_names"),
            rows,
        )
    print(f"Loaded {len(rows)} places from GeoNames.")


if __name__ == "__main__":
    main()
