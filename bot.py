"""
LifeCoach Bot — Главный файл запуска
"""
import asyncio
import logging
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from config import BOT_TOKEN
from handlers import checkin, scores, goals, crisis, commands
from services.scheduler import start_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# KEEP-ALIVE сервер для Render
# ──────────────────────────────────────────────

async def handle_ping(request):
    return web.Response(text="I'm alive 🔥")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle_ping)
    app.router.add_get("/ping", handle_ping)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", 8080)
    await site.start()
    logger.info("Keep-alive server started on port 8080")


async def main():
    bot = Bot(token=BOT_TOKEN)
    storage = MemoryStorage()
    dp = Dispatcher(storage=storage)

    # Регистрируем роутеры
    dp.include_router(commands.router)
    dp.include_router(checkin.router)
    dp.include_router(scores.router)
    dp.include_router(goals.router)
    dp.include_router(crisis.router)

    # Запускаем keep-alive сервер и планировщик
    await start_web_server()
    await start_scheduler(bot)

    logger.info("🚀 LifeCoach Bot запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
