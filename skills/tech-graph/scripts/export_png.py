"""Export a self-contained, static infographic SVG with local Chromium."""
import argparse
import base64
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET


def dimensions(data, scale):
    root = ET.fromstring(data)
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError("Expected an SVG root with xmlns")
    w, h = (int(root.attrib[k]) for k in ("width", "height"))
    if list(map(float, root.attrib["viewBox"].split())) != [0, 0, w, h]:
        raise ValueError("Use viewBox='0 0 width height'")
    w, h = w * scale, h * scale
    if min(w, h) < 1 or max(w, h) > 16384 or w * h > 64000000:
        raise ValueError("Invalid size or oversized canvas, reduce scale or split pages")
    for node in root.iter():
        if node.tag.split("}")[-1] in {"script", "foreignObject", "animate", "animateTransform", "set"}:
            raise ValueError("Only static SVG elements are supported")
        for key, value in node.attrib.items():
            if key.split("}")[-1] == "href" and not value.startswith("#"):
                raise ValueError("Only local fragment references are supported")
    return w, h


def export(source, target, scale, browser):
    if target.suffix.lower() != ".png" or target.exists():
        raise ValueError("Choose a new .png path")
    data = source.read_bytes()
    w, h = dimensions(data, scale)
    if not browser:
        choices = ["chromium", "chromium-browser", "google-chrome", "chrome", "msedge",
                   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                   "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
        for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            if os.environ.get(key):
                for exe in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
                    choices.append(str(Path(os.environ[key]) / exe))
        browser = next((shutil.which(c) for c in choices if shutil.which(c)), None)
    if not browser:
        raise ValueError("Chromium not found. Set --browser to Chrome, Edge or Chromium")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        page = folder / "render.html"
        png = folder / "render.png"
        page.write_text(
            '<!doctype html><meta http-equiv="Content-Security-Policy" '
            'content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'">'
            f'<body style="margin:0;overflow:hidden"><img width="{w}" height="{h}" '
            'src="data:image/svg+xml;base64,' + base64.b64encode(data).decode() + '">', encoding="ascii")
        subprocess.run([browser, "--headless", "--disable-background-networking", "--no-first-run",
                        "--disable-extensions", "--disable-sync", "--force-device-scale-factor=1",
                        f"--user-data-dir={folder / 'profile'}", f"--window-size={w},{h}",
                        f"--screenshot={png}", page.as_uri()], check=True, timeout=60, capture_output=True)
        result = png.read_bytes()
        if result[:8] != b"\x89PNG\r\n\x1a\n" or result[16:24] != struct.pack(">II", w, h):
            raise ValueError("Unexpected screenshot format or dimensions")
        with target.open("xb") as output:
            output.write(result)
    print(f"{target} ({w} x {h})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", type=Path)
    parser.add_argument("png", type=Path)
    parser.add_argument("--scale", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--browser")
    args = parser.parse_args()
    try:
        export(args.svg, args.png, args.scale, args.browser)
    except (KeyError, ValueError, ET.ParseError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
