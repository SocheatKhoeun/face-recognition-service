import math
from pathlib import Path

import numpy as np
import pytest

from app.core.exceptions import InvalidClip, InvalidLivenessToken, LivenessSessionNotFound
from app.infrastructure.liveness_session_store import InMemorySessionStore
from app.interfaces.clip_analyzer import ClipDecodeError, ClipFaceAnalyzer, FrameFace, FrameObservation
from app.usecases import active_liveness as al
from app.usecases.active_liveness import (
    BLINK,
    LOOK_UP,
    SMILE,
    TURN_LEFT,
    TURN_RIGHT,
    ActionThresholds,
    ActiveLivenessService,
)

FRAME_MS = 66  # ~15 fps
OPEN, CLOSED = 0.35, 0.08
EMB = np.array([1.0, 0.0, 0.0], dtype="float32")
OTHER = np.array([0.0, 1.0, 0.0], dtype="float32")


def make_face(openness=OPEN, yaw=0.0, pitch=0.0, smile=1.0, x=200.0, y=150.0, size=200.0) -> FrameFace:
    """Synthetic face. yaw shifts the nose sideways, pitch moves it up toward the eyes,
    smile widens the mouth; eye contours are ellipses with the given height/width."""
    eye_dist = 70.0
    le = np.array([x + size / 2 - eye_dist / 2, y + 80])
    re = le + [eye_dist, 0]
    mouth_c = (le + re) / 2 + [0, 70]
    half_mouth = 25 * smile
    nose = (le + re) / 2 + [yaw * eye_dist, 40 - pitch * 30]
    kps = np.array([le, re, nose, mouth_c - [half_mouth, 0], mouth_c + [half_mouth, 0]], dtype="float32")
    lm = np.zeros((106, 2), dtype="float32")
    ang = np.linspace(0, 2 * math.pi, 10, endpoint=False)
    for sl, c in ((slice(33, 43), le), (slice(87, 97), re)):
        lm[sl] = c + np.stack([15 * np.cos(ang), 15 * openness * np.sin(ang)], axis=1)
    ang20 = np.linspace(0, 2 * math.pi, 20, endpoint=False)
    lm[52:72] = mouth_c + np.stack([half_mouth * np.cos(ang20), 8 * np.sin(ang20)], axis=1)
    return FrameFace(bbox=(x, y, x + size, y + size), kps=kps, landmarks_106=lm, det_score=0.9)


def clip(frames):
    """frames: list of FrameFace, or list-of-faces per frame."""
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    return [
        FrameObservation(timestamp_ms=i * FRAME_MS, image=image, faces=f if isinstance(f, list) else [f])
        for i, f in enumerate(frames)
    ]


def still(n, **kw):
    return [make_face(**kw) for _ in range(n)]


def action_clip(action):
    """Starts neutral (the reference frames), does the action, comes back."""
    if action == BLINK:
        return still(8) + still(2, openness=CLOSED) + still(8)  # ~1.2 s
    motion = {
        TURN_LEFT: {"yaw": 0.4},
        TURN_RIGHT: {"yaw": -0.4},
        LOOK_UP: {"pitch": 0.4},
        SMILE: {"smile": 1.3},
    }[action]
    return still(7) + still(4, **motion) + still(7)  # ~1.2 s


class FakeAnalyzer(ClipFaceAnalyzer):
    """Returns the next scripted clip on each call; `embeddings` per call (default EMB)."""

    def __init__(self, clips=(), error=None, embeddings=None):
        self.clips = list(clips)
        self.error = error
        self.embeddings = list(embeddings or [])
        self.calls = 0

    def analyze(self, clip_path, sample_fps, max_duration_ms):
        if self.error:
            raise self.error
        self.calls += 1
        return self.clips.pop(0)

    def embed(self, image, face):
        return self.embeddings.pop(0) if self.embeddings else EMB


@pytest.fixture
def store():
    return InMemorySessionStore()


def service(store, analyzer, detector, challenge=(TURN_LEFT, BLINK), **kw):
    kw.setdefault("actions", list(al.SUPPORTED_ACTIONS))
    svc = ActiveLivenessService(store, analyzer, detector, threshold=0.8, face_match_threshold=0.6, **kw)
    svc._random_challenge = lambda: list(challenge)
    return svc


def step(svc, session_id):
    return svc.submit_step(session_id, Path("clip.mp4"))


# --- measurements -----------------------------------------------------------------


def test_eye_openness_open_vs_closed():
    assert al.eye_openness(make_face().landmarks_106) == pytest.approx(OPEN, abs=0.03)
    assert al.eye_openness(make_face(openness=CLOSED).landmarks_106) < 0.1


def test_eye_openness_ignores_head_roll():
    lm = make_face().landmarks_106
    a = math.radians(30)
    rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]], dtype="float32")
    assert al.eye_openness(lm @ rot.T) == pytest.approx(al.eye_openness(lm), abs=0.01)


def test_mouth_width_grows_with_smile():
    assert al.mouth_width(make_face(smile=1.3).landmarks_106) == pytest.approx(
        1.3 * al.mouth_width(make_face().landmarks_106), rel=0.01
    )


def test_pitch_ratio_drops_when_looking_up():
    assert al.pitch_ratio(make_face().kps) == pytest.approx(40 / 70, abs=0.01)
    assert al.pitch_ratio(make_face(pitch=0.4).kps) < al.pitch_ratio(make_face().kps) - 0.1


def test_iou():
    assert al.iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert al.iou((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0


# --- action detection -------------------------------------------------------------


def samples(frames, mirrored=False):
    return al.to_samples(clip(frames), mirrored)


@pytest.mark.parametrize("action", al.SUPPORTED_ACTIONS)
def test_each_action_is_detected(action):
    check = al.check_action(action, samples(action_clip(action)), ActionThresholds())
    assert check.detected_at is not None


@pytest.mark.parametrize("action", al.SUPPORTED_ACTIONS)
def test_no_action_in_a_still_clip(action):
    check = al.check_action(action, samples(still(15)), ActionThresholds())
    assert check.detected_at is None


@pytest.mark.parametrize(
    "asked, done",
    [(TURN_LEFT, TURN_RIGHT), (TURN_RIGHT, TURN_LEFT), (SMILE, BLINK), (LOOK_UP, TURN_LEFT), (BLINK, SMILE)],
)
def test_wrong_action_is_not_accepted(asked, done):
    check = al.check_action(asked, samples(action_clip(done)), ActionThresholds())
    assert check.detected_at is None


def test_long_eye_closure_is_not_a_blink():
    frames = still(5) + still(15, openness=CLOSED) + still(5)  # ~1 s closed
    assert al.detect_blinks(samples(frames), max_yaw=0.1) == []


def test_closing_eyes_while_turned_is_not_a_blink():
    frames = still(6) + still(2, openness=CLOSED, yaw=0.4) + still(6)
    assert al.detect_blinks(samples(frames), max_yaw=0.1) == []


def test_one_frame_spike_is_not_a_turn():
    assert al.detect_turns(samples(still(3) + still(1, yaw=0.5) + still(3)), 0.2, +1) == []


def test_mirrored_video_flips_direction():
    s = samples(action_clip(TURN_LEFT), mirrored=True)
    assert al.detect_turns(s, 0.2, -1) and not al.detect_turns(s, 0.2, +1)


def test_check_reports_measured_and_needed():
    turn = al.check_action(TURN_LEFT, samples(still(5) + still(3, yaw=0.15) + still(5)), ActionThresholds())
    blink = al.check_action(BLINK, samples(action_clip(BLINK)), ActionThresholds())

    assert turn.detected_at is None
    assert turn.measured == pytest.approx(0.15, abs=0.01)
    assert (turn.needed, turn.passes_when) == (0.2, "above")
    assert blink.measured < blink.needed and blink.passes_when == "below"


# --- session flow -----------------------------------------------------------------


def test_session_reveals_only_the_first_action(store, liveness_detector):
    svc = service(store, FakeAnalyzer(), liveness_detector, challenge=(SMILE, TURN_LEFT, LOOK_UP))

    s = svc.create_session()

    assert (s.step, s.total_steps, s.action) == (1, 3, SMILE)
    assert "challenge" not in s.model_dump()
    assert s.clip_max_sec == 5.0


def test_random_challenge_uses_the_configured_pool(store, liveness_detector):
    svc = ActiveLivenessService(
        store, FakeAnalyzer(), liveness_detector, 0.8, 0.6, actions=[SMILE, LOOK_UP, BLINK], challenge_count=0
    )
    seen = set()
    for _ in range(30):
        s = svc.create_session()
        assert s.total_steps == 3 and s.action in (SMILE, LOOK_UP, BLINK)
        seen.add(s.action)
    assert len(seen) > 1


def test_challenge_count_limits_steps(store, liveness_detector):
    svc = ActiveLivenessService(
        store, FakeAnalyzer(), liveness_detector, 0.8, 0.6, actions=list(al.SUPPORTED_ACTIONS), challenge_count=2
    )
    assert svc.create_session().total_steps == 2


def test_unknown_action_in_config_refuses_to_start(store, liveness_detector):
    with pytest.raises(ValueError, match="wink"):
        ActiveLivenessService(store, FakeAnalyzer(), liveness_detector, 0.8, 0.6, actions=["blink", "wink"])


def test_all_five_actions_step_by_step(store, liveness_detector):
    order = (LOOK_UP, BLINK, TURN_RIGHT, SMILE, TURN_LEFT)
    svc = service(store, FakeAnalyzer([clip(action_clip(a)) for a in order]), liveness_detector, challenge=order)
    sid = svc.create_session().session_id

    results = [step(svc, sid) for _ in order]

    for i, (r, action) in enumerate(zip(results, order)):
        assert r.passed, (action, r.reason, r.check)
        assert (r.step, r.action) == (i + 1, action)
    assert [r.next_action for r in results[:-1]] == list(order[1:])
    assert all(not r.completed and r.liveness_token is None for r in results[:-1])
    last = results[-1]
    assert last.completed and last.is_live and last.liveness_token
    assert last.next_action is None
    assert last.score == pytest.approx(0.99)


def test_failed_step_can_be_retried(store, liveness_detector):
    clips = [clip(still(20)), clip(action_clip(TURN_LEFT)), clip(action_clip(BLINK))]
    svc = service(store, FakeAnalyzer(clips), liveness_detector)
    sid = svc.create_session().session_id

    first = step(svc, sid)
    assert not first.passed and first.reason == al.ACTION_NOT_DETECTED
    assert (first.next_step, first.next_action, first.attempts_left) == (1, TURN_LEFT, 1)
    assert step(svc, sid).passed
    assert step(svc, sid).liveness_token


def test_out_of_attempts_ends_the_session(store, liveness_detector):
    svc = service(store, FakeAnalyzer([clip(still(20)), clip(still(20))]), liveness_detector)
    sid = svc.create_session().session_id

    step(svc, sid)
    last = step(svc, sid)

    assert last.completed and last.is_live is False and last.attempts_left == 0
    with pytest.raises(LivenessSessionNotFound):
        step(svc, sid)


def test_different_person_in_a_later_step_ends_the_session(store, liveness_detector):
    clips = [clip(action_clip(TURN_LEFT)), clip(action_clip(BLINK))]
    svc = service(store, FakeAnalyzer(clips, embeddings=[EMB, OTHER]), liveness_detector)
    sid = svc.create_session().session_id

    assert step(svc, sid).passed
    swapped = step(svc, sid)

    assert swapped.reason == al.FACE_CHANGED
    assert swapped.completed and swapped.is_live is False
    with pytest.raises(LivenessSessionNotFound):
        step(svc, sid)


def test_spoof_score_fails_the_step(store, liveness_detector):
    liveness_detector.score = 0.1
    svc = service(store, FakeAnalyzer([clip(action_clip(TURN_LEFT))]), liveness_detector)
    sid = svc.create_session().session_id

    r = step(svc, sid)

    assert not r.passed and r.reason == al.SPOOF_DETECTED
    assert r.score == pytest.approx(0.1)


def test_broken_upload_does_not_cost_an_attempt(store, liveness_detector):
    analyzer = FakeAnalyzer([clip(action_clip(TURN_LEFT))])
    svc = service(store, analyzer, liveness_detector)
    sid = svc.create_session().session_id

    analyzer.error = ClipDecodeError("bad")
    with pytest.raises(InvalidClip):
        step(svc, sid)
    analyzer.error = None
    r = step(svc, sid)

    assert r.passed and r.step == 1


def test_expired_session(store, liveness_detector):
    now = [1000.0]
    svc = service(store, FakeAnalyzer([clip(action_clip(TURN_LEFT))]), liveness_detector, clock=lambda: now[0])
    sid = svc.create_session().session_id
    now[0] += 181

    with pytest.raises(LivenessSessionNotFound):
        step(svc, sid)


def test_unknown_session(store, liveness_detector):
    with pytest.raises(LivenessSessionNotFound):
        step(service(store, FakeAnalyzer(), liveness_detector), "nope")


@pytest.mark.parametrize(
    "frames, reason",
    [
        (still(5), al.CLIP_TOO_SHORT),
        ([[] for _ in range(20)], al.NO_FACE),
        ([[make_face(), make_face(x=420)] for _ in range(20)], al.MULTIPLE_FACES),
        (still(10) + [[] for _ in range(10)], al.FACE_NOT_CONTINUOUS),
        (still(10) + still(10, x=420), al.FACE_CHANGED),
    ],
)
def test_bad_clips(store, liveness_detector, frames, reason):
    svc = service(store, FakeAnalyzer([clip(frames)]), liveness_detector)
    r = step(svc, svc.create_session().session_id)

    assert not r.passed and r.reason == reason


# --- tokens -----------------------------------------------------------------------


def finished_token(store, detector):
    clips = [clip(action_clip(TURN_LEFT)), clip(action_clip(BLINK))]
    svc = service(store, FakeAnalyzer(clips), detector)
    sid = svc.create_session().session_id
    step(svc, sid)
    return svc, step(svc, sid).liveness_token


def test_token_is_single_use(store, liveness_detector):
    svc, token = finished_token(store, liveness_detector)

    svc.consume_token(token, EMB)
    with pytest.raises(InvalidLivenessToken) as e:
        svc.consume_token(token, EMB)
    assert e.value.reason == "token_invalid_or_expired"


def test_token_for_another_face_is_rejected_and_spent(store, liveness_detector):
    svc, token = finished_token(store, liveness_detector)

    with pytest.raises(InvalidLivenessToken) as e:
        svc.consume_token(token, OTHER)
    assert e.value.reason == "face_mismatch"
    with pytest.raises(InvalidLivenessToken):
        svc.consume_token(token, EMB)


# --- session store ----------------------------------------------------------------


def test_in_memory_store_expires_and_pops_once():
    now = [0.0]
    s = InMemorySessionStore(clock=lambda: now[0])
    s.put("a", {"v": 1}, ttl_sec=10)
    s.put("b", {"v": 2}, ttl_sec=10)

    assert s.pop("a") == {"v": 1}
    assert s.pop("a") is None
    now[0] = 11
    assert s.pop("b") is None


def test_redis_store_uses_getdel_with_ttl():
    from app.infrastructure.liveness_session_store import RedisSessionStore

    class FakeRedis:
        def __init__(self):
            self.data, self.ttl = {}, {}

        def set(self, k, v, ex):
            self.data[k], self.ttl[k] = v, ex

        def getdel(self, k):
            return self.data.pop(k, None)

    r = FakeRedis()
    s = RedisSessionStore(r)
    s.put("token:x", {"a": 1}, 60)

    assert r.ttl["face:liveness:token:x"] == 60
    assert s.pop("token:x") == {"a": 1}
    assert s.pop("token:x") is None
