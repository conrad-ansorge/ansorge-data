#!/usr/bin/env python3
"""
Werke aus dem Konzertkalender, die (noch) keine PMB-Nummer haben -> pmb-neue-werke.csv.

Grundlage: pmb-werke.csv (Zeilen ohne pmb) und data/indices/listevent.xml.
Schreibvarianten desselben Werks (gleiche Komponisten, gleiche Opus-/Katalognummer
bzw. gleiche Kernwörter, Tonart und Nummer) werden zu einer Zeile zusammengefasst.

Spalte 'kategorie':
  Einzelwerk       ein bestimmtes Werk -> anlegen
  Sammelangabe     mehrere Werke in einer Angabe ('Sonaten opp. 31/2, 53') -> aufteilen
  Sammelangabe?    wahrscheinlich mehrere Werke ('Impromptu Fis-Dur und Ballade As-Dur')
  unspezifisch     Werk nicht bestimmbar ('Chopin: Valse', 'CA: Sechs Lieder')
  ohne Komponist   im Programm ohne Komponistennamen

Spalte 'pmb_kandidaten': schwache Treffer aus pmb-match.py -> vielleicht doch in der PMB.

Aufruf:
  python3 pmb-neue-werke.py
"""
import csv
import importlib.util
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
LISTEVENT = HERE.parent / "data" / "indices" / "listevent.xml"
N = "{http://www.tei-c.org/ns/1.0}"
XID = "{http://www.w3.org/XML/1998/namespace}id"
FIELDS = ["pmb", "id", "kategorie", "titel", "gattung", "gattung_id", "komponisten_pmb", "komponisten",
          "bearbeiter_pmb", "bearbeiter", "im_kalender", "anzahl", "konzerte",
          "pmb_kandidaten"]
CATEGORY_ORDER = ["Einzelwerk", "Sammelangabe?", "Sammelangabe", "unspezifisch", "ohne Komponist"]

_spec = importlib.util.spec_from_file_location("pmb_match", HERE / "pmb-match.py")
pm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pm)

# Gattung (PMB 'work_kind') aus dem Titel; nur wo es eindeutig genug ist.
# Namen und IDs aus dem PMB-Vokabular (apis_vocabularies.worktype.csv)
WORKTYPE_IDS = {
    "Klavier solo": "5152", "Lied": "1079", "Lieder": "1081", "Sinfonie": "1666",
    "Ouvertüre": "5153", "Instrumentalkonzert": "5155", "Orchesterwerk": "5154",
    "Kammermusik (mit Klavier)": "5158", "Kammermusik (Streicher)": "5156",
    "Kammermusik (Bläser)": "5157", "Chormusik": "5160", "Messe": "5159", "Orgelwerk": "5218",
    "Oratorium": "1810", "Kantate": "4243", "Melodram": "5223", "Oper": "1059",
    "Operette": "1070", "Ballett": "1077", "Schauspielmusik": "5219",
}
KINDS = [
    (r"Melodram", "Melodram"),
    (r"Rosamunde|Ballett-?[Mm]usik|Entr.acte", "Schauspielmusik"),
    (r"Psalm", "Chormusik"),
    (r"Marsch|March|Menuett|Menuetto|Kleine Stücke", "Klavier solo"),
    (r"\bMesse\b|Requiem", "Messe"),
    (r"Oratorium", "Oratorium"),
    (r"Kantate", "Kantate"),
    (r"\bOper\b|Opera\b", "Oper"),
    (r"Orgel", "Orgelwerk"),
    (r"für (?:Violine|Violoncello|Vl|Vlc|Flöte|Horn|Klarinette|Bratsche)\w*|Violinsonate|"
     r"Cellosonate|Klaviertrio|Klavierquartett|Klavierquintett|und Klavier", "Kammermusik (mit Klavier)"),
    (r"Bläser|Bläserquintett", "Kammermusik (Bläser)"),
    (r"Streichquartett|Streichquintett|Streichtrio|Quartett", "Kammermusik (Streicher)"),
    (r"Trio|Quintett|Sextett", "Kammermusik (mit Klavier)"),
    (r"Sinfonie|Symphonie", "Sinfonie"),
    (r"Sinfonische Dichtung|Symphonische Dichtung|Suite für (?:großes )?Orchester|für Orchester",
     "Orchesterwerk"),
    (r"Ouvert", "Ouvertüre"),
    (r"Konzert|Concert|Concerto", "Instrumentalkonzert"),
    (r"^(?:\d+|Zwei|Drei|Vier|Fünf|Sechs|Sieben|Acht|Neun|Zehn|Zwölf)\s+(?:\w+\s+)?(?:Lieder|Gesänge)",
     "Lieder"),
    (r"\bLied|Gesang|Gesänge|Ballade für Gesang", "Lied"),
    (r"Chor\b|Chöre|Männerchor|Frauenchor", "Chormusik"),
    (r"Sonate|Sonata|Etüde|Etude|Nocturne|Walzer|Valse|Prélude|Präludium|Polonaise|Mazurka|"
     r"Ballade|Scherzo|Impromptu|Rhapsodie|Bagatelle|Berceuse|Barcarol|Fantasie|Phantasie|"
     r"Toccata|Variationen|Capric|Intermezzo|Rondo|Moment musical|Klavierstück|Novellette",
     "Klavier solo"),
]
assert all(k in WORKTYPE_IDS for _, k in KINDS)
# Liederkomponisten: Titel ohne Gattungswort gelten als Lied
SONG_COMPOSERS = {"12729": "Schubert", "13152": "Hugo Wolf", "205779": "Robert Franz"}


def kind_of(title):
    for rx, k in KINDS:
        if re.search(rx, title):
            return k
    return ""


def category(composers, title, method):
    if not composers:
        return "ohne Komponist"
    if method == "Sammelangabe":
        return "Sammelangabe"
    f = pm.work_features(title)
    if not (f["op"] or f["cat"] or f["words"] or (f["genres"] and (f["key"] or f["nr"]))):
        return "unspezifisch"
    if len(f["genres"] - {"praludium", "fuge", "variationen", "fantasie"}) >= 2 \
            or re.search(r",\s*(?:[A-ZÄÖÜ„»]|\d+\.)", title):
        return "Sammelangabe?"
    return "Einzelwerk"


def work_key(title):
    """Schlüssel für Schreibvarianten desselben Werks."""
    f = pm.work_features(title)
    if f["op"]:
        return ("op", f["op"], f["sub"] or "")
    if f["cat"]:
        return ("cat",) + tuple(f["cat"])
    stems = tuple(sorted({w[:5] for w in f["words"]}))
    return ("t", tuple(sorted(f["genres"])), f["key"] or "", f["nr"] or "", stems)


TEMP_PREFIX = "ansorge_temp_werk_"


def assign_temp_ids(rows):
    """Temporäre IDs ansorge_temp_werk_XXXX: aus der bisherigen pmb-neue-werke.csv
    übernehmen (gleiche Komponisten, gemeinsame Schreibweise), sonst fortlaufend neu."""
    out = HERE / "pmb-neue-werke.csv"
    old = {}
    if out.exists():
        with open(out, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("id", "").startswith(TEMP_PREFIX):
                    comp = r["komponisten_pmb"] + "/" + r["bearbeiter_pmb"]
                    for v in r["im_kalender"].split(" | "):
                        old[(comp, v)] = r["id"]
    counter = max((int(i[len(TEMP_PREFIX):]) for i in old.values()), default=0)
    used = set()
    for r in rows:
        comp = r["komponisten_pmb"] + "/" + r["bearbeiter_pmb"]
        known = sorted({old[(comp, v)] for v in r["im_kalender"].split(" | ")
                        if (comp, v) in old} - used)
        if known:
            r["id"] = known[0]
        else:
            counter += 1
            r["id"] = f"{TEMP_PREFIX}{counter:04d}"
        used.add(r["id"])


def main():
    with open(HERE / "pmb-personen.csv", encoding="utf-8") as fh:
        person = {r["name"]: (r["pmb"], r["pmb_name"]) for r in csv.DictReader(fh)}
    with open(HERE / "pmb-werke.csv", encoding="utf-8") as fh:
        open_works = [r for r in csv.DictReader(fh) if not r["pmb"].strip()]

    # Konzerte je (Komponisten, Werk), wie in pmb-match.collect()
    events = defaultdict(list)
    for ev in ET.parse(LISTEVENT).getroot().iter(N + "event"):
        date = (ev.findtext(f"{N}desc/{N}date") or "").strip()
        names = {"".join(rs.itertext())
                 for rs in ev.findall(f"{N}desc/{N}desc[@type='anlass']/{N}rs[@type='person']")}
        anlass_comp = names.pop() if len(names) == 1 else ""
        for item in ev.iter(N + "item"):
            composers, seen_work = [], False
            for rs in item.findall(N + "rs"):
                txt = "".join(rs.itertext())
                if rs.get("type") == "person":
                    if seen_work:
                        composers, seen_work = [], False
                    composers.append(txt)
                elif rs.get("type") == "work":
                    seen_work = True
                    events[("/".join(composers) or anlass_comp, rs.get("n") or txt)].append(
                        f"{ev.get(XID)} ({date})")

    groups = {}
    for r in open_works:
        comp, title = r["komponisten"], r["werk"]
        names = comp.split("/") if comp else []
        ids = [person.get(n, ("", ""))[0] or n for n in names]  # Schreibvarianten über pmb-ID
        cat = category(comp, title, r["methode"])
        key = (cat, tuple(ids), work_key(title) if cat == "Einzelwerk" else title)
        g = groups.setdefault(key, {"cat": cat, "names": names, "variants": {}, "events": [],
                                    "cands": []})
        g["variants"][title] = g["variants"].get(title, 0) + int(r["anzahl"])
        g["events"] += events.get((comp, title), [])
        if r["methode"] == "zu schwach" and r["kandidaten"]:
            # nur Kandidaten mit nennenswerter Punktzahl ('… (2.0)'), nicht 'Der Kuß (0.0)'
            good = [c for c in r["kandidaten"].split(" | ")
                    if float((re.search(r"\(([\d.]+)\)$", c) or [0, "0"])[1]) >= 1.5]
            if good:
                g["cands"].append(" | ".join(good))

    # Varianten mit Zusatzwörtern zusammenführen: 'Rhapsodie Nr. 14' ~ 'Ungar. Rhapsodie Nr. 14',
    # 'Nocturne Nr. 1' ~ 'Nocturne Nr. 1 As-Dur' (gleiche Gattung, gemeinsame Nummer/Tonart)
    def compatible(k1, k2):
        if k1[0] != "t" or k2[0] != "t" or k1[1] != k2[1] or not k1[1]:
            return False
        _, _, key1, nr1, w1 = k1
        _, _, key2, nr2, w2 = k2
        if (key1 and key2 and key1 != key2) or (nr1 and nr2 and nr1 != nr2):
            return False
        shared = (key1 and key1 == key2) or (nr1 and nr1 == nr2)
        return bool(shared) and (set(w1) <= set(w2) or set(w2) <= set(w1))
    keys = sorted(groups, key=lambda k: -sum(groups[k]["variants"].values()))
    for i, k1 in enumerate(keys):
        if k1 not in groups or k1[0] != "Einzelwerk":
            continue
        for k2 in keys[i + 1:]:
            if k2 in groups and k2[:2] == k1[:2] and compatible(k1[2], k2[2]):
                g1, g2 = groups[k1], groups.pop(k2)
                for v, n in g2["variants"].items():
                    g1["variants"][v] = g1["variants"].get(v, 0) + n
                g1["events"] += g2["events"]
                g1["cands"] += g2["cands"]

    rows = []
    for (cat, ids, _), g in groups.items():
        title = max(g["variants"], key=lambda v: (g["variants"][v], -len(v)))
        comp_ids, arr_ids = list(ids[:1]), list(ids[1:])   # 'Schubert/Liszt': Liszt bearbeitet
        comp_names, arr_names = g["names"][:1], g["names"][1:]
        kind = kind_of(title) if cat == "Einzelwerk" else ""
        # Titel ohne Gattungswort bei Liederkomponisten: Lied (nicht bei Bearbeitungen,
        # 'Schubert/Liszt: Erlkönig' ist ein Klavierstück)
        if cat == "Einzelwerk" and not kind and not arr_ids and comp_ids[0] in SONG_COMPOSERS:
            kind = "Lied"

        def label(n):
            return person.get(n, ("", n))[1] or n
        rows.append({
            "kategorie": cat,
            "titel": title,
            "gattung": kind,
            "gattung_id": WORKTYPE_IDS.get(kind, ""),
            "komponisten_pmb": " | ".join(f"pmb:{i}" for i in comp_ids if i.isdigit()),
            "komponisten": " | ".join(label(n) for n in comp_names),
            "bearbeiter_pmb": " | ".join(f"pmb:{i}" for i in arr_ids if i.isdigit()),
            "bearbeiter": " | ".join(label(n) for n in arr_names),
            "im_kalender": " | ".join(sorted(g["variants"])),
            "anzahl": sum(g["variants"].values()),
            "konzerte": ", ".join(g["events"][:6]) + (" …" if len(g["events"]) > 6 else ""),
            "pmb_kandidaten": " || ".join(dict.fromkeys(g["cands"]))[:500],
        })
    rows.sort(key=lambda r: (CATEGORY_ORDER.index(r["kategorie"]), r["komponisten"],
                             -r["anzahl"], r["titel"]))
    assign_temp_ids(rows)
    with open(HERE / "pmb-neue-werke.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"pmb-neue-werke.csv: {len(rows)} Zeilen aus {len(open_works)} Titelformen")
    for c in CATEGORY_ORDER:
        sel = [r for r in rows if r["kategorie"] == c]
        print(f"  {c:15} {len(sel):5} Zeilen, {sum(r['anzahl'] for r in sel):5} Nennungen, "
              f"{sum(1 for r in sel if r['pmb_kandidaten'])} mit PMB-Kandidaten")


if __name__ == "__main__":
    main()
