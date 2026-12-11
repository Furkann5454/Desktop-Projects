"""Turns Noto animated emoji WebP files into the frame strips the window reads.

Usage: python3 prepare.py <webp_folder>
Every <mode>.webp -> <mode>.png in this folder: frames side by side from left
to right, each FRAME x FRAME pixels. The window finds the frame count as
width / height and plays 30 frames a second. Only this conversion needs
Pillow; the app does not.

Source: https://googlefonts.github.io/noto-emoji-animation/ (512.webp)
"""
import glob
import os
import sys

from PIL import Image

FRAME = 96   # 40 px in the window, room for HiDPI
HERE = os.path.dirname(os.path.abspath(__file__))
# The police light is one color (red) in Noto: a blue copy of the loop is
# added, so it flashes red one round and blue the next
BLUE_ROUND = {"police"}


def to_blue(img):
    """Turns reddish pixels blue; white, gray and the blue base stay."""
    a = img.getchannel("A")
    h, s, v = img.convert("RGB").convert("HSV").split()
    red = [hh < 25 or hh > 230 for hh in h.getdata()]
    sat = list(s.getdata())
    h.putdata([160 if r and ss > 50 else hh for r, ss, hh in zip(red, sat, h.getdata())])
    out = Image.merge("HSV", (h, s, v)).convert("RGBA")
    out.putalpha(a)
    return out


for path in sorted(glob.glob(os.path.join(sys.argv[1], "*.webp"))):
    im = Image.open(path)
    n = im.n_frames
    frames = []
    for i in range(n):
        im.seek(i)
        frames.append(im.convert("RGBA").resize((FRAME, FRAME), Image.LANCZOS))
    # the still icon is the first frame: move the fullest frame to the front
    # (full rainbow, bulb lit); the animation loops, so this keeps the flow
    best = max(range(n), key=lambda i: sum(frames[i].getchannel("A").getdata()))
    frames = frames[best:] + frames[:best]
    name = os.path.splitext(os.path.basename(path))[0]
    if name in BLUE_ROUND:
        frames += [to_blue(f) for f in frames]
    strip = Image.new("RGBA", (FRAME * len(frames), FRAME))
    for i, f in enumerate(frames):
        strip.paste(f, (i * FRAME, 0))
    out = os.path.join(HERE, name + ".png")
    strip.save(out, optimize=True)
    print(os.path.basename(out), len(frames))
