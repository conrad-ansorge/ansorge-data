#!/usr/bin/env python3
"""
In die PMB importierte Werke (pmb-neue-werke.csv) -> pmb-ID in pmb-werke.csv.

Die PMB vergibt beim Import neue IDs; die Zuordnung steht im PMB-Export (listBibl.xml)
als idno subtype="ansorge" mit .../ansorge_temp_werk_XXXX.html. Jede Zeile von
pmb-werke.csv ohne pmb-ID, die in pmb-neue-werke.csv zu einem importierten Werk gehört
(gleiche Komponisten/Bearbeiter, Titel unter 'im_kalender'), bekommt dessen pmb-ID,
sicherheit=sicher, methode='importiert (ansorge_temp_werk_XXXX)' und manuell=ja
(damit pmb-match.py sie bei einem neuen Lauf nicht überschreibt).

Danach html-to-listevent.py laufen lassen, damit listevent.xml die Referenzen bekommt.

Aufruf:
  python3 pmb-werke-importiert.py [listBibl.xml]
"""
import csv
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent
N = "{http://www.tei-c.org/ns/1.0}"
XID = "{http://www.w3.org/XML/1998/namespace}id"
TEMP_RX = re.compile(r"/(ansorge_temp_werk_\d+)\.html$")


def temp_to_pmb(bibl_file):
    out = {}
    for _, el in ET.iterparse(bibl_file):
        if el.tag != N + "bibl" or not el.get(XID, "").startswith("work__"):
            continue
        for idno in el.findall(N + "idno"):
            m = TEMP_RX.search(idno.text or "") if idno.get("subtype") == "ansorge" else None
            if m:
                out[m.group(1)] = (el.get(XID).split("__")[1], el.findtext(f"{N}title") or "")
        el.clear()
    return out


def main():
    bibl_file = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "listbibl.xml"
    imported = temp_to_pmb(bibl_file)

    with open(HERE / "pmb-personen.csv", encoding="utf-8") as fh:
        person = {r["name"]: r["pmb"] for r in csv.DictReader(fh)}
    # wie in pmb-neue-werke.py: (Komponist, Bearbeiter, Titelform) -> temporäre ID
    temp_of = {}
    with open(HERE / "pmb-neue-werke.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            for v in r["im_kalender"].split(" | "):
                key = (r["komponisten_pmb"], r["bearbeiter_pmb"], v)
                if key in temp_of and temp_of[key] != r["id"]:
                    sys.exit(f"mehrdeutig: {key} -> {temp_of[key]}, {r['id']}")
                temp_of[key] = r["id"]

    with open(HERE / "pmb-werke.csv", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        fields, rows = reader.fieldnames, list(reader)
    done, missing, not_imported = 0, [], set()
    for r in rows:
        if r["pmb"].strip():
            continue
        ids = [person.get(n) or n for n in r["komponisten"].split("/")] if r["komponisten"] else []
        key = (" | ".join(f"pmb:{i}" for i in ids[:1] if i.isdigit()),
               " | ".join(f"pmb:{i}" for i in ids[1:] if i.isdigit()), r["werk"])
        temp = temp_of.get(key)
        if not temp:
            missing.append(r)
            continue
        if temp not in imported:
            not_imported.add(temp)
            continue
        pid, title = imported[temp]
        r.update({"pmb": pid, "pmb_titel": title, "sicherheit": "sicher",
                  "methode": f"importiert ({temp})", "kandidaten": "", "manuell": "ja"})
        done += 1

    with open(HERE / "pmb-werke.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(imported)} importierte Werke im Export, {done} Titelformen in pmb-werke.csv "
          f"ergänzt; {len(not_imported)} temporäre IDs nicht im Export, "
          f"{len(missing)} Titelformen ohne temporäre ID")
    for r in missing[:20]:
        print(f"  ohne temporäre ID: {r['komponisten']}: {r['werk']}")
    for t in sorted(not_imported)[:20]:
        print(f"  nicht im Export: {t}")


if __name__ == "__main__":
    main()
