"""
model.py (crime mix) - loads the crime-type model trained in Google Colab and turns its answer into a ranked list.

The model was trained with ml-crime-analysis/colab/crime_mix_notebook.ipynb on Dhaka crime news reports whose
crime time was REALLY written in the article (no simulated times). Its files are in model_files/:
  crime_mix_REAL.json     classes, areas, the time periods it was trained with, report counts, what kind of model
  crime_mix_REAL.joblib   the trained scikit-learn model (only when the winner was a scikit-learn model)
  model_card.json         data, test scores on 2024-2026 news, what the output means
To use a newly trained model: replace these three files with the ones from Colab and restart the API.

The notebook can pick any of four kinds of winner, and this file can use all of them:
  "count"           smoothed counts (plain numbers in the JSON)
  "logistic"        logistic regression (plain numbers in the JSON)
  "sklearn-joblib"  random forest / gradient boosting (needs scikit-learn, the same version as in Colab)

The result is an ESTIMATED CRIME-CATEGORY DISTRIBUTION: of crimes reported in the news for similar places and times,
the share of each kind. It is NOT the probability that a crime will happen.
"""
import json
import logging
import math
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.errors import AppError
from app.modules.crime_mix import periods

log = logging.getLogger(__name__)
FILES = Path(__file__).parent / "model_files"
WEEKEND = ["yes", "no", "unknown"]          # the order the notebook used
FEW_REPORTS = 20                            # below this, a thana's list leans mostly on the Dhaka-wide pattern

# Names shown to people (the model's own labels are the English keys)
CATEGORY_NAMES = {
    "Snatching / mugging": ("Snatching / mugging", "ছিনতাই"),
    "Robbery / dacoity": ("Robbery / dacoity", "ডাকাতি"),
    "Theft": ("Theft", "চুরি"),
    "Burglary": ("Burglary (house break-in)", "ঘরে সিঁধ কেটে চুরি"),
    "Vehicle theft": ("Vehicle theft", "যানবাহন চুরি"),
    "Murder": ("Murder", "হত্যা"),
    "Assault": ("Assault", "মারধর / হামলা"),
    "Rape / sexual violence": ("Rape / sexual violence", "ধর্ষণ / যৌন সহিংসতা"),
    "Arson / explosives": ("Arson / explosives", "অগ্নিসংযোগ / বিস্ফোরক"),
    "Drugs / smuggling": ("Drugs / smuggling", "মাদক / চোরাচালান"),
    "Other crimes": ("Other crimes", "অন্যান্য অপরাধ"),
}
PERIOD_NAMES_BN = {"Late Night": "গভীর রাত", "Early Morning": "ভোর", "Morning": "সকাল", "Afternoon": "দুপুর–বিকেল",
                   "Evening": "সন্ধ্যা (মাগরিব–এশা)", "After Isha": "এশার পর"}


class CrimeMixModel:
    def __init__(self, folder: Path, source: str = "REAL"):
        self.info = json.loads((folder / f"crime_mix_{source}.json").read_text(encoding="utf-8"))
        self.card = json.loads((folder / "model_card.json").read_text(encoding="utf-8"))["models"][source]
        self.config = self.info["period_config"]
        self.period_names = [p["name"] for p in self.config["periods"]]
        self.classes = self.info["classes"]
        self.kind = self.info["kind"]
        self.estimator = None
        self._city_cache: dict = {}  # (period, weekend, hour) -> Dhaka-wide answer (at most 6 x 2 x 24 entries)
        if self.kind == "sklearn-joblib":
            import joblib  # comes with scikit-learn
            import sklearn
            made_with = json.loads((folder / "model_card.json").read_text(encoding="utf-8"))["scikit_learn"]
            if sklearn.__version__ != made_with:
                log.warning("crime-mix model was saved with scikit-learn %s, this server has %s",
                            made_with, sklearn.__version__)
            self.estimator = joblib.load(folder / f"crime_mix_{source}.joblib")  # our own file, never an upload

    # --- the same features the notebook used (Encoder in Step 5) ---
    def _area_index(self, area: str) -> int:
        areas = self.info["areas"]
        return areas.index(area) if area in areas else areas.index("unknown")

    def _onehot(self, area: str, period: str, weekend: str, hour: int) -> np.ndarray:
        areas = self.info["areas"]
        x = np.zeros(len(areas) + len(self.period_names) + len(WEEKEND) + 2)
        x[self._area_index(area)] = 1
        x[len(areas) + self.period_names.index(period)] = 1
        x[len(areas) + len(self.period_names) + WEEKEND.index(weekend)] = 1
        x[-2], x[-1] = math.sin(2 * math.pi * hour / 24), math.cos(2 * math.pi * hour / 24)
        return x

    def proba(self, area: str, period: str, weekend: str, hour: int) -> np.ndarray:
        """One share per class (same order as self.classes), adding up to 1."""
        k = len(self.classes)
        if self.kind == "count":
            info = self.info
            prior = np.array(info["prior"])
            p = prior.copy()
            if info["use_area"] and area in info["area_counts"]:
                a = np.array(info["area_counts"][area], dtype=float)
                p = (a + info["alpha"] * prior) / (a.sum() + info["alpha"])
            if info["beta"]:
                t = np.array(info["period_counts"].get(period, [0] * k), dtype=float)
                pt = (t + info["alpha_period"] * prior) / (t.sum() + info["alpha_period"])
                p = p * (pt / prior) ** info["beta"]
        elif self.kind == "logistic":
            z = np.array(self.info["coef"]) @ self._onehot(area, period, weekend, hour) + np.array(self.info["intercept"])
            e = np.exp(z - z.max())
            p = np.zeros(k)
            p[self.info["class_index"]] = e / e.sum()
        else:
            if self.info["ordinal"]:
                x = [[self._area_index(area), self.period_names.index(period), WEEKEND.index(weekend), hour]]
            else:
                x = [self._onehot(area, period, weekend, hour)]
            p = np.zeros(k)
            p[self.estimator.classes_] = self.estimator.predict_proba(x)[0]
        return p / p.sum()

    def _all_areas(self, period: str, weekend: str, hour: int) -> tuple[list[str], np.ndarray, np.ndarray]:
        """Every area's answer at once: (area codes, report counts, one row of shares per area).
        Remembered per (period, weekend, hour); scikit-learn models get all areas in ONE call (fast)."""
        key = (period, weekend, hour)
        if key not in self._city_cache:
            weights = self.info.get("area_reports") or {"unknown": 1}
            areas = list(weights)
            w = np.array([weights[a] for a in areas], dtype=float)
            if self.estimator is not None:
                if self.info["ordinal"]:
                    X = [[self._area_index(a), self.period_names.index(period), WEEKEND.index(weekend), hour] for a in areas]
                else:
                    X = [self._onehot(a, period, weekend, hour) for a in areas]
                P = np.zeros((len(areas), len(self.classes)))
                P[:, self.estimator.classes_] = self.estimator.predict_proba(X)
            else:
                P = np.array([self.proba(a, period, weekend, hour) for a in areas])
            self._city_cache[key] = (areas, w, P)
        return self._city_cache[key]

    def city_proba(self, period: str, weekend: str, hour: int) -> np.ndarray:
        """All of Dhaka: every area's answer, weighted by how many reports that area had in the training data
        (busy areas count more, like in reality). "unknown" = reports that named only "Dhaka"."""
        _, w, P = self._all_areas(period, weekend, hour)
        p = (w[:, None] * P).sum(axis=0)
        return p / p.sum()

    def where(self, category: str, when: datetime) -> dict:
        """WHERE is this crime type most likely now? For each thana:
              reports in that thana (dataset)  x  the model's share of this type there at this time
           = how many reports of this type we would expect from that thana at this time; as % of all thanas.
        (Bayes: P(thana | type, time) is proportional to P(thana) x P(type | thana, time).)
        Reports that named only "Dhaka" have no thana, so they are left out here."""
        period = periods.period_for(self.config, when)
        weekend = "yes" if when.weekday() in (4, 5) else "no"
        areas, w, P = self._all_areas(period, weekend, when.hour)
        k = self.classes.index(category)
        keep = [i for i, a in enumerate(areas) if a != "unknown"]
        expected = np.array([w[i] * P[i, k] for i in keep])
        percents = _percents_adding_to_100(expected / expected.sum())
        rows = sorted(({"code": areas[i], "percent": percents[j], "share_there": round(100 * float(P[i, k]), 1),
                        "reports": int(w[i])} for j, i in enumerate(keep)), key=lambda r: -r["percent"])
        return {"period": period, "period_bn": PERIOD_NAMES_BN.get(period, period), "weekend": weekend == "yes",
                "areas": rows}

    def ranked(self, area: str | None, when: datetime) -> dict:
        """The ranked list for a thana code (or None = all of Dhaka) at a Dhaka date and time."""
        period = periods.period_for(self.config, when)
        weekend = "yes" if when.weekday() in (4, 5) else "no"  # Friday and Saturday
        p = self.city_proba(period, weekend, when.hour) if area is None else self.proba(area, period, weekend, when.hour)
        percents = _percents_adding_to_100(p)
        order = sorted(range(len(self.classes)), key=lambda i: -p[i])
        items = []
        for rank, i in enumerate(order, 1):
            en, bn = CATEGORY_NAMES.get(self.classes[i], (self.classes[i], self.classes[i]))
            items.append({"rank": rank, "category": self.classes[i], "name_en": en, "name_bn": bn,
                          "percent": percents[i]})
        return {"period": period, "period_bn": PERIOD_NAMES_BN.get(period, period), "weekend": weekend == "yes",
                "prayer_times": periods.prayer_times(self.config, when.date()), "categories": items}


def _percents_adding_to_100(p: np.ndarray) -> list[float]:
    """Percentages with one decimal that add up to exactly 100.0 (largest remainders get the spare tenths)."""
    tenths = p * 1000
    base = np.floor(tenths).astype(int)
    for i in np.argsort(-(tenths - base))[: 1000 - base.sum()]:
        base[i] += 1
    return [round(int(b) / 10, 1) for b in base]


@lru_cache(maxsize=2)
def get_model(source: str = "REAL") -> CrimeMixModel:
    """Loaded once, on first use (the file is about 17 MB)."""
    try:
        return CrimeMixModel(FILES, source)
    except Exception as e:  # missing files or an incompatible scikit-learn
        log.error("crime-mix model could not be loaded: %s", e)
        raise AppError(503, "crime_mix_unavailable", "The crime-type estimate is not available right now.") from e
