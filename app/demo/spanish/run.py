import pandas as pd
from app import tagger
from app.demo.spanish import model


def run(docs, cfg, cwd, progress, preview, checkpoint_path):
    import stanza

    if cfg["language"] != "es":
        raise ValueError("Select Spanish for the Spanish intensifier tagger.")
    nlp = stanza.Pipeline("es", processors="tokenize,mwt", **tagger.PIPE)
    network, tokenizer, meta = model.load(checkpoint_path)
    variant = cfg["variants"]
    zero = variant["zero"]
    rows, read, seen = [], 0, 0
    extra = [c for c in docs.columns if c not in ("doc", "file", "text")]
    for n, doc in enumerate(docs.to_dict("records")):
        progress(n, len(docs))
        read += 1
        words, segments, contexts = [], [], []
        segment = 0
        speakers = cfg["speaker_prefix"] and str(doc.get("file", "")).lower().endswith(
            ".txt"
        )
        for number, (sent, speaker) in enumerate(
            tagger.parse(nlp, str(doc["text"]), cfg["paragraphs"], speakers), 1
        ):
            if preview and seen >= preview * tagger.PREVIEW_SENTENCES:
                break
            seen += 1
            start = sent.tokens[0].start_char
            for word in sent.words:
                token = word.parent
                words.append(word.text.replace("_", "-"))
                segments.append(segment)
                contexts.append(
                    (number, sent.text, token, token.start_char - start, speaker)
                )
                if word.text in (",", ".", "!", "?"):
                    segment += 1
            segment += 1

        for index, factors in model.predict(network, tokenizer, meta, words, segments):
            number, sentence, token, offset, speaker = contexts[index]
            value = tagger.fold(factors.pop("variant"), variant["fold_accents"]) or zero
            row = {
                "doc": str(doc["doc"]),
                "sentence_id": number,
                "slot": token.text,
                "sentence": sentence,
                "slot_at": offset,
                "variant": value,
                **factors,
            }
            row.update({col: doc[col] for col in extra})
            if speaker:
                row["speaker"] = speaker
            if preview:
                row.update(
                    left=sentence[:offset], right=sentence[offset + len(token.text) :]
                )
            rows.append(row)
            if preview and len(rows) == preview:
                break
        if preview and (
            len(rows) == preview or seen >= preview * tagger.PREVIEW_SENTENCES
        ):
            break
    progress(len(docs), len(docs))
    slots = pd.DataFrame(rows)
    if slots.empty:
        slots = pd.DataFrame(
            columns=[
                "doc",
                "sentence_id",
                "slot",
                "lemma",
                "upos",
                "variant",
                "sentence",
            ]
        )
    slots, missing = tagger.add_metadata(slots, cfg, cwd)
    report = {
        "documents": len(docs),
        "slots": len(slots),
        "applied": int((slots["variant"] != zero).sum()),
    }
    if missing:
        report["metadata_missing"] = missing[:20]
    if preview:
        report.update(preview_sentences=seen, preview_documents=read)
    return slots, report
