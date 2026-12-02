import cv2
import numpy as np
import pytest

from scraper.smm_scene_finder import find_heuristic_srt_peak
from scraper.smm_scene_scorer import (
    _sample_window_visuals,
    parse_audio_profile_stderr,
    score_audio_profile,
)


def _write_test_video(path: str, kind: str, fps: int = 12, duration_sec: int = 12) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(path, fourcc, fps, (320, 180))
    total_frames = fps * duration_sec
    for i in range(total_frames):
        if kind == "static_talk":
            # Bright static room with tiny jitter (simulating standing & talking)
            frame = np.full((180, 320, 3), 165, dtype=np.uint8)
            cv2.circle(frame, (160, 80), 32, (120, 110, 100), -1)
            if i % 4 == 0:
                cv2.rectangle(frame, (152, 95), (168, 100), (80, 60, 60), -1)
        else:
            # Darker dynamic fight: alternating sharp camera cuts & fast moving shapes
            bg = 45 if (i // 8) % 2 == 0 else 190
            frame = np.full((180, 320, 3), bg, dtype=np.uint8)
            x1 = (i * 29) % 260
            y1 = (i * 17) % 120
            cv2.rectangle(frame, (x1, y1), (x1 + 55, y1 + 55), (20, 20, 230), -1)
            cv2.line(frame, (319 - x1, 10), (x1, 170), (240, 240, 240), 4)
        writer.write(frame)
    writer.release()


def test_high_motion_rapid_cut_fight_beats_static_bright_talking(tmp_path):
    talk_mp4 = str(tmp_path / "talk.mp4")
    fight_mp4 = str(tmp_path / "fight.mp4")
    _write_test_video(talk_mp4, "static_talk")
    _write_test_video(fight_mp4, "fight")

    talk_score, _ = _sample_window_visuals(talk_mp4, 0.5, 10.0)
    fight_score, _ = _sample_window_visuals(fight_mp4, 0.5, 10.0)

    assert fight_score > talk_score + 15.0, (
        f"Dynamic fight ({fight_score}) must beat bright static talking ({talk_score}) decisively!"
    )


def test_explosive_action_audio_beats_calm_studio_chatter():
    calm_stderr = "mean_volume: -24.0 dB\nmax_volume: -15.0 dB\nsilence_start: 1.0\nsilence_end: 1.8\nsilence_duration: 0.8\n"
    action_stderr = "mean_volume: -16.0 dB\nmax_volume: -0.8 dB\nsilence_start: 2.0\nsilence_end: 5.2\nsilence_duration: 3.2\n"

    calm_prof = parse_audio_profile_stderr(calm_stderr, window_dur=20.0)
    action_prof = parse_audio_profile_stderr(action_stderr, window_dur=20.0)

    assert action_prof["max_db"] == pytest.approx(-0.8, abs=0.1)
    assert score_audio_profile(action_prof) > score_audio_profile(calm_prof) + 12.0


def test_heuristic_srt_prefers_action_exclamations_before_epilogue():
    blocks = []
    # Calm early intro
    for t in range(30, 300, 10):
        blocks.append((float(t), float(t + 4), "Where are we going today? Let us walk slowly."))
    # Mid-late action/fight clash (~58% = 700s of 1200s)
    blocks.extend([
        (698.0, 700.0, "Look out!"),
        (701.0, 703.0, "Behind you!!"),
        (704.0, 706.0, "Run now!!"),
        (708.0, 711.0, "No! Don't shoot!"),
        (713.0, 715.0, "Attack!!"),
    ])
    # Quiet wordy epilogue at 86% (1030s)
    for idx, t in enumerate(range(1010, 1060, 4)):
        blocks.append((float(t), float(t + 3), f"Everything turned out fine after all sentence number {idx}."))

    pick = find_heuristic_srt_peak(blocks, 1200.0)
    assert pick is not None
    assert 670.0 <= pick["peak_sec"] <= 740.0, f"Should pick battle shouts (670..740s), not epilogue ({pick['peak_sec']}s)"
