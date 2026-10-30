import shutil
import subprocess
from pathlib import Path

import pytest

from app.infrastructure.liveness_session_store import InMemorySessionStore
from app.usecases import active_liveness as al
from tests.conftest import FakeLivenessDetector

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "liveness"

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None
    or not Path("~/.insightface/models/buffalo_l").expanduser().exists(),
    reason="needs ffmpeg and the buffalo_l models",
)


@pytest.fixture(scope="module")
def analyzer():
    from app.infrastructure.insightface_clip_analyzer import InsightFaceClipAnalyzer

    return InsightFaceClipAnalyzer("buffalo_l")


def photo_clip(tmp_path, ext, codec_args):
    """A 'replay attack': a still photo turned into a 2.5 s video."""
    out = tmp_path / f"photo{ext}"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-i", str(FIXTURES / "image_T1.jpg"),
         "-t", "2.5", "-r", "30", "-vf", "scale=480:640", *codec_args, str(out)],
        check=True, timeout=60,
    )
    return out


@pytest.mark.parametrize(
    "ext, codec",
    [(".mp4", ["-c:v", "libx264", "-pix_fmt", "yuv420p"]), (".webm", ["-c:v", "libvpx-vp9"])],
)
def test_decodes_and_finds_one_face_per_frame(analyzer, tmp_path, ext, codec):
    path = photo_clip(tmp_path, ext, codec)

    frames = analyzer.analyze(path, sample_fps=15, max_duration_ms=6000)

    assert 30 <= len(frames) <= 40  # 2.5 s at ~15 fps
    assert all(len(f.faces) == 1 for f in frames)
    assert frames[0].faces[0].landmarks_106.shape == (106, 2)
    times = [f.timestamp_ms for f in frames]
    assert times == sorted(times) and times[-1] > 2000


@pytest.mark.parametrize("action", al.SUPPORTED_ACTIONS)
def test_still_photo_video_fails_every_action(analyzer, tmp_path, action):
    path = photo_clip(tmp_path, ".mp4", ["-c:v", "libx264", "-pix_fmt", "yuv420p"])
    svc = al.ActiveLivenessService(
        InMemorySessionStore(), analyzer, FakeLivenessDetector(), threshold=0.8,
        face_match_threshold=0.6, actions=[action],
    )
    session = svc.create_session()

    result = svc.submit_step(session.session_id, path)

    assert result.passed is False
    assert result.reason == al.ACTION_NOT_DETECTED


def test_garbage_file_is_a_decode_error(analyzer, tmp_path):
    from app.interfaces.clip_analyzer import ClipDecodeError

    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video at all")
    with pytest.raises(ClipDecodeError):
        analyzer.analyze(bad, 15, 6000)
