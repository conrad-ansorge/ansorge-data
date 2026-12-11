#!/usr/bin/env python3
"""
data/indices/listevent.xml -> ansorge_events.csv (Konzerte für den Import in die PMB).

Format nach https://github.com/arthur-schnitzler/pmb-service/blob/main/import-entities-to-pmb.md
(Abschnitt 4.5, Ereignis). Eine Zeile je Konzert; Kommentare (event type="kommentar")
sind keine Veranstaltungen und fehlen.

  domain, domain_uri     ansorge, Seite des Konzerts in ansorge-static
  name                   'Konzert, <Ort>, <Datum>'
  kind                   Konzert
  start_date_written     ISO-Datum; erschlossene oder unsichere Daten als geschriebenes
                         Datum mit frühestem und spätestem Tag: '[1889/90]<1889-01-01,…>'
  person                 r1256 (mitwirkend): Conrad Ansorge, außer bei 'ohne CA'
  place                  r1202 (Veranstaltungsort von): Saal, sonst Ort
  work                   r1201 (ist Aufführung von): Werke im Programm; Zuordnungen mit
                         cert="low" nur mit --mit-unsicheren, sonst in notes
  collection             83
  notes                  Uhrzeit, Anlass, Programm, Flügel
  references             Quellen

Aufruf:
  python3 pmb-events.py [--mit-unsicheren] [listevent.xml] [ansorge_events.csv]
"""
import calendar
import csv
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent
N = "{http://www.tei-c.org/ns/1.0}"
XID = "{http://www.w3.org/XML/1998/namespace}id"
DOMAIN = "ansorge"
COLLECTION = "83"
ANSORGE = "28247"
URI = "https://conrad-ansorge.github.io/ansorge-static/{}.html"
REL_PERSON, REL_PLACE, REL_WORK = "1256", "1202", "1201"
FIELDS = ["domain", "domain_uri", "pmb_id", "name", "kind", "start_date_written",
          "end_date_written", "uris", "person", "place", "work", "institution", "event",
          "collection", "notes", "references", "img_url"]


def text(el):
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else ""


def pmb(el):
    m = re.fullmatch(r"#pmb(\d+)", el.get("ref", "") if el is not None else "")
    return m.group(1) if m else ""


def uniq(xs):
    return list(dict.fromkeys(x for x in xs if x))


def span(iso):
    """'1906-05' -> ('1906-05-01', '1906-05-31'), '1883' -> ('1883-01-01', '1883-12-31')."""
    p = [int(x) for x in iso.split("-")]
    if len(p) == 3:
        return iso, iso
    if len(p) == 2:
        return f"{iso}-01", f"{iso}-{calendar.monthrange(*p)[1]:02d}"
    return f"{iso}-01-01", f"{iso}-12-31"


def de_date(iso):
    """'1905-03-12' -> '12.3.1905', '1905-03' -> '3.1905'."""
    parts = iso.split("-")
    return ".".join([str(int(p)) for p in reversed(parts[1:])] + [parts[0]])


def date_written(ev, d):
    """Datum für start_date_written und die Beziehungen."""
    written = re.sub(r"\s+\]", "]", text(d))
    when = ev.get("when")
    uncertain = "[" in written or "?" in written or d.get("cert") == "low" or not when
    if not uncertain:
        return when
    first = span(when or ev.get("notBefore"))[0]
    last = span(when or ev.get("notAfter"))[1]
    if first == last:
        return f"{written}<{first}>"
    return f"{written}<{first},{first},{last}>"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    with_low = "--mit-unsicheren" in sys.argv
    src = Path(args[0]) if args else HERE.parent / "data" / "indices" / "listevent.xml"
    out = Path(args[1]) if len(args) > 1 else HERE / "ansorge_events.csv"
    root = ET.parse(src).getroot()
    rows, stats = [], {"ohne Ansorge": 0, "ohne Ort": 0, "Werke": 0, "Werke unsicher": 0}
    for ev in root.iter(N + "event"):
        if ev.get("type") == "kommentar":
            continue
        desc = ev.find(N + "desc")
        d = desc.find(N + "date")
        date = date_written(ev, d)
        rel_date = "{" + date + "}"

        pn = desc.find(N + "placeName")
        orte = pn.findall(N + "settlement") if pn is not None else []
        venue = pn.find(f"{N}placeName[@type='venue']") if pn is not None else None
        places = [pmb(venue)] if pmb(venue) else uniq(pmb(o) for o in orte)
        stats["ohne Ort"] += not places
        place_text = text(pn)

        anlass = text(desc.find(f"{N}desc[@type='anlass']"))
        ohne_ca = bool(re.search(r"ohne (?:CA|Conrad Ansorge|Ansorge)", anlass))
        stats["ohne Ansorge"] += ohne_ca
        items = list(desc.iter(N + "item"))
        works = [w for i in items for w in i.findall(f"{N}rs[@type='work']") if pmb(w)]
        sure = uniq(pmb(w) for w in works if with_low or w.get("cert") != "low")
        low = [w for w in uniq(pmb(w) for w in works if w.get("cert") == "low")
               if w not in sure]
        stats["Werke"] += len(sure)
        stats["Werke unsicher"] += len(low)

        label = de_date(ev.get("when")) if date == ev.get("when") else date.split("<")[0]
        name_place = place_text if len(place_text) <= 80 else place_text[:77].rstrip() + "…"
        notes = [
            ("Uhrzeit", text(desc.find(N + "time"))),
            ("Anlass", anlass),
            ("Programm", "; ".join(text(i) for i in items)),
            ("Flügel", text(desc.find(f"{N}rs[@type='fluegel']"))),
            ("Unsichere Werkzuordnungen (PMB)", ", ".join(low)),
        ]
        rows.append({
            "domain": DOMAIN,
            "domain_uri": URI.format(ev.get(XID)),
            "name": ", ".join(x for x in ("Konzert", name_place, label) if x),
            "kind": "Konzert",
            "start_date_written": date,
            "person": "" if ohne_ca else f"r{REL_PERSON}:{ANSORGE}{rel_date}",
            "place": "|".join(f"r{REL_PLACE}:{p}{rel_date}" for p in places),
            "work": "|".join(f"r{REL_WORK}:{w}{rel_date}" for w in sure),
            "collection": COLLECTION,
            "notes": "\n".join(f"{k}: {v}" for k, v in notes if v),
            "references": "; ".join(text(b) for b in ev.iter(N + "bibl")),
        })

    for r in rows:   # Regeln der Anleitung: kein '|' in Werten, nichts beginnt mit '='
        for k in ("name", "notes", "references"):
            assert "|" not in r[k] and not r[k].startswith("="), (r["domain_uri"], k)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{out.name}: {len(rows)} Konzerte, {stats['ohne Ansorge']} ohne Ansorge, "
          f"{stats['ohne Ort']} ohne Ort, {stats['Werke']} Werkbeziehungen"
          + ("" if with_low else f", {stats['Werke unsicher']} unsichere nur in notes"))


if __name__ == "__main__":
    main()
