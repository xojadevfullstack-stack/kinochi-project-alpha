import numpy as np
import pytest
from unittest.mock import patch
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.ingest_service import IngestService
from scraper import video_verifier as vv_mod
from scraper.video_verifier import VideoVerifier


def test_select_candidate_seconds_caps_sparse_seeks_on_partial_prefix():
    # Simulate Kaltakesak Leo (1143.6 MB, 5895s) with only 12 MB downloaded -> ~61s covered
    secs = vv_mod._select_candidate_seconds(
        total_size=1143 * 1024 * 1024,
        written_bytes=12 * 1024 * 1024,
        duration_sec=5895,
    )
    assert secs
    # Must NOT start with sparse 175s/145s/120s offsets that cause partial-file timeout
    assert secs[0] <= 55
    assert 175 not in secs
    assert 145 not in secs


@pytest.mark.asyncio
async def test_extract_frames_progressively_extends_prefix_and_relaxes_animation_threshold():
    offsets_requested: list[int] = []

    class _FakeDoc:
        mime_type = "video/mp4"
        size = 60 * 1024 * 1024
        attributes = []

    class _FakeMedia:
        document = _FakeDoc()

    class _FakeMsg:
        media = _FakeMedia()

    class _FakeClient:
        async def iter_download(self, media, offset=0, request_size=1024 * 1024):
            offsets_requested.append(offset)
            # First pass (offset=0): emit 12 MB with 'moov' atom
            if offset == 0:
                chunk = b"\x00\x00\x00\x20moov" + (b"\x01" * (1024 * 1024 - 8))
                for _ in range(12):
                    yield chunk
            else:
                # Progressive extension pass (offset=12 MB): emit +12 MB
                chunk = b"\x02" * (1024 * 1024)
                for _ in range(12):
                    yield chunk

    dark_anim_frame = np.full((360, 640, 3), 9, dtype=np.uint8)
    # Dark 3D animation frame (brightness < 15 strict, >= 8 relaxed; sharp stripes >= 10 relaxed)
    dark_anim_frame[80:280:20, 160:480] = 24

    decode_calls = {"count": 0}

    class _FakeCap:
        def get(self, prop):
            return 24.0

        def set(self, prop, val):
            return True

        def read(self):
            # Pass 1 (12 MB) yields no frames (simulating intro/partial file);
            # Pass 2 (24 MB) yields valid dark animation frames.
            if decode_calls["count"] == 1:
                return False, None
            return True, dark_anim_frame.copy()

        def release(self):
            pass

    def _fake_vc(path):
        decode_calls["count"] += 1
        return _FakeCap()

    vv = VideoVerifier(api_key="test-key")
    with patch.object(vv_mod.cv2, "VideoCapture", side_effect=_fake_vc):
        frames = await vv.extract_frames_from_message(
            _FakeClient(), _FakeMsg(), num_frames=2, chunk_size_mb=12
        )

    assert len(frames) >= 1
    assert decode_calls["count"] == 2
    assert offsets_requested == [0, 12 * 1024 * 1024]


@pytest.mark.asyncio
async def test_claim_next_prefers_lower_attempts_to_prevent_starvation(db_session: AsyncSession):
    svc = IngestService(db_session)
    await svc.add_batch([
        {
            "source": "asilmedia",
            "source_id": "18147",
            "media_type": "multfilm",
            "title": "Leo",
            "year": 2023,
            "status": "queued",
            "priority": 0,
            "attempts": 4,
        },
        {
            "source": "asilmedia",
            "source_id": "18160",
            "media_type": "multfilm",
            "title": "Mune: Oy qo'riqchisi",
            "year": 2014,
            "status": "queued",
            "priority": 0,
            "attempts": 1,
        },
    ])

    first = await svc.claim_next(worker_id="w1", source="asilmedia", media_type="multfilm")
    assert first is not None
    assert first.source_id == "18160"
