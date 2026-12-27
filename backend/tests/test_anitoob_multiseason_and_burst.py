import re
import pytest

def extract_episode_num(caption: str) -> int | None:
    if not caption:
        return None
    cap = caption.lower()
    m_q = re.search(r'(\d+)\s*-\s*qism', cap) or re.search(r'qismi?\s*:\s*(\d+)', cap)
    return int(m_q.group(1)) if m_q else None

def test_extract_episode_num():
    assert extract_episode_num("Mening qahramonlik akademiyam  1-fasl, 1-qism") == 1
    assert extract_episode_num("Mening qahramonlik akademiyam  1-fasl, 12-qism") == 12
    assert extract_episode_num("Naruto Shippuden 79 - qism") == 79
    assert extract_episode_num("86: Eighty Six Qismi: 5") == 5
    assert extract_episode_num("Tasodifiy video matni") is None

def test_multi_season_season_skip_condition():
    # Season 1 has 13 episodes
    # Season 2 has 24 episodes
    episodes_in_db = {
        1: [i for i in range(1, 14)], # S1 complete
        2: [i for i in range(1, 5)],  # S2 partial (4 eps)
    }

    # Case 1: Checking S1 with candidate_ep_count = 13
    s1_complete = len(episodes_in_db.get(1, [])) >= 13
    assert s1_complete is True

    # Case 2: Checking S2 with candidate_ep_count = 24
    s2_complete = len(episodes_in_db.get(2, [])) >= 24
    assert s2_complete is False

    # Case 3: Checking S3 with candidate_ep_count = 25
    s3_complete = len(episodes_in_db.get(3, [])) >= 25
    assert s3_complete is False

def test_anime_item_timeout():
    def get_timeout(media_type: str) -> int:
        return 14400 if media_type in ("series", "dorama", "anime") else 1200

    assert get_timeout("movie") == 1200
    assert get_timeout("series") == 14400
    assert get_timeout("dorama") == 14400
    assert get_timeout("anime") == 14400

