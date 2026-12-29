from collections import OrderedDict
import hashlib
import httpx
import logging
import os
import asyncio
from typing import Tuple, Callable, Optional
from fastapi import HTTPException
from app.core.config import settings

logger = logging.getLogger(__name__)

class SendMessageResult:
    def __init__(
        self,
        success: bool,
        error: Optional[str] = None,
        is_unreachable: bool = False,
        file_id: Optional[str] = None,
        message_id: Optional[int] = None,
    ):
        self.success = success
        self.error = error
        self.is_unreachable = is_unreachable
        self.file_id = file_id
        self.message_id = message_id

    def __bool__(self) -> bool:
        return self.success

    def __iter__(self):
        yield self.success
        yield self.error
        yield self.is_unreachable


class TelegramClient:
    def __init__(self):
        self.bot_token = settings.BOT_TOKEN
        self.storage_channel_id = settings.STORAGE_CHANNEL_ID
        self.base_url = f"https://api.telegram.org/bot{self.bot_token}"
        self._pyrogram_app = None
        self._pyrogram_lock = asyncio.Lock()
        self._poster_cache: OrderedDict[str, Tuple[bytes, str]] = OrderedDict()
        self._poster_cache_bytes: int = 0
        self._poster_semaphores: dict[int, tuple[int, asyncio.Semaphore]] = {}
        self._poster_http_clients: dict[int, httpx.AsyncClient] = {}

    def clear_poster_cache(self) -> None:
        self._poster_cache.clear()
        self._poster_cache_bytes = 0

    def _get_poster_http_client(self) -> httpx.AsyncClient:
        try:
            loop_id = id(asyncio.get_running_loop())
        except RuntimeError:
            loop_id = 0
        client = self._poster_http_clients.get(loop_id)
        if client is None or client.is_closed:
            client = httpx.AsyncClient(
                timeout=20.0,
                limits=httpx.Limits(max_keepalive_connections=12, max_connections=24, keepalive_expiry=60.0),
            )
            self._poster_http_clients[loop_id] = client
        return client

    def _get_poster_semaphore(self) -> asyncio.Semaphore:
        limit = max(1, int(os.getenv("TG_POSTER_MAX_CONCURRENT", "6") or "6"))
        try:
            loop_id = id(asyncio.get_running_loop())
        except RuntimeError:
            loop_id = 0
        cached = self._poster_semaphores.get(loop_id)
        if cached is None or cached[0] != limit:
            sem = asyncio.Semaphore(limit)
            self._poster_semaphores[loop_id] = (limit, sem)
            return sem
        return cached[1]

    def _get_poster_cache(self, file_id: str) -> Optional[Tuple[bytes, str]]:
        hit = self._poster_cache.get(file_id)
        if hit is not None:
            self._poster_cache.move_to_end(file_id)
        return hit

    def _put_poster_cache(self, file_id: str, entry: Tuple[bytes, str]) -> None:
        max_bytes = max(0, int(os.getenv("TG_POSTER_CACHE_MAX_BYTES", str(24 * 1024 * 1024)) or "0"))
        max_entry = max(1, int(os.getenv("TG_POSTER_CACHE_MAX_ENTRY_BYTES", str(512 * 1024)) or "524288"))
        size = len(entry[0])
        if max_bytes <= 0 or size > max_bytes or (max_bytes > 4096 and size > max_entry):
            return
        old = self._poster_cache.pop(file_id, None)
        if old is not None:
            self._poster_cache_bytes -= len(old[0])
        while self._poster_cache and (self._poster_cache_bytes + size) > max_bytes:
            _, evicted = self._poster_cache.popitem(last=False)
            self._poster_cache_bytes -= len(evicted[0])
        self._poster_cache[file_id] = entry
        self._poster_cache_bytes += size

    async def get_pyrogram_client(self):
        """
        Returns a persistent singleton Pyrogram Client to prevent
        expensive MTProto handshakes on every upload and eliminate FloodWait risks.
        """
        if not self.bot_token or not settings.TELEGRAM_API_ID or not settings.TELEGRAM_API_HASH:
            return None
        async with self._pyrogram_lock:
            if self._pyrogram_app is None or not getattr(self._pyrogram_app, "is_connected", False):
                from pyrogram import Client
                self._pyrogram_app = Client(
                    "kinochi_uploader",
                    api_id=settings.TELEGRAM_API_ID,
                    api_hash=settings.TELEGRAM_API_HASH,
                    bot_token=self.bot_token,
                    in_memory=True
                )
                await self._pyrogram_app.start()
            return self._pyrogram_app

    async def send_video_to_storage(
        self,
        tmp_path: str,
        filename: str,
        mime_type: str = "video/mp4",
        caption: Optional[str] = None,
        on_progress: Optional[Callable[[int], None]] = None,
    ) -> Tuple[str, int]:
        """
        Vaqtinchalik fayldan Telegram storage kanaliga video yuklaydi.
        RAM'ni tejash uchun faylni disk'dan o'qib, to'g'ridan-to'g'ri Pyrogram singleton orqali uzatadi.

        Args:
            tmp_path:    Disk'dagi vaqtinchalik fayl yo'li (/tmp/...)
            filename:    Original fayl nomi
            mime_type:   Video MIME turi
            caption:     (ixtiyoriy) Video ostidagi qisqa matn
            on_progress: (ixtiyoriy) 0-100 oralig'ida progress callback
        """
        if not self.bot_token or not self.storage_channel_id:
            raise HTTPException(status_code=500, detail="Telegram konfiguratsiyasi topilmadi (.env).")
        if not settings.TELEGRAM_API_ID or not settings.TELEGRAM_API_HASH:
            raise HTTPException(status_code=500, detail="TELEGRAM_API_ID yoki TELEGRAM_API_HASH topilmadi (.env).")

        from pyrogram import enums

        app = await self.get_pyrogram_client()
        if not app:
            raise HTTPException(status_code=500, detail="Telegram uploader initialization error.")

        try:
            async def progress(current, total):
                if on_progress and total:
                    pct = int(current / total * 100)
                    on_progress(pct)

            # Convert storage_channel_id to int if it's numeric, otherwise keep as string (e.g. @channel)
            chat_id = self.storage_channel_id
            if isinstance(chat_id, str) and chat_id.lstrip('-').isdigit():
                chat_id = int(chat_id)

            message = await app.send_video(
                chat_id=chat_id,
                video=tmp_path,
                file_name=filename,
                caption=caption,
                parse_mode=enums.ParseMode.HTML if caption else None,
                progress=progress
            )
            
            if not message or not message.video:
                raise HTTPException(status_code=500, detail="Telegram video qabul qilmadi (Noma'lum xato).")
                
            return message.video.file_id, message.id

        except Exception as e:
            logger.error(f"Telegram upload generic error via Pyrogram: {str(e)}", exc_info=True)
            raise HTTPException(status_code=500, detail=f"Telegram bilan aloqada xato: {str(e)}")
        finally:
            # Vaqtinchalik faylni har qanday holatda o'chiramiz
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
                    logger.info(f"Tmp file removed: {tmp_path}")
            except Exception as cleanup_err:
                logger.warning(f"Could not remove tmp file {tmp_path}: {cleanup_err}")

    async def get_video_meta_from_message(self, message_id: int, source_url: Optional[str] = None) -> dict:
        """
        Inspect a Telegram message by forwarding it temporarily to storage channel,
        returning {'file_id', 'duration', 'file_size'}.
        """
        if not self.bot_token or not self.storage_channel_id:
            raise HTTPException(status_code=500, detail="Telegram configuration is missing (.env)")

        from_chat_id = self.storage_channel_id
        target_message_id = message_id

        if source_url:
            from app.utils.telegram_link_parser import parse_telegram_link
            try:
                parsed = parse_telegram_link(source_url)
                if parsed.get("chat_id"):
                    from_chat_id = parsed["chat_id"]
                if parsed.get("message_id"):
                    target_message_id = parsed["message_id"]
            except ValueError:
                pass # If parsing fails, fallback to storage_channel_id and message_id

        url_forward = f"{self.base_url}/forwardMessage"
        data_forward = {
            "chat_id": self.storage_channel_id,
            "from_chat_id": from_chat_id,
            "message_id": target_message_id,
            "disable_notification": True
        }

        async with httpx.AsyncClient() as client:
            try:
                # 1. Forward the message to get the Message object
                response = None
                for attempt in range(2):
                    try:
                        response = await client.post(url_forward, json=data_forward, timeout=60.0)
                        break
                    except (httpx.ReadTimeout, httpx.ConnectTimeout):
                        if attempt == 1:
                            raise
                        await asyncio.sleep(1.0)
                result = response.json()
                
                if not response.is_success or not result.get("ok"):
                    error_desc = result.get('description', 'Unknown error')
                    if "message to forward not found" in error_desc.lower():
                        raise HTTPException(status_code=404, detail="Ko'rsatilgan xabar topilmadi.")
                    logger.error(f"Telegram forwardMessage error: {error_desc}")
                    raise HTTPException(status_code=400, detail=f"Xabarni tekshirishda xatolik: {error_desc}")
                
                message = result["result"]
                new_message_id = message["message_id"]
                
                # 2. Extract video file_id, duration, and file_size
                file_id = None
                duration = None
                file_size = None
                if "video" in message:
                    file_id = message["video"]["file_id"]
                    duration = message["video"].get("duration")
                    file_size = message["video"].get("file_size")
                elif "document" in message and message["document"].get("mime_type", "").startswith("video/"):
                    file_id = message["document"]["file_id"]
                    file_size = message["document"].get("file_size")
                
                # 3. Immediately delete the forwarded message
                url_delete = f"{self.base_url}/deleteMessage"
                await client.post(url_delete, json={
                    "chat_id": self.storage_channel_id,
                    "message_id": new_message_id
                }, timeout=5.0)
                
                # 4. Check if we found a video
                if not file_id:
                    raise HTTPException(status_code=400, detail="Bu xabar video emas. Qaytadan tekshiring.")
                    
                return {"file_id": file_id, "duration": duration, "file_size": file_size}
                
            except httpx.HTTPStatusError as e:
                logger.error(f"Telegram forward HTTP error {e.response.status_code}")
                raise HTTPException(status_code=502, detail="Telegram API bilan bog'lanishda xatolik.")
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Telegram get_video generic error: {str(e)}", exc_info=True)
                raise HTTPException(status_code=500, detail="Kutilmagan xatolik yuz berdi.")

    async def get_video_file_id_from_message(self, message_id: int, source_url: Optional[str] = None) -> str:
        """Return only the Telegram file_id extracted from a message."""
        meta = await self.get_video_meta_from_message(message_id, source_url=source_url)
        return meta["file_id"]

    async def send_message(
        self,
        chat_id: int | str,
        text: str,
        reply_markup: Optional[dict] = None,
        message_thread_id: Optional[int] = None,
    ) -> SendMessageResult:
        if not self.bot_token:
            logger.error("BOT_TOKEN is missing")
            return SendMessageResult(False, error="BOT_TOKEN is missing")

        url = f"{self.base_url}/sendMessage"

        async with httpx.AsyncClient() as client:
            # First try HTML mode. If HTML syntax error occurs, retry with plain text (parse_mode=None).
            for parse_mode in ["HTML", None]:
                data = {"chat_id": chat_id, "text": text}
                if parse_mode:
                    data["parse_mode"] = parse_mode
                if reply_markup:
                    data["reply_markup"] = reply_markup
                if message_thread_id is not None and int(message_thread_id) > 0:
                    data["message_thread_id"] = int(message_thread_id)

                for attempt in range(3):
                    try:
                        response = await client.post(url, json=data, timeout=10.0)

                        if response.status_code == 429:
                            retry_after = 3
                            try:
                                retry_after = response.json().get("parameters", {}).get("retry_after", 3)
                            except Exception as parse_err:
                                logger.debug(f"retry_after parametrini ajratishda xatolik: {parse_err}")
                            logger.warning(f"Telegram flood wait {retry_after}s for chat {chat_id}")
                            await asyncio.sleep(retry_after + 1)
                            continue

                        response.raise_for_status()
                        result = response.json()
                        if not result.get("ok"):
                            desc = result.get("description", "Unknown error")
                            logger.error(f"Failed to send message to {chat_id}: {desc}")
                            is_unreachable = any(k in desc.lower() for k in ["blocked", "deactivated", "not found"])
                            return SendMessageResult(False, error=desc, is_unreachable=is_unreachable)

                        msg_id = result.get("result", {}).get("message_id")
                        return SendMessageResult(True, message_id=msg_id)

                    except httpx.HTTPStatusError as e:
                        try:
                            detail = e.response.json().get("description", e.response.text)
                        except Exception:
                            detail = e.response.text

                        # If HTML parse error and we tried HTML, fallback to plain text
                        if e.response.status_code == 400 and "can't parse entities" in detail.lower() and parse_mode == "HTML":
                            logger.warning(f"HTML parse error sending message to {chat_id}. Retrying as plain text...")
                            break  # exit retry loop to try next parse_mode

                        if e.response.status_code == 429:
                            retry_after = 3
                            try:
                                retry_after = e.response.json().get("parameters", {}).get("retry_after", 3)
                            except Exception as parse_err:
                                logger.debug(f"retry_after parametrini ajratishda xatolik: {parse_err}")
                            logger.warning(f"Telegram flood wait {retry_after}s for chat {chat_id}")
                            await asyncio.sleep(retry_after + 1)
                            continue

                        is_unreachable = (
                            e.response.status_code == 403
                            or "blocked" in detail.lower()
                            or "deactivated" in detail.lower()
                            or "chat not found" in detail.lower()
                        )
                        logger.warning(f"HTTP error sending message to {chat_id} ({e.response.status_code}): {detail}")
                        return SendMessageResult(False, error=detail, is_unreachable=is_unreachable)

                    except Exception as e:
                        logger.error(f"Generic error sending message to {chat_id}: {str(e)}")
                        return SendMessageResult(False, error=str(e), is_unreachable=False)

            return SendMessageResult(False, error="Failed after attempts", is_unreachable=False)


    async def send_photo_url_or_file(
        self,
        chat_id: int | str,
        photo: str,
        caption: Optional[str] = None,
        reply_markup: Optional[dict] = None,
    ) -> SendMessageResult:
        """
        Sends photo via URL or Telegram file_id.
        Returns SendMessageResult with cached file_id on success.
        """
        if not self.bot_token:
            logger.error("BOT_TOKEN is missing")
            return SendMessageResult(False, error="BOT_TOKEN is missing")

        url = f"{self.base_url}/sendPhoto"

        async with httpx.AsyncClient() as client:
            for parse_mode in ["HTML", None]:
                data = {"chat_id": str(chat_id), "photo": photo}
                if caption:
                    data["caption"] = caption[:1024]
                if parse_mode:
                    data["parse_mode"] = parse_mode
                if reply_markup:
                    data["reply_markup"] = reply_markup

                for attempt in range(3):
                    try:
                        response = await client.post(url, json=data, timeout=20.0)

                        if response.status_code == 429:
                            retry_after = 3
                            try:
                                retry_after = response.json().get("parameters", {}).get("retry_after", 3)
                            except Exception as err:
                                logger.debug("Could not parse retry_after from 429 response: %s", err)
                            logger.warning(f"Telegram flood wait {retry_after}s for chat {chat_id}")
                            await asyncio.sleep(retry_after + 1)
                            continue

                        response.raise_for_status()
                        result = response.json()
                        if not result.get("ok"):
                            desc = result.get("description", "Unknown error")
                            logger.error(f"Failed to send photo to {chat_id}: {desc}")
                            is_unreachable = any(k in desc.lower() for k in ["blocked", "deactivated", "not found"])
                            return SendMessageResult(False, error=desc, is_unreachable=is_unreachable)

                        # Extract Telegram file_id for subsequent recipients
                        cached_file_id = None
                        result_data = result.get("result", {})
                        if "photo" in result_data and isinstance(result_data["photo"], list) and result_data["photo"]:
                            cached_file_id = result_data["photo"][-1].get("file_id")

                        msg_id = result_data.get("message_id")
                        return SendMessageResult(True, file_id=cached_file_id, message_id=msg_id)

                    except httpx.HTTPStatusError as e:
                        try:
                            detail = e.response.json().get("description", e.response.text)
                        except Exception:
                            detail = e.response.text

                        if e.response.status_code == 400 and "can't parse entities" in detail.lower() and parse_mode == "HTML":
                            logger.warning(f"HTML parse error sending photo to {chat_id}. Retrying plain text...")
                            break

                        if e.response.status_code == 429:
                            retry_after = 3
                            try:
                                retry_after = e.response.json().get("parameters", {}).get("retry_after", 3)
                            except Exception as err:
                                logger.debug("Could not parse retry_after from 429 error response: %s", err)
                            logger.warning(f"Telegram flood wait {retry_after}s for chat {chat_id}")
                            await asyncio.sleep(retry_after + 1)
                            continue

                        is_unreachable = (
                            e.response.status_code == 403
                            or "blocked" in detail.lower()
                            or "deactivated" in detail.lower()
                            or "chat not found" in detail.lower()
                        )
                        logger.warning(f"HTTP error sending photo to {chat_id} ({e.response.status_code}): {detail}")
                        return SendMessageResult(False, error=detail, is_unreachable=is_unreachable)

                    except Exception as e:
                        logger.error(f"Generic error sending photo to {chat_id}: {str(e)}")
                        return SendMessageResult(False, error=str(e), is_unreachable=False)

            return SendMessageResult(False, error="Failed after attempts", is_unreachable=False)

    async def send_video_url_or_file(
        self,
        chat_id: int | str,
        video: str,
        caption: Optional[str] = None,
        reply_markup: Optional[dict] = None,
    ) -> SendMessageResult:
        """
        Sends video via URL or Telegram file_id.
        Returns SendMessageResult with cached file_id on success.
        """
        if not self.bot_token:
            logger.error("BOT_TOKEN is missing")
            return SendMessageResult(False, error="BOT_TOKEN is missing")

        url = f"{self.base_url}/sendVideo"

        async with httpx.AsyncClient() as client:
            for parse_mode in ["HTML", None]:
                data = {"chat_id": str(chat_id), "video": video}
                if caption:
                    data["caption"] = caption[:1024]
                if parse_mode:
                    data["parse_mode"] = parse_mode
                if reply_markup:
                    data["reply_markup"] = reply_markup

                for attempt in range(3):
                    try:
                        response = await client.post(url, json=data, timeout=30.0)

                        if response.status_code == 429:
                            retry_after = 3
                            try:
                                retry_after = response.json().get("parameters", {}).get("retry_after", 3)
                            except Exception as err:
                                logger.debug("Could not parse retry_after from 429 response: %s", err)
                            logger.warning(f"Telegram flood wait {retry_after}s for chat {chat_id}")
                            await asyncio.sleep(retry_after + 1)
                            continue

                        response.raise_for_status()
                        result = response.json()
                        if not result.get("ok"):
                            desc = result.get("description", "Unknown error")
                            logger.error(f"Failed to send video to {chat_id}: {desc}")
                            is_unreachable = any(k in desc.lower() for k in ["blocked", "deactivated", "not found"])
                            return SendMessageResult(False, error=desc, is_unreachable=is_unreachable)

                        cached_file_id = None
                        result_data = result.get("result", {})
                        if "video" in result_data and isinstance(result_data["video"], dict):
                            cached_file_id = result_data["video"].get("file_id")

                        msg_id = result_data.get("message_id")
                        return SendMessageResult(True, file_id=cached_file_id, message_id=msg_id)

                    except httpx.HTTPStatusError as e:
                        try:
                            detail = e.response.json().get("description", e.response.text)
                        except Exception:
                            detail = e.response.text

                        if e.response.status_code == 400 and "can't parse entities" in detail.lower() and parse_mode == "HTML":
                            logger.warning(f"HTML parse error sending video to {chat_id}. Retrying plain text...")
                            break

                        if e.response.status_code == 429:
                            retry_after = 3
                            try:
                                retry_after = e.response.json().get("parameters", {}).get("retry_after", 3)
                            except Exception as err:
                                logger.debug("Could not parse retry_after from 429 error response: %s", err)
                            logger.warning(f"Telegram flood wait {retry_after}s for chat {chat_id}")
                            await asyncio.sleep(retry_after + 1)
                            continue

                        is_unreachable = (
                            e.response.status_code == 403
                            or "blocked" in detail.lower()
                            or "deactivated" in detail.lower()
                            or "chat not found" in detail.lower()
                        )
                        logger.warning(f"HTTP error sending video to {chat_id} ({e.response.status_code}): {detail}")
                        return SendMessageResult(False, error=detail, is_unreachable=is_unreachable)

                    except Exception as e:
                        logger.error(f"Generic error sending video to {chat_id}: {str(e)}")
                        return SendMessageResult(False, error=str(e), is_unreachable=False)

            return SendMessageResult(False, error="Failed after attempts", is_unreachable=False)

    async def _create_topic_via_userbot(self, chat_id: int | str, name: str) -> Optional[int]:
        try:
            from scraper.telethon_moderator_pipeline import create_telethon_client
            from telethon.tl.functions.messages import CreateForumTopicRequest
            import random

            client = create_telethon_client()
            await client.connect()
            try:
                cid = int(chat_id) if (isinstance(chat_id, int) or (isinstance(chat_id, str) and chat_id.lstrip('-').isdigit())) else chat_id
                peer = await client.get_input_entity(cid)
                r_id = random.randint(1, 2**31 - 1)
                res = await client(CreateForumTopicRequest(
                    peer=peer,
                    title=name.strip()[:128],
                    random_id=r_id
                ))
                for u in getattr(res, 'updates', []):
                    if hasattr(u, 'message') and hasattr(u.message, 'id'):
                        return u.message.id
                    elif hasattr(u, 'id'):
                        return u.id
            finally:
                await client.disconnect()
        except Exception as e:
            logger.error(f"Userbot create_forum_topic fallback xatosi: {e}")
        return None

    async def _send_topic_msg_via_userbot(self, chat_id: int | str, message_thread_id: int, text: str) -> int:
        try:
            from scraper.telethon_moderator_pipeline import create_telethon_client
            client = create_telethon_client()
            await client.connect()
            try:
                cid = int(chat_id) if (isinstance(chat_id, int) or (isinstance(chat_id, str) and chat_id.lstrip('-').isdigit())) else chat_id
                sent = await client.send_message(
                    cid,
                    message=text,
                    reply_to=message_thread_id,
                    parse_mode="html"
                )
                if sent:
                    return sent.id
            finally:
                await client.disconnect()
        except Exception as e:
            logger.error(f"Userbot send_topic_message fallback xatosi: {e}")
        return 0

    async def create_forum_topic(self, chat_id: int | str, name: str) -> int:
        """
        Telegram superguruhda yangi forum topic ochadi.
        Bot API ishlamasa avtomatik Userbot (Telethon) orqali ochadi.
        Qaytaradi: message_thread_id (int).
        """
        safe_name = name.strip()[:128]

        # 1. Bot API orqali urinib ko'rish (429 / vaqtinchalik timeout retry bilan)
        if self.bot_token:
            url = f"{self.base_url}/createForumTopic"
            payload = {"chat_id": chat_id, "name": safe_name}
            for attempt in range(3):
                try:
                    async with httpx.AsyncClient(timeout=15.0) as client:
                        resp = await client.post(url, json=payload)
                        if resp.status_code == 200:
                            data = resp.json()
                            if data.get("ok"):
                                return data["result"]["message_thread_id"]
                        if resp.status_code == 429 and attempt < 2:
                            retry_after = 1.0
                            try:
                                retry_after = float(resp.json().get("parameters", {}).get("retry_after", 1))
                            except Exception:
                                pass
                            await asyncio.sleep(min(10.0, max(0.0, retry_after)))
                            continue
                        logger.warning(f"Telegram Bot API orqali topic ochib bo'lmadi (HTTP {resp.status_code}: {resp.text}). Userbot'ga o'tilmoqda...")
                        break
                except (httpx.TimeoutException, httpx.ConnectError) as e:
                    if attempt < 2:
                        logger.warning(f"Telegram Bot API createForumTopic timeout ({attempt + 1}/3): {e}")
                        await asyncio.sleep(1.0)
                        continue
                    logger.warning(f"Telegram Bot API so'rovida xatolik: {e}. Userbot'ga o'tilmoqda...")
                except Exception as e:
                    logger.warning(f"Telegram Bot API so'rovida xatolik: {e}. Userbot'ga o'tilmoqda...")
                    break

        # 2. Userbot fallback
        userbot_tid = await self._create_topic_via_userbot(chat_id=chat_id, name=safe_name)
        if userbot_tid:
            logger.info(f"✅ Forum Topic Userbot orqali ochildi (Thread ID: {userbot_tid})")
            return userbot_tid

        raise HTTPException(
            status_code=400,
            detail="Topic ochib bo'lmadi. Bot yoki Userbotda guruhda 'Manage Topics' huquqi borligini tekshiring."
        )

    async def send_topic_message(
        self, chat_id: int | str, message_thread_id: int, text: str, parse_mode: str = "HTML"
    ) -> int:
        """
        Topic ichiga xabar yuboradi.
        Qaytaradi: yuborilgan xabarning message_id si (0 agar xato bo'lsa).
        """
        if self.bot_token:
            url = f"{self.base_url}/sendMessage"
            payload = {
                "chat_id": chat_id,
                "message_thread_id": message_thread_id,
                "text": text,
                "parse_mode": parse_mode,
            }
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.post(url, json=payload)
                    if resp.status_code == 200:
                        data = resp.json()
                        if data.get("ok"):
                            return data["result"]["message_id"]
            except Exception as e:
                logger.warning(f"send_topic_message Bot API error: {e}")

        # Userbot fallback
        return await self._send_topic_msg_via_userbot(
            chat_id=chat_id,
            message_thread_id=message_thread_id,
            text=text
        )

    async def send_photo_with_result(
        self,
        chat_id: int | str,
        photo_bytes: bytes,
        filename: str = "screenshot.jpg",
        caption: Optional[str] = None,
        reply_markup: Optional[dict] = None,
        parse_mode: str = "HTML",
        message_thread_id: Optional[int] = None,
    ) -> SendMessageResult:
        """Telegram chat yoki forum topiciga rasm yuborib, file_id ni qaytaradi."""
        if not self.bot_token:
            logger.error("BOT_TOKEN is missing")
            return SendMessageResult(False, "BOT_TOKEN is missing")

        url = f"{self.base_url}/sendPhoto"
        data = {"chat_id": str(chat_id)}
        if message_thread_id is not None:
            data["message_thread_id"] = str(message_thread_id)
        if parse_mode:
            data["parse_mode"] = parse_mode
        if caption:
            data["caption"] = caption[:1024]
        if reply_markup:
            import json
            data["reply_markup"] = json.dumps(reply_markup)

        files = {"photo": (filename, photo_bytes)}
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, data=data, files=files)
                if resp.status_code != 200 or not resp.json().get("ok"):
                    if "can't parse entities" in resp.text.lower() and parse_mode:
                        data.pop("parse_mode", None)
                        resp = await client.post(url, data=data, files={"photo": (filename, photo_bytes)})
                if resp.status_code == 200:
                    body = resp.json()
                    if body.get("ok"):
                        res_data = body.get("result") or {}
                        photos = res_data.get("photo") or []
                        file_id = photos[-1].get("file_id") if photos else None
                        return SendMessageResult(True, file_id=file_id, message_id=res_data.get("message_id"))
                logger.error(f"send_photo error ({resp.status_code}): {resp.text}")
                return SendMessageResult(False, resp.text)
        except Exception as e:
            logger.error(f"send_photo exception: {e}")
            return SendMessageResult(False, str(e))

    async def send_photo(
        self,
        chat_id: int | str,
        photo_bytes: bytes,
        filename: str = "screenshot.jpg",
        caption: Optional[str] = None,
        reply_markup: Optional[dict] = None,
        parse_mode: str = "HTML",
        message_thread_id: Optional[int] = None,
    ) -> bool:
        """Telegram chatiga rasm / skrinshot yuboradi."""
        res = await self.send_photo_with_result(
            chat_id=chat_id,
            photo_bytes=photo_bytes,
            filename=filename,
            caption=caption,
            reply_markup=reply_markup,
            parse_mode=parse_mode,
            message_thread_id=message_thread_id,
        )
        return res.success

    async def _download_bytes_with_token(
        self, client: httpx.AsyncClient, token: str, file_id: str
    ) -> Optional[Tuple[bytes, str]]:
        from app.core.cache import get_cache, set_cache

        tok_tag = hashlib.sha256(token.encode("utf-8")).hexdigest()[:8]
        cache_key = f"cache:tg_file_path:{tok_tag}:{file_id}"
        force_refresh = False

        for attempt in range(2):
            file_path: Optional[str] = None if force_refresh else await get_cache(cache_key)
            if not file_path:
                meta_resp = await client.get(f"https://api.telegram.org/bot{token}/getFile", params={"file_id": file_id})
                if meta_resp.status_code != 200 or not meta_resp.json().get("ok"):
                    logger.warning(f"Telegram getFile failed for {file_id}: {meta_resp.status_code}")
                    if meta_resp.status_code in {429, 500, 502, 503, 504} and attempt == 0:
                        await asyncio.sleep(0.25)
                        force_refresh = True
                        continue
                    return None
                file_path = (meta_resp.json().get("result") or {}).get("file_path")
                if not file_path:
                    return None
                await set_cache(cache_key, file_path, ttl_seconds=2700)

            dl_url = f"https://api.telegram.org/file/bot{token}/{file_path.lstrip('/')}"
            file_resp = await client.get(dl_url)
            if file_resp.status_code == 200:
                mime = "image/png" if file_path.lower().endswith(".png") else "image/jpeg"
                return file_resp.content, mime

            logger.warning(f"Telegram file download failed ({file_resp.status_code}) for {file_id}")
            if attempt == 0:
                force_refresh = True
                await asyncio.sleep(0.2)
                continue
            return None
        return None

    async def download_file_bytes(self, file_id: str) -> Optional[Tuple[bytes, str]]:
        """Telegram file_id bo'yicha fayl baytlarini LRU kesh, semaphore va fallback bilan yuklaydi."""
        if not file_id:
            return None
        cached = self._get_poster_cache(file_id)
        if cached is not None:
            return cached

        tokens: list[str] = []
        for raw_tok in (self.bot_token, os.getenv("LEGACY_BOT_TOKEN", "")):
            tok = (raw_tok or "").strip()
            if tok and tok not in tokens:
                tokens.append(tok)
        if not tokens:
            return None

        try:
            async with self._get_poster_semaphore():
                cached_after_wait = self._get_poster_cache(file_id)
                if cached_after_wait is not None:
                    return cached_after_wait
                client = self._get_poster_http_client()
                for tok in tokens:
                    res = await self._download_bytes_with_token(client, tok, file_id)
                    if res is not None:
                        self._put_poster_cache(file_id, res)
                        return res
        except Exception as e:
            logger.warning(f"download_file_bytes error for {file_id}: {e}")
        return None

    async def send_video(
        self,
        chat_id: int | str,
        video_bytes: bytes,
        filename: str = "video.mp4",
        caption: Optional[str] = None,
        reply_markup: Optional[dict] = None,
        parse_mode: str = "HTML",
        message_thread_id: Optional[int] = None,
    ) -> bool:
        """Telegram chatiga video yuboradi."""
        if not self.bot_token:
            logger.error("BOT_TOKEN is missing")
            return False

        url = f"{self.base_url}/sendVideo"
        data = {"chat_id": str(chat_id)}
        if parse_mode:
            data["parse_mode"] = parse_mode
        if caption:
            data["caption"] = caption[:1024]
        if message_thread_id is not None and int(message_thread_id) > 0:
            data["message_thread_id"] = str(int(message_thread_id))
        if reply_markup:
            import json
            data["reply_markup"] = json.dumps(reply_markup)

        files = {"video": (filename, video_bytes)}
        try:
            async with httpx.AsyncClient(timeout=90.0) as client:
                resp = await client.post(url, data=data, files=files)
                if resp.status_code == 200 and resp.json().get("ok"):
                    return True
                logger.error(f"send_video error ({resp.status_code}): {resp.text}")
                if "can't parse entities" in resp.text.lower() and parse_mode:
                    data.pop("parse_mode", None)
                    resp_retry = await client.post(url, data=data, files={"video": (filename, video_bytes)})
                    return resp_retry.status_code == 200 and resp_retry.json().get("ok")
                return False
        except Exception as e:
            logger.error(f"send_video exception: {e}")
            return False

    async def edit_forum_topic(self, chat_id: int | str, message_thread_id: int, name: str) -> bool:
        """Rename an existing Telegram forum topic via Bot API editForumTopic (best-effort)."""
        if not chat_id or not message_thread_id or not (name or "").strip() or not self.bot_token:
            return False
        url = f"{self.base_url}/editForumTopic"
        payload = {"chat_id": chat_id, "message_thread_id": int(message_thread_id), "name": name.strip()[:128]}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code == 200 and resp.json().get("ok"):
                    return True
                logger.warning("editForumTopic Bot API returned %s: %s", resp.status_code, resp.text[:200])
        except Exception as e:
            logger.warning("editForumTopic Bot API error: %s", e)
        return False

    async def delete_forum_topic(self, chat_id: int | str, message_thread_id: int) -> bool:
        """
        Telegram superguruhdagi forum topicni butunlay o'chiradi.
        Bot API yoki Userbot orqali o'chiradi.
        """
        if not chat_id or not message_thread_id:
            return False
        # 1. Bot API
        if self.bot_token:
            url = f"{self.base_url}/deleteForumTopic"
            payload = {"chat_id": chat_id, "message_thread_id": message_thread_id}
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(url, json=payload)
                    if resp.status_code == 200 and resp.json().get("ok"):
                        logger.info(f"✅ Forum topic {message_thread_id} bot orqali o'chirildi ({chat_id})")
                        return True
                    logger.warning(f"deleteForumTopic Bot API returned {resp.status_code}: {resp.text}")
            except Exception as e:
                logger.warning(f"deleteForumTopic Bot API error: {e}")

        # 2. Userbot fallback
        try:
            from scraper.telethon_moderator_pipeline import create_telethon_client
            from telethon.tl.functions.channels import DeleteTopicHistoryRequest
            client = create_telethon_client()
            await client.connect()
            try:
                cid = int(chat_id) if (isinstance(chat_id, int) or (isinstance(chat_id, str) and chat_id.lstrip('-').isdigit())) else chat_id
                peer = await client.get_input_entity(cid)
                await client(DeleteTopicHistoryRequest(channel=peer, top_msg_id=message_thread_id))
                logger.info(f"✅ Forum topic {message_thread_id} userbot orqali o'chirildi ({chat_id})")
                return True
            finally:
                await client.disconnect()
        except Exception as e:
            logger.warning(f"delete_forum_topic userbot error: {e}")
            return False

telegram_client = TelegramClient()


