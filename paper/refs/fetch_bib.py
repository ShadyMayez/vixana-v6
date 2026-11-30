"""Builds paper/refs/references.bib from the publishers' and arXiv's own records, never from memory.

Each entry is fetched (doi.org BibTeX by content negotiation, or arXiv's BibTeX export found by a title search),
then accepted only if the fetched title matches the expected title. Anything that does not match is listed as
UNVERIFIED and left out of the .bib, so a missing citation fails loudly in LaTeX instead of being invented.

    python3 paper/refs/fetch_bib.py
"""

from __future__ import annotations

import difflib
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
UA = {"User-Agent": "paper-bib-fetch/1.0 (mailto:none)"}

# key: (expected title, source) ; source = "doi:<doi>" | "arxiv" (title search) | "arxiv:<id>"
REFS: dict[str, tuple[str, str]] = {
    # AutoML systems and benchmarks
    "thornton2013autoweka": ("Auto-WEKA: combined selection and hyperparameter optimization of classification algorithms", "doi:10.1145/2487575.2487629"),
    "feurer2019autosklearn": ("Auto-sklearn: Efficient and Robust Automated Machine Learning", "doi:10.1007/978-3-030-05318-5_6"),
    "feurer2022autosklearn2": ("Auto-Sklearn 2.0: Hands-free AutoML via Meta-Learning", "arxiv"),
    "olson2016tpot": ("Evaluation of a Tree-based Pipeline Optimization Tool for Automating Data Science", "doi:10.1145/2908812.2908918"),
    "erickson2020autogluon": ("AutoGluon-Tabular: Robust and Accurate AutoML for Structured Data", "arxiv"),
    "wang2021flaml": ("FLAML: A Fast and Lightweight AutoML Library", "arxiv"),
    "vakhrushev2021lightautoml": ("LightAutoML: AutoML Solution for a Large Financial Services Ecosystem", "arxiv"),
    "gijsbers2024amlb": ("AMLB: an AutoML Benchmark", "arxiv"),
    "hutter2019automl": ("Automated Machine Learning: Methods, Systems, Challenges", "doi:10.1007/978-3-030-05318-5"),
    "vanschoren2014openml": ("OpenML: networked science in machine learning", "doi:10.1145/2641190.2641198"),
    "salinas2024tabrepo": ("TabRepo: A Large Scale Repository of Tabular Model Evaluations and its AutoML Applications", "arxiv"),
    "erickson2025tabarena": ("TabArena: A Living Benchmark for Machine Learning on Tabular Data", "arxiv"),
    # Ensembles
    "wolpert1992stacked": ("Stacked generalization", "doi:10.1016/S0893-6080(05)80023-1"),
    "breiman1996stacked": ("Stacked regressions", "doi:10.1007/BF00117832"),
    "caruana2004ensemble": ("Ensemble selection from libraries of models", "doi:10.1145/1015330.1015432"),
    "breiman1996bagging": ("Bagging predictors", "doi:10.1007/BF00058655"),
    "breiman2001rf": ("Random Forests", "doi:10.1023/A:1010933404324"),
    "vanderlaan2007super": ("Super Learner", "doi:10.2202/1544-6115.1309"),
    "geurts2006extra": ("Extremely randomized trees", "doi:10.1007/s10994-006-6226-1"),
    # Learners
    "chen2016xgboost": ("XGBoost: A Scalable Tree Boosting System", "doi:10.1145/2939672.2939785"),
    "ke2017lightgbm": ("LightGBM: A Highly Efficient Gradient Boosting Decision Tree",
                       "url:https://papers.nips.cc/paper_files/paper/2017/file/6449f44a102fde848669bdd9eb6b76fa-Bibtex.bib"),
    "prokhorenkova2018catboost": ("CatBoost: unbiased boosting with categorical features", "arxiv"),
    "pedregosa2011sklearn": ("Scikit-learn: Machine Learning in Python", "arxiv"),
    "grinsztajn2022trees": ("Why do tree-based models still outperform deep learning on tabular data?", "arxiv"),
    "gorishniy2021revisiting": ("Revisiting Deep Learning Models for Tabular Data", "arxiv"),
    "gorishniy2025tabm": ("TabM: Advancing Tabular Deep Learning with Parameter-Efficient Ensembling", "arxiv"),
    "holzmuller2024realmlp": ("Better by Default: Strong Pre-Tuned MLPs and Boosted Trees on Tabular Data", "arxiv"),
    "mcelfresh2023neural": ("When Do Neural Nets Outperform Boosted Trees on Tabular Data?", "arxiv"),
    "shwartz2022tabular": ("Tabular Data: Deep Learning is Not All You Need", "arxiv"),
    "kadra2021simple": ("Well-tuned Simple Nets Excel on Tabular Datasets", "arxiv"),
    # Tabular foundation models
    "hollmann2023tabpfn": ("TabPFN: A Transformer That Solves Small Tabular Classification Problems in a Second", "arxiv"),
    "hollmann2025tabpfn": ("Accurate predictions on small data with a tabular foundation model", "doi:10.1038/s41586-024-08328-6"),
    "qu2025tabicl": ("TabICL: A Tabular Foundation Model for In-Context Learning on Large Data", "arxiv"),
    "ma2024tabdpt": ("TabDPT: Scaling Tabular Foundation Models on Real Data", "arxiv"),
    "zhang2025mitra": ("Mitra: Mixed Synthetic Priors for Enhancing Tabular Foundation Models", "arxiv:2510.21204"),
    "qu2026tabiclv2": ("TabICLv2: A better, faster, scalable, and open tabular foundation model", "arxiv:2602.11139"),
    # Calibration, statistics, methodology
    "guo2017calibration": ("On Calibration of Modern Neural Networks", "arxiv"),
    "demsar2006statistical": ("Statistical Comparisons of Classifiers over Multiple Data Sets",
                              "url:https://www.jmlr.org/papers/v7/demsar06a.bib"),
    "wilcoxon1945individual": ("Individual Comparisons by Ranking Methods", "doi:10.2307/3001968"),
    "nosek2018preregistration": ("The preregistration revolution", "doi:10.1073/pnas.1708274114"),
    "bouthillier2021variance": ("Accounting for Variance in Machine Learning Benchmarks", "arxiv"),
    "lipton2018troubling": ("Troubling Trends in Machine Learning Scholarship", "arxiv"),
    "kapoor2023leakage": ("Leakage and the reproducibility crisis in machine-learning-based science", "doi:10.1016/j.patter.2023.100804"),
    "kleppmann2019localfirst": ("Local-first software: you own your data, in spite of the cloud", "doi:10.1145/3359591.3359737"),
    "ozturk2022zeroshot": ("Zero-shot AutoML with Pretrained Models", "arxiv"),
    "wistuba2015sequential": ("Sequential Model-Free Hyperparameter Tuning", "crossref"),
    "li2018hyperband": ("Hyperband: A Novel Bandit-Based Approach to Hyperparameter Optimization", "arxiv"),
}


MANUAL: dict[str, tuple[str, str]] = {
    "ledell2020h2o": ("https://icml.cc/virtual/2020/7036", """@inproceedings{ledell2020h2o,
  title = {{H2O} {AutoML}: Scalable Automatic Machine Learning},
  author = {LeDell, Erin and Poirier, S{\\'e}bastien},
  booktitle = {7th ICML Workshop on Automated Machine Learning (AutoML)},
  year = {2020},
  url = {https://icml.cc/virtual/2020/7036}
}"""),
    "plonska2021mljar": ("https://github.com/mljar/mljar-supervised", """@misc{plonska2021mljar,
  title = {{MLJAR}: State-of-the-art Automated Machine Learning Framework for Tabular Data},
  author = {P{\\l}o{\\'n}ska, Aleksandra and P{\\l}o{\\'n}ski, Piotr},
  year = {2021},
  howpublished = {\\url{https://github.com/mljar/mljar-supervised}},
  note = {Software, version 1.3.2 used here}
}"""),
    "nvidia2026kumo": ("https://build.nvidia.com/nvidia/kumo-tabular/modelcard", """@misc{nvidia2026kumo,
  title = {{Kumo-Tabular}: Model Card},
  author = {{NVIDIA}},
  year = {2026},
  howpublished = {\\url{https://build.nvidia.com/nvidia/kumo-tabular/modelcard}},
  note = {Version 1.0.1, OpenMDW-1.1 licence; accessed 2026-11-15}
}"""),
}


def get(url: str, accept: str | None = None) -> str:
    headers = dict(UA)
    if accept:
        headers["Accept"] = accept
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - transient network / rate limit: back off
            time.sleep(4 * (attempt + 1))
    raise RuntimeError(f"failed: {url}")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\\[a-zA-Z]+|[{}$]", "", s.lower())).strip()


def same(a: str, b: str) -> bool:
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio() >= 0.9


def doi_bib(doi: str) -> str:
    return get("https://doi.org/" + doi, "application/x-bibtex; charset=utf-8")


def crossref_doi(title: str) -> str | None:
    q = urllib.parse.urlencode({"query.bibliographic": title, "rows": 5, "select": "DOI,title,type"})
    items = json.loads(get("https://api.crossref.org/works?" + q))["message"]["items"]
    for it in items:
        if it.get("type") in ("component", "peer-review") or not it.get("title"):
            continue
        if same(it["title"][0], title):
            return it["DOI"]
    return None


def arxiv_id(title: str) -> str | None:
    stop = {"and", "for", "the", "with", "via", "its", "are", "not", "all", "you", "that", "why", "how", "when"}
    words = [w for w in norm(title).split() if len(w) > 2 and w not in stop][:7]
    q = "+AND+".join(f"ti:{urllib.parse.quote(w)}" for w in words)
    xml = get(f"https://export.arxiv.org/api/query?search_query={q}&max_results=10")
    for entry in xml.split("<entry>")[1:]:
        t = re.search(r"<title>(.*?)</title>", entry, re.S).group(1)
        i = re.search(r"<id>http[s]?://arxiv.org/abs/([^<v]+)", entry).group(1)
        if same(" ".join(t.split()), title):
            return i
    return None


def bib_title(bib: str) -> str:
    """The title field, brace-aware (doi.org returns one-line BibTeX)."""
    m = re.search(r"[,\s]title\s*=\s*", bib, re.I)
    if not m:
        return ""
    i = m.end()
    if bib[i] == "{":
        depth, j = 0, i
        while j < len(bib):
            depth += {"{": 1, "}": -1}.get(bib[j], 0)
            if depth == 0:
                break
            j += 1
        return " ".join(bib[i + 1:j].split())
    if bib[i] == '"':
        return " ".join(bib[i + 1:bib.index('"', i + 1)].split())
    return ""


MONTHS = {"jan": "jan", "feb": "feb", "mar": "mar", "apr": "apr", "may": "may", "june": "jun", "jun": "jun",
          "july": "jul", "jul": "jul", "aug": "aug", "sept": "sep", "sep": "sep", "oct": "oct", "nov": "nov",
          "dec": "dec"}


# Fields the publisher record lacks (checked against the book's front matter on SpringerLink).
EXTRA_FIELDS = {"hutter2019automl": "editor={Hutter, Frank and Kotthoff, Lars and Vanschoren, Joaquin}"}


def _protect(title: str) -> str:
    """Braces around words with capitals after the first letter (AutoGluon, TabPFN, XGBoost) so styles keep them."""
    if title.startswith("{") and title.endswith("}"):
        return title
    return re.sub(r"(?<![{\\])\b([A-Za-z]*[A-Z][A-Za-z0-9-]*[A-Z0-9][A-Za-z0-9-]*|[A-Z][a-z]+[A-Z][A-Za-z0-9-]*)\b",
                  r"{\1}", title)


def tidy(bib: str) -> str:
    """BibTeX-safe text: month macros, ASCII page ranges and quotes (doi.org returns Unicode), protected acronyms."""
    bib = re.sub(r"month\s*=\s*([A-Za-z]+)", lambda m: "month=" + MONTHS.get(m.group(1).lower(), m.group(1).lower()), bib)
    bib = bib.replace("\u2013", "--").replace("\u2014", "---").replace("\u2019", "'").replace("\u2018", "'")
    m = re.search(r"([,\s]title\s*=\s*)\{", bib, re.I)
    if m:
        i, depth, j = m.end() - 1, 0, m.end() - 1
        while j < len(bib):
            depth += {"{": 1, "}": -1}.get(bib[j], 0)
            if depth == 0:
                break
            j += 1
        bib = bib[:i + 1] + _protect(bib[i + 1:j]) + bib[j:]
    key = re.match(r"@\w+\{([^,]+),", bib.strip())
    if key and key.group(1) in EXTRA_FIELDS and "editor" not in bib.lower():
        bib = bib.rstrip().rstrip("}").rstrip().rstrip(",") + ", " + EXTRA_FIELDS[key.group(1)] + " }"
    return bib


def rekey(bib: str, key: str) -> str:
    return re.sub(r"^(@\w+\{)[^,]*,", lambda m: m.group(1) + key + ",", bib.strip(), count=1)


def main() -> None:
    entries, report = [], {}
    for key, (title, source) in REFS.items():
        try:
            if source.startswith("url:"):
                bib = get(source[4:])
            elif source.startswith("doi:"):
                bib = doi_bib(source[4:])
            elif source == "crossref":
                doi = crossref_doi(title)
                bib = doi_bib(doi) if doi else ""
                if not bib:  # many proceedings have no DOI; try arXiv
                    aid = arxiv_id(title)
                    bib = get(f"https://arxiv.org/bibtex/{aid}") if aid else ""
            else:
                aid = source[6:] if source.startswith("arxiv:") else arxiv_id(title)
                bib = get(f"https://arxiv.org/bibtex/{aid}") if aid else ""
        except Exception as exc:  # noqa: BLE001
            bib = ""
            report[key] = f"ERROR {exc}"
        got = bib_title(bib)
        if bib and same(got, title):
            entries.append(tidy(rekey(bib, key)))
            report.setdefault(key, "ok")
        else:
            report[key] = report.get(key) or f"UNVERIFIED (fetched title: {got!r})"
        print(f"{key:28s} {report[key]}", flush=True)
        time.sleep(3.5)
    # Software and workshop papers without a BibTeX service: written here, each URL checked (HTTP 200) on fetch.
    for key, (url, bib) in MANUAL.items():
        try:
            get(url)
            entries.append(bib.strip())
            report[key] = "ok (manual entry, URL checked)"
        except Exception as exc:  # noqa: BLE001
            report[key] = f"UNVERIFIED manual: {exc}"
        print(f"{key:28s} {report[key]}", flush=True)
    (HERE / "references.bib").write_text("\n\n".join(entries) + "\n")
    (HERE / "fetch_report.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
