"""capsules feature: optional photo (docs/API.md "capsules").

Supabase Storage is replaced by an in-memory fake (`fake_storage`), so these tests
never touch a real bucket. Unit tests at the top need no database.
"""
import base64
import json
import struct
import zlib
from datetime import timedelta

import pytest

from backend.app.core import config, storage
from backend.app.core.config import CAPSULE_PHOTO_BUCKET, CAPSULE_PHOTO_MAX_BYTES
from backend.app.features.capsules import photos, service
from conftest import API, FUNABASHI, OOKAYAMA, at
from test_capsule_gif import ANIMATED_CLEAN, ANIMATED_DIRTY, MINIMAL as GIF

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64 + b"\xff\xd9"
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32


def _png() -> bytes:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\xff\xff")) + chunk(b"IEND", b""))


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


# ---- photos.decode (pure) -----------------------------------------------------
@pytest.mark.parametrize("data, content_type, ext", [
    (JPEG, "image/jpeg", "jpg"), (_png(), "image/png", "png"), (WEBP, "image/webp", "webp"),
    (GIF, "image/gif", "gif"),
])
def test_decode_detects_type_from_bytes(data, content_type, ext):
    photo = photos.decode(b64(data))
    assert photo == photos.Photo(data, content_type, ext)


def test_decode_strips_gif_metadata_but_keeps_the_animation():
    photo = photos.decode("data:image/gif;base64," + b64(ANIMATED_DIRTY))
    assert photo == photos.Photo(ANIMATED_CLEAN, "image/gif", "gif")


def test_decode_accepts_data_url_whatever_type_it_claims():
    # The type comes from the bytes, not from the client's label.
    assert photos.decode("data:image/gif;base64," + b64(JPEG)).content_type == "image/jpeg"


@pytest.mark.parametrize("value, message", [
    (b64(b"GIF89a" + b"\x00" * 20), photos.NOT_AN_IMAGE),
    (b64(GIF[:-3]), photos.NOT_AN_IMAGE),
    (b64(b"<svg xmlns='http://www.w3.org/2000/svg'/>"), photos.NOT_AN_IMAGE),
    ("not base64 !!", photos.BAD_ENCODING),
    ("data:image/jpeg;base64", photos.BAD_ENCODING),
])
def test_decode_rejects_bad_input(value, message):
    with pytest.raises(ValueError, match=message):
        photos.decode(value)


def test_decode_rejects_too_large():
    big = JPEG[:3] + b"\x00" * (CAPSULE_PHOTO_MAX_BYTES + 1)
    with pytest.raises(ValueError, match="too large"):
        photos.decode(b64(big))


def test_object_path_is_under_the_capsule():
    path = photos.object_path("cap_abc", "jpg")
    assert path.startswith("cap_abc/pho_") and path.endswith(".jpg")


# ---- core.storage (no network) ------------------------------------------------
def test_storage_not_configured_without_env(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    assert not storage.configured()
    with pytest.raises(storage.StorageNotConfigured):
        storage.upload("b", "p", b"x", "image/jpeg")


def test_signed_url_is_made_absolute(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co/")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "k")
    seen = {}

    def fake_request(method, url, body=None, headers=None):
        seen.update(method=method, url=url, body=json.loads(body))
        return {"signedURL": "/object/sign/capsule-photos/cap_1/p.jpg?token=t"}

    monkeypatch.setattr(storage, "_request", fake_request)
    url = storage.signed_url("capsule-photos", "cap_1/p.jpg", 60)
    assert url == "https://proj.supabase.co/storage/v1/object/sign/capsule-photos/cap_1/p.jpg?token=t"
    assert seen == {"method": "POST", "body": {"expiresIn": 60},
                    "url": "https://proj.supabase.co/storage/v1/object/sign/capsule-photos/cap_1/p.jpg"}


# ---- endpoints (database + fake storage) ----------------------------------------
class FakeStorage:
    def __init__(self):
        self.objects = {}
        self.fail = False

    def upload(self, bucket, path, data, content_type):
        if self.fail:
            raise storage.StorageError("boom")
        assert (bucket, path) not in self.objects
        self.objects[(bucket, path)] = (data, content_type)

    def signed_url(self, bucket, path, expires_s):
        if (bucket, path) not in self.objects:
            raise storage.StorageError("missing")
        return f"https://storage.test/{bucket}/{path}?expires={expires_s}"

    def delete(self, bucket, paths):
        for path in paths:
            self.objects.pop((bucket, path), None)


@pytest.fixture
def fake_storage(monkeypatch):
    fake = FakeStorage()
    monkeypatch.setattr(storage, "configured", lambda: True)
    monkeypatch.setattr(storage, "upload", fake.upload)
    monkeypatch.setattr(storage, "signed_url", fake.signed_url)
    monkeypatch.setattr(storage, "delete", fake.delete)
    return fake


@pytest.fixture
def author(make_user):
    return make_user("Author", home=OOKAYAMA)


@pytest.fixture
def friend(make_user, befriend, author):
    person = make_user("Friend")
    befriend(author["id"], person["id"])
    return person


def _count_capsules(db, user_id):
    db.rollback()
    return db.execute("SELECT COUNT(*) AS n FROM capsules WHERE user_id = ?", (user_id,)).fetchone()["n"]


def test_create_with_photo_uploads_and_returns_signed_url(fake_storage, make_capsule, db, author):
    c = make_capsule(author["id"], photo={"data": "data:image/jpeg;base64," + b64(JPEG)})
    assert c["has_photo"] is True and c["is_unlocked"] is True
    [(bucket, path)] = fake_storage.objects
    assert bucket == CAPSULE_PHOTO_BUCKET and path.startswith(c["id"] + "/")
    assert fake_storage.objects[(bucket, path)] == (JPEG, "image/jpeg")
    assert c["photo_url"] == f"https://storage.test/{bucket}/{path}?expires={config.PHOTO_URL_TTL_S}"
    row = db.execute("SELECT photo_path FROM capsules WHERE id = ?", (c["id"],)).fetchone()
    assert row["photo_path"] == path


def test_create_with_gif_stores_it_without_metadata(fake_storage, make_capsule, author):
    c = make_capsule(author["id"], photo={"data": "data:image/gif;base64," + b64(ANIMATED_DIRTY)})
    [(bucket, path)] = fake_storage.objects
    assert path.startswith(c["id"] + "/") and path.endswith(".gif")
    assert fake_storage.objects[(bucket, path)] == (ANIMATED_CLEAN, "image/gif")


def test_create_without_photo(fake_storage, make_capsule, author):
    c = make_capsule(author["id"])
    assert c["has_photo"] is False and c["photo_url"] is None
    assert fake_storage.objects == {}


def test_photo_hidden_while_locked_but_flagged(fake_storage, make_capsule, client, author, friend):
    # A 'friends' capsule is visible to the author's friend.
    c = make_capsule(author["id"], photo={"data": b64(JPEG)})
    far = client.get(f"{API}/capsules/{c['id']}", params=at(FUNABASHI), headers=friend["headers"])
    assert far.status_code == 200, far.text
    locked = far.json()["capsule"]
    assert locked["is_unlocked"] is False
    assert locked["has_photo"] is True and locked["photo_url"] is None and locked["body"] is None
    # The author created it on the spot, so it stays open for them (permanent unlock).
    mine = client.get(f"{API}/capsules/{c['id']}", params=at(FUNABASHI), headers=author["headers"]).json()["capsule"]
    assert mine["photo_url"] is not None
    near = client.get(f"{API}/capsules/{c['id']}", params=at(OOKAYAMA), headers=friend["headers"]).json()["capsule"]
    assert near["is_unlocked"] is True and near["photo_url"].startswith("https://storage.test/")


def test_photo_hidden_before_open_at(fake_storage, make_capsule, author):
    open_at = (service.utcnow() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    c = make_capsule(author["id"], photo={"data": b64(JPEG)}, open_at=open_at)
    assert c["lock_reason"] == "not_yet" and c["photo_url"] is None and c["has_photo"] is True


def test_list_shows_has_photo_only(fake_storage, make_capsule, client, author):
    c = make_capsule(author["id"], photo={"data": b64(_png())})
    listed = client.get(f"{API}/capsules", params=at(OOKAYAMA), headers=author["headers"]).json()["capsules"]
    mine = next(x for x in listed if x["id"] == c["id"])
    assert mine["has_photo"] is True and "photo_url" not in mine


@pytest.mark.parametrize("data", [b64(b"GIF89a....."), "%%%"])
def test_bad_photo_is_422_and_creates_nothing(fake_storage, make_capsule, db, author, data):
    make_capsule(author["id"], expect=422, photo={"data": data})
    assert _count_capsules(db, author["id"]) == 0 and fake_storage.objects == {}


def test_storage_not_configured_is_503(monkeypatch, make_capsule, db, author):
    monkeypatch.setattr(storage, "configured", lambda: False)
    make_capsule(author["id"], expect=503, photo={"data": b64(JPEG)})
    assert _count_capsules(db, author["id"]) == 0
    make_capsule(author["id"])  # without a photo, creating still works (201) on such a server


def test_upload_failure_is_502_and_rolls_back(fake_storage, make_capsule, db, author):
    fake_storage.fail = True
    make_capsule(author["id"], expect=502, photo={"data": b64(JPEG)})
    assert _count_capsules(db, author["id"]) == 0


def test_signing_failure_still_opens_capsule(fake_storage, make_capsule, client, author):
    c = make_capsule(author["id"], body="Look at this", photo={"data": b64(JPEG)})
    fake_storage.objects.clear()  # signing now fails
    got = client.get(f"{API}/capsules/{c['id']}", params=at(OOKAYAMA), headers=author["headers"]).json()["capsule"]
    assert got["is_unlocked"] is True and got["body"] == "Look at this"
    assert got["has_photo"] is True and got["photo_url"] is None


def test_delete_removes_photo(fake_storage, make_capsule, client, author):
    c = make_capsule(author["id"], photo={"data": b64(WEBP)})
    assert len(fake_storage.objects) == 1
    res = client.delete(f"{API}/capsules/{c['id']}", headers=author["headers"])
    assert res.status_code == 200, res.text
    assert fake_storage.objects == {}
