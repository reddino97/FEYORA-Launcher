"""Native off-screen checks: no visible window, input hooks or game capture."""
import ctypes
from ctypes import wintypes
import os
import unittest
from unittest.mock import patch

from hud_renderer import HudRenderer


@unittest.skipUnless(os.name == "nt", "Windows GDI renderer")
class RendererTests(unittest.TestCase):
    def setUp(self):
        self.user = ctypes.WinDLL("user32")
        self.user.GetDC.argtypes = [wintypes.HWND]
        self.user.GetDC.restype = wintypes.HDC
        self.user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        self.user.GetGuiResources.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        self.process = kernel.GetCurrentProcess()
        self.renderer = HudRenderer()
        self.gdi = self.renderer.gdi
        screen = self.user.GetDC(None)
        self.dc = self.gdi.CreateCompatibleDC(screen)
        self.bitmap = self.gdi.CreateCompatibleBitmap(screen, 1280, 480)
        self.old = self.gdi.SelectObject(self.dc, self.bitmap)
        self.user.ReleaseDC(None, screen)
        self.actions = [(f"Comando {i}", "volume_up") for i in range(8)]

    def tearDown(self):
        self.renderer.close()
        self.gdi.SelectObject(self.dc, self.old)
        self.gdi.DeleteObject(self.bitmap)
        self.gdi.DeleteDC(self.dc)

    def paint(self, selected=0, width=1280):
        self.renderer.paint(self.dc, width, 480, 3, selected, self.actions)

    def test_exposure_reuses_frame_but_navigation_repaints(self):
        with patch.object(self.renderer, "_draw", wraps=self.renderer._draw) as draw:
            self.paint()
            surface = self.renderer._bitmap
            for _ in range(20):
                self.paint()
            self.assertEqual(draw.call_count, 1)
            self.paint(1)
            self.assertEqual(draw.call_count, 2)
            self.assertEqual(self.renderer._bitmap, surface)

    def test_close_releases_surface_and_repeated_resize_does_not_leak_handles(self):
        self.paint()
        self.renderer.release_frame()
        before = self.user.GetGuiResources(self.process, 0)
        for _ in range(60):
            self.paint()
            self.renderer.release_frame()
        self.assertIsNone(self.renderer._buffer_dc)
        self.assertIsNone(self.renderer._bitmap)
        self.assertEqual(self.user.GetGuiResources(self.process, 0), before)

    def test_fonts_are_bounded_after_many_resizes(self):
        for width in range(500, 1280, 11):
            self.paint(width=width)
        self.assertLessEqual(len(self.renderer.fonts), 64)

    def test_paint_exception_releases_gdiplus_graphics_and_can_recover(self):
        self.paint()
        before = self.user.GetGuiResources(self.process, 0)
        with patch.object(self.renderer, "_draw", side_effect=ValueError("paint failure")):
            for _ in range(20):
                with self.assertRaises(ValueError):
                    self.paint(1)
        self.assertEqual(self.user.GetGuiResources(self.process, 0), before)
        self.paint(1)


if __name__ == "__main__":
    unittest.main()
