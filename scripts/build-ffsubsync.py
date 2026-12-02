"""Freeze a pinned FFsubsync and test its server before publishing."""
import gzip
import importlib.metadata as metadata
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request

VERSION = "0.5.1"
FFMPEG_TAG = "b6.1.1"
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "engines"
WORK = ROOT / ".engine-build"
OUT.mkdir(exist_ok=True)
WORK.mkdir(exist_ok=True)
system = platform.system()
arch = {"AMD64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}[platform.machine()]
prefix = {"Windows": "win32", "Darwin": "darwin", "Linux": "linux"}[system]
asset_platform = {"Windows": "win", "Darwin": "macos", "Linux": "linux"}[system]
asset_arch = "amd64" if arch == "x64" else arch
suffix = ".exe" if system == "Windows" else ""
target = OUT / f"ffsubsync_bin_{asset_platform}_{asset_arch}"
assert metadata.version("ffsubsync") == VERSION

# Compatibility with PyInstaller's webrtcvad metadata hook.
dist = metadata.distribution("webrtcvad-wheels")
alias = dist._path.with_name(f"webrtcvad-{dist.version}.dist-info")
if not alias.exists():
    shutil.copytree(dist._path, alias)

import ffsubsync
Path(ffsubsync.__file__).with_name("_frozen_version.py").write_text(
    f'FFSUBSYNC_VERSION = "{VERSION}"\n', encoding="utf-8"
)

# FFsubsync 0.5.1 uses a negative slice start when the allowed shift exceeds
# a short reference's FFT window; that masks valid offsets. Clamp both
# indices, including the endpoints. Fail if the pinned source changes.
aligners = Path(ffsubsync.__file__).with_name("aligners.py")
source = aligners.read_text(encoding="utf-8")
old_mask = "        convolve[: _offset_to_index(-self.max_offset_samples)] = float(\"-inf\")\n        convolve[_offset_to_index(self.max_offset_samples) :] = float(\"-inf\")"
new_mask = "        lower = max(0, _offset_to_index(-self.max_offset_samples))\n        upper = min(len(convolve), _offset_to_index(self.max_offset_samples) + 1)\n        convolve[:lower] = float(\"-inf\")\n        convolve[upper:] = float(\"-inf\")"
if source.count(old_mask) != 1:
    raise RuntimeError("Unexpected FFsubsync 0.5.1 FFT alignment source")
aligners.write_text(source.replace(old_mask, new_mask), encoding="utf-8")
# Import in a fresh process so the test cannot accidentally use a cached module.
subprocess.run([sys.executable, "-c", """
import numpy as np
from ffsubsync.aligners import FFTAligner
ref = np.zeros(2900)
shifted = np.zeros(3200)
for a, b in [(2,4),(7,8),(10,13),(18,20),(25,29)]:
    ref[a*100:b*100] = 1
    shifted[(a+3)*100:(b+3)*100] = 1
for limit in (500, 6000, 12000):
    assert FFTAligner(limit).fit_transform(ref, shifted) == -300
    assert FFTAligner(limit).fit_transform(shifted, ref) == 300
print("FFT short-reference regression passed")
"""], check=True)

def download(name):
    url = f"https://github.com/eugeneware/ffmpeg-static/releases/download/{FFMPEG_TAG}/{name}"
    request = urllib.request.Request(url, headers={"User-Agent": "SubRenamer-CI"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()

binaries = []
for name in ("ffmpeg", "ffprobe"):
    path = WORK / (name + suffix)
    path.write_bytes(gzip.decompress(download(f"{name}-{prefix}-{arch}.gz")))
    path.chmod(0o755)
    binaries.extend(["--add-binary", f"{path}:ffmpeg-bin"])
license_path = WORK / "FFmpeg-LICENSE.txt"
license_path.write_bytes(download(f"{prefix}-{arch}.LICENSE"))
readme_path = WORK / "FFmpeg-README.txt"
readme_path.write_bytes(download(f"{prefix}-{arch}.README"))

subprocess.run([
    sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm",
    "--onefile", "--noupx", "--name", "ffsubsync_bin",
    "--distpath", str(WORK / "dist"), "--workpath", str(WORK / "work"),
    "--specpath", str(WORK), "--python-option", "u", "--collect-data", "ffsubsync",
    "--copy-metadata", "ffsubsync", *binaries,
    "--add-data", f"{license_path}:.", "--add-data", f"{readme_path}:.",
    str(ROOT / "ffsubsync-server.py"),
], check=True)
exe = WORK / "dist" / ("ffsubsync_bin" + suffix)
version = subprocess.check_output([str(exe), "--version"], text=True, timeout=60)
print(version)
assert VERSION in version, version

def subtitle(offset):
    def stamp(seconds):
        return f"00:00:{seconds:02d},000"
    return "\n".join(
        f"{i}\n{stamp(a+offset)} --> {stamp(b+offset)}\nTest {i}\n"
        for i, (a,b) in enumerate([(2,4),(7,8),(10,13),(18,20),(25,29)], 1)
    )

# Exercise server mode and real +3 second sync using an embedded reference track.
with tempfile.TemporaryDirectory(prefix="ffsubsync-test-") as tmp:
    tmp = Path(tmp)
    ref = tmp / "reference.srt"
    sub = tmp / "shifted subtitle.srt"
    video = tmp / "reference.mkv"
    ref.write_text(subtitle(0), encoding="utf-8")
    sub.write_text(subtitle(3), encoding="utf-8")
    subprocess.run([
        str(WORK / ("ffmpeg" + suffix)), "-nostdin", "-v", "error",
        "-f", "lavfi", "-i", "color=c=black:s=32x32:r=1:d=35",
        "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-i", str(ref),
        "-map", "0:v", "-map", "1:a", "-map", "2:s",
        "-c:v", "ffv1", "-c:a", "pcm_s16le", "-c:s", "srt", "-t", "35", str(video),
    ], check=True, timeout=60)
    command = f'add:"{video.as_posix()}" -i "{sub.as_posix()}" --overwrite-input --no-fix-framerate'
    proc = subprocess.run([str(exe), "--server"], input=command + "\nstart\nexit\n",
                          text=True, encoding="utf-8", errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
    print(proc.stdout)
    proc.check_returncode()
    states = [json.loads(line[9:])["status"] for line in proc.stdout.splitlines()
              if line.startswith("[SERVER] ")]
    assert states == ["ready", "added", "running", "done", "ready", "exit"], states
    import srt
    actual = list(srt.parse(sub.read_text(encoding="utf-8-sig")))
    expected = list(srt.parse(subtitle(0)))
    assert len(actual) == len(expected)
    for a, b in zip(actual, expected):
        assert abs((a.start - b.start).total_seconds()) <= 0.15, (a, b)
        assert abs((a.end - b.end).total_seconds()) <= 0.15, (a, b)

# End-to-end split regression: scaled upstream test_recovers_mid_file_break.
# Both halves contain substantial matching speech time, so penalty 5 is meaningful.
with tempfile.TemporaryDirectory(prefix="ffsubsync-split-") as tmp:
    import srt
    from datetime import timedelta
    tmp = Path(tmp)
    reference = tmp / "reference.srt"
    shifted = tmp / "piecewise subtitle.srt"
    video = tmp / "reference.mkv"

    def make_cues(intervals):
        return srt.compose([
            srt.Subtitle(i, timedelta(seconds=a), timedelta(seconds=b), f"Test {i}")
            for i, (a, b) in enumerate(intervals, 1)
        ])

    expected = [(8, 11.2), (24, 31.2), (136, 140.8), (152, 160)]
    original = [(8, 11.2), (24, 31.2), (88, 92.8), (104, 112)]
    reference.write_text(make_cues(expected), encoding="utf-8")
    shifted.write_text(make_cues(original), encoding="utf-8")
    subprocess.run([
        str(WORK / ("ffmpeg" + suffix)), "-nostdin", "-v", "error",
        "-f", "lavfi", "-i", "color=c=black:s=32x32:r=1:d=176",
        "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-i", str(reference),
        "-map", "0:v", "-map", "1:a", "-map", "2:s",
        "-c:v", "ffv1", "-c:a", "pcm_s16le", "-c:s", "srt", "-t", "176", str(video),
    ], check=True, timeout=60)
    command = f'add:"{video.as_posix()}" -i "{shifted.as_posix()}" --overwrite-input --no-fix-framerate --split-penalty 5 --max-offset-seconds 56'
    proc = subprocess.run([str(exe), "--server"], input=command + "\nstart\nexit\n",
                          text=True, encoding="utf-8", errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
    print(proc.stdout)
    proc.check_returncode()
    states = [json.loads(line[9:])["status"] for line in proc.stdout.splitlines()
              if line.startswith("[SERVER] ")]
    assert states == ["ready", "added", "running", "done", "ready", "exit"], states
    actual = list(srt.parse(shifted.read_text(encoding="utf-8-sig")))
    assert len(actual) == len(expected), actual
    for cue, (a, b) in zip(actual, expected):
        assert abs(cue.start.total_seconds() - a) <= 0.15, cue
        assert abs(cue.end.total_seconds() - b) <= 0.15, cue
    print("Piecewise sync: both sections matched within 150 ms")

shutil.copy2(exe, target)
target.chmod(0o755)
print(f"Verified {target}")
