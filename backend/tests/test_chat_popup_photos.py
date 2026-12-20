"""chat feature: photos in pop-up chats (docs/API.md "Pop-up chats").

Supabase Storage is replaced by an in-memory fake, so these tests never touch a real
bucket. The unit tests at the top need no database.
"""
import base64

import pytest

from backend.app.core import storage
from backend.app.core.config import CHAT_PHOTO_BUCKET, CHAT_PHOTO_MAX_BYTES
from backend.app.features.chat import photos, popups_router
from conftest import API
from test_chat_popups import DEMACHI, NORTH_1500, created, detail, expire, ws_connect



def seg(marker: int, payload: bytes) -> bytes:
    """One JPEG marker segment: FF, marker, 2-byte length (payload + 2), payload."""
    return bytes([0xFF, marker]) + (len(payload) + 2).to_bytes(2, "big") + payload


# A JPEG with JFIF (APP0), EXIF (APP1, with a fake GPS tag), XMP (APP1), ICC (APP2) and a
# comment, then the coding segments and the scan (with a stuffed FF00 byte).
APP0 = seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
EXIF = seg(0xE1, b"Exif\x00\x00GPS 35.0300N 135.7720E")
XMP = seg(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta/>")
ICC = seg(0xE2, b"ICC_PROFILE\x00")
COM = seg(0xFE, b"hello")
DQT = seg(0xDB, b"\x00" + bytes(range(64)))
SOF = seg(0xC0, b"\x08\x00\x01\x00\x01\x01\x01\x11\x00")
SOS_AND_SCAN = seg(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x12\x34\xff\x00\x56" + b"\xff\xd9"
DIRTY = b"\xff\xd8" + APP0 + EXIF + XMP + ICC + COM + DQT + SOF + SOS_AND_SCAN
CLEAN = b"\xff\xd8" + APP0 + DQT + SOF + SOS_AND_SCAN
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


# ---- photos.decode (pure) -----------------------------------------------------
def test_decode_strips_metadata_segments():
    assert photos.decode("data:image/jpeg;base64," + b64(DIRTY)) == CLEAN
    assert photos.decode(b64(CLEAN)) == CLEAN


@pytest.mark.parametrize("value, message", [
    (b64(PNG), photos.NOT_A_JPEG),
    (b64(b"GIF89a" + b"\x00" * 20), photos.NOT_A_JPEG),
    (b64(b"\xff\xd8\xff\xe1\x00\xff"), photos.NOT_A_JPEG),  # segment runs past the end
    (b64(b"\xff\xd8" + APP0), photos.NOT_A_JPEG),  # no scan, no EOI
    ("not base64 !!", photos.BAD_ENCODING),
    ("data:image/jpeg;base64", photos.BAD_ENCODING),
])
def test_decode_rejects_bad_input(value, message):
    with pytest.raises(ValueError, match=message):
        photos.decode(value)


def test_decode_rejects_too_large():
    with pytest.raises(ValueError, match="too large"):
        photos.decode(b64(b"\xff\xd8\xff" + b"\x00" * CHAT_PHOTO_MAX_BYTES))


def test_signed_urls_batch(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "k")
    seen = {}

    def fake_request(method, url, body=None, headers=None):
        seen.update(method=method, url=url, body=body)
        return [{"path": "a/1.jpg", "signedURL": "/object/sign/chat-photos/a/1.jpg?token=t", "error": None},
                {"path": "a/2.jpg", "signedURL": None, "error": "Either the object does not exist"}]

    monkeypatch.setattr(storage, "_request", fake_request)
    urls = storage.signed_urls("chat-photos", ["a/1.jpg", "a/2.jpg", "a/1.jpg"], 90)
    assert urls == {"a/1.jpg": "https://proj.supabase.co/storage/v1/object/sign/chat-photos/a/1.jpg?token=t"}
    assert seen["method"] == "POST" and seen["url"] == "https://proj.supabase.co/storage/v1/object/sign/chat-photos"
    assert b'"paths": ["a/1.jpg", "a/2.jpg"]' in seen["body"] and b'"expiresIn": 90' in seen["body"]
    assert storage.signed_urls("chat-photos", [], 90) == {}


# ---- endpoints (database + fake storage) ----------------------------------------
class FakeStorage:
    def __init__(self):
        self.objects = {}
        self.fail = False
        self.sign_calls = 0

    def upload(self, bucket, path, data, content_type):
        if self.fail:
            raise storage.StorageError("boom")
        assert (bucket, path) not in self.objects
        self.objects[(bucket, path)] = (data, content_type)

    def signed_urls(self, bucket, paths, expires_s):
        self.sign_calls += 1
        return {p: f"https://storage.test/{bucket}/{p}?expires={expires_s}"
                for p in paths if (bucket, p) in self.objects}

    def delete(self, bucket, paths):
        for path in paths:
            self.objects.pop((bucket, path), None)


@pytest.fixture
def fake_storage(monkeypatch):
    fake = FakeStorage()
    monkeypatch.setattr(storage, "configured", lambda: True)
    monkeypatch.setattr(storage, "upload", fake.upload)
    monkeypatch.setattr(storage, "signed_urls", fake.signed_urls)
    monkeypatch.setattr(storage, "delete", fake.delete)
    return fake


@pytest.fixture(autouse=True)
def _cleanup_popups(request):
    if "client" not in request.fixturenames:
        yield
        return
    db = request.getfixturevalue("db")
    yield
    db.execute("DELETE FROM chat_popups")
    db.commit()


@pytest.fixture
def local(make_user):
    return make_user("Local", home=DEMACHI)


@pytest.fixture
def guest(make_user):
    return make_user("Guest")


def send(client, headers, popup_id, body="", photo=None, point=DEMACHI):
    payload = {"body": body, "lat": point["lat"], "lng": point["lng"]}
    if photo is not None:
        payload["photo"] = {"data": photo}
    return client.post(f"{API}/chat/popups/{popup_id}/messages", headers=headers, json=payload)


def test_post_photo_uploads_clean_jpeg_and_signs_it(client, fake_storage, local, guest, db):
    popup = created(client, local["headers"], duration_min=120)
    res = send(client, guest["headers"], popup["id"], "  look!  ", "data:image/jpeg;base64," + b64(DIRTY))
    assert res.status_code == 201, res.text
    msg = res.json()["message"]
    assert msg["body"] == "look!" and "photo_path" not in msg
    path = f"{popup['id']}/{msg['id']}.jpg"
    assert fake_storage.objects == {(CHAT_PHOTO_BUCKET, path): (CLEAN, "image/jpeg")}
    assert msg["photo_url"].startswith(f"https://storage.test/{CHAT_PHOTO_BUCKET}/{path}?expires=")
    ttl = int(msg["photo_url"].rsplit("=", 1)[1])
    assert 2 * 3600 < ttl <= 2 * 3600 + popups_router.PHOTO_URL_MARGIN_S  # until a little after it ends
    stored = db.execute("SELECT photo_path FROM chat_popup_messages WHERE id = ?", (msg["id"],)).fetchone()
    assert stored["photo_path"] == path


def test_photo_without_text_and_text_without_photo(client, fake_storage, local):
    popup = created(client, local["headers"])
    photo_only = send(client, local["headers"], popup["id"], "", b64(CLEAN)).json()["message"]
    text_only = send(client, local["headers"], popup["id"], "hi").json()["message"]
    assert photo_only["body"] == "" and photo_only["photo_url"]
    assert text_only["photo_url"] is None
    calls = fake_storage.sign_calls
    messages = detail(client, local["headers"], popup["id"]).json()["messages"]
    assert [m["id"] for m in messages] == [photo_only["id"], text_only["id"]]
    assert messages[0]["photo_url"] and messages[1]["photo_url"] is None
    assert fake_storage.sign_calls == calls + 1  # one Storage request for the whole list


@pytest.mark.parametrize("body, photo", [("", None), ("   ", None), ("", b64(PNG)), ("hi", "!!")])
def test_post_validation(client, fake_storage, local, body, photo):
    popup = created(client, local["headers"])
    assert send(client, local["headers"], popup["id"], body, photo).status_code == 422
    assert fake_storage.objects == {}


def test_photo_too_far_or_ended_uploads_nothing(client, fake_storage, local, guest, db):
    popup = created(client, local["headers"])
    assert send(client, guest["headers"], popup["id"], "", b64(CLEAN), NORTH_1500).status_code == 403
    expire(db, popup["id"])
    assert send(client, guest["headers"], popup["id"], "", b64(CLEAN)).status_code == 404
    assert fake_storage.objects == {}


def test_storage_not_configured_is_503(client, monkeypatch, local):
    monkeypatch.setattr(storage, "configured", lambda: False)
    popup = created(client, local["headers"])
    res = send(client, local["headers"], popup["id"], "hi", b64(CLEAN))
    assert res.status_code == 503
    assert send(client, local["headers"], popup["id"], "text still works").status_code == 201


def test_upload_failure_posts_nothing(client, fake_storage, local, db):
    fake_storage.fail = True
    popup = created(client, local["headers"])
    res = send(client, local["headers"], popup["id"], "hi", b64(CLEAN))
    assert res.status_code == 502
    db.rollback()
    assert db.execute("SELECT COUNT(*) FROM chat_popup_messages WHERE popup_id = ?",
                      (popup["id"],)).fetchone()[0] == 0


def test_closing_deletes_the_photos(client, fake_storage, local):
    popup = created(client, local["headers"])
    send(client, local["headers"], popup["id"], "", b64(CLEAN))
    send(client, local["headers"], popup["id"], "two", b64(CLEAN))
    assert len(fake_storage.objects) == 2
    assert client.delete(f"{API}/chat/popups/{popup['id']}", headers=local["headers"]).status_code == 200
    assert fake_storage.objects == {}


def test_time_up_deletes_the_photos(client, fake_storage, local, guest, db):
    ended = created(client, local["headers"])
    kept = created(client, guest["headers"])
    send(client, local["headers"], ended["id"], "", b64(CLEAN))
    send(client, guest["headers"], kept["id"], "", b64(CLEAN))
    expire(db, ended["id"])
    assert client.portal.call(popups_router.end_due_popups) == 1
    [(bucket, path)] = fake_storage.objects  # only the photo of the pop-up still running
    assert bucket == CHAT_PHOTO_BUCKET and path.startswith(kept["id"] + "/")


def test_lazy_delete_on_list_deletes_the_photos(client, fake_storage, local, db):
    popup = created(client, local["headers"])
    send(client, local["headers"], popup["id"], "", b64(CLEAN))
    expire(db, popup["id"])
    res = client.get(f"{API}/chat/popups", params=DEMACHI, headers=local["headers"])
    assert res.status_code == 200 and res.json()["popups"] == []
    assert fake_storage.objects == {}


def test_ws_members_get_the_photo_url(client, fake_storage, local, guest):
    popup = created(client, local["headers"])
    with ws_connect(client, guest) as sock:
        sock.send_json({"type": "popup_join", "popup_id": popup["id"]})
        sock.receive_json()
        msg = send(client, local["headers"], popup["id"], "", b64(CLEAN)).json()["message"]
        frame = sock.receive_json()
        assert frame == {"type": "popup_message", "message": msg}
        assert frame["message"]["photo_url"] and "photo_path" not in frame["message"]


def test_body_limit_allows_a_photo_with_a_session(client, fake_storage, local):
    """The default 64 KiB limit would reject any real photo: this route gets 5 MiB."""
    popup = created(client, local["headers"])
    big = b"\xff\xd8" + APP0 + DQT + SOF + seg(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x11" * 500_000 + b"\xff\xd9"
    res = send(client, local["headers"], popup["id"], "", b64(big))
    assert res.status_code == 201, res.text[:200]
    anon = client.post(f"{API}/chat/popups/{popup['id']}/messages",
                       json={"body": "", "photo": {"data": b64(big)}, **DEMACHI})
    assert anon.status_code in (401, 413)
