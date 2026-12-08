"""Spanish adjective types from Stanza dependencies."""

FILLERS = {
    "mhm",
    "mjum",
    "ajá",
    "aja",
    "eh",
    "eeh",
    "ehh",
    "mm",
    "mmm",
    "hum",
    "humm",
    "jum",
    "ah",
    "aah",
    "umm",
    "ehm",
}
COPULAR_VERBS = {"ser", "estar", "parecer", "quedar", "sentir"}
DEPICTIVE_PRONOUNS = {"yo", "tú", "él", "ese", "este", "aquel", "aquél", "todo"}
COPULAR_RELATIONS = {"obj", "advcl", "advmod", "ccomp", "parataxis"}


def adjective_type(sent, word):
    if word.upos != "ADJ":
        return ""
    words = sent.words
    head = words[word.head - 1] if word.head else None
    while word.deprel in {"conj", "amod"} and head and head.upos == "ADJ":
        word = head
        head = words[word.head - 1] if word.head else None
    relation = word.deprel.split(":")[0]
    children = {child.deprel.split(":")[0] for child in words if child.head == word.id}
    if head and head.text.lower() in FILLERS:
        return "ambiguous"
    if relation == "amod" and head:
        if (
            head.upos == "PRON"
            and (head.lemma or "").lower() in DEPICTIVE_PRONOUNS
            and head.text.lower() != "lo"
            and (word.lemma or "").lower() != "mismo"
            and (head.id == 1 or words[head.id - 2].text.lower() != "de")
        ):
            return "predicative"
        return "attributive"
    if "cop" in children:
        return "predicative"
    if head and relation == "acl" and head.upos in {"NOUN", "PROPN"}:
        return "attributive"
    if head and (
        relation == "xcomp"
        or (
            head.lemma in COPULAR_VERBS
            and relation in COPULAR_RELATIONS
            and "case" not in children
        )
    ):
        return "predicative"
    return "ambiguous"
