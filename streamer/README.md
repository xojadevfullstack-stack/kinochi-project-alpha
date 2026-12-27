# MediaPlus MTProto Streamer (VPS Deploy)

Mustaqil video oqim mikroservisi (`206 Partial Content`, Multi-Bot Pyrogram Pool, Redis kesh, Caddy avtomatik HTTPS).

## 1. Tayyorgarlik
1. Domen panelida (Cloudflare / DNS) `stream.<domeningiz>` uchun `A` yozuvini VPS IP manziliga qarating (**Cloudflare'da DNS-only / kulrang bulut** holatida).
2. `@BotFather` orqali 3–5 ta yordamchi bot ochib, barchasini `STORAGE_CHANNEL_ID` kanaliga **Admin** qiling.

## 2. VPS da ishga tushirish (Ubuntu 22.04 / 24.04)
```bash
# Docker o'rnatish
curl -fsSL https://get.docker.com | sh

# Loyiha ichidan streamer/ papkasiga kirish
cd streamer
cp .env.example .env
nano .env  # STREAM_DOMAIN, STREAM_SIGNING_SECRET, TELEGRAM_API_ID, TELEGRAM_API_HASH, STREAM_BOT_TOKENS, CORS_ORIGINS ni to'ldiring

# Ishga tushirish (Redis + Streamer + Caddy HTTPS)
docker compose up -d --build
```

## 3. Tekshirish va Render ulash
1. `curl https://stream.<domeningiz>/health` -> `{"status":"ok","bots_connected":3}` qaytishi kerak.
2. Render `backend` Environment Variables ga qo'shing:
   - `STREAM_SERVICE_URL=https://stream.<domeningiz>`
   - `STREAM_SIGNING_SECRET=<VPS .env dagisi bilan 100% bir xil kalit>`
   - `CORS_ALLOWED_ORIGINS` ga asosiy domeningizni qo'shing.
