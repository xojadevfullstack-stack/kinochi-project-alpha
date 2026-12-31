"""Google Colab -> Cloudflare R2 video uploader (zero local bandwidth).

Colab cell 1:
    !pip -q install boto3 requests telethon

Colab cell 2:
    Paste and run this script. Enter your Cloudflare R2 credentials via getpass
    (never hardcode secrets in a notebook). It downloads a direct HTTP(S) video
    URL or a Telegram message link, uploads it to R2 with multipart support, and
    prints the public HTTPS URL to paste into the Admin Panel 'R2' button.
"""
import asyncio
import getpass
import mimetypes
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import boto3
from boto3.s3.transfer import TransferConfig
import requests


def _build_r2_client(account_id: str, access_key: str, secret_key: str):
    return boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="auto",
    )


def _download_http(url: str, dest: Path) -> Path:
    with requests.get(url, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in resp.iter_content(chunk_size=4 * 1024 * 1024):
                if chunk:
                    f.write(chunk)
    return dest


async def _download_telegram(tg_link: str, dest_dir: Path) -> Path:
    from telethon import TelegramClient

    api_id = int(getpass.getpass("Telegram API_ID: ").strip())
    api_hash = getpass.getpass("Telegram API_HASH: ").strip()

    match = re.match(r"^https?://t\.me/(?:c/(\d+)|([A-Za-z0-9_]+))/(\d+)", tg_link.strip())
    if not match:
        raise ValueError("Noto'g'ri t.me xabar linki. Masalan: https://t.me/channel/123")

    channel_id_str, username, msg_id_str = match.groups()
    entity = int(f"-100{channel_id_str}") if channel_id_str else username
    msg_id = int(msg_id_str)

    async with TelegramClient("colab_r2_session", api_id, api_hash) as client:
        msg = await client.get_messages(entity, ids=msg_id)
        if not msg or not msg.media:
            raise RuntimeError("Xabarda video topilmadi.")
        saved = await client.download_media(msg, file=str(dest_dir))
        if not saved:
            raise RuntimeError("Telegramdan yuklab bo'lmadi.")
        return Path(saved)


def upload_to_r2(local_path: Path, r2_key: str) -> str:
    account_id = getpass.getpass("Cloudflare ACCOUNT_ID: ").strip()
    access_key = getpass.getpass("R2 ACCESS_KEY_ID: ").strip()
    secret_key = getpass.getpass("R2 SECRET_ACCESS_KEY: ").strip()
    bucket = input("R2 bucket nomi: ").strip()
    public_base = input("R2 Public URL (masalan https://pub-xxxx.r2.dev): ").strip().rstrip("/")

    if local_path.suffix.lower() not in (".mp4", ".m4v", ".webm"):
        print(
            f"OGOHLANTIRISH: '{local_path.suffix}' formati hamma brauzerda (masalan iPhone) ochilmasligi mumkin. "
            "Imkon bo'lsa MP4 (H.264/AAC) yuklang."
        )

    content_type = mimetypes.guess_type(local_path.name)[0] or "video/mp4"
    client = _build_r2_client(account_id, access_key, secret_key)
    config = TransferConfig(multipart_threshold=16 * 1024 * 1024, multipart_chunksize=16 * 1024 * 1024)
    print(f"Yuklanmoqda: {local_path.name} ({local_path.stat().st_size / (1024 * 1024):.1f} MB) -> {r2_key}")
    client.upload_file(
        str(local_path),
        bucket,
        r2_key.lstrip("/"),
        ExtraArgs={
            "ContentType": content_type,
            "CacheControl": "public, max-age=31536000",
        },
        Config=config,
    )
    return f"{public_base}/{r2_key.lstrip('/')}"


def main() -> None:
    source = input("Video manbasi (to'g'ridan-to'g'ri https://... yoki t.me/... link): ").strip()
    r2_key = input("R2 dagi yo'l (masalan movies/boyka-4.mp4): ").strip().lstrip("/")
    work_dir = Path("/content/r2_tmp")
    work_dir.mkdir(parents=True, exist_ok=True)

    if "t.me/" in source:
        local_file = asyncio.run(_download_telegram(source, work_dir))
    else:
        parsed_name = os.path.basename(urlparse(source).path) or "video.mp4"
        local_file = _download_http(source, work_dir / parsed_name)

    public_url = upload_to_r2(local_file, r2_key)
    print("\nTAYYOR! Admin Paneldagi 'R2' tugmasiga shu havolani qo'ying:")
    print(public_url)


if __name__ == "__main__":
    main()
