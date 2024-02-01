import pytest

from aegishand.camera.camera_stream import CameraStreamConfig, CameraStreamError


def test_camera_config_accepts_valid_values() -> None:
    config = CameraStreamConfig(
        index=0,
        width=1280,
        height=720,
        fps_limit=30,
    )

    config.validate()


def test_camera_config_rejects_negative_index() -> None:
    config = CameraStreamConfig(
        index=-1,
        width=1280,
        height=720,
        fps_limit=30,
    )

    with pytest.raises(CameraStreamError):
        config.validate()


def test_camera_config_rejects_tiny_resolution() -> None:
    config = CameraStreamConfig(
        index=0,
        width=100,
        height=100,
        fps_limit=30,
    )

    with pytest.raises(CameraStreamError):
        config.validate()


def test_camera_config_rejects_invalid_fps() -> None:
    config = CameraStreamConfig(
        index=0,
        width=1280,
        height=720,
        fps_limit=0,
    )

    with pytest.raises(CameraStreamError):
        config.validate()

def test_preview_loop_reads_keys_and_times_out_without_frames() -> None:
    from fakes import FakeCamera, FakeClock, FakeDisplay

    from aegishand.camera.camera_stream import preview_loop

    display = FakeDisplay([-1] * 50)

    with pytest.raises(CameraStreamError):
        preview_loop(
            camera=FakeCamera([]),
            display=display,
            camera_index=0,
            camera_timeout_seconds=2.0,
            clock=FakeClock(step=0.5),
        )

    assert display.delays, "keys must be polled while no frames arrive"


def test_preview_loop_closes_on_q() -> None:
    from fakes import FakeCamera, FakeClock, FakeDisplay, make_frame

    from aegishand.camera.camera_stream import preview_loop

    display = FakeDisplay([ord("q")])

    preview_loop(
        camera=FakeCamera([make_frame()]),
        display=display,
        camera_index=0,
        clock=FakeClock(step=0.0),
    )

    assert display.shown == 1
