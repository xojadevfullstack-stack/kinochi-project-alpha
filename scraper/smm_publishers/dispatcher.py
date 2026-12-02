"""Parallel multi-platform dispatcher with per-platform failure isolation."""
from __future__ import annotations

import asyncio
from typing import Dict, Iterable, Optional

from scraper.smm_policy_gate import check_publish_gate, sanitize_caption_for_platform
from scraper.smm_publishers.base import BaseSocialPublisher, PublishResult
from scraper.smm_publishers.meta_pub import FacebookReelsPublisher, InstagramReelsPublisher
from scraper.smm_publishers.telegram_pub import TelegramChannelPublisher
from scraper.smm_publishers.youtube_tiktok_pub import TikTokPublisher, YouTubeShortsPublisher


class MultiPlatformDispatcher:
    """Dispatches a single rendered 9:16 clip to all enabled social platforms concurrently."""

    def __init__(self, publishers: Optional[Dict[str, BaseSocialPublisher]] = None):
        self.publishers: Dict[str, BaseSocialPublisher] = publishers or {
            "telegram": TelegramChannelPublisher(),
            "instagram": InstagramReelsPublisher(),
            "facebook": FacebookReelsPublisher(),
            "youtube": YouTubeShortsPublisher(),
            "tiktok": TikTokPublisher(),
        }

    async def publish_all(
        self,
        video_path: str,
        caption: str,
        movie_code: str,
        platforms: Optional[Iterable[str]] = None,
        **kwargs,
    ) -> Dict[str, PublishResult]:
        targets = [p for p in (platforms or self.publishers.keys()) if p in self.publishers]
        duration_sec = kwargs.pop("duration_sec", None)
        is_18_plus = bool(kwargs.pop("is_18_plus", False))
        has_unblurred_ad = bool(kwargs.pop("has_unblurred_ad", False))
        clip_mode = kwargs.pop("clip_mode", None)
        ig_recommendable = bool(kwargs.pop("ig_recommendable", True))
        has_watermark = bool(kwargs.pop("has_watermark", False))
        copyright_shield_applied = bool(kwargs.pop("copyright_shield_applied", True))

        outcomes: Dict[str, PublishResult] = {}
        active_targets = []
        tasks = []
        for p in targets:
            safe_cap = sanitize_caption_for_platform(p, caption or "")
            allowed, gate_err = check_publish_gate(
                p,
                video_path,
                safe_cap,
                duration_sec=duration_sec,
                is_18_plus=is_18_plus,
                has_unblurred_ad=has_unblurred_ad,
                clip_mode=clip_mode,
                ig_recommendable=ig_recommendable,
                has_watermark=has_watermark,
                copyright_shield_applied=copyright_shield_applied,
            )
            if not allowed:
                outcomes[p] = PublishResult(platform=p, success=False, error=gate_err or "Policy gate rejected")
                continue
            active_targets.append(p)
            tasks.append(self.publishers[p].publish(video_path, safe_cap, movie_code, **kwargs))

        raw_results = await asyncio.gather(*tasks, return_exceptions=True) if tasks else []
        for platform, item in zip(active_targets, raw_results):
            if isinstance(item, Exception):
                outcomes[platform] = PublishResult(platform=platform, success=False, error=str(item))
            else:
                outcomes[platform] = item
        return outcomes
