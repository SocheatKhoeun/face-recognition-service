import json

import pytest

from app.core.exceptions import NoFaceDetected, NoUsersRegistered, UserNotFound
from app.usecases.user import FaceService


def img(vec):
    return json.dumps(vec).encode()


def make_service(user_repo, face_index, embedder, threshold=0.6):
    return FaceService(user_repo, face_index, embedder, threshold=threshold)


def test_register_new_user(user_repo, face_index, embedder):
    service = make_service(user_repo, face_index, embedder)

    res = service.register("alice", img([1.0, 0.0, 0.0]))

    assert res.message == "User registered"
    assert res.user_id == "alice"
    assert user_repo.get("alice") is not None
    assert len(face_index) == 1


def test_register_same_id_updates_face(user_repo, face_index, embedder):
    service = make_service(user_repo, face_index, embedder)
    service.register("alice", img([1.0, 0.0, 0.0]))

    res = service.register("alice", img([0.0, 1.0, 0.0]))

    assert res.message == "User face updated"
    assert len(face_index) == 1  # not duplicated


def test_register_no_face_raises(user_repo, face_index, embedder):
    service = make_service(user_repo, face_index, embedder)
    with pytest.raises(NoFaceDetected):
        service.register("alice", b"")


def test_verify_match(user_repo, face_index, embedder):
    service = make_service(user_repo, face_index, embedder)
    service.register("alice", img([1.0, 0.0, 0.0]))

    res = service.verify(img([1.0, 0.0, 0.0]))

    assert res.match is True
    assert res.user_id == "alice"
    assert res.score == pytest.approx(1.0)


def test_verify_unknown_face_returns_no_user(user_repo, face_index, embedder):
    service = make_service(user_repo, face_index, embedder)
    service.register("alice", img([1.0, 0.0, 0.0]))

    res = service.verify(img([0.0, 1.0, 0.0]))

    assert res.match is False
    assert res.user_id is None


def test_verify_no_users_raises(user_repo, face_index, embedder):
    service = make_service(user_repo, face_index, embedder)
    with pytest.raises(NoUsersRegistered):
        service.verify(img([1.0, 0.0, 0.0]))


def test_verify_with_user_id_match(user_repo, face_index, embedder):
    service = make_service(user_repo, face_index, embedder)
    service.register("alice", img([1.0, 0.0, 0.0]))
    service.register("bob", img([0.0, 1.0, 0.0]))

    res = service.verify(img([1.0, 0.0, 0.0]), user_id="alice")

    assert res.match is True
    assert res.user_id == "alice"
    assert res.score == pytest.approx(1.0)


def test_verify_with_user_id_mismatch_returns_no_match(user_repo, face_index, embedder):
    service = make_service(user_repo, face_index, embedder)
    service.register("alice", img([1.0, 0.0, 0.0]))

    res = service.verify(img([0.0, 1.0, 0.0]), user_id="alice")

    assert res.match is False
    assert res.user_id is None


def test_verify_with_unknown_user_id_raises(user_repo, face_index, embedder):
    service = make_service(user_repo, face_index, embedder)
    with pytest.raises(UserNotFound):
        service.verify(img([1.0, 0.0, 0.0]), user_id="ghost")


# --- liveness -------------------------------------------------------------------

from app.core.exceptions import LivenessCheckFailed, PoorImageQuality  # noqa: E402
from tests.conftest import StubLivenessChecker  # noqa: E402


def with_liveness(user_repo, face_index, embedder, checker):
    return FaceService(user_repo, face_index, embedder, threshold=0.6, liveness=checker)


def test_liveness_off_returns_no_liveness(user_repo, face_index, embedder):
    service = make_service(user_repo, face_index, embedder)
    service.register("alice", img([1.0, 0.0, 0.0]))

    assert service.verify(img([1.0, 0.0, 0.0])).liveness is None


def test_report_mode_attaches_result_and_never_blocks(user_repo, face_index, embedder):
    spoof = StubLivenessChecker(mode="report", is_live=False, reason="spoof_detected", score=0.1)
    service = with_liveness(user_repo, face_index, embedder, spoof)

    reg = service.register("alice", img([1.0, 0.0, 0.0]))
    res = service.verify(img([1.0, 0.0, 0.0]))
    one = service.verify(img([1.0, 0.0, 0.0]), user_id="alice")

    assert reg.liveness.is_live is False
    assert res.match is True and res.user_id == "alice"
    assert res.liveness.reason == "spoof_detected"
    assert res.reason is None
    assert one.match is True


def test_enforce_mode_live_face_matches(user_repo, face_index, embedder):
    live = StubLivenessChecker(mode="enforce", is_live=True)
    service = with_liveness(user_repo, face_index, embedder, live)
    service.register("alice", img([1.0, 0.0, 0.0]))

    res = service.verify(img([1.0, 0.0, 0.0]))

    assert res.match is True
    assert res.liveness.is_live is True


@pytest.mark.parametrize("user_id", [None, "alice"])
def test_enforce_mode_verify_rejects_spoof(user_repo, face_index, embedder, user_id):
    make_service(user_repo, face_index, embedder).register("alice", img([1.0, 0.0, 0.0]))
    spoof = StubLivenessChecker(mode="enforce", is_live=False, reason="spoof_detected", score=0.1)
    service = with_liveness(user_repo, face_index, embedder, spoof)

    res = service.verify(img([1.0, 0.0, 0.0]), user_id=user_id)

    assert res.match is False
    assert res.user_id is None
    assert res.score == 0.0  # no similarity leaked to a spoofed face
    assert res.reason == "liveness_failed"
    assert res.liveness.reason == "spoof_detected"


def test_enforce_mode_register_spoof_raises_and_saves_nothing(user_repo, face_index, embedder):
    spoof = StubLivenessChecker(mode="enforce", is_live=False, reason="spoof_detected", score=0.1)
    service = with_liveness(user_repo, face_index, embedder, spoof)

    with pytest.raises(LivenessCheckFailed) as e:
        service.register("alice", img([1.0, 0.0, 0.0]))

    assert e.value.reason == "spoof_detected"
    assert user_repo.get("alice") is None
    assert len(face_index) == 0


def test_enforce_mode_register_bad_quality_raises(user_repo, face_index, embedder):
    blurry = StubLivenessChecker(mode="enforce", is_live=False, reason="too_blurry", score=0.9)
    service = with_liveness(user_repo, face_index, embedder, blurry)

    with pytest.raises(PoorImageQuality) as e:
        service.register("alice", img([1.0, 0.0, 0.0]))

    assert e.value.reason == "too_blurry"


def test_liveness_on_no_face_still_raises_no_face(user_repo, face_index, embedder):
    service = with_liveness(user_repo, face_index, embedder, StubLivenessChecker())

    with pytest.raises(NoFaceDetected):
        service.register("alice", b"")


def test_register_from_token_without_active_liveness_raises(user_repo, face_index, embedder):
    from app.core.exceptions import InvalidLivenessToken

    service = make_service(user_repo, face_index, embedder)

    with pytest.raises(InvalidLivenessToken) as e:
        service.register_from_token("alice", "token")
    assert e.value.reason == "active_liveness_disabled"
    assert user_repo.get("alice") is None


def test_verify_from_token_without_active_liveness_raises(user_repo, face_index, embedder):
    from app.core.exceptions import InvalidLivenessToken

    service = make_service(user_repo, face_index, embedder)

    with pytest.raises(InvalidLivenessToken) as e:
        service.verify_from_token("token", "alice")
    assert e.value.reason == "active_liveness_disabled"
