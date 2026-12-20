"""discover feature: a local spot's optional photo (docs/API.md POST /places).

Supabase Storage is replaced by an in-memory fake (`fake_storage`), so these tests never
touch a real bucket. The unit tests at the top need no database.
"""
import base64

import pytest

from backend.app.core import storage
from backend.app.core.config import PLACE_PHOTO_BUCKET, PLACE_PHOTO_MAX_BYTES
from backend.app.features.discover import photos
from conftest import API, OOKAYAMA, at
from test_capsule_gif import MINIMAL as GIF

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64 + b"\xff\xd9"
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
HOME = at(OOKAYAMA)
PUBLIC = "https://proj.supabase.co/storage/v1/object/public/"


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def spot(**overrides):
    body = {"name": "Corner bakery", "category": "food", "rating": 5,
            "review": "Melon pan fresh at eight.", **HOME, "here_lat": HOME["lat"], "here_lng": HOME["lng"]}
    body.update(overrides)
    return body


# ---- photos.decode (pure) -----------------------------------------------------------
@pytest.mark.parametrize("data, content_type, ext", [
    (JPEG, "image/jpeg", "jpg"), (PNG, "image/png", "png"), (WEBP, "image/webp", "webp"),
])
def test_decode_takes_still_images(data, content_type, ext):
    assert photos.decode("data:image/png;base64," + b64(data)) == photos.Photo(data, content_type, ext)


@pytest.mark.parametrize("value, message", [
    (b64(GIF), photos.NOT_AN_IMAGE),  # a spot photo is a photo, not a GIF
    (b64(b"<svg xmlns='http://www.w3.org/2000/svg'/>"), photos.NOT_AN_IMAGE),
    ("not base64 !!", photos.BAD_ENCODING),
    ("data:image/jpeg;base64", photos.BAD_ENCODING),
])
def test_decode_rejects_bad_input(value, message):
    with pytest.raises(ValueError, match=message):
        photos.decode(value)


def test_decode_rejects_too_large():
    with pytest.raises(ValueError, match="too large"):
        photos.decode(b64(JPEG[:3] + b"\x00" * (PLACE_PHOTO_MAX_BYTES + 1)))


def test_public_url_and_stored_path(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-key")
    url = storage.public_url(PLACE_PHOTO_BUCKET, "plc_1/pho_2.jpg")
    assert url == PUBLIC + "place-photos/plc_1/pho_2.jpg"
    assert photos.stored_path(url) == "plc_1/pho_2.jpg"
    assert photos.stored_path("/assets/places/plc_x.jpg") is None  # a curated photo is not ours
    assert photos.stored_path(None) is None


# ---- endpoints (database + fake storage) ------------------------------------------------
class FakeStorage:
    def __init__(self):
        self.objects = {}
        self.fail = False

    def upload(self, bucket, path, data, content_type):
        if self.fail:
            raise storage.StorageError("boom")
        self.objects[(bucket, path)] = (data, content_type)

    def delete(self, bucket, paths):
        for path in paths:
            self.objects.pop((bucket, path), None)


@pytest.fixture
def fake_storage(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-key")
    fake = FakeStorage()
    monkeypatch.setattr(storage, "upload", fake.upload)
    monkeypatch.setattr(storage, "delete", fake.delete)
    return fake


@pytest.fixture
def local(make_user):
    return make_user("Baker fan", home=HOME)


def test_spot_with_photo_gets_a_public_photo_url(client, fake_storage, local, visitor):
    res = client.post(f"{API}/places", json=spot(photo={"data": "data:image/jpeg;base64," + b64(JPEG)}),
                      headers=local["headers"])
    assert res.status_code == 201, res.text
    place = res.json()["place"]
    [(bucket, path)] = fake_storage.objects
    assert bucket == PLACE_PHOTO_BUCKET and path.startswith(place["id"] + "/pho_") and path.endswith(".jpg")
    assert fake_storage.objects[(bucket, path)] == (JPEG, "image/jpeg")
    assert place["photo_url"] == PUBLIC + f"place-photos/{path}"
    # Everyone sees it (a new spot is not a hidden gem).
    seen = client.get(f"{API}/places/{place['id']}", params=HOME, headers=visitor).json()["place"]
    assert seen["photo_url"] == place["photo_url"]


def test_spot_without_photo_is_unchanged(client, fake_storage, local):
    res = client.post(f"{API}/places", json=spot(), headers=local["headers"])
    assert res.status_code == 201 and res.json()["place"]["photo_url"] is None
    assert fake_storage.objects == {}


def test_a_gif_is_refused_and_nothing_is_added(client, fake_storage, local, db):
    res = client.post(f"{API}/places", json=spot(photo={"data": b64(GIF)}), headers=local["headers"])
    assert res.status_code == 422 and res.json() == {"detail": photos.NOT_AN_IMAGE}
    db.rollback()
    assert db.execute("SELECT COUNT(*) AS n FROM places WHERE added_by_user_id = ?",
                      (local["id"],)).fetchone()["n"] == 0


def test_failed_upload_adds_nothing(client, fake_storage, local, db):
    fake_storage.fail = True
    res = client.post(f"{API}/places", json=spot(photo={"data": b64(JPEG)}), headers=local["headers"])
    assert res.status_code == 502
    db.rollback()
    assert db.execute("SELECT COUNT(*) AS n FROM places WHERE added_by_user_id = ?",
                      (local["id"],)).fetchone()["n"] == 0


def test_without_storage_a_photo_gets_503(client, monkeypatch, local):
    monkeypatch.setattr(storage, "configured", lambda: False)
    res = client.post(f"{API}/places", json=spot(photo={"data": b64(JPEG)}), headers=local["headers"])
    assert res.status_code == 503


def test_a_photo_may_be_larger_than_the_usual_body_limit(client, fake_storage, local):
    big = JPEG[:4] + b"\x00" * (200 * 1024)  # well over 64 KB as base64
    res = client.post(f"{API}/places", json=spot(photo={"data": b64(big)}), headers=local["headers"])
    assert res.status_code == 201, res.text


def test_deleting_the_spot_deletes_its_photo(client, fake_storage, local):
    place = client.post(f"{API}/places", json=spot(photo={"data": b64(WEBP)}), headers=local["headers"]).json()["place"]
    assert len(fake_storage.objects) == 1
    assert client.delete(f"{API}/places/{place['id']}", headers=local["headers"]).json() == {"ok": True}
    assert fake_storage.objects == {}
