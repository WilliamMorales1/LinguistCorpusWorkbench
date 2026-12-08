# Corpus Workbench

CSC 4343 final project. A no-code web app for variationist linguistics. Upload cleaned text, define an envelope of variation, tag variants with a neural model or word list, then run statistics and charts.

## Need

Variationist work needs several tools chained by hand: LVS or Rbrul need pre-coded sheets, AntConc and #LancsBox have no models or regression, INCEpTION and doccano have no statistics. Corpus Workbench goes from raw files to a custom tagger to stats in one browser app, for linguists who do not code.

## Run

```
docker compose up --build        # http://localhost:8000
```

NVIDIA GPU (untested locally):

```
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

- Data lives in the `data` volume.
- The image includes the English, Spanish, and French demo parsers.
- The Spanish intensifiers demo downloads a pinned 2.25 GB checkpoint on first use.
- API docs: `http://localhost:8000/docs`. Health: `/health`.
- No local GPU? The Run tab can send a job to a Colab worker (notebook and bundle linked in the tab).

## Use

1. Start: try English contractions, Spanish intensifiers, or French <em>ne</em> deletion. Each demo loads its texts and settings, then opens Run.
2. Files: upload cleaned text (txt, md, docx, pdf, html, csv, xlsx, json, eaf, TextGrid, cha, srt, conllu, TEI, or a zip). Optional speaker sheet.
3. What to find: define tokens and variants (POS, lemma, word, dependency rules, model labels, word lists). Settings save to JSON.
4. Run: preview 40 tokens, run, review and correct tokens, export CSV.
5. Analysis: suggested analyses, rates, chi-square, logistic regression, speakers, trend, collocates, correspondence analysis. Charts and tables.
6. Models: list, upload, import from Hugging Face, Colab training notebook.

## Functions

- File readers for 15+ formats, language detection.
- Rule engine over Stanza parses, plus neural span tagging and word-list matching.
- Token review with drop and recode, saved as a child state.
- Analysis reads stored tokens. It never re-runs the model.
- Every state records parent, config, package versions.
- CPU, local GPU, or Colab remote worker.

## Tests (validation)

```
docker compose up -d --build
docker exec <container> pip install --user pytest
docker exec <container> python -m pytest -q -p no:cacheprovider tests    # about 7 min
node tests/ui_smoke.mjs http://localhost:8000 <outdir>                   # headless Chromium, about 4 min
```

- Last full run: 79 passed, 6 skipped (5 dev-variable cases, 1 Colab CLI case).
- Dev-variable cases (`DEV_CASES=1`, about 22 min; Japanese needs the `ja` parser): 4 of 5 pass; quotative fails.
- UI smoke covers file upload, language detection, word-list run, settings JSON, demo preview, Stop, full runs, token review, analysis cards, Models.
- Demo counts on CPU: English 141 tokens (96 contracted), Spanish 721 (147 intensified), French 185 (14 with `ne`).
- Model quality numbers are in the report.

## Limitations

- Stanza parse errors carry into tokens; the review panel mitigates.
- Meaning-dependent variables (quotatives) still need manual review.
- No in-app labeling. Own models need BIO data and the training notebook.
- Logistic regression is not a mixed model. Speaker clustering applies at 20 or more groups.
- GPU compose override untested (no local NVIDIA GPU).
- Some Spanish demo excerpts overlap the tagger's development corpus.

## Layout

```
app/                 FastAPI backend (*.py)
  plugins/readers/   file format readers
  static/            browser UI
  demo/<study>/      english, spanish, french: settings, sources, data
  notebooks/         model training and Colab worker
tests/               pytest, UI smoke, eval scripts, dev cases
report/              report.tex, report.pdf
```

`AGENTS.md`, `STATE.md`, `LOG.md` are development notes.
