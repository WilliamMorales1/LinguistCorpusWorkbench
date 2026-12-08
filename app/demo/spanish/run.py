from app.demo.spanish import model
from app.demo.spanish.checkpoint import LABEL


class SpanishSpans:
    """SpanishSpans annotates a parsed sentence with intensifier spans and per-word fields."""

    def __init__(self, checkpoint_path, labels, device="cpu"):
        self.network, self.tokenizer, self.meta = model.load(checkpoint_path, device)
        self.on = not labels or LABEL in labels

    def annotate(self, sent):
        words, segments, segment = [], [], 0
        for word in sent.words:
            words.append(word.text.replace("_", "-"))
            segments.append(segment)
            if word.text in (",", ".", "!", "?"):
                segment += 1
        spans, fields = {}, {}
        for index, found, extra in model.predict(
            self.network, self.tokenizer, self.meta, words, segments
        ):
            fields[index] = extra
            if found and self.on:
                spans[found[0]] = found[1]
        start = sent.tokens[0].start_char
        return [
            (
                sent.words[i].parent.start_char - start,
                sent.words[i].parent.end_char - start,
                LABEL,
                form,
            )
            for i, form in sorted(spans.items())
        ], fields
