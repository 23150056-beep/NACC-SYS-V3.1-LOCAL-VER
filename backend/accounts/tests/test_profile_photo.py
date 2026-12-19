"""The profile picture: what goes in, what comes out, and who may see it.

The processing tests read the stored bytes back with Pillow rather than
trusting a response code: the claims that matter (square, small, no metadata,
turned upright) are about the file.
"""
import io
import struct
import zlib
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from accounts import photos
from accounts.models import Role, UserProfile

User = get_user_model()
ME = "/api/auth/me/photo/"


def jpeg(size=(300, 200), color=(200, 30, 30), exif=None):
    out = io.BytesIO()
    kwargs = {"exif": exif} if exif else {}
    Image.new("RGB", size, color).save(out, "JPEG", **kwargs)
    return out.getvalue()


def upload(data, name="p.jpg", ctype="image/jpeg"):
    return {"photo": SimpleUploadedFile(name, data, content_type=ctype)}


def opened(field):
    field.open("rb")
    try:
        return Image.open(io.BytesIO(field.read()))
    finally:
        field.close()


class Base(APITestCase):
    def setUp(self):
        self.admin_role = Role.objects.create(role_name=Role.ADMINISTRATOR)
        self.staff_role = Role.objects.create(role_name=Role.STAFF)
        self.admin = self.make("admin@racco1.gov.ph", self.admin_role)
        self.me = self.make("me@racco1.gov.ph", self.staff_role)
        self.other = self.make("other@racco1.gov.ph", self.staff_role)

    def make(self, email, role):
        return User.objects.create_user(
            email=email, username=email, password="pass1234", role=role)

    def auth(self, email):
        token = self.client.post("/api/auth/login/", {
            "email": email, "password": "pass1234"}).data["access"]
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + token)

    def put(self, data, **kw):
        return self.client.put(ME, upload(data, **kw), format="multipart")

    def profile(self, user=None):
        return UserProfile.objects.get(user=user or self.me)


class ProcessingTest(Base):
    def setUp(self):
        super().setUp()
        self.auth("me@racco1.gov.ph")

    def test_a_jpeg_becomes_two_webp_squares(self):
        r = self.put(jpeg((300, 200)))
        self.assertEqual(r.status_code, 200, r.data)
        p = self.profile()
        big, small = opened(p.photo), opened(p.photo_small)
        self.assertEqual((big.format, big.size), ("WEBP", (512, 512)))
        self.assertEqual((small.format, small.size), ("WEBP", (128, 128)))
        self.assertEqual(r.data["photo_version"], p.photo_version)
        self.assertEqual(len(p.photo_version), 12)

    def test_exif_including_gps_is_gone(self):
        exif = Image.Exif()
        exif[0x010F] = "SomePhone"
        exif.get_ifd(0x8825)[1] = "N"  # a GPS block
        self.assertEqual(self.put(jpeg(exif=exif.tobytes())).status_code, 200)
        for field in (self.profile().photo, self.profile().photo_small):
            img = opened(field)
            self.assertEqual(len(img.getexif()), 0)
            self.assertNotIn("exif", img.info)

    def test_orientation_is_applied(self):
        # A wide image tagged "rotate 90": upright it is tall. A left red half
        # and right blue half turns into a top and bottom half.
        src = Image.new("RGB", (400, 200), (0, 0, 255))
        src.paste((255, 0, 0), (0, 0, 200, 200))
        exif = Image.Exif()
        exif[0x0112] = 6
        out = io.BytesIO()
        src.save(out, "JPEG", exif=exif.tobytes(), quality=95)
        self.assertEqual(self.put(out.getvalue()).status_code, 200)
        img = opened(self.profile().photo).convert("RGB")
        top, bottom = img.getpixel((256, 20)), img.getpixel((256, 490))
        self.assertGreater(top[0], 200)
        self.assertGreater(bottom[2], 200)

    def test_transparent_png_is_flattened_on_white(self):
        src = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        out = io.BytesIO()
        src.save(out, "PNG")
        self.assertEqual(self.put(out.getvalue(), name="p.png", ctype="image/png").status_code, 200)
        img = opened(self.profile().photo)
        self.assertEqual(img.mode, "RGB")
        r, g, b = img.getpixel((10, 10))
        self.assertTrue(min(r, g, b) >= 250)

    def test_gif_is_refused(self):
        out = io.BytesIO()
        Image.new("P", (50, 50)).save(out, "GIF")
        r = self.put(out.getvalue(), name="p.jpg", ctype="image/jpeg")
        self.assertEqual(r.status_code, 400)
        self.assertIn("JPEG or PNG", r.data["detail"])

    def test_not_an_image_is_refused_whatever_it_claims_to_be(self):
        r = self.put(b"<html>hello</html>", name="p.jpg", ctype="image/jpeg")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(UserProfile.objects.filter(user=self.me).exclude(photo="").exclude(
            photo=None).exists())

    def test_missing_field_is_refused(self):
        r = self.client.put(ME, {}, format="multipart")
        self.assertEqual(r.status_code, 400)

    @override_settings(PROFILE_PHOTO_MAX_MB=0.001)
    def test_oversize_is_refused(self):
        r = self.put(jpeg((600, 600)))
        self.assertEqual(r.status_code, 400)
        self.assertIn("larger than", r.data["detail"])

    def test_a_pixel_bomb_is_refused_without_decoding(self):
        def chunk(kind, body):
            return (struct.pack(">I", len(body)) + kind + body
                    + struct.pack(">I", zlib.crc32(kind + body)))
        # A real header claiming 30,000 x 30,000 (900 MP) and almost no data.
        data = (b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", 30000, 30000, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(b"\x00" * 10)) + chunk(b"IEND", b""))
        with mock.patch.object(Image.Image, "load", side_effect=AssertionError("decoded")):
            r = self.put(data, name="p.png", ctype="image/png")
        self.assertEqual(r.status_code, 400)
        self.assertIn("too large", r.data["detail"])

    def test_process_refuses_just_over_the_pixel_limit(self):
        with mock.patch.object(photos, "MAX_PIXELS", 100):
            with self.assertRaises(photos.PhotoError):
                photos.process(SimpleUploadedFile("p.jpg", jpeg((11, 10))))


class ReplaceAndRemoveTest(Base):
    def setUp(self):
        super().setUp()
        self.auth("me@racco1.gov.ph")

    def test_replacing_deletes_old_files_only_after_commit(self):
        self.put(jpeg())
        old = self.profile()
        old_names = [old.photo.name, old.photo_small.name]
        storage = old.photo.storage
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            self.assertEqual(self.put(jpeg(color=(0, 0, 200))).status_code, 200)
        for n in old_names:
            self.assertTrue(storage.exists(n), "deleted before the commit")
        for cb in callbacks:
            cb()
        for n in old_names:
            self.assertFalse(storage.exists(n))
        new = self.profile()
        self.assertNotEqual(new.photo.name, old_names[0])
        self.assertTrue(storage.exists(new.photo.name))

    def test_delete_removes_both_files(self):
        self.put(jpeg())
        p = self.profile()
        names, storage = [p.photo.name, p.photo_small.name], p.photo.storage
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.delete(ME)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.data["photo_version"])
        for n in names:
            self.assertFalse(storage.exists(n))
        self.assertIsNone(self.profile().photo_version)
        self.assertEqual(self.client.get(ME).status_code, 404)

    def test_delete_with_nothing_is_fine(self):
        r = self.client.delete(ME)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.data["photo_version"])

    def test_deleting_the_profile_removes_the_files(self):
        self.put(jpeg())
        p = self.profile()
        names, storage = [p.photo.name, p.photo_small.name], p.photo.storage
        with self.captureOnCommitCallbacks(execute=True):
            p.delete()
        for n in names:
            self.assertFalse(storage.exists(n))


class ServingTest(Base):
    def setUp(self):
        super().setUp()
        self.auth("me@racco1.gov.ph")
        self.version = self.put(jpeg()).data["photo_version"]

    def test_own_photo_with_headers(self):
        r = self.client.get(ME)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/webp")
        self.assertEqual(r["Cache-Control"], "private, no-cache")
        self.assertEqual(r["ETag"], f'"{self.version}"')
        self.assertEqual(Image.open(io.BytesIO(b"".join(r.streaming_content))).size, (512, 512))

    def test_small_rendition(self):
        r = self.client.get(ME + "?size=128")
        self.assertEqual(Image.open(io.BytesIO(b"".join(r.streaming_content))).size, (128, 128))

    def test_matching_version_is_immutable(self):
        r = self.client.get(ME + f"?v={self.version}")
        self.assertEqual(r["Cache-Control"], "private, max-age=31536000, immutable")
        stale = self.client.get(ME + "?v=000000000000")
        self.assertEqual(stale["Cache-Control"], "private, no-cache")

    def test_etag_gives_304(self):
        r = self.client.get(ME, HTTP_IF_NONE_MATCH=f'"{self.version}"')
        self.assertEqual(r.status_code, 304)

    def test_no_photo_is_404(self):
        self.auth("other@racco1.gov.ph")
        self.assertEqual(self.client.get(ME).status_code, 404)

    def test_anonymous_is_401(self):
        self.client.credentials()
        self.assertEqual(self.client.get(ME).status_code, 401)
        self.assertEqual(self.client.put(ME, {}, format="multipart").status_code, 401)

    def test_user_photo_active_colleague_admin_and_self(self):
        url = f"/api/users/{self.me.pk}/photo/"
        self.assertEqual(self.client.get(url).status_code, 200)  # self
        self.auth("admin@racco1.gov.ph")
        self.assertEqual(self.client.get(url).status_code, 200)
        self.auth("other@racco1.gov.ph")  # an active colleague, Staff
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.credentials()
        self.assertEqual(self.client.get(url).status_code, 401)

    def test_a_psychologist_sees_an_active_colleague(self):
        role = Role.objects.create(role_name=Role.PSYCHOLOGIST)
        self.make("psy@racco1.gov.ph", role)
        self.auth("psy@racco1.gov.ph")
        self.assertEqual(self.client.get(f"/api/users/{self.me.pk}/photo/").status_code, 200)

    def test_a_non_active_account_photo_is_for_its_owner_and_the_isa(self):
        for status in (User.PENDING, User.ARCHIVED):
            User.objects.filter(pk=self.me.pk).update(status=status)
            url = f"/api/users/{self.me.pk}/photo/"
            self.auth("other@racco1.gov.ph")
            self.assertEqual(self.client.get(url).status_code, 404, status)
            self.auth("admin@racco1.gov.ph")
            self.assertEqual(self.client.get(url).status_code, 200, status)
        # The owner's own route never depended on status.
        User.objects.filter(pk=self.me.pk).update(status=User.ACTIVE, is_active=True)

    def test_the_officer_is_not_an_administrator_for_photos(self):
        role, _ = Role.objects.get_or_create(role_name=Role.OFFICER)
        self.make("officer@racco1.gov.ph", role)
        self.auth("officer@racco1.gov.ph")
        url = f"/api/users/{self.me.pk}/photo/"
        self.assertEqual(self.client.get(url).status_code, 200)
        for status in (User.PENDING, User.ARCHIVED):
            User.objects.filter(pk=self.me.pk).update(status=status)
            self.assertEqual(self.client.get(url).status_code, 404, status)
        User.objects.filter(pk=self.me.pk).update(status=User.ACTIVE, is_active=True)

    def test_user_photo_without_one_is_404_for_admin(self):
        self.auth("admin@racco1.gov.ph")
        self.assertEqual(self.client.get(f"/api/users/{self.other.pk}/photo/").status_code, 404)

    def test_user_photo_does_not_open_the_rest_of_the_directory(self):
        self.auth("other@racco1.gov.ph")
        self.assertEqual(self.client.get("/api/users/").status_code, 403)


class VersionInPayloadsTest(Base):
    def test_version_reaches_me_login_and_directory(self):
        self.auth("me@racco1.gov.ph")
        self.assertIsNone(self.client.get("/api/auth/me/").data["photo_version"])
        version = self.put(jpeg()).data["photo_version"]
        self.assertEqual(self.client.get("/api/auth/me/").data["photo_version"], version)
        login = self.client.post("/api/auth/login/", {
            "email": "me@racco1.gov.ph", "password": "pass1234"})
        self.assertEqual(login.data["user"]["photo_version"], version)
        self.auth("admin@racco1.gov.ph")
        rows = {u["id"]: u for u in self.client.get("/api/users/").data}
        self.assertEqual(rows[self.me.pk]["photo_version"], version)
        self.assertIsNone(rows[self.other.pk]["photo_version"])

    def test_directory_queries_do_not_grow_with_users(self):
        self.auth("admin@racco1.gov.ph")

        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def count():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client.get("/api/users/").status_code, 200)
            return len(ctx)

        few = count()
        for i in range(5):
            u = self.make(f"extra{i}@racco1.gov.ph", self.staff_role)
            if i % 2:
                UserProfile.objects.create(user=u)
        self.assertEqual(count(), few)


class PeoplePhotosMapTest(Base):
    URL = "/api/people/photos/"

    def give_photo(self, user):
        large, small = "profile_photos/%s.webp", "profile_photos/%s-128.webp"
        token = "%012x" % (user.pk * 7919)
        UserProfile.objects.update_or_create(
            user=user, defaults={"photo": large % token, "photo_small": small % token})
        return token

    def test_lists_only_active_accounts_with_a_photo(self):
        mine = self.give_photo(self.me)
        pending = self.make("pending@racco1.gov.ph", self.staff_role)
        self.give_photo(pending)
        User.objects.filter(pk=pending.pk).update(status=User.PENDING)
        archived = self.make("gone@racco1.gov.ph", self.staff_role)
        self.give_photo(archived)
        User.objects.filter(pk=archived.pk).update(status=User.ARCHIVED)
        UserProfile.objects.get_or_create(user=self.other)  # a profile, no photo
        self.auth("other@racco1.gov.ph")
        r = self.client.get(self.URL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, {str(self.me.pk): mine})

    def test_the_version_matches_the_one_the_owner_sees(self):
        self.auth("me@racco1.gov.ph")
        version = self.put(jpeg()).data["photo_version"]
        self.auth("other@racco1.gov.ph")
        self.assertEqual(self.client.get(self.URL).data[str(self.me.pk)], version)

    def test_anonymous_is_401(self):
        self.assertEqual(self.client.get(self.URL).status_code, 401)

    def test_one_query_whatever_the_number_of_photos(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.auth("other@racco1.gov.ph")

        def count():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client.get(self.URL).status_code, 200)
            return len(ctx)

        for i in range(2):
            self.give_photo(self.make(f"a{i}@racco1.gov.ph", self.staff_role))
        two = count()
        for i in range(4):
            self.give_photo(self.make(f"b{i}@racco1.gov.ph", self.staff_role))
        self.assertEqual(count(), two)
        self.assertEqual(len(self.client.get(self.URL).data), 6)
