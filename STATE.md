# STATE

## Novice sim 2026-12-01 (dev :8001, CDP; 7 real transcripts + xlsx, 2 English txt + csv, demo)

All 2026-11-30 blockers/bugs/UX items fixed. Remaining, known limits:

- Replace naive language detector with an actual embedded language detector model.
- Logit with < 20 speakers: speaker clustering off with note (7 speakers -> naive SEs). No mixed model.
- Own-model training needs BIO jsonl (Colab notebook); no in-app labeling.
- Sim script only in session scratchpad (not in repo); `tests/ui_smoke.mjs` covers core path.

## What to find: non-intensifier sim 2026-12-01

Persona: sociolinguist, Goldvarb/spreadsheet coding, no code, no UD knowledge. Goal: replicate published variables on open corpora.
Dev cases `tests/dev/` (run `DEV_CASES=1 pytest -s tests/dev`; skipped by default; built by `tests/eval/build_dev_variables.py <ud_dir>`; gold from UD gold trees). Metric: per-doc variant-count agreement >= .85, variant rate within 5 points.
Results 2026-12-02 with variable-kind presets (`tests/dev/cases.json` "config"; 2026-12-01 in brackets):
| case | gold tokens | app slots | agreement | variant rate gold / app | remaining cause |
|---|---|---|---|---|---|
| en_future | 362 | 424 (7685) | .830 (.035) | 1 / 1 | over-match: motion "going to", "will" noun/modal; needs B8 review or feats (VerbForm) on variant mode |
| en_relativizer | 757 | 801 (~760) | .905 (.850) PASS | .555 / .543 | deprel acl:relcl + dependents scope |
| en_quotative | 54 | 91 (3011) | .440 (0) | 1 / 1 | say/go non-quotative uses; has_dependent ccomp/parataxis too loose; be like 9 vs 21 (parse) |
| fr_ne | 187 | 330 (0) | .567 (0) | .064 / .073 | plus/personne/rien non-negative uses; needs slot feats Polarity=Neg or head rule |
| ja_ranuki | 21 | 20 (20) | .810 (0) | 1 / .900 | reru 5 vs 9: slot_forms \*れ misses some fused forms |

1 of 5 pass. Run time ~16 min on ia-dev CPU; tmux.

Open tasks (ID = cause; cases hit). Done 2026-12-02: A1, D1, B1-B9, B10, B11, C1-C7, C9, C11, T1.

- [ ] C8 No positive zero definition (zero quotative, zero relativizer needs relcl present). (en_relativizer, en_quotative)
- [~] C10 app span alignment: notebook verified on Colab T4 with xlm-roberta-base (dev F1 .884, test .800); upload loads in transformers 5.24. Demo run had P .853, R .309, F1 .453 (ALBERT .866). Leading-whitespace offsets are not the cause: tokenizer offsets correctly exclude preceding spaces. Updated `ModelSpans` to expand predicted subword offsets to full Unicode words and join BIO I- spans across whitespace. 51 pytest + 5 skipped and dev UI smoke pass. Still open: rerun True Values with `xlmr-int` and `es-int-albert`; confirm XLM-R F1 improves and ALBERT remains .866. If not, inspect label/entity aggregation. Old Colab/Kaggle job notes in prior STATE backup.
- [ ] D3 CoNLL-U: option "use annotation in the file" instead of re-parse. (gum, parisstories)

## Spanish tagger import verification

- Models import uses the pinned demo loader and shared cache.
- Pytest log: `/tmp/cw-tagger-pytest.log`. Compose build log: `/tmp/cw-tagger-build.log`.
- Browser smoke session: `cw-tagger-smoke`. Log: `/tmp/cw-tagger-smoke.log`.
