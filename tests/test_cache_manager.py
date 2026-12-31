import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from io import BytesIO
from unittest.mock import patch

from cache_manager import CacheManager
import server


class CacheManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.cache = CacheManager(Path(self.temp_dir.name), ram_budget=128, disk_budget=2048)

    def tearDown(self):
        self.cache.clear()
        self.temp_dir.cleanup()

    def test_verified_file_bookkeeping_is_bounded(self):
        for index in range(5000):
            self.cache._remember_verified((str(index), 100, index))
        self.assertEqual(len(self.cache._verified_files), 4096)
        self.assertNotIn(("0", 100, 0), self.cache._verified_files)
        self.assertIn(("4999", 100, 4999), self.cache._verified_files)

    def test_json_is_shared_between_ram_and_disk_and_expires(self):
        value = {"games": ["one", "two"]}
        self.assertTrue(self.cache.put("Store", "home", value, ttl=1))
        self.assertEqual(self.cache.get("Store", "home"), value)
        self.cache._l1.clear()
        self.cache._ram_size = 0
        self.assertEqual(self.cache.get("Store", "home"), value)
        self.cache.put("Store", "short", {"x": 1}, ttl=0.01)
        time.sleep(0.02)
        self.assertIsNone(self.cache.get("Store", "short"))

    def test_weighted_lru_evicts_oldest_unpinned_entry(self):
        self.cache.put("Metadata", "one", "a" * 50)
        self.cache.put("Metadata", "two", "b" * 50)
        self.assertEqual(self.cache.get("Metadata", "one"), "a" * 50)
        self.cache.put("Metadata", "three", "c" * 50)
        self.assertNotIn(("Metadata", self.cache._digest("Metadata", "two")), self.cache._l1)
        self.assertEqual(self.cache.get("Metadata", "one"), "a" * 50)

    def test_simultaneous_loads_share_one_result(self):
        calls = []
        gate = threading.Event()

        def loader():
            calls.append(1)
            gate.wait(1)
            return {"result": "ok"}

        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(self.cache.get_or_load, "Store", "same", 60, loader) for _ in range(5)]
            time.sleep(0.02)
            gate.set()
            results = [future.result(timeout=2) for future in futures]
        self.assertEqual(len(calls), 1)
        self.assertEqual(results, [{"result": "ok"}] * 5)

    def test_simultaneous_failed_load_is_not_retried_by_waiters(self):
        calls = []
        gate = threading.Event()

        def loader():
            calls.append(1)
            gate.wait(1)
            raise ValueError("source unavailable")

        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(self.cache.get_or_load, "Store", "failure", 60, loader) for _ in range(5)]
            time.sleep(0.02)
            gate.set()
            errors = []
            for future in futures:
                with self.assertRaises(ValueError) as raised:
                    future.result(timeout=2)
                errors.append(str(raised.exception))
        self.assertEqual(calls, [1])
        self.assertEqual(errors, ["source unavailable"] * 5)

    def test_file_cache_deduplicates_and_recovers_corruption(self):
        first = self.cache.put_file("Thumbnails", "url-a", b"webp-bytes", "webp")
        second = self.cache.put_file("Thumbnails", "url-b", b"webp-bytes", "webp")
        self.assertEqual(first, second)
        self.assertEqual(self.cache.get_file("Thumbnails", "url-a")[0], first)
        Path(first).write_bytes(b"corrupt!!")
        self.assertIsNone(self.cache.get_file("Thumbnails", "url-a"))
        rebuilt = self.cache.put_file("Thumbnails", "url-a", b"replacement", "webp")
        self.assertNotEqual(Path(rebuilt).read_bytes(), b"corrupt!!")


class ImageCacheTests(unittest.TestCase):
    def test_remote_images_are_resized_to_webp(self):
        from PIL import Image

        source = BytesIO()
        Image.new("RGB", (1800, 1200), (50, 100, 180)).save(source, format="PNG")
        image_bytes = source.getvalue()

        class FakeResponse:
            is_redirect = False
            is_permanent_redirect = False
            headers = {"Content-Type": "image/png", "Content-Length": str(len(image_bytes))}

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def raise_for_status(self):
                return None

            def iter_content(self, _size):
                yield image_bytes

        with patch.object(server, "_validate_public_image_url", return_value="https://images.example/game.png"), \
             patch.object(server.requests, "get", return_value=FakeResponse()):
            result, extension = server._fetch_cached_image("https://images.example/game.png", (600, 800))
        with Image.open(BytesIO(result)) as resized:
            self.assertEqual(extension, "webp")
            self.assertEqual(resized.format, "WEBP")
            self.assertLessEqual(resized.width, 600)
            self.assertLessEqual(resized.height, 800)

    def test_images_fill_the_requested_box_and_are_never_enlarged(self):
        from PIL import Image
        def size(box):
            source = BytesIO()
            Image.new("RGB", (600, 900)).save(source, "PNG")
            with Image.open(BytesIO(server._resize_image(source.getvalue(), (600, 800), box)[0])) as image:
                return image.size
        self.assertEqual(server._image_box(200, 263), (208, 272))
        self.assertIsNone(server._image_box(0, 10))
        self.assertEqual(size((208, 272)), (208, 312))
        self.assertEqual(size((1600, 1600)), (600, 900))

    def test_sharper_version_is_tried_first(self):
        steam = "https://cdn.cloudflare.steamstatic.com/steam/apps/1/library_600x900.jpg"
        self.assertEqual(server._image_sources(steam),
                         [steam.replace("900.jpg", "900_2x.jpg"), steam])
        self.assertEqual(server._image_sources("https://images.igdb.com/a/t_cover_big/x.jpg")[0],
                         "https://images.igdb.com/a/t_1080p/x.jpg")
        self.assertEqual(server._image_sources("https://example.com/library_600x900.jpg"),
                         ["https://example.com/library_600x900.jpg"])
        with patch.object(server, "_fetch_image",
                          side_effect=[server.requests.HTTPError(), (b"x", "webp")]) as fetch:
            self.assertEqual(server._fetch_cached_image(steam, (1, 1)), (b"x", "webp"))
        self.assertEqual(fetch.call_args.args[0], steam)

    def test_private_image_hosts_are_rejected(self):
        with self.assertRaises(ValueError):
            server._validate_public_image_url("http://127.0.0.1:8000/private")


if __name__ == "__main__":
    unittest.main()
