"""Corpus intake: route files to readers by extension, unpack zips, add filename-pattern metadata."""

import io
import re
import zipfile
from pathlib import Path, PurePosixPath

MAX_ZIP_BYTES = 500 * 2**20
IGNORED = {"Thumbs.db", "desktop.ini"}


def ignored(name):
    parts = PurePosixPath(name.replace("\\", "/")).parts
    return (
        not parts
        or any(p.startswith(".") or p == "__MACOSX" for p in parts)
        or parts[-1] in IGNORED
    )


def pattern_regex(pattern):
    """pattern_regex turns `{speaker}_{gender}_{year}` into a regex with one named group per field."""
    out, pos = "", 0
    for m in re.finditer(r"\{(\w+)\}", pattern):
        out += re.escape(pattern[pos : m.start()]) + f"(?P<{m.group(1)}>.+?)"
        pos = m.end()
    return re.compile("^" + out + re.escape(pattern[pos:]) + "$")


def filename_meta(filename, pattern):
    """filename_meta matches the file stem against the pattern; no match gives no fields."""
    if not pattern:
        return {}
    m = pattern_regex(pattern).match(Path(filename).stem)
    return m.groupdict() if m else {}


def expand(filename, data):
    """expand yields (name, bytes) for a file, or for each member of a zip (nested zips included)."""
    if ignored(filename):
        return
    if Path(filename).suffix.lower() != ".zip":
        yield filename, data
        return
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_ZIP_BYTES:
            raise ValueError(f"zip unpacks to more than {MAX_ZIP_BYTES >> 20} MB")
        for info in z.infolist():
            if not info.is_dir():
                yield from expand(
                    f"{Path(filename).stem}/{info.filename}", z.read(info)
                )


def read_files(files, readers, fallback, settings=None):
    """read_files returns (documents, errors); one bad file is reported and the rest continue."""
    settings = settings or {}
    options = settings.get("reader_options") or {}
    pattern = settings.get("filename_pattern")
    docs, errors, used, seen = [], [], set(), set()
    for filename, data in files:
        try:
            members = list(expand(filename, data))
        except Exception as exc:  # noqa: BLE001
            errors.append({"filename": filename, "stage": "read", "error": str(exc)})
            continue
        for name, raw in members:
            ext = Path(name).suffix.lower()
            reader = readers.get(ext, fallback)
            try:
                got = list(
                    reader.read(
                        name,
                        raw,
                        {**options.get("*", {}), **options.get(ext.lstrip("."), {})},
                    )
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(
                    {
                        "filename": name,
                        "stage": "read",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
                continue
            if not any(d.text.strip() for d in got):
                errors.append(
                    {"filename": name, "stage": "read", "error": "Empty file"}
                )
                continue
            used.add(f"{reader.name}@{reader.version}")
            fmeta = filename_meta(name, pattern)
            for d in got:
                if d.text.strip():
                    # same stem in two zip folders would merge two speakers, so later ones get a suffix
                    base, n = d.doc_id, 2
                    while d.doc_id in seen:
                        d.doc_id, n = f"{base}_{n}", n + 1
                    seen.add(d.doc_id)
                    d.source = name
                    d.meta = {**fmeta, **d.meta}
                    docs.append(d)
    return docs, errors, sorted(used)
