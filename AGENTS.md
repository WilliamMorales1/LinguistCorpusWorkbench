# AGENTS.md

Corpus Workbench. Language-agnostic variationist linguistics web app: upload cleaned files, then two no-code GUI tabs: Model (slots + variants via parser + neural model or word list, gold scoring) and Analysis (stats, charts). For linguists who do not code. FastAPI backend, single-page HTML frontend, Docker.
CSC 4343 final project. UI and backend stay general: the Start tab offers English contractions across GUM genres and Spanish intensifiers across 24 Colombian interview excerpts. Start also offers French ne deletion across 32 Paris Stories recordings. The Spanish demo uses the full `Hydragon123/spanish-intensifier-tagger` checkpoint. The checkpoint downloads on first click.

## Course requirements (report/FinalProject.pdf, not tracked)

App must:

1. Meet new and realistic need.
2. Browser frontend.
3. FastAPI backend, runs in Docker.
4. Use deep neural network model(s) for a task (own or third-party API).

Submission:

1. Dockerfile + all source + docker config. Image builds and runs app, downloads weights.
2. Report PDF: design docs; tests run to validate app; reflection (dev experience, model capability, how well app delivers, test completeness, limitations).

Grading: novelty/benefit/impact; full functionality + how validated; learning (market/user, DNN capability).

## Doc rules

- Three docs only: `AGENTS.md` (stable facts), `STATE.md` (current phase plan + open items), `LOG.md` (status history + facts: report numbers, gotchas).
- `LOG.md` is append-only. Do not read it by default; grep it when report numbers or past gotchas are needed.
- Finished plan or phase: delete its plan and detail from `STATE.md`. Append one status line to `LOG.md` "Status". Append facts needed later to `LOG.md` "Facts", terse.

## Core concepts

- Variable: phenomenon studied ((ING), intensification, future tense). Defined by Model tab settings (config JSON).
- Slot: one eligible context (envelope). Rate denominator = slots.
- Variant: value at slot. Zero is a variant.
- Factor: column of `slots`, linguistic (tagger/parser) or social (metadata sheet merged by doc id).
- Input: user uploads already-cleaned text; upload gives `docs` (one row per document). No cleaning step.
- Model run: Stanza parse; slot = token matching UPOS / lemma list / word regex (minus exclude); variant = model span (chosen labels) or word-list match on slot or within N words before; none = zero; variant mode can add zero tokens via `slots.zero` token rules (no variant in reach); optional slot_names (on-slot pattern => name), groups -> `variant_group`. Leaves `slots` (one row per slot) + `errors` (gold disagreements).
- Slot columns: Stanza names renamed at tagger output (`tagger.COLUMNS`: part*of_speech, relation, features, head*\*, word_before/after, has_copula). Analysis, tokens.csv, and tables show doc/slot as document/token (`analysis.VIEW`, JS `COL_NAMES`). Factor list order and hover text: `analysis.ORDER`/`ABOUT`.
- Analysis reads stored `slots`. Never re-runs the model. Shared params: outcome (any variant, one variant, or one variant group), target-vs-zero denominator, filters, derived columns (bin, recode).
- Pitch: no single tool goes raw files -> custom tagger (rules or neural) -> variationist stats. LVS/Rbrul need pre-coded sheets; AntConc/LancsBox no models or regression; INCEpTION/doccano no stats. "LVS + AntConc + annotation tool, connected."

## Layout

- `app/main.py`: all routes. `/api/files` (upload -> state with `docs`, detected language), `/api/files/{fid}[/columns?name=]`, `/api/model/run` {state, config, device auto/cpu/gpu, remote {url, token}?} -> {state, frames, report, seconds, slots, applied} (X-Run-Id), `/api/model/preview` (same body; first 40 slots or 400 sentences, KWIC left/slot/right, nothing stored), `/api/review/rows` {state, offset, limit, show all/applied/zero/edited, q, edits} (paged KWIC), `/api/review/save` {state, edits {row: {exclude}|{variant}}} -> child state step review, `/api/progress/{rid}`, `/api/config/default`, `/api/analysis/factors?state=`, `/api/analysis/{kind}` {state, params} -> {items}, `/api/states/{sid}[/{name}.csv]`, `/api/languages` (GET installed, POST download), `/api/models` (list, upload zip, HF import, delete, zip), `/api/demo/{config,load,files/*,sources,train.ipynb,train-data.zip}`, `/api/cancel/{id}`, `/health` {status, versions}, `/api/device` {gpu, name, worker}, `/api/worker/{health,run}` (Bearer `WORKER_TOKEN`; 404 if unset), `/api/worker/test` {url, token}, `/api/colab/{status,login,code,start,stop}` (Colab CLI: login -> Google URL, code -> sign-in, start {gpu T4/L4/A100/''} -> background worker, poll status for url + token), `/api/worker/bundle.zip` (worker files + requirements), `/api/demo/worker.ipynb`. OpenAPI at `/docs`.
- `app/tagger.py`: `run(docs, cfg, cwd, models_root, progress, preview=0)` -> (slots, report). `DEFAULT` config; long paragraphs chunked (2k chars).
- `app/langid.py`: upload language guess, Stanza langid in a child (`python -m app.langid`), None if unsure or model missing.
- `app/colnames.py`: suggested-analysis trend pick. Numeric column name -> age/year/date/period or not, via multilingual MiniLM (`paraphrase-multilingual-MiniLM-L12-v2`, baked in image) in a child; nearest of English anchors, sim >= .55; cached per name. Last stage of `/api/model/run`, always local (progress `stage`), stored as meta `time_columns`; recommend reads it (review states via parent), else judges live; model missing -> no trend.
- `app/device.py`: auto/cpu/gpu -> cpu/cuda; `server_info` probes CUDA in a child once.
- `app/colab.py`: Colab CLI 0.7.4 (`/opt/colab` venv, `COLAB_BIN` override) with HOME=`$DATA_DIR/colab` (token.json there). Login = CLI copy-paste OAuth flow over stdin. Start = `new -s cw-worker` + upload worker bundle + `exec` setup (install, uvicorn `app.worker:app`, cloudflared) -> `CW_URL=`. One worker per server. Start ETA = median of last 5 starts (`colab/start_seconds.json`, default 300 s).
- `app/worker.py`: worker routes (`/api/worker/{health,run}`, router mounted in main) + slim standalone `app.worker:app` (adds `/health`, token-guarded cancel/progress). `bundle()` zips only `FILES` (tagger, jobs, device, cancel, remote, Spanish demo model) + worker-only requirements; no UI, files, states, analysis.
- `app/remote.py`: worker client (urllib); mirrors worker progress into local progress file; Stop -> worker cancel. Speaker sheet merged locally; uploaded models refused remotely.
- `app/jobs.py`: model run in child python (pickle in/out), child resolves device, RLIMIT_AS 6 GB (skipped on cuda) + CPU, Stop kills child, progress file `$DATA_DIR/progress/<rid>.json`, HF offline env. `app/cancel.py`: Stop (X-Run-Id, 499).
- `app/analysis.py`: kinds summary, rates, variants, chisq, logit (statsmodels, LR tests), speakers, trend, collocates, ca; items table/text/png. Runs in server process on cached slots.
- `app/review.py`: token review; edits keyed by row of base model slots, kept in review meta; variant_group recomputed; full runs store `slot_at` (char offset, skipped as factor).
- `app/states.py`: frames per run as gzipped split JSON `$DATA_DIR/states/<id>/`, meta (step, parent, files, config, report, seconds, versions); newest 200.
- `app/files.py`: uploads `$DATA_DIR/uploads/<id>/`, zips unpacked under zip stem folder, `..`/dot paths dropped; text readers -> `docs` (doc, file, text, reader meta; CoNLL-U adds hidden `_conllu`, kept out of previews and slot factors). csv/xlsx/json not docs (metadata or model training records).
- `app/models.py`: registry `$DATA_DIR/models/<name>/` (HF folders).
- `app/plugins/readers/` (txt, md, csv/tsv, xlsx, json/jsonl, docx, pdf, html, eaf, TextGrid, cha, srt/vtt, conllu, TEI), `app/corpus.py` (zip expand, ignore rules).
- `app/static/index.html`: UI (Tailwind, vanilla JS, no editor). Terms: dotted-underline words, one fixed viewport-clamped tooltip (`#term-tip`) from `GLOSS` + `data-note`. No numbered or lettered sections. Examples and parentheticals live only in hovers (`data-note`), never in visible text or placeholders. Tabs (hash routes): Start (#start: overview, three single-language demos -> load + open Run), Files (#files: text, language, and speaker data upload/settings), What to find (#find, order follows Tagliamonte's variable definition steps; no variable-kind field, since level of grammar does not fix settings: variant source (word list / neural model), variants (words, form rules, groups), "Variable context" (one token per variant found / eligible word with zero; POS, lemmas, pattern with mode-dependent heading; collapsed relation/feature/head rules and "Also add zero rows"), "Where the variant sits" (window), "Don't-count cases" (excluded words/lemmas and relations), collapsed naming/spelling, collapsed parser stages + settings file. Collapsed groups open when settings or warnings use them. POS and relation pickers share layout + definition hovers; relation boxes sync with deprel field), Run (#run: plain summary of files + settings with change links, "Where to run" (device select Auto/CPU/GPU/Remote GPU; Remote GPU alone shows: Sign in to Google opens tab + code box, machine select, Start/Stop Colab worker fills URL/token; manual URL/token/Test + bundle/notebook collapsed; token in sessionStorage), Run/Preview 40 slots (KWIC)/Stop, progress, results, csv; "Check and correct slots" panel: keep box, variant input, show filter, search, 50/page, save -> Analysis uses corrected state), Analysis (#analysis: output picker grouped into charts with tables and tables only, axes and optional legend where applicable, collapsed "Options for every analysis" (outcome, filters, new columns) with one-line summary, result cards showing nondefault settings), Models (#models: list, upload zip, HF import, Colab train links and scoring notebook). Ticks on Files/Run tabs when done. Config in localStorage, state ids in sessionStorage (`cw.v3.*`).
- `app/demo/<study>/` (english, spanish, french): `config.json`, `sources.txt`, `data/` (texts + metadata sheet). English: 24 GUM texts. Spanish also: native XLM-R span finder (same token and window settings as other models; model fields via the generic `annotate` hook), pinned checkpoint downloader, `train/` BIO example.
- `app/notebooks/`: `train.ipynb` (optional BIO training, exact-span evaluation), `worker.ipynb` (manual Colab worker).
- `tests/eval/`: tokenizer A/B, `int_gold.py` -> True Values, `build_dev_variables.py <ud_dir>` -> `tests/dev/`.
- `tests/dev/`: non-intensifier dev cases (en future/relativizer/quotative from GUM spoken, fr ne from ParisStories, ja ra-nuki hand-written); `cases.json` + `test_dev_variables.py`, skipped unless DEV_CASES=1 (~10 min, tmux).
- `tests/`: pytest plus `ui_smoke.mjs` (headless Chromium via CDP: Files language detection and speaker metadata, word-list run, settings JSON, demo preview + Stop + progress + full run, token review, analysis cards, Models).

## Run

- Docker: `docker compose up --build` -> :8000. NVIDIA GPU: add `-f docker-compose.gpu.yml` (CUDA torch via `TORCH_INDEX` build arg; untested, no local GPU). One service, volume `data`. Stanza en, es, and fr baked in image (`/code/stanza_resources`). The Spanish demo downloads its pinned 2.25 GB checkpoint on first use into the data volume's HF cache. English contractions needs no checkpoint download.
- Build long: tmux per global rule.
- Dev container `ia-dev` (:8001, reload, image final-web, ro mounts app/tests, /silver = `~/Public/SpanishIntensifiers/data/text`, `--memory 6g`). Data dir holds stanza es under `/code/data/stanza`.
  - Recreate: `docker run -d --name ia-dev -p 8001:8000 --memory 6g --memory-swap 6g -v $PWD/app:/code/app:ro -v $PWD/tests:/code/tests:ro final-web uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload` then `docker exec ia-dev pip install --user pytest`.
  - Tests: `docker exec ia-dev python -m pytest -q -p no:cacheprovider tests` (~7 min; tests use temp DATA_DIR).
  - UI smoke: `node tests/ui_smoke.mjs http://localhost:8001 <existing outdir>` (~4 min).
- Local conda envs lack torch + fastapi together; use container.

## Rules

- Analysis reads stored DataFrames; never re-run a model.
- Every state records parent, config, package versions.
- No user code execution. Settings are data (config JSON).
- Language logic only in user config or `app/demo/`.
- Never commit tokens or `.env`.
- Verify end to end (pytest + UI smoke) before done.
- Heavy training / full-corpus inference: Colab/Kaggle.
