"""make_mixed writes a mixed-format, two-language corpus (es, en) to the given folder; names follow {language}_{speaker}_{gender}."""

import io
import json
import sys
import zipfile
from pathlib import Path

ES = [
    "La película fue muy buena y el final súper emocionante.",
    "Estoy bastante cansada, pero la clase fue interesantísima.",
    "El examen no fue tan difícil como pensaba.",
]
EN = [
    "She was running really fast and the morning was so cold.",
    "I'm going to the store, it's kinda far though.",
    "Nothing was very interesting about the meeting.",
]


def build(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "es_ana_f.txt").write_text(
        "ANA: " + ES[0] + "\nENT: ¿Y después?\nANA: [risas] " + ES[1] + "\n",
        encoding="utf-8",
    )
    (out / "en_bob_m.md").write_text(
        "# Notes\n\n" + EN[0] + " **Really** fun.\n\n```\ncode()\n```\n",
        encoding="utf-8",
    )
    (out / "rows.csv").write_text(
        "id,language,gender,text\nes_carla_f,es,f,"
        + ES[2]
        + '\nen_dan_m,en,m,"'
        + EN[1]
        + '"\n',
        encoding="utf-8",
    )
    (out / "es_eva_f.html").write_text(
        "<html><head><title>Blog</title><script>var x=1;</script></head><body><nav>menu</nav><p>"
        + ES[0]
        + "</p><p>"
        + ES[2]
        + "&nbsp;Fin.</p></body></html>",
        encoding="utf-8",
    )
    (out / "en_fay_f.jsonl").write_text(
        "\n".join(
            json.dumps({"text": t, "meta": {"turn": i}}) for i, t in enumerate(EN)
        )
        + "\n",
        encoding="utf-8",
    )

    import docx

    d = docx.Document()
    d.core_properties.title = "Entrevista"
    for t in ES:
        d.add_paragraph(t)
    d.save(out / "es_gil_m.docx")

    import pymupdf

    pdf = pymupdf.open()
    for t in EN[:2]:
        pdf.new_page().insert_text((72, 72), t, fontsize=11)
    pdf.save(out / "en_hal_m.pdf")

    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["id", "language", "gender", "text"])
    ws.append(["es_ines_f", "es", "f", ES[1]])
    ws.append(["en_jo_m", "en", "m", EN[2]])
    wb.save(out / "sheet.xlsx")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("inner/es_kiko_m.txt", ES[2] + " Está muy bien.")
        z.writestr("inner/en_lu_f.txt", EN[0])
        z.writestr("__MACOSX/._junk", "x")
    (out / "bundle.zip").write_bytes(buf.getvalue())
    (out / "empty.txt").write_text("   \n", encoding="utf-8")
    return out


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else "sample_mixed"))
