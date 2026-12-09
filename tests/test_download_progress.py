"""Progress must remain isolated across concurrent sync installer threads."""
import asyncio
import unittest
import uuid

import anyio
import download_progress as progress


class ProgressTests(unittest.IsolatedAsyncioTestCase):
    async def test_threadpool_reports_stay_in_their_request_context(self):
        async def install(received):
            key = str(uuid.uuid4())
            self.assertTrue(progress.begin(key))
            token = progress.current.set(key)
            try:
                await anyio.to_thread.run_sync(progress.report, "downloading", received, 100)
                await asyncio.sleep(0)
                return progress.snapshot(key)
            finally:
                progress.current.reset(token)

        first, second = await asyncio.gather(install(20), install(80))
        self.assertEqual(first["received"], 20)
        self.assertEqual(second["received"], 80)
        self.assertIsNone(progress.current.get())

    async def test_unknown_total_and_installing_do_not_invent_percentage(self):
        key = str(uuid.uuid4())
        self.assertTrue(progress.begin(key))
        self.assertFalse(progress.begin(key))
        token = progress.current.set(key)
        try:
            progress.report("downloading", 2048)
            self.assertEqual(progress.snapshot(key)["total"], 0)
            progress.report("installing")
            self.assertEqual(progress.snapshot(key)["phase"], "installing")
            progress.report("error")
            self.assertEqual(progress.snapshot(key)["phase"], "error")
        finally:
            progress.current.reset(token)


if __name__ == "__main__":
    unittest.main()
