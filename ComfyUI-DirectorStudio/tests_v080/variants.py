"""Synthesised 'other people's media' for robustness tests, built from the user's real originals/takes:
phone-style rotations, containers, codecs, alpha, greyscale, tiny images, location videos."""
import subprocess
from pathlib import Path
import cv2, numpy as np
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
ORIG = ROOT / 'originals'; EV = ROOT / 'reference' / 'studio_media'

def ff(*args): subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', *map(str, args)], check=True)

def exif_rotated_jpeg(dst):
    """Pixels stored sideways + EXIF Orientation=6 (how phones save portrait photos)."""
    im = Image.open(ORIG / 'grandpa_original_full.png').convert('RGB').resize((512, 768))
    stored = im.transpose(Image.Transpose.ROTATE_90)          # sideways on disk
    exif = Image.Exif(); exif[0x0112] = 6                      # viewer must rotate 90 deg clockwise
    stored.save(dst, 'JPEG', quality=92, exif=exif.tobytes()); return dst

def alpha_png(dst):
    im = cv2.imread(str(ORIG / 'hallway_original_opening_full.png'))
    a = np.zeros(im.shape[:2], np.uint8); h, w = a.shape; a[int(h * .15):int(h * .95), int(w * .3):int(w * .72)] = 255
    rgba = np.dstack([im, a]); cv2.imwrite(str(dst), rgba); return dst

def grey_jpeg(dst):
    im = cv2.imread(str(ORIG / 'grandpa_original_full.png'), cv2.IMREAD_GRAYSCALE)
    cv2.imwrite(str(dst), cv2.resize(im, (512, 768))); return dst

def tiny_png(dst):
    cv2.imwrite(str(dst), cv2.resize(cv2.imread(str(ORIG / 'grandpa_original_face.png')), (60, 62))); return dst

def person_base(dst):
    ff('-i', EV / 'TEST_take.mp4', '-frames:v', '100', '-map_metadata', '-1', '-c:v', 'libx264', '-crf', '18', '-an', dst); return dst

def rotated_phone_video(base, dst):
    """Stored landscape with a 90-degree display matrix, like a phone held upright."""
    tmp = Path(dst).with_suffix('.land.mp4')
    ff('-i', base, '-vf', 'transpose=2', '-c:v', 'libx264', '-crf', '18', tmp)
    ff('-display_rotation', '90', '-i', tmp, '-c', 'copy', dst); tmp.unlink(); return dst

def hevc_4k_60_mov(base, dst):
    ff('-i', base, '-vf', 'scale=2160:3840:flags=bicubic,fps=60', '-c:v', 'libx265', '-preset', 'ultrafast', '-crf', '28',
       '-tag:v', 'hvc1', '-an', dst); return dst

def vp9_webm(base, dst):
    ff('-i', base, '-c:v', 'libvpx-vp9', '-b:v', '1M', '-deadline', 'realtime', '-cpu-used', '8', '-an', dst); return dst

def two_people_video(dst):
    ff('-i', EV / 'Duo01_take.mp4', '-map_metadata', '-1', '-c:v', 'libx264', '-crf', '20', '-an', dst); return dst

def location_video(dst):
    """Two empty-ish angles of the hallway (crops without the presenter) + one frame WITH her."""
    im = cv2.imread(str(ORIG / 'hallway_original_opening_full.png')); h, w = im.shape[:2]
    d = Path(dst).parent / 'locframes'; d.mkdir(exist_ok=True)
    a = cv2.resize(im[0:int(h * .29), 0:w], (720, 1280))                         # ceiling/far hallway, above her head (face starts at y=0.32)
    b = cv2.resize(cv2.flip(im[int(h * .02):int(h * .27), :int(w * .6)], 1), (720, 1280))   # mirrored side: a different 'angle'
    b = cv2.convertScaleAbs(b, alpha=0.85, beta=-10)
    c = im                                                                       # contains the presenter
    for i, f in enumerate([c, a, b]): cv2.imwrite(str(d / f'{i}.png'), f)
    ff('-framerate', '1', '-i', d / '%d.png', '-vf', 'fps=24,format=yuv420p', '-c:v', 'libx264', '-crf', '18', dst)
    return dst

def studio_location_image(dst):
    """A different PLACE: a plain grey studio wall (built from the grandpa photo's backdrop, no person)."""
    im = cv2.imread(str(ORIG / 'grandpa_original_full.png'))
    patch = im[5:60, 5:60]
    wall = cv2.resize(patch, (720, 1280), interpolation=cv2.INTER_CUBIC)
    wall = cv2.GaussianBlur(wall, (0, 0), 3)
    cv2.imwrite(str(dst), wall); return dst
