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
