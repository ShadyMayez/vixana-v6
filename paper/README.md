# Paper: Vixana — Local-First AutoML for Tabular Data on One Laptop

| File | What it is |
|---|---|
| `main.tex` | The paper (NeurIPS style, preprint mode) |
| `refs/references.bib` | Bibliography, built by `refs/fetch_bib.py` from doi.org, arXiv, NeurIPS and JMLR records; every entry's title was checked against the fetched record (`refs/fetch_report.json`) |
| `figures/make_figures.py` | Draws `figures/*.pdf` and `tables/per_task.tex` from `docs/research/vs_autogluon_v2_result.json` only |
| `neurips.sty` | NeurIPS style file |

Every number in the paper comes from the registered v2 analysis (`docs/research/V2_RESULTS.md`,
`docs/research/vs_autogluon_v2_verdict.md`). The one descriptive comparison not in those files (G-final vs V5.7.1 on
the same tables) is computed from the same result file.

## Build

TeX Live is not needed on the host; a container is enough:

```bash
python3 paper/figures/make_figures.py
podman run --rm -v "$PWD/paper:/paper:Z" -w /paper vixana-tex latexmk -pdf -interaction=nonstopmode main.tex
```

`vixana-tex` is a Fedora image with `texlive-scheme-medium`, `texlive-algorithm2e`, `texlive-xurl` and `latexmk`.

## Before submitting

- Confirm the author block and affiliation.
- Pick the venue and switch `neurips.sty` from `preprint` to that venue's style.
- Make the repository public (the paper links to it).
