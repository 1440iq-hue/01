import asyncio
import os
import discord
from discord.ext import commands
import imageio_ffmpeg
import yt_dlp

FFMPEG_EXECUTABLE = imageio_ffmpeg.get_ffmpeg_exe()

YTDL_OPTIONS = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "no_warnings": True,
    "default_search": "ytsearch",
    "ffmpeg_location": FFMPEG_EXECUTABLE,
}

FFMPEG_OPTIONS = {
    "before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn",
}

ytdl = yt_dlp.YoutubeDL(YTDL_OPTIONS)

intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True

bot = commands.Bot(command_prefix="!", intents=intents)
queues: dict[int, list[dict]] = {}


def get_queue(guild_id: int) -> list[dict]:
    if guild_id not in queues:
        queues[guild_id] = []
    return queues[guild_id]


async def extract_track(query: str) -> dict:
    loop = asyncio.get_running_loop()
    data = await loop.run_in_executor(
        None, lambda: ytdl.extract_info(query, download=False)
    )
    if "entries" in data and data["entries"]:
        data = data["entries"][0]
    return {
        "title": data.get("title") or "Без названия",
        "url": data["url"],
    }


def play_next(ctx: commands.Context):
    queue = get_queue(ctx.guild.id)
    vc = ctx.voice_client
    if not vc or not vc.is_connected():
        return
    if not queue:
        return

    track = queue.pop(0)
    source = discord.FFmpegPCMAudio(
        track["url"],
        executable=FFMPEG_EXECUTABLE,
        before_options=FFMPEG_OPTIONS["before_options"],
        options=FFMPEG_OPTIONS["options"],
    )

    def after_playing(error):
        if error:
            print(f"[PLAY-ERROR] {error}")
        fut = asyncio.run_coroutine_threadsafe(
            ctx.send(f"Ошибка воспроизведения: `{error}`")
            if error
            else asyncio.sleep(0),
            bot.loop,
        )
        try:
            fut.result(timeout=5)
        except Exception:
            pass
        play_next(ctx)

    vc.play(source, after=after_playing)
    asyncio.run_coroutine_threadsafe(
        ctx.send(f"Сейчас играет: **{track['title']}**"), bot.loop
    )


@bot.event
async def on_ready():
    print(f"[BOT] Запущен как {bot.user} | ffmpeg: {FFMPEG_EXECUTABLE}")


@bot.command(name="play")
async def play_cmd(ctx: commands.Context, *, query: str):
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Зайди сначала в голосовой канал.")
        return

    channel = ctx.author.voice.channel
    if not ctx.voice_client:
        await channel.connect()
    elif ctx.voice_client.channel != channel:
        await ctx.voice_client.move_to(channel)

    await ctx.send(f"Ищу: `{query}`...")
    try:
        track = await extract_track(query)
    except Exception as e:
        await ctx.send(f"Ошибка при получении трека: `{e}`")
        return

    queue = get_queue(ctx.guild.id)
    queue.append(track)

    if not ctx.voice_client.is_playing():
        play_next(ctx)
    else:
        await ctx.send(f"Добавлено в очередь: **{track['title']}**")


@bot.command(name="skip")
async def skip_cmd(ctx: commands.Context):
    if ctx.voice_client and ctx.voice_client.is_playing():
        ctx.voice_client.stop()
        await ctx.send("Трек пропущен.")


@bot.command(name="stop")
async def stop_cmd(ctx: commands.Context):
    get_queue(ctx.guild.id).clear()
    if ctx.voice_client:
        await ctx.voice_client.disconnect()
        await ctx.send("Остановлено и отключено.")


TOKEN = os.getenv("DISCORD_TOKEN") or os.getenv("BOT_TOKEN") or ""
if not TOKEN:
    raise RuntimeError("Не задан токен бота в переменных окружения (DISCORD_TOKEN / BOT_TOKEN).")

bot.run(TOKEN)