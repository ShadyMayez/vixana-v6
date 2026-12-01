"""Builds paper-v5-agents/refs/references.bib, never from memory.

New entries: arXiv's own BibTeX export (https://arxiv.org/bibtex/<id>), accepted only if the exported title matches the
title in the arXiv API record (papers/arxiv_meta.xml, papers/meta2.xml), with the key renamed. A venue note is added
only where the fetched PDF prints the venue (papers/STUDY.md). Entries shared with the V6 paper are copied verbatim
from paper/refs/references.bib (verified there, paper/refs/fetch_report.json).

    python3 paper-v5-agents/refs/fetch_bib.py
"""
import difflib, json, re, time, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NEW = {  # key: (arXiv id, venue note printed in the PDF or None)
    "trirat2025automlagent": ("2410.02958", "ICML 2025"), "jiang2025aide": ("2502.13138", None),
    "chan2025mlebench": ("2410.07095", "ICLR 2025"), "huang2024mlagentbench": ("2310.03302", None),
    "guo2024dsagent": ("2402.17453", "ICML 2024"), "hong2024datainterpreter": ("2402.18679", None),
    "li2024autokaggle": ("2410.20424", None), "hollmann2023caafe": ("2305.03403", "NeurIPS 2023"),
    "fang2025mlzero": ("2505.13941", None), "jing2025dsbench": ("2409.07703", "ICLR 2025"),
    "grosnit2024agentk": ("2411.03562", None), "chi2024sela": ("2410.17238", None),
    "cemri2025mast": ("2503.13657", "NeurIPS 2025 Datasets and Benchmarks Track"),
    "kapoor2024agents": ("2407.01502", None), "zhu2025abc": ("2507.02825", None),
    "li2024moreagents": ("2402.05120", "Transactions on Machine Learning Research, 10/2024"),
    "huang2024selfcorrect": ("2310.01798", "ICLR 2024"), "smit2024mad": ("2311.17371", "ICML 2024"),
    "chen2024overthinking": ("2412.21187", None), "yang2025qwen3": ("2505.09388", None),
    "luccioni2024power": ("2311.16863", "ACM FAccT 2024"), "tornede2024automl": ("2306.08107", None),
    "belcak2025slm": ("2506.02153", None), "xia2024agentless": ("2407.01489", None),
}
V6_KEYS = ["erickson2020autogluon", "gijsbers2024amlb", "feurer2019autosklearn", "feurer2022autosklearn2", "wang2021flaml",
           "thornton2013autoweka", "olson2016tpot", "hutter2019automl", "salinas2024tabrepo", "erickson2025tabarena",
           "vakhrushev2021lightautoml", "ledell2020h2o", "plonska2021mljar", "caruana2004ensemble", "wolpert1992stacked",
           "breiman1996bagging", "grinsztajn2022trees", "shwartz2022tabular", "hollmann2025tabpfn", "qu2026tabiclv2",
           "nvidia2026kumo", "kapoor2023leakage", "nosek2018preregistration", "demsar2006statistical",
           "wilcoxon1945individual", "vanschoren2014openml", "kleppmann2019localfirst", "chen2016xgboost",
           "ke2017lightgbm", "prokhorenkova2018catboost", "bouthillier2021variance", "lipton2018troubling"]
ns = {"a": "http://www.w3.org/2005/Atom"}
api = {}
for fn in ("arxiv_meta.xml", "meta2.xml"):
    for e in ET.parse(HERE.parent / "papers" / fn).getroot().findall("a:entry", ns):
        api[e.find("a:id", ns).text.rsplit("/", 1)[-1].split("v")[0]] = " ".join(e.find("a:title", ns).text.split())
norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
out, report = [], {}
for key, (aid, venue) in NEW.items():
    req = urllib.request.Request(f"https://arxiv.org/bibtex/{aid}", headers={"User-Agent": "paper-bib-fetch/1.0"})
    bib = urllib.request.urlopen(req, timeout=60).read().decode()
    title = re.search(r"title\s*=\s*\{(.+?)\},\s*\n", bib, re.S).group(1)
    ratio = difflib.SequenceMatcher(None, norm(title), norm(api[aid])).ratio()
    report[key] = {"arxiv": aid, "fetched_title": " ".join(title.split()), "api_title": api[aid], "match": round(ratio, 3)}
    if ratio < 0.95:
        report[key]["status"] = "UNVERIFIED"; continue
    bib = re.sub(r"^@(\w+)\{[^,]+,", lambda m: f"@{m.group(1)}{{{key},", bib.strip(), count=1)
    if venue:
        bib = bib.rstrip().rstrip("}").rstrip().rstrip(",") + f",\n      note={{{venue}}}\n}}"
    out.append(bib); report[key]["status"] = "OK"
    time.sleep(1)
v6 = (ROOT / "paper" / "refs" / "references.bib").read_text()
entries = re.split(r"\n(?=@)", v6)
for k in V6_KEYS:
    hit = [e for e in entries if re.match(r"@\w+\{" + re.escape(k) + ",", e.strip())]
    report[k] = {"status": "OK (V6 bib)" if hit else "MISSING in V6 bib"}
    if hit: out.append(hit[0].strip())
out.append("""@misc{mayez2026liveness,
  author = {Mayez, Shady},
  title = {Schema-Valid but Never Executed: Silent Fallback Degradation in Bounded-Reasoning {LLM} Pipelines},
  year = {2026},
  note = {Manuscript, 15 September 2026}
}""")
out.append("""@misc{mayez2026vixana,
  author = {Mayez, Shady},
  title = {Vixana: Budget-Planned Tabular {AutoML} with a Foundation-Model Lane, and a Registered Evaluation on Held-Out Tables},
  year = {2026},
  note = {Manuscript}
}""")
out.append("""@misc{ollama,
  author = {{Ollama}},
  title = {Ollama},
  howpublished = {\\url{https://github.com/ollama/ollama}},
  note = {Version 0.40.3 was installed on the machine of this study},
  year = {2026}
}""")
(HERE / "references.bib").write_text("\n\n".join(out) + "\n")
(HERE / "fetch_report.json").write_text(json.dumps(report, indent=1))
print({k: v["status"] for k, v in report.items() if not v["status"].startswith("OK")} or "all OK", len(out), "entries")
