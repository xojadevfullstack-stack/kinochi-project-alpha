import asyncio
import json
import logging
import os
import sys
from collections.abc import Mapping
import uvicorn
from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(PROJECT_ROOT, "backend", ".env"), override=False)
load_dotenv(os.path.join(PROJECT_ROOT, "bot", ".env"), override=False)

# Ensure python path includes project root, backend, and bot directories
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
sys.path.append(os.path.join(PROJECT_ROOT, "backend"))
sys.path.append(os.path.join(PROJECT_ROOT, "bot"))

# ── Logging Configuration ──────────────────────────────────────────
def setup_global_logging():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


# ── Service Role & Worker Health Server ──────────────────────────
SERVICE_ROLE_PRESETS: dict[str, dict[str, bool]] = {
    "all": {"api": True, "bot": True, "redirect_bot": True, "catalog": True, "smm": True},
    "api_bot": {"api": True, "bot": True, "redirect_bot": True, "catalog": False, "smm": False},
    "catalog": {"api": False, "bot": False, "redirect_bot": False, "catalog": True, "smm": False},
    "smm": {"api": False, "bot": False, "redirect_bot": False, "catalog": False, "smm": True},
    "api": {"api": True, "bot": False, "redirect_bot": False, "catalog": False, "smm": False},
    "bot": {"api": False, "bot": True, "redirect_bot": True, "catalog": False, "smm": False},
}

_FLAG_ENV_MAP: dict[str, str] = {
    "api": "RUN_API",
    "bot": "RUN_LOCAL_BOT",
    "redirect_bot": "RUN_REDIRECT_BOT",
    "catalog": "RUN_CATALOG_WORKER",
    "smm": "RUN_SMM_WORKER",
}


def _parse_bool_env(raw: str) -> bool:
    return raw.strip().lower() not in {"false", "0", "no", "off", ""}


def resolve_runtime_flags(env: Mapping[str, str] | None = None) -> dict[str, str | bool]:
    """Resolve active runtime components from SERVICE_ROLE preset plus explicit RUN_* overrides."""
    source = os.environ if env is None else env
    role = (source.get("SERVICE_ROLE") or "all").strip().lower()
    if role not in SERVICE_ROLE_PRESETS:
        valid = ", ".join(sorted(SERVICE_ROLE_PRESETS))
        raise ValueError(f"Unsupported SERVICE_ROLE={role!r}. Valid values: {valid}")
    flags: dict[str, str | bool] = {"role": role, **SERVICE_ROLE_PRESETS[role]}
    for key, env_name in _FLAG_ENV_MAP.items():
        if env_name in source and source[env_name].strip() != "":
            flags[key] = _parse_bool_env(source[env_name])
    return flags


async def start_worker_health_server(host: str, port: int, role: str) -> asyncio.AbstractServer:
    """Start a minimal DB-free HTTP /health server so Render Free Web Services stay healthy."""
    payload = json.dumps({"status": "healthy", "mode": "worker", "role": role}).encode("utf-8")

    async def _handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await asyncio.wait_for(reader.read(1024), timeout=5.0)
            first_line = raw.split(b"\r\n", 1)[0].decode("latin-1", errors="ignore")
            parts = first_line.split(" ")
            method = parts[0].upper() if len(parts) >= 1 else ""
            path = parts[1].split("?", 1)[0] if len(parts) >= 2 else ""
            if method in {"GET", "HEAD"} and path in {"/", "/health"}:
                body = b"" if method == "HEAD" else payload
                response = (
                    b"HTTP/1.1 200 OK\r\n"
                    b"Content-Type: application/json\r\n"
                    + f"Content-Length: {len(payload)}\r\n".encode("ascii")
                    + b"Connection: close\r\n\r\n"
                    + body
                )
            else:
                not_found = b'{"detail":"Not Found"}'
                body = b"" if method == "HEAD" else not_found
                response = (
                    b"HTTP/1.1 404 Not Found\r\n"
                    b"Content-Type: application/json\r\n"
                    + f"Content-Length: {len(not_found)}\r\n".encode("ascii")
                    + b"Connection: close\r\n\r\n"
                    + body
                )
            writer.write(response)
            await writer.drain()
        except Exception as exc:
            logging.debug("Worker health connection error: %s", exc)
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception as exc:
                logging.debug("Worker health close error: %s", exc)

    return await asyncio.start_server(_handle_client, host=host, port=port)


async def run_worker_health_server(role: str) -> None:
    """Run minimal /health server on $PORT for worker-only Render services."""
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")
    server = await start_worker_health_server(host=host, port=port, role=role)
    logging.info("[WORKER_HEALTH] Listening on %s:%s (role=%s)", host, port, role)
    async with server:
        await server.serve_forever()


async def worker_keep_alive() -> None:
    """Self-ping RENDER_EXTERNAL_URL/health every 14m when FastAPI lifespan is not running."""
    url = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if not url:
        return
    import httpx

    ping_url = f"{url}/health"
    while True:
        await asyncio.sleep(14 * 60)
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await client.get(ping_url)
        except Exception as exc:
            logging.warning("Worker keep-alive ping failed: %s", exc)

# ── Uvicorn API Runner ───────────────────────────────────────────
async def run_api():
    try:
        logging.info("CHECKPOINT 3: run_api() funksiyasiga kirildi")
        port = int(os.environ.get("PORT", 8000))
        host = os.environ.get("HOST", "0.0.0.0")
        
        # Custom log config for uvicorn
        log_config = uvicorn.config.LOGGING_CONFIG.copy()
        for formatter in log_config["formatters"].values():
            if "fmt" in formatter:
                formatter["fmt"] = f"[API] {formatter['fmt']}"
        
        config = uvicorn.Config(
            "app.main:app", # The backend directory is in sys.path, so app.main:app should work
            host=host, 
            port=port, 
            log_config=log_config,
            workers=1, # Very important: 1 worker to save memory
            timeout_keep_alive=65,
            loop="asyncio"
        )
        server = uvicorn.Server(config)
        
        logging.info("CHECKPOINT 4: Uvicorn Server.serve() chaqirilmoqda")
        logging.info(f"CHECKPOINT 4b: PORT env = {os.environ.get('PORT')}, kodda ishlatilayotgan port = {port}")
        logging.info(f"CHECKPOINT 4c: Uvicorn log_config berilgan: ha, log_level={config.log_level}")
        logging.info(f"[API] Starting Uvicorn server on {host}:{port}")
        await server.serve()
        logging.info("CHECKPOINT 9: Uvicorn Server.serve() tugadi")
    except Exception:
        logging.error("run_api() ICHIDA XATO:", exc_info=True)
        raise

# ── Bot Supervisor ───────────────────────────────────────────────
MAX_BOT_RESTARTS = int(os.environ.get("MAX_BOT_RESTARTS", "5"))
BOT_RESTART_BASE_DELAY = float(os.environ.get("BOT_RESTART_BASE_DELAY", "2.0"))
BOT_RESTART_MAX_DELAY = float(os.environ.get("BOT_RESTART_MAX_DELAY", "60.0"))

async def supervised_run_bot():
    """
    Supervises run_bot():
    On an exception, logs the traceback and restarts it with exponential backoff
    (limited attempts up to MAX_BOT_RESTARTS). If all attempts are exhausted,
    exits with non-zero exit code so Render restarts the service.
    """
    from bot.main import run_bot
    try:
        from app.core.bot_status import set_bot_alive, set_bot_status
    except Exception:
        def set_bot_alive(v): pass
        def set_bot_status(v): pass

    max_attempts = int(os.environ.get("MAX_BOT_RESTARTS", "5"))
    base_delay = float(os.environ.get("BOT_RESTART_BASE_DELAY", "2.0"))
    max_delay = float(os.environ.get("BOT_RESTART_MAX_DELAY", "60.0"))

    attempts = 0
    delay = base_delay

    if os.environ.get("RUN_LOCAL_BOT", "true").lower() in ("false", "0", "no"):
        logging.info("[SUPERVISOR] Local bot polling o'chirilgan (RUN_LOCAL_BOT=false). Faqat FastAPI API ishlaydi.")
        while True:
            await asyncio.sleep(3600)

    while attempts < max_attempts:
        try:
            logging.info(f"[SUPERVISOR] Starting run_bot() (attempt {attempts + 1}/{max_attempts})...")
            set_bot_alive(True)
            await run_bot()
            set_bot_alive(False)
            logging.info("[SUPERVISOR] run_bot() completed normally.")
            return
        except (KeyboardInterrupt, asyncio.CancelledError):
            set_bot_alive(False)
            raise
        except Exception as exc:
            set_bot_alive(False)
            is_conflict = "conflict" in str(exc).lower() or "TelegramConflictError" in type(exc).__name__
            if is_conflict:
                logging.warning(
                    f"[SUPERVISOR] Telegram bot polling conflict (boshqa nusxa ishlamoqda). "
                    f"Bot polling {max_delay:.0f}s ga to'xtatildi. FastAPI API to'liq faol qoladi."
                )
                await asyncio.sleep(max_delay)
                continue
            attempts += 1
            logging.error(f"[SUPERVISOR] run_bot() crashed with exception (attempt {attempts}/{max_attempts}):", exc_info=True)
            if attempts >= max_attempts:
                set_bot_status("degraded")
                logging.critical(
                    f"[SUPERVISOR] run_bot() failed after {max_attempts} attempts. "
                    "Leaving FastAPI API alive in degraded mode instead of killing the process."
                )
                while True:
                    await asyncio.sleep(3600)
            logging.info(f"[SUPERVISOR] Restarting bot in {delay:.1f}s...")
            await asyncio.sleep(delay)
            delay = min(delay * 2, max_delay)
    set_bot_status("degraded")

async def safe_run_smm_worker():
    """Run supervised SMM worker while isolating startup/import faults from API and Bot."""
    try:
        from scraper.smm_worker import supervised_run_smm_worker

        await supervised_run_smm_worker()
    except (KeyboardInterrupt, asyncio.CancelledError):
        raise
    except Exception as exc:
        logging.error(f"[SUPERVISOR] SMM worker ishga tushmadi (API/Bot faol qoladi): {exc}", exc_info=True)
        while True:
            await asyncio.sleep(3600)


async def safe_run_redirect_bot():
    """Run legacy redirect bot alongside the main bot while isolating any faults."""
    try:
        from redirect_bot import supervised_run_redirect_bot

        await supervised_run_redirect_bot()
    except (KeyboardInterrupt, asyncio.CancelledError):
        raise
    except Exception as exc:
        logging.error(f"[SUPERVISOR] Redirect bot ishga tushmadi (asosiy Bot/API faol qoladi): {exc}", exc_info=True)
        while True:
            await asyncio.sleep(3600)


def should_run_standalone_channel_digest(flags: Mapping[str, str | bool]) -> bool:
    """Run lightweight channel digest/announcer loop on api_bot/api/bot when dedicated smm worker is off."""
    return not bool(flags.get("smm")) and (bool(flags.get("api")) or bool(flags.get("bot")))


async def run_standalone_channel_digest_tick() -> int:
    """Flush due channel_digest (and optional channel_announcer) directly without importing scraper.smm_worker."""
    from app.core.channel_digest import flush_due_channel_digest
    from app.infrastructure.db.session import async_session_factory

    ann_on = os.getenv("CHANNEL_ANNOUNCE_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
    dig_on = os.getenv("CHANNEL_DIGEST_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
    sent = 0
    async with async_session_factory() as db:
        if ann_on:
            from app.core.channel_announcer import flush_due_channel_announcements

            sent += await flush_due_channel_announcements(db)
        if dig_on:
            sent += await flush_due_channel_digest(db)
        await db.commit()
    return sent


async def safe_run_channel_digest_loop() -> None:
    """Run channel_digest + channel_announcer every 180s independently of SMM_AUTOPILOT_ENABLED."""
    from app.core.bot_status import record_digest_loop_tick

    interval = max(60, int(os.getenv("CHANNEL_DIGEST_POLL_SEC", "180") or "180"))
    startup_delay = max(0, int(os.getenv("CHANNEL_DIGEST_STARTUP_DELAY_SEC", "15") or "15"))
    record_digest_loop_tick(sent=0, error=None, running=True)
    if startup_delay > 0:
        await asyncio.sleep(startup_delay)
    while True:
        try:
            sent = await run_standalone_channel_digest_tick()
            record_digest_loop_tick(sent=sent, error=None, running=True)
            if sent:
                logging.info("[DIGEST_LOOP] Kanalga %s ta e'lon/dayjest yuborildi", sent)
        except (KeyboardInterrupt, asyncio.CancelledError):
            raise
        except Exception as exc:
            record_digest_loop_tick(sent=0, error=f"{type(exc).__name__}: {exc}", running=True)
            logging.warning("[DIGEST_LOOP] Kanal dayjest sikli xatosi (API/Bot faol qoladi): %s", exc)
        await asyncio.sleep(interval)


async def safe_run_catalog_worker():
    """Run Render-safe forward-only catalog worker while isolating startup/runtime faults."""
    try:
        from scraper.catalog_worker import supervised_run_catalog_worker

        await supervised_run_catalog_worker()
    except (KeyboardInterrupt, asyncio.CancelledError):
        raise
    except Exception as exc:
        logging.error(f"[SUPERVISOR] Catalog worker ishga tushmadi (asosiy Bot/API faol qoladi): {exc}", exc_info=True)
        while True:
            await asyncio.sleep(3600)


# ── Main Entrypoint ──────────────────────────────────────────────
async def main():
    setup_global_logging()
    logging.info("CHECKPOINT 1: run.py main() boshlandi")
    flags = resolve_runtime_flags(os.environ)
    logging.info("CHECKPOINT 1b: Runtime flags = %s", flags)

    # Patch BACKEND_API_URL to local port only when FastAPI API runs in this same container
    if flags["api"]:
        port = os.environ.get("PORT", "8000")
        backend_url = os.environ.get("BACKEND_API_URL", "http://127.0.0.1:8000/api/v1")
        if "localhost" in backend_url or "127.0.0.1" in backend_url:
            os.environ["BACKEND_API_URL"] = f"http://127.0.0.1:{port}/api/v1"

    tasks = []
    if flags["api"]:
        tasks.append(run_api())
    else:
        tasks.append(run_worker_health_server(str(flags["role"])))
        tasks.append(worker_keep_alive())
    if flags["bot"]:
        tasks.append(supervised_run_bot())
    if flags["redirect_bot"]:
        tasks.append(safe_run_redirect_bot())
    if flags["smm"]:
        tasks.append(safe_run_smm_worker())
    elif should_run_standalone_channel_digest(flags):
        tasks.append(safe_run_channel_digest_loop())
    if flags["catalog"]:
        tasks.append(safe_run_catalog_worker())

    logging.info("CHECKPOINT 2: %d ta faol komponent ishga tushirilmoqda (role=%s)", len(tasks), flags["role"])
    await asyncio.gather(*tasks)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Shutting down cleanly...")
