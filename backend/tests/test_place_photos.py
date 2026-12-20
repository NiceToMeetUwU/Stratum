"""Curated place photos (web/assets/places/, ARCHITECTURE §6): freely licensed, credited,
1200 x 750 JPEG, and set as photo_url by the seed."""
import re
import struct

import pytest

from backend.app.seed import run_seed
from backend.app.seed.curated import CREDITS_FILE, PHOTO_DIR, photo_credits, photo_url
from backend.app.seed.places import PLACES

WIDTH, HEIGHT = 1200, 750  # the detail panel's 16:10 hero
LICENSE = re.compile(r"^(CC0( 1\.0)?|Public domain|CC BY( \d\.\d)?|CC BY-SA( \d\.\d)?)$")
CREDITS = photo_credits()


def jpeg_size(data: bytes):
    """(width, height) from a JPEG's SOF marker; None when it is not a baseline/progressive JPEG."""
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            return width, height
        i += 2 + length
    return None


def test_credits_cover_only_curated_places_with_a_free_license():
    curated = {p[0] for p in PLACES}
    for place_id, credit in CREDITS.items():
        assert place_id in curated, place_id
        assert credit["author"].strip(), place_id
        assert LICENSE.match(credit["license"]), (place_id, credit["license"])
        assert credit["source_page"].startswith("https://"), place_id


@pytest.mark.parametrize("place_id", sorted(CREDITS) or ["(no photos yet)"])
def test_every_credited_photo_is_a_1200_by_750_jpeg(place_id):
    if not CREDITS:
        pytest.skip("no photos yet")
    path = PHOTO_DIR / f"{place_id}.jpg"
    assert path.is_file(), path
    data = path.read_bytes()
    assert jpeg_size(data) == (WIDTH, HEIGHT), place_id
    assert len(data) < 300_000, place_id  # keep the page light


def test_every_photo_file_is_credited():
    files = {p.stem for p in PHOTO_DIR.glob("*.jpg")} if PHOTO_DIR.is_dir() else set()
    assert files == set(CREDITS)


def test_seed_sets_photo_url_only_where_empty(empty_db):
    conn = empty_db
    if not CREDITS:
        pytest.skip("no photos yet")
    some = sorted(CREDITS)[0]
    run_seed(conn)
    urls = {r["id"]: r["photo_url"] for r in conn.execute("SELECT id, photo_url FROM places")}
    assert {pid for pid, url in urls.items() if url} == set(CREDITS)
    assert urls[some] == photo_url(some)
    conn.execute("UPDATE places SET photo_url = '/elsewhere.jpg' WHERE id = ?", (some,))
    conn.commit()
    run_seed(conn)
    assert conn.execute("SELECT photo_url FROM places WHERE id = ?", (some,)).fetchone()["photo_url"] == "/elsewhere.jpg"


def test_credits_file_is_served(client):
    if not CREDITS_FILE.is_file():
        pytest.skip("no photos yet")
    res = client.get("/assets/places/credits.json")
    assert res.status_code == 200 and res.json() == CREDITS

