from typing import ClassVar

"""Transcript readers: ELAN .eaf, Praat .TextGrid, CHAT .cha, subtitles .srt/.vtt, TEI XML; one document per speaker by default."""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from app.plugins.readers._util import decode, doc

SPLITS = ("speaker", "file", "utterance")
SPLIT_OPTION = "speaker (default): one doc per speaker | file: one doc | utterance: one doc per turn with start_s/end_s"
# stanza and settings language codes are ISO 639-1; CHAT and TEI often give 639-3
ISO3 = {
    "eng": "en",
    "spa": "es",
    "fra": "fr",
    "fre": "fr",
    "deu": "de",
    "ger": "de",
    "ita": "it",
    "por": "pt",
    "cat": "ca",
    "nld": "nl",
    "dut": "nl",
    "zho": "zh",
    "chi": "zh",
    "jpn": "ja",
    "rus": "ru",
    "ara": "ar",
    "eus": "eu",
    "glg": "gl",
}


@dataclass
class Utt:
    speaker: str
    text: str
    start: float | None = None
    end: float | None = None


@dataclass
class Transcript:
    utts: list
    meta: dict = field(default_factory=dict)
    speakers: dict = field(default_factory=dict)


def lang2(code):
    code = (code or "").strip().lower()
    return code if len(code) == 2 else ISO3.get(code)


def safe(name):
    return re.sub(r"\W+", "_", name).strip("_") or "x"


def to_docs(reader, filename, tr, options):
    """to_docs groups utterances by the split option; speaker meta (age, sex, role) lands on each speaker's documents."""
    split = (options or {}).get("split") or reader.default_split
    if split not in SPLITS:
        raise ValueError(f"split must be one of {SPLITS}, got {split!r}")
    keep = set((options or {}).get("speakers") or [])
    utts = [u for u in tr.utts if u.text.strip() and (not keep or u.speaker in keep)]
    stem = Path(filename).stem
    if split == "file" or not any(u.speaker for u in utts):
        yield doc(
            reader,
            filename,
            "\n".join(u.text for u in utts),
            utterances=len(utts),
            speakers=",".join(dict.fromkeys(u.speaker for u in utts if u.speaker)),
            **tr.meta,
        )
    elif split == "speaker":
        by = {}
        for u in utts:
            by.setdefault(u.speaker, []).append(u)
        for who, us in by.items():
            yield doc(
                reader,
                filename,
                "\n".join(u.text for u in us),
                doc_id=f"{stem}_{safe(who)}",
                **{
                    **tr.meta,
                    **tr.speakers.get(who, {}),
                    "speaker": who,
                    "utterances": len(us),
                },
            )
    else:
        for i, u in enumerate(utts, 1):
            yield doc(
                reader,
                filename,
                u.text,
                doc_id=f"{stem}_{i}",
                **{
                    **tr.meta,
                    **tr.speakers.get(u.speaker, {}),
                    "speaker": u.speaker,
                    "utt": i,
                    "start_s": u.start,
                    "end_s": u.end,
                },
            )


class _Base:
    version = "1"
    default_split = "speaker"
    options: ClassVar[dict[str, str]] = {
        "split": SPLIT_OPTION,
        "speakers": "list of speakers to keep (default all)",
    }

    def read(self, filename, data, options=None):
        yield from to_docs(self, filename, self.parse(data, options or {}), options)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


class EafReader(_Base):
    """EafReader reads ELAN tiers; top-level tiers by default, speaker = PARTICIPANT or tier id."""

    name = "eaf"
    extensions = (".eaf",)
    options: ClassVar[dict[str, str]] = {
        **_Base.options,
        "tiers": "list of tier ids to read (default: tiers without a parent)",
    }

    def parse(self, data, options):
        root = ET.fromstring(data)
        times = {
            t.get("TIME_SLOT_ID"): t.get("TIME_VALUE") for t in root.iter("TIME_SLOT")
        }
        sec = lambda ref: (
            float(times[ref]) / 1000 if times.get(ref) not in (None, "") else None
        )
        wanted = set(options.get("tiers") or [])
        utts, speakers = [], {}
        for tier in root.iter("TIER"):
            tid = tier.get("TIER_ID")
            if (wanted and tid not in wanted) or (
                not wanted and tier.get("PARENT_REF")
            ):
                continue
            who = tier.get("PARTICIPANT") or tid
            if tier.get("ANNOTATOR"):
                speakers.setdefault(who, {})["annotator"] = tier.get("ANNOTATOR")
            for ann in tier.iter("ALIGNABLE_ANNOTATION"):
                utts.append(
                    Utt(
                        who,
                        (ann.findtext("ANNOTATION_VALUE") or "").strip(),
                        sec(ann.get("TIME_SLOT_REF1")),
                        sec(ann.get("TIME_SLOT_REF2")),
                    )
                )
            for ann in tier.iter("REF_ANNOTATION"):
                utts.append(Utt(who, (ann.findtext("ANNOTATION_VALUE") or "").strip()))
        utts.sort(key=lambda u: (u.start is None, u.start or 0))
        return Transcript(utts, {}, speakers)


TG_LABEL = re.compile(
    r"^[ \t]*[A-Za-z][A-Za-z :]*?=[ \t]*|^[ \t]*[A-Za-z]+ \[\d*\]:?[ \t]*$",
    re.MULTILINE,
)
TG_VALUE = re.compile(r'"((?:[^"]|"")*)"|<exists>|<absent>|[-+]?\d[\d.eE+-]*')


def textgrid_values(text):
    """textgrid_values flattens long or short TextGrid into its value sequence; long-format labels are dropped first."""
    out = []
    for m in TG_VALUE.finditer(TG_LABEL.sub("", text)):
        if m.group(1) is not None:
            out.append(m.group(1).replace('""', '"'))
        elif m.group() in ("<exists>", "<absent>"):
            out.append(m.group())
        else:
            out.append(float(m.group()))
    return out


class TextGridReader(_Base):
    """TextGridReader reads Praat interval and point tiers (long or short text format, UTF-8 or UTF-16); speaker = tier name."""

    name = "textgrid"
    extensions = (".textgrid",)
    options: ClassVar[dict[str, str]] = {
        **_Base.options,
        "tiers": "list of tier names to read (default all)",
    }

    def parse(self, data, options):
        text = (
            data.decode("utf-16")
            if data[:2] in (b"\xff\xfe", b"\xfe\xff")
            else decode(data)
        )
        v = textgrid_values(text)
        if v[:2] != ["ooTextFile", "TextGrid"]:
            raise ValueError("not a Praat TextGrid (no ooTextFile header)")
        i = 4
        if v[i] == "<absent>":
            return Transcript([])
        i += 1 if v[i] == "<exists>" else 0
        n_tiers, i = int(v[i]), i + 1
        wanted = set(options.get("tiers") or [])
        utts = []
        for _ in range(n_tiers):
            cls, name, n = v[i], v[i + 1], int(v[i + 4])
            i += 5
            width = 3 if cls == "IntervalTier" else 2
            for _ in range(n):
                if not wanted or name in wanted:
                    if width == 3:
                        utts.append(Utt(name, v[i + 2].strip(), v[i], v[i + 1]))
                    else:
                        utts.append(Utt(name, v[i + 1].strip(), v[i], v[i]))
                i += width
        utts.sort(key=lambda u: u.start)
        return Transcript(utts)


CHAT_ID = (
    "language",
    "corpus",
    "code",
    "age",
    "sex",
    "group",
    "ses",
    "role",
    "education",
    "custom",
)
CHAT_CODES = [
    (re.compile(r"\x15[^\x15]*\x15"), ""),
    (re.compile(r"\[[^\]]*\]"), ""),
    (re.compile(r"&=\S+"), ""),
    (re.compile(r"(?<!\S)(?:xxx|yyy|www|0)(?!\S)"), ""),
    (re.compile(r"\+[.!?/\"<^,+]+|\(\.+\)|\(\d+(?:\.\d*)?\)"), ""),
    (re.compile(r"[<>‡„]"), ""),
    (re.compile(r"(\w)@[\w:]+"), r"\1"),
    (re.compile(r"(?<!\S)&[+~]\S*"), ""),
    (re.compile(r"(?<!\S)&-"), ""),
    (re.compile(r"[ \t]+([.!?,])"), r"\1"),
    (re.compile(r"[ \t]{2,}"), " "),
]
BULLET = re.compile(r"\x15(\d+)_(\d+)\x15")


class ChatReader(_Base):
    """ChatReader reads CHILDES/TalkBank CHAT main tiers; @ID headers give speaker age, sex, role; codes are stripped."""

    name = "cha"
    extensions = (".cha",)
    options: ClassVar[dict[str, str]] = {
        **_Base.options,
        "omitted": "restore (default: goin(g) -> going) | drop (goin(g) -> goin)",
        "keep_codes": "true keeps CHAT codes as written",
    }

    def clean(self, line, options):
        line = re.sub(
            r"\((\w+)\)", "" if options.get("omitted") == "drop" else r"\1", line
        )
        for rx, sub in CHAT_CODES:
            line = rx.sub(sub, line)
        return line.strip()

    def parse(self, data, options):
        lines, cur = [], None
        for raw in decode(data).replace("\r\n", "\n").split("\n"):
            if raw.startswith("\t") and cur is not None:
                lines[-1] += " " + raw.strip()
            elif raw.strip():
                lines.append(raw)
                cur = raw
        meta, speakers, utts = {}, {}, []
        for line in lines:
            if line.startswith("@ID:"):
                f = (line.split(":", 1)[1].strip().split("|") + [""] * 10)[:10]
                info = {
                    k: v.strip().rstrip(".") for k, v in zip(CHAT_ID, f) if v.strip()
                }
                code = info.pop("code", "?")
                if "language" in info:
                    raw_lang = info.pop("language")
                    info[
                        "language" if lang2(raw_lang.split(",")[0]) else "chat_language"
                    ] = lang2(raw_lang.split(",")[0]) or raw_lang
                speakers[code] = {k: v for k, v in info.items() if v}
            elif line.startswith("@Languages:"):
                meta["chat_languages"] = line.split(":", 1)[1].strip()
            elif line.startswith(("@Date:", "@Location:", "@Situation:")):
                key, val = line[1:].split(":", 1)
                meta[key.lower()] = val.strip()
            elif line.startswith("@Participants:"):
                for part in line.split(":", 1)[1].split(","):
                    bits = part.split()
                    if len(bits) >= 2:
                        speakers.setdefault(bits[0], {})["participant"] = " ".join(
                            bits[1:]
                        )
            elif line.startswith("*"):
                who, _, body = line[1:].partition(":")
                b = BULLET.search(body)
                start, end = (
                    (int(b.group(1)) / 1000, int(b.group(2)) / 1000)
                    if b
                    else (None, None)
                )
                text = (
                    body.strip()
                    if options.get("keep_codes")
                    else self.clean(body, options)
                )
                utts.append(Utt(who.strip(), text, start, end))
        lang = next(
            (lang2(c) for c in meta.get("chat_languages", "").split(",") if lang2(c)),
            None,
        )
        if lang:
            meta["language"] = lang
        return Transcript(utts, meta, speakers)


SUB_TIME = re.compile(r"(\d+):(\d+):(\d+)[.,](\d+)|(\d+):(\d+)[.,](\d+)")


def sub_seconds(s):
    m = SUB_TIME.search(s)
    if not m:
        return None
    if m.group(1):
        h, mi, se, ms = m.group(1, 2, 3, 4)
    else:
        h, (mi, se, ms) = 0, m.group(5, 6, 7)
    return int(h) * 3600 + int(mi) * 60 + int(se) + int(ms) / 10 ** len(ms)


VOICE = re.compile(r"<v(?:\.[\w.]+)?\s+([^>]+)>")
LABEL = re.compile(r"^\s*(?:\[([^\]]{1,40})\]|([A-Z][A-Z0-9 .'-]{0,30})):\s*")


class SubtitleReader(_Base):
    """SubtitleReader reads SRT and WebVTT cues; speaker from <v Name> or a leading NAME: label, else one document."""

    name = "subtitle"
    extensions = (".srt", ".vtt")
    default_split = "speaker"

    def parse(self, data, options):
        text = decode(data).replace("\r\n", "\n")
        utts = []
        for block in re.split(r"\n\s*\n", text):
            rows = [r for r in block.strip().split("\n") if r.strip()]
            t = next((k for k, r in enumerate(rows) if "-->" in r), None)
            if t is None:
                continue
            a, _, b = rows[t].partition("-->")
            body = " ".join(rows[t + 1 :])
            voice = VOICE.search(body)
            who = voice.group(1).strip() if voice else ""
            body = re.sub(r"<[^>]+>|\{\\[^}]*\}", "", body).strip()
            lab = LABEL.match(body)
            if lab and not who:
                who, body = (lab.group(1) or lab.group(2)).strip(), body[lab.end() :]
            utts.append(Utt(who, body.strip(), sub_seconds(a), sub_seconds(b)))
        return Transcript(utts)


TEI_BLOCK = {"p", "l", "head", "u", "ab", "s", "item", "sp", "quote", "lg", "seg"}
TEI_SKIP = {"teiHeader", "note", "fw", "pb", "lb", "figDesc", "del"}


def tei_text(el):
    """tei_text joins text inside el, dropping editorial notes and deletions but keeping tails after them."""
    out = [el.text or ""] if _local(el.tag) not in TEI_SKIP else []
    for ch in el:
        if _local(ch.tag) not in TEI_SKIP:
            out.append(tei_text(ch))
        elif _local(ch.tag) == "lb":
            out.append(" ")
        out.append(ch.tail or "")
    return "".join(out)


class TeiReader(_Base):
    """TeiReader reads TEI XML: spoken <u who> turns (speaker meta from particDesc) or written <p>/<l> blocks as one document."""

    name = "tei"
    extensions = (".xml", ".tei")
    default_split = "speaker"

    def parse(self, data, options):
        root = ET.fromstring(data)
        meta = {}
        for el in root.iter():
            tag = _local(el.tag)
            if tag == "title" and "title" not in meta and (el.text or "").strip():
                meta["title"] = " ".join(el.text.split())
            elif (
                tag == "language" and "language" not in meta and lang2(el.get("ident"))
            ):
                meta["language"] = lang2(el.get("ident"))
            elif tag == "text" and lang2(
                el.get("{http://www.w3.org/XML/1998/namespace}lang")
            ):
                meta["language"] = lang2(
                    el.get("{http://www.w3.org/XML/1998/namespace}lang")
                )
        speakers = {}
        for el in root.iter():
            if _local(el.tag) == "person":
                pid = el.get("{http://www.w3.org/XML/1998/namespace}id")
                if pid:
                    info = {k: el.get(k) for k in ("sex", "age", "role") if el.get(k)}
                    for ch in el:
                        t = _local(ch.tag)
                        val = ch.get("value") or " ".join(tei_text(ch).split())
                        if (
                            t
                            in (
                                "sex",
                                "age",
                                "education",
                                "occupation",
                                "residence",
                                "birth",
                                "persName",
                            )
                            and val
                        ):
                            info[t] = val
                    speakers[pid] = info
        body = next((el for el in root.iter() if _local(el.tag) == "body"), root)
        us = [el for el in body.iter() if _local(el.tag) == "u"]
        if us:
            utts = []
            for u in us:
                who = (
                    (u.get("who") or "").split()[0].lstrip("#") if u.get("who") else ""
                )
                utts.append(
                    Utt(
                        who,
                        " ".join(tei_text(u).split()),
                        _float(u.get("start")),
                        _float(u.get("end")),
                    )
                )
            return Transcript(utts, meta, speakers)
        blocks = [
            el
            for el in body.iter()
            if _local(el.tag) in TEI_BLOCK
            and not any(_local(c.tag) in TEI_BLOCK for c in el)
        ]
        if not blocks:
            blocks = [body]
        return Transcript(
            [Utt("", " ".join(tei_text(b).split())) for b in blocks], meta
        )


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


PLUGINS = [EafReader, TextGridReader, ChatReader, SubtitleReader, TeiReader]
