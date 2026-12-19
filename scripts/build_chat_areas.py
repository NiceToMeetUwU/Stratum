"""Build the chat area file (backend/app/features/chat/data/areas_jp.json) from MLIT N03 data.

One chat room per municipality, with Tokyo's special wards and the wards of designated
cities as separate rooms (docs/design/chat-area-rooms.md). Run by hand when the area
list should change; the server only reads the output.

    python scripts/build_chat_areas.py <dir with N03-20260101_XX_GML.zip files>

Input: the per-prefecture N03 zips from https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html
(never committed). Only the GeoJSON inside each zip is read.
English and Traditional Chinese names come from Wikidata (CC0), matched by the
municipality code (P429); the script queries https://query.wikidata.org once.

Boundaries are simplified (Douglas-Peucker, SIMPLIFY_DEG) and rounded to 5 decimals,
so neighbouring areas can overlap or leave gaps of a few tens of metres. The server
resolves a point in such a gap to the nearest area (chat.rooms.NEAR_AREA_M).
"""
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "backend" / "app" / "features" / "chat" / "data" / "areas_jp.json"
EDITION = "N03-2026 (as of 2026-01-01)"
CREDIT = ("Area boundaries: processed from MLIT National Land Numerical Information, "
          "administrative areas (N03), https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html "
          "(CC BY 4.0). Names: Wikidata (CC0).")
SIMPLIFY_DEG = 0.0004          # ~40 m
MIN_RING_AREA_DEG2 = 2e-7      # ~0.002 km²: drop specks (rocks, tiny islets)
DECIMALS = 5

# Designated cities whose wards are separate rooms: (first ward code, last ward code,
# city code, English city name). Only the wards of the prefectures in the input are used.
DESIGNATED = [
    (1101, 1110, "01100", "Sapporo"), (12101, 12106, "12100", "Chiba"),
    (14101, 14118, "14100", "Yokohama"), (14131, 14137, "14130", "Kawasaki"),
    (14151, 14153, "14150", "Sagamihara"), (26101, 26111, "26100", "Kyoto"),
    (27102, 27128, "27100", "Osaka"), (27141, 27147, "27140", "Sakai"),
    (34101, 34108, "34100", "Hiroshima"),
]
TOKYO_WARDS = (13101, 13123)   # Tokyo's 23 special wards
SEP = " \u00b7 "                # " · ", as in today's area labels ("Kyoto · Gion")
WARD_JA, WARD_ZH = "\u533a", "\u5340"    # the ward character: Japanese / Traditional Chinese form
CITY_JA = "\u5e02"                       # "city" suffix, dropped from Chinese city names

Ring = List[Tuple[float, float]]


# ---- geometry --------------------------------------------------------------------
def _perp_dist(p, a, b) -> float:
    (x, y), (x1, y1), (x2, y2) = p, a, b
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
    return ((x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2) ** 0.5


def simplify(points: Sequence[Tuple[float, float]], tol: float) -> Ring:
    """Douglas-Peucker on an open polyline (iterative, so long coastlines do not recurse deeply)."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        best, index = 0.0, None
        for i in range(first + 1, last):
            d = _perp_dist(points[i], points[first], points[last])
            if d > best:
                best, index = d, i
        if index is not None and best > tol:
            keep[index] = True
            stack.append((first, index))
            stack.append((index, last))
    return [p for p, k in zip(points, keep) if k]


def ring_area(ring: Ring) -> float:
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]))) / 2


def simplify_ring(ring: Ring) -> Ring:
    """Simplify a closed ring: split at the point farthest from the start so both ends stay."""
    pts = [tuple(p[:2]) for p in ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 4:
        return []
    far = max(range(len(pts)), key=lambda i: (pts[i][0] - pts[0][0]) ** 2 + (pts[i][1] - pts[0][1]) ** 2)
    half1 = simplify(pts[: far + 1], SIMPLIFY_DEG)
    half2 = simplify(pts[far:] + [pts[0]], SIMPLIFY_DEG)
    out = [(round(x, DECIMALS), round(y, DECIMALS)) for x, y in half1[:-1] + half2[:-1]]
    deduped = [p for i, p in enumerate(out) if p != out[i - 1]]
    return deduped if len(deduped) >= 3 else []


# ---- N03 ---------------------------------------------------------------------------
def read_features(folder: Path):
    for path in sorted(folder.glob("N03-*_GML.zip")):
        with zipfile.ZipFile(path) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".geojson"))
            for feature in json.loads(zf.read(name))["features"]:
                yield feature


def designated_city(code: str):
    """(city code, English name) when `code` is a ward of a designated city."""
    for lo, hi, city_code, en in DESIGNATED:
        if lo <= int(code) <= hi:
            return city_code, en
    return None


def is_tokyo_ward(code: str) -> bool:
    return TOKYO_WARDS[0] <= int(code) <= TOKYO_WARDS[1]


def ja_name(props, code: str) -> str:
    """Japanese room name from N03's own fields: 'city · ward', 'Tokyo · ward' or the municipality."""
    city, ward = props["N03_004"], props.get("N03_005")
    if ward:
        return city + SEP + ward
    if is_tokyo_ward(code):
        return props["N03_001"][:-1] + SEP + city  # prefecture name without its last character
    return city


# ---- Wikidata ----------------------------------------------------------------------
SPARQL = """
SELECT ?code ?label (LANG(?label) AS ?lang) WHERE {
  ?item wdt:P429 ?code .
  FILTER(SUBSTR(?code, 1, 2) IN (%s))
  FILTER NOT EXISTS { ?item wdt:P576 [] }
  ?item rdfs:label ?label .
  FILTER(LANG(?label) IN ("en", "zh-tw", "zh-hant", "zh"))
}"""


def wikidata_labels(prefectures: Sequence[str]) -> Dict[str, Dict[str, str]]:
    query = SPARQL % ", ".join(f'"{p}"' for p in sorted(prefectures))
    body = urllib.parse.urlencode({"query": query, "format": "json"}).encode()
    req = urllib.request.Request("https://query.wikidata.org/sparql", data=body,
                                 headers={"User-Agent": "stratum-area-build/1.0 (open-source demo app)",
                                          "Accept": "application/sparql-results+json"})
    with urllib.request.urlopen(req, timeout=120) as res:
        rows = json.load(res)["results"]["bindings"]
    labels: Dict[str, Dict[str, str]] = {}
    for row in rows:
        code = row["code"]["value"][:5]  # P429 may carry the 6th check digit
        labels.setdefault(code, {})[row["lang"]["value"]] = row["label"]["value"]
    return labels


def plain_en(label: str) -> str:
    """'Sakyō-ku, Kyoto' -> 'Sakyo'; 'Kamakura' stays."""
    text = unicodedata.normalize("NFKD", label.split(",")[0])
    text = "".join(c for c in text if not unicodedata.combining(c)).strip()
    text = re.sub(r"\s+(ward|city|town|village)$", "", text, flags=re.I)
    return re.sub(r"-(ku|shi|machi|cho|mura|son)$", "", text, flags=re.I)


def zh_label(code: str, labels: Dict[str, Dict[str, str]], fallback: str) -> str:
    own = labels.get(code, {})
    text = own.get("zh-tw") or own.get("zh-hant") or own.get("zh") or fallback
    return text.replace(WARD_JA, WARD_ZH)


def names_for(props, code: str, labels: Dict[str, Dict[str, str]]) -> Dict[str, str]:
    ja = ja_name(props, code)
    own = labels.get(code, {})
    en = plain_en(own["en"]) if "en" in own else None
    zh = zh_label(code, labels, props.get("N03_005") or props["N03_004"])
    city = designated_city(code)
    if city:
        city_code, city_en = city
        city_zh = zh_label(city_code, labels, props["N03_004"]).rstrip(CITY_JA)
        return {"en": city_en + SEP + en if en else ja, "ja": ja, "zh-TW": city_zh + SEP + zh}
    if is_tokyo_ward(code):
        tokyo_ja = props["N03_001"][:-1]
        return {"en": "Tokyo" + SEP + en if en else ja, "ja": ja, "zh-TW": tokyo_ja + SEP + zh}
    return {"en": en or ja, "ja": ja, "zh-TW": zh}


# ---- main ------------------------------------------------------------------------------
def main(folder: Path) -> None:
    areas: Dict[str, dict] = {}
    for feature in read_features(folder):
        props = feature["properties"]
        code = props.get("N03_007")
        if not code or code.endswith("000"):  # land not yet assigned to a municipality
            continue
        area = areas.setdefault(code, {"props": props, "polygons": []})
        geom = feature["geometry"]
        polygons = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        for polygon in polygons:
            outer = simplify_ring(polygon[0])
            if not outer or ring_area(outer) < MIN_RING_AREA_DEG2:
                continue
            holes = [h for h in (simplify_ring(r) for r in polygon[1:]) if h and ring_area(h) >= MIN_RING_AREA_DEG2]
            area["polygons"].append([outer] + holes)
    labels = wikidata_labels({code[:2] for code in areas})
    out, missing = [], []
    for code in sorted(areas):
        area = areas[code]
        if not area["polygons"]:
            continue
        names = names_for(area["props"], code, labels)
        if names["en"] == names["ja"]:
            missing.append(code)
        xs = [x for poly in area["polygons"] for x, _ in poly[0]]
        ys = [y for poly in area["polygons"] for _, y in poly[0]]
        out.append({
            "code": code,
            "names": names,
            "bbox": [min(xs), min(ys), max(xs), max(ys)],
            # each polygon: [outer ring, holes...]; each ring a flat [lng, lat, lng, lat, ...] list
            "polygons": [[[c for point in ring for c in point] for ring in poly] for poly in area["polygons"]],
        })
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    data = {"edition": EDITION, "credit": CREDIT, "areas": out}
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    vertices = sum(len(ring) // 2 for a in out for poly in a["polygons"] for ring in poly)
    print(f"{len(out)} areas, {vertices} vertices, {OUTPUT.stat().st_size / 1e6:.2f} MB -> {OUTPUT}")
    if missing:
        print("no English name on Wikidata (Japanese used):", ", ".join(missing))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
