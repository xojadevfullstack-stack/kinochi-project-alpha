import logging
import httpx

logger = logging.getLogger(__name__)
from typing import Optional, Dict, Any, List, Union
from config import settings

class APIConnectionError(Exception):
    """Raised when backend API times out or cannot be reached (not a 404)."""
    pass

class APIClient:
    def __init__(self):
        self.base_url = settings.BACKEND_API_URL.rstrip('/')
        # X-Bot-Secret header — backend /users/register himoyasi uchun
        headers = {}
        if settings.BOT_API_SECRET:
            headers["X-Bot-Secret"] = settings.BOT_API_SECRET
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=25.0,
            headers=headers,
            limits=httpx.Limits(max_keepalive_connections=20, max_connections=50, keepalive_expiry=30.0),
        )
        self._ban_cache: dict[int, tuple[bool, float]] = {}

    async def close(self):
        await self.client.aclose()

    async def register_user(self, telegram_id: int, username: Optional[str], first_name: Optional[str], last_name: Optional[str]) -> Dict[str, Any]:
        payload = {
            "telegram_id": telegram_id,
            "username": username,
            "first_name": first_name,
            "last_name": last_name
        }
        try:
            response = await self.client.post("/users/register", json=payload)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error registering user: {e}")
            return {}

    async def get_movie_by_code(self, code: str) -> Optional[Dict[str, Any]]:
        clean_code = str(code).strip()
        try:
            response = await self.client.get(f"/movies/code/{clean_code}")
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as e:
            logger.error(f"Network/timeout error fetching movie {code}: {e}")
            raise APIConnectionError(f"Backend timeout or connection error: {e}")
        except httpx.HTTPError as e:
            logger.error(f"Error fetching movie {code}: {e}")
            return None

    async def get_movie_franchise_context(self, code: str) -> Optional[Dict[str, Any]]:
        clean_code = str(code).strip()
        try:
            response = await self.client.get(f"/collections/movie-context/{clean_code}")
            if response.status_code in (404, 204):
                return None
            response.raise_for_status()
            data = response.json()
            return data if data else None
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as e:
            logger.warning(f"Network error fetching franchise context for {code}: {e}")
            return None
        except httpx.HTTPError as e:
            logger.error(f"Error fetching franchise context for movie {code}: {e}")
            return None

    async def get_movie_by_id(self, movie_id: int) -> Optional[Dict[str, Any]]:
        try:
            response = await self.client.get(f"/movies/{movie_id}")
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as e:
            logger.error(f"Network/timeout error fetching movie by ID {movie_id}: {e}")
            raise APIConnectionError(f"Backend timeout or connection error: {e}")
        except httpx.HTTPError as e:
            logger.error(f"Error fetching movie by ID {movie_id}: {e}")
            return None

    async def get_episode_by_code(self, code: str) -> Optional[Dict[str, Any]]:
        clean_code = str(code).strip()
        try:
            response = await self.client.get(f"/series/episodes/code/{clean_code}")
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as e:
            logger.error(f"Network/timeout error fetching episode {code}: {e}")
            raise APIConnectionError(f"Backend timeout or connection error: {e}")
        except httpx.HTTPError as e:
            logger.error(f"Error fetching episode {code}: {e}")
            return None

    async def get_series_by_id(self, series_id: int) -> Optional[Dict[str, Any]]:
        try:
            response = await self.client.get(f"/series/{series_id}")
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as e:
            logger.error(f"Network/timeout error fetching series {series_id}: {e}")
            raise APIConnectionError(f"Backend timeout or connection error: {e}")
        except httpx.HTTPError as e:
            logger.error(f"Error fetching series {series_id}: {e}")
            return None

    async def get_series_by_code(self, code: str) -> Optional[Dict[str, Any]]:
        clean_code = str(code).strip()
        # Direct check if it's numeric or s_id / s{id} / series_{id} / serial_{id}
        if clean_code.isdigit():
            return await self.get_series_by_id(int(clean_code))
        lower_code = clean_code.lower()
        if lower_code.startswith("s_") and lower_code[2:].isdigit():
            return await self.get_series_by_id(int(lower_code[2:]))
        if lower_code.startswith("s") and lower_code[1:].isdigit():
            return await self.get_series_by_id(int(lower_code[1:]))
        if lower_code.startswith("series_") and lower_code[7:].isdigit():
            return await self.get_series_by_id(int(lower_code[7:]))
        if lower_code.startswith("serial_") and lower_code[7:].isdigit():
            return await self.get_series_by_id(int(lower_code[7:]))

        try:
            response = await self.client.get(f"/series/code/{clean_code}")
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as e:
            logger.error(f"Network/timeout error fetching series by code {code}: {e}")
            raise APIConnectionError(f"Backend timeout or connection error: {e}")
        except httpx.HTTPError as e:
            logger.error(f"Error fetching series by code {code}: {e}")
            return None


    async def get_series_by_source(self, chat_id: int, topic_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        try:
            params = {"chat_id": chat_id}
            if topic_id is not None:
                params["topic_id"] = topic_id
            response = await self.client.get("/series/by-source", params=params)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error fetching series by source {chat_id}/{topic_id}: {e}")
            return None

    async def create_episode(self, season_id: int, episode_number: int, title: Optional[str] = None) -> Optional[Dict[str, Any]]:
        payload = {
            "season_id": season_id,
            "episode_number": episode_number
        }
        if title:
            payload["title"] = title
            
        try:
            response = await self.client.post(f"/series/seasons/{season_id}/episodes", json=payload)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error creating episode {episode_number} for season {season_id}: {e}")
            return None

    async def reserve_episodes(self, season_id: int, items: list[dict]) -> Optional[list[dict]]:
        import asyncio

        for attempt in range(2):
            try:
                response = await self.client.post(
                    f"/series/seasons/{season_id}/reserve-episodes",
                    json={"items": items},
                    timeout=45.0,
                )
                if response.status_code in (502, 503, 504) and attempt == 0:
                    logger.warning(f"Transient HTTP {response.status_code} reserving episodes for season {season_id}, retrying...")
                    await asyncio.sleep(1.0)
                    continue
                response.raise_for_status()
                return response.json()
            except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as e:
                if attempt == 0:
                    logger.warning(f"Transient network/timeout reserving episodes for season {season_id}, retrying: {e}")
                    await asyncio.sleep(1.0)
                    continue
                logger.error(f"Error reserving episodes for season {season_id} after retry: {e}")
                return None
            except httpx.HTTPError as e:
                resp = getattr(e, "response", None)
                detail = f" status={resp.status_code} body={resp.text[:250]}" if resp is not None else ""
                logger.error(f"Error reserving episodes for season {season_id}: {e}{detail}")
                return None
        return None


    async def get_active_channels(self) -> list[Dict[str, Any]]:
        try:
            response = await self.client.get("/channels/active")
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error fetching active channels: {e}")
            return []

    async def verify_channel_subscription(self, channel_id: int, user_id: int) -> bool:
        try:
            response = await self.client.post(
                f"/channels/{channel_id}/verify-subscriber",
                json={"user_id": user_id}
            )
            response.raise_for_status()
            data = response.json()
            return data.get("success", False)
        except httpx.HTTPError as e:
            logger.error(f"Error verifying subscription for channel {channel_id}: {e}")
            return False

    async def get_movies(
        self,
        skip: int = 0,
        limit: int = 10,
        page_id: Optional[int] = None,
        exclude_paged: bool = False,
        exclude_anime: bool = False,
    ) -> Dict[str, Any]:
        try:
            params: Dict[str, Any] = {"skip": skip, "limit": limit}
            if page_id:
                params["page_id"] = page_id
            if exclude_paged:
                params["exclude_paged"] = "true"
            if exclude_anime:
                params["exclude_anime"] = "true"
            response = await self.client.get("/movies", params=params)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error fetching movies: {e}")
            return {"items": [], "total": 0}

    async def get_series(
        self,
        skip: int = 0,
        limit: int = 10,
        page_id: Optional[int] = None,
        exclude_paged: bool = False,
        exclude_anime: bool = False,
    ) -> Dict[str, Any]:
        try:
            params: Dict[str, Any] = {"skip": skip, "limit": limit}
            if page_id:
                params["page_id"] = page_id
            if exclude_paged:
                params["exclude_paged"] = "true"
            if exclude_anime:
                params["exclude_anime"] = "true"
            response = await self.client.get("/series", params=params)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error fetching series: {e}")
            return {"items": [], "total": 0}

    async def search_movies(self, query: str, skip: int = 0, limit: int = 10) -> Dict[str, Any]:
        try:
            response = await self.client.get(
                "/movies/search",
                params={"q": query, "skip": skip, "limit": limit}
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error searching movies with query '{query}': {e}")
            return {"items": [], "total": 0}

    async def search_series(self, query: str, skip: int = 0, limit: int = 10) -> Dict[str, Any]:
        try:
            response = await self.client.get(
                "/series/search",
                params={"q": query, "skip": skip, "limit": limit}
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error searching series with query '{query}': {e}")
            return {"items": [], "total": 0}

    async def live_search(self, query: str, limit: int = 10) -> Dict[str, Any]:
        import asyncio

        for attempt in range(2):
            try:
                response = await self.client.get(
                    "/search/live",
                    params={"q": query, "limit": limit},
                    timeout=15.0,
                )
                if response.status_code in (502, 503, 504) and attempt == 0:
                    logger.warning(f"Transient HTTP {response.status_code} live searching '{query}', retrying...")
                    await asyncio.sleep(0.8)
                    continue
                response.raise_for_status()
                return response.json()
            except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as e:
                if attempt == 0:
                    logger.warning(f"Transient error live searching '{query}', retrying: {e}")
                    await asyncio.sleep(0.8)
                    continue
                logger.error(f"Network/timeout error live searching '{query}': {e}")
                raise APIConnectionError(f"Live search timeout or connection error: {e}")
            except httpx.HTTPError as e:
                resp = getattr(e, "response", None)
                status = getattr(resp, "status_code", None)
                logger.error(f"Error live searching with query '{query}' (status={status}): {e}")
                if status is not None and status >= 500:
                    raise APIConnectionError(f"Live search server error ({status}): {e}")
                return {"query": query, "total": 0, "results": []}
        raise APIConnectionError(f"Live search failed after retries for '{query}'")

    async def get_pages(self, skip: int = 0, limit: int = 100) -> Dict[str, Any]:
        try:
            response = await self.client.get("/pages", params={"skip": skip, "limit": limit})
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error fetching pages: {e}")
            return {"items": [], "total": 0}

    async def generate_login_token(self, telegram_id: int, first_name: Optional[str] = None, username: Optional[str] = None) -> Optional[str]:
        """
        Requests an access_token from /auth/bot-login (or /auth/dev-login as fallback).
        """
        payload = {
            "telegram_id": telegram_id,
            "first_name": first_name or "Foydalanuvchi",
            "username": username or "user"
        }
        
        # 1. Try secure /auth/bot-login via self.client (with X-Bot-Secret header)
        try:
            response = await self.client.post("/auth/bot-login", json=payload)
            if response.status_code == 200:
                data = response.json()
                token = data.get("access_token")
                if token:
                    return token
            logger.warning(f"Internal /auth/bot-login returned status {response.status_code}: {response.text}")
        except Exception as e:
            logger.warning(f"Internal /auth/bot-login failed: {e}")

        # 2. Fallback to /auth/dev-login in local development
        try:
            response = await self.client.post("/auth/dev-login", json=payload)
            if response.status_code == 200:
                data = response.json()
                token = data.get("access_token")
                if token:
                    return token
        except Exception as e:
            logger.debug(f"Dev-login fallback failed: {e}")

        # 3. Fallback via public Render backend
        headers = {}
        if settings.BOT_API_SECRET:
            headers["X-Bot-Secret"] = settings.BOT_API_SECRET
        public_url = "https://kinochi-project-alpha.onrender.com/api/v1/auth/bot-login"
        try:
            async with httpx.AsyncClient(timeout=10.0) as fallback_client:
                response = await fallback_client.post(public_url, json=payload, headers=headers)
                if response.status_code == 200:
                    data = response.json()
                    return data.get("access_token")
                logger.error(f"Fallback /auth/bot-login returned status {response.status_code}: {response.text}")
        except Exception as e:
            logger.error(f"Fallback /auth/bot-login failed: {e}")

        return None

    async def toggle_series_subscription(self, series_id: int, telegram_user_id: int) -> Dict[str, Any]:
        """Subscribes or unsubscribes a user to series new episode alerts."""
        try:
            resp = await self.client.post(f"/series/{series_id}/subscribe", json={"telegram_user_id": telegram_user_id})
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.error(f"Error toggling series subscription: {e}")
            return {"is_subscribed": False}

    async def check_series_subscription(self, series_id: int, telegram_user_id: int) -> bool:
        """Checks if user is subscribed to series new episode alerts."""
        try:
            resp = await self.client.get(f"/series/{series_id}/subscription-status", params={"telegram_user_id": telegram_user_id})
            if resp.status_code == 200:
                return resp.json().get("is_subscribed", False)
            return False
        except Exception as e:
            logger.error(f"Error checking series subscription: {e}")
            return False

    async def notify_new_episode(self, series_id: int, season_number: int, episode_number: int, display_code: str, episode_title: Optional[str] = None) -> bool:
        """Calls backend to notify all subscribers that a new episode is ready."""
        try:
            payload = {
                "season_number": season_number,
                "episode_number": episode_number,
                "display_code": display_code,
                "episode_title": episode_title
            }
            resp = await self.client.post(f"/series/{series_id}/notify-new-episode", json=payload)
            return resp.status_code == 200
        except Exception as e:
            logger.warning(f"Error calling notify_new_episode for series {series_id}: {e}")
            return False

    async def get_user_summary(self, telegram_id: int) -> Optional[Dict[str, Any]]:
        """Fetches complete user profile summary from backend."""
        try:
            resp = await self.client.get(f"/users/by-telegram/{telegram_id}/summary")
            if resp.status_code == 200:
                return resp.json()
            return None
        except Exception as e:
            logger.warning(f"Error fetching user summary for {telegram_id}: {e}")
            return None

    async def toggle_collection_subscription(self, collection_id: int, telegram_user_id: int) -> Dict[str, Any]:
        """Subscribes or unsubscribes a user to franchise / collection new item alerts."""
        try:
            resp = await self.client.post(
                f"/collections/{collection_id}/subscribe",
                json={"telegram_user_id": telegram_user_id}
            )
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.error(f"Error toggling collection subscription: {e}")
            return {"is_subscribed": False}

    async def check_collection_subscription(self, collection_id: int, telegram_user_id: int) -> bool:
        """Checks if user is subscribed to franchise / collection updates."""
        try:
            resp = await self.client.get(
                f"/collections/{collection_id}/subscription-status",
                params={"telegram_user_id": telegram_user_id}
            )
            if resp.status_code == 200:
                return resp.json().get("is_subscribed", False)
            return False
        except Exception as e:
            logger.error(f"Error checking collection subscription: {e}")
            return False

    async def notify_collection_new_item(
        self,
        collection_id: int,
        movie_id: Optional[int] = None,
        series_id: Optional[int] = None,
        custom_message: Optional[str] = None
    ) -> bool:
        """Calls backend to broadcast smart notification to all collection subscribers."""
        try:
            payload = {
                "movie_id": movie_id,
                "series_id": series_id,
                "custom_message": custom_message
            }
            resp = await self.client.post(f"/collections/{collection_id}/notify-new-item", json=payload)
            return resp.status_code == 200
        except Exception as e:
            logger.warning(f"Error calling notify_collection_new_item for collection {collection_id}: {e}")
            return False

    async def get_collections(
        self,
        franchise_only: bool = False,
        category_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Fetches active collections / franchises."""
        try:
            params = {}
            if franchise_only:
                params["franchise_only"] = "true"
            if category_type:
                params["category_type"] = category_type
            resp = await self.client.get("/collections", params=params)
            if resp.status_code == 200:
                return resp.json()
            return []
        except Exception as e:
            logger.warning(f"Error fetching collections: {e}")
            return []

    async def get_collection(self, slug_or_id: Union[str, int]) -> Optional[Dict[str, Any]]:
        """Fetches collection detail with items."""
        try:
            resp = await self.client.get(f"/collections/{slug_or_id}")
            if resp.status_code == 200:
                return resp.json()
            return None
        except Exception as e:
            logger.warning(f"Error fetching collection {slug_or_id}: {e}")
            return None

    async def check_user_banned(self, telegram_id: int) -> bool:
        """Checks if user is banned with 300-second TTL cache via lightweight /ban-status."""
        import time
        now = time.monotonic()
        stale_is_banned = None
        if telegram_id in self._ban_cache:
            is_banned, expire_at = self._ban_cache[telegram_id]
            if now < expire_at:
                return is_banned
            stale_is_banned = is_banned

        try:
            resp = await self.client.get(f"/users/by-telegram/{telegram_id}/ban-status")
            if resp.status_code == 200:
                is_banned = bool(resp.json().get("is_banned", False))
                self._ban_cache[telegram_id] = (is_banned, now + 300.0)
                return is_banned
            if resp.status_code == 404:
                summary = await self.get_user_summary(telegram_id)
                if summary and "user" in summary:
                    is_banned = bool(summary["user"].get("is_banned", False))
                    self._ban_cache[telegram_id] = (is_banned, now + 300.0)
                    return is_banned
        except Exception as e:
            logger.warning(f"Backend error during ban check for {telegram_id}: {e}")

        # Stale-while-error: If user was known to be banned, retain ban during backend outage
        if stale_is_banned is True:
            logger.warning(f"Stale ban cache retained for banned user {telegram_id} during backend outage")
            return True

        if stale_is_banned is None:
            logger.warning(f"Fail-open: unrecorded user {telegram_id} permitted access due to backend unavailability")

        return False

    def invalidate_ban_cache(self, telegram_id: int):
        self._ban_cache.pop(telegram_id, None)

    async def clear_user_history(self, telegram_id: int) -> bool:
        """Clears all watch history for user via backend API."""
        try:
            resp = await self.client.delete(f"/users/by-telegram/{telegram_id}/history")
            return resp.status_code in (200, 204)
        except Exception as e:
            logger.warning(f"Error clearing history for user {telegram_id}: {e}")
            return False

    async def submit_report(
        self,
        media_type: str,
        issue_type: str,
        movie_id: Optional[int] = None,
        series_id: Optional[int] = None,
        episode_id: Optional[int] = None,
        description: Optional[str] = None,
        telegram_user_id: Optional[int] = None,
    ) -> bool:
        """Submits an issue report for a movie, series, or episode."""
        try:
            data = {
                "media_type": media_type,
                "issue_type": issue_type,
            }
            if movie_id:
                data["movie_id"] = str(movie_id)
            if series_id:
                data["series_id"] = str(series_id)
            if episode_id:
                data["episode_id"] = str(episode_id)
            if description:
                data["description"] = description
            if telegram_user_id:
                data["telegram_user_id"] = str(telegram_user_id)

            resp = await self.client.post("/reports", data=data)
            return resp.status_code in (200, 201)
        except Exception as e:
            logger.warning(f"Error submitting report: {e}")
            return False

    async def external_search(self, query: str, media_type: str = "all", limit: int = 10) -> Dict[str, Any]:
        """Search TMDB/Kinopoisk external catalog via backend API."""
        try:
            resp = await self.client.get(
                "/content-requests/external-search",
                params={"q": query, "media_type": media_type, "limit": limit}
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as e:
            logger.warning(f"Error calling external search: {e}")
        return {"query": query, "total": 0, "results": []}

    async def submit_content_request(
        self,
        title: str,
        media_type: str = "movie",
        tmdb_id: Optional[int] = None,
        release_year: Optional[int] = None,
        poster_url: Optional[str] = None,
        overview: Optional[str] = None,
        preferred_language: str = "uz",
        telegram_user_id: Optional[int] = None,
        user_contact: Optional[str] = None
    ) -> Dict[str, Any]:
        """Submit a user content request for missing movie/series."""
        try:
            payload = {
                "title": title,
                "media_type": media_type,
                "tmdb_id": tmdb_id,
                "release_year": release_year,
                "poster_url": poster_url,
                "overview": overview,
                "preferred_language": preferred_language,
                "telegram_user_id": telegram_user_id,
                "user_contact": user_contact
            }
            resp = await self.client.post("/content-requests", json=payload)
            if resp.status_code in (200, 201):
                return resp.json()
        except Exception as e:
            logger.warning(f"Error submitting content request: {e}")
        return {"success": False, "message": "Xatolik yuz berdi"}

    async def act_on_smm_job(
        self,
        job_id: int,
        action: str = "approve",
        publish_now: bool = False,
        telegram_user_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Execute approve/publish/reject/recut on an SMM clip job via bot secret endpoint."""
        try:
            op = action if action in ("reject", "recut") else "approve"
            endpoint = f"/smm/bot/jobs/{job_id}/{op}"
            body: Dict[str, Any] = {} if op != "approve" else {"publish_now": publish_now}
            if telegram_user_id is not None:
                body["telegram_user_id"] = int(telegram_user_id)
            resp = await self.client.post(endpoint, json=body)
            if resp.status_code == 200:
                return resp.json()
        except Exception as e:
            logger.warning(f"Error acting on SMM job #{job_id} ({action}): {e}")
        return None

    async def register_broadcast_topic_media(
        self,
        file_id: str,
        label: Optional[str] = None,
        message_id: Optional[int] = None,
        topic_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Register a broadcast photo posted to the broadcasts archive topic (10002)."""
        try:
            payload = {
                "file_id": file_id,
                "label": label,
                "message_id": message_id,
                "topic_id": topic_id,
            }
            resp = await self.client.post("/broadcasts/topic-media", json=payload)
            if resp.status_code == 200:
                return resp.json()
            logger.warning("Failed to register broadcast topic media (%s): %s", resp.status_code, resp.text[:160])
        except Exception as e:
            logger.warning("Error registering broadcast topic media: %s", e)
        return None


api_client = APIClient()

