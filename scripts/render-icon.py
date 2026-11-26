"""Render assets/icon.svg to assets/icon.png (1024px, transparent) using AppKit. macOS only."""
import sys
from pathlib import Path

from AppKit import NSBitmapImageRep, NSGraphicsContext, NSImage, NSPNGFileType
from Foundation import NSMakeRect, NSZeroRect

root = Path(__file__).resolve().parent.parent
src, dst, size = root / "assets/icon.svg", root / "assets/icon.png", 1024
img = NSImage.alloc().initWithContentsOfFile_(str(src))
if img is None:
    sys.exit("could not load SVG (needs macOS 14+)")
rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
    None, size, size, 8, 4, True, False, "NSCalibratedRGBColorSpace", 0, 0)
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.setCurrentContext_(NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep))
img.drawInRect_fromRect_operation_fraction_(NSMakeRect(0, 0, size, size), NSZeroRect, 2, 1.0)  # 2 = source-over
NSGraphicsContext.restoreGraphicsState()
rep.representationUsingType_properties_(NSPNGFileType, {}).writeToFile_atomically_(str(dst), True)
print(f"wrote {dst}")
