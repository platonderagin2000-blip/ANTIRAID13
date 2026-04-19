import discord
from discord.ext import commands
import json
import os
import logging
import asyncio
import re
import time
import uuid

# --- НАСТРОЙКИ ---
OWNER_ID = 1483538095939911871
DATA_FILE = 'data.json'

# --- ЛОГИРОВАНИЕ ---
logger = logging.getLogger('discord')
logger.setLevel(logging.INFO)
handler = logging.FileHandler(filename='logs.txt', encoding='utf-8', mode='a')
handler.setFormatter(logging.Formatter('%(asctime)s:%(levelname)s:%(name)s: %(message)s'))
logger.addHandler(handler)

# --- РЕГУЛЯРНЫЕ ВЫРАЖЕНИЯ ---
# Защита от ссылок-инвайтов, включая транслит и пробелы (d i s c o r d . g g)
INVITE_REGEX = re.compile(r'(?:d\s*i\s*s\s*c\s*o\s*r\s*d\s*(?:\.\s*g\s*g|a\s*p\s*p\s*\.\s*c\s*o\s*m\s*/\s*i\s*n\s*v\s*i\s*t\s*e)|d\s*i\s*s\s*c\s*o\s*r\s*d\s*.\s*m\s*e)', re.IGNORECASE)
# Защита от Zalgo (комбинируемые символы Unicode)
ZALGO_REGEX = re.compile(r'[\u0300-\u036F\u0483-\u0489\u1DC0-\u1DFF\u20D0-\u20FF\u2DE0-\u2DFF\uA640-\uA69F\uFE20-\uFE2F]')

# --- ИНИЦИАЛИЗАЦИЯ ДАННЫХ ---
default_data = {
    "trusted": [OWNER_ID],
    "banwords": [],
    "backups": {},
    "stats": {
        "preventive_bans": 0,
        "total_bans": 0,
        "deleted_channels": 0,
        "deleted_messages": 0,
        "total_raids": 0
    },
    "raid_mode": False
}

def load_data():
    if not os.path.exists(DATA_FILE):
        save_data(default_data)
    with open(DATA_FILE, 'r', encoding='utf-8') as f:
        try:
            return json.load(f)
        except:
            return default_data

def save_data(data):
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4)

db = load_data()

# --- КЛАСС БОТА ---
class RoflAntiRaid(commands.Bot):
    def __init__(self):
        intents = discord.Intents.all()
        super().__init__(command_prefix="?", intents=intents, help_command=None)
        self.start_time = time.time()
        self.owner_id = OWNER_ID

    async def setup_hook(self):
        await self.tree.sync()
        print("Слеш-команды синхронизированы.")

bot = RoflAntiRaid()

# --- ПРОВЕРКИ ---
def is_owner_or_trusted():
    async def predicate(ctx):
        if ctx.author.id == OWNER_ID or ctx.author.id in db["trusted"]:
            return True
        await ctx.send("У вас нет прав для использования этой команды.", ephemeral=True)
        return False
    return commands.check(predicate)

# --- ИВЕНТЫ (АВТОМОДЕРАЦИЯ И АНТИРЕЙД) ---
@bot.event
async def on_ready():
    print(f'Бот {bot.user} (ROFL ANTIRAID) успешно запущен!')
    logger.info("Бот запущен.")

@bot.event
async def on_message(message):
    if message.author.bot and message.author.id not in db["trusted"]:
        # Подозрительная активность от других ботов
        pass 

    if message.author.id not in db["trusted"] and not message.author.guild_permissions.administrator:
        content = message.content.lower()
        
        # 1. Проверка на инвайты
        if INVITE_REGEX.search(content):
            await message.delete()
            db["stats"]["deleted_messages"] += 1
            save_data(db)
            await message.channel.send(f"{message.author.mention}, отправка ссылок-инвайтов запрещена!", delete_after=5)
            logger.info(f"Удален инвайт от {message.author}.")
            return

        # 2. Проверка на Zalgo
        if ZALGO_REGEX.search(content):
            await message.delete()
            db["stats"]["deleted_messages"] += 1
            save_data(db)
            logger.info(f"Удален Zalgo-текст от {message.author}.")
            return

        # 3. Проверка на банворды
        for word in db["banwords"]:
            if word in content:
                await message.delete()
                db["stats"]["deleted_messages"] += 1
                try:
                    await message.author.ban(reason="Использование запрещенного слова")
                    db["stats"]["total_bans"] += 1
                    save_data(db)
                except discord.Forbidden:
                    pass
                logger.info(f"Пользователь {message.author} забанен за банворд.")
                return

    await bot.process_commands(message)

@bot.event
async def on_guild_channel_create(channel):
    # Простейшая защита от масс-создания каналов (рейда)
    # Если за короткое время создается много каналов - бот удаляет их параллельно
    if db["raid_mode"]:
        try:
            await channel.delete(reason="Антирейд: удаление спам-канала")
            db["stats"]["deleted_channels"] += 1
            save_data(db)
        except:
            pass

@bot.event
async def on_member_join(member):
    # Превентивный бан подозрительных ботов
    if member.bot and member.id not in db["trusted"]:
        try:
            await member.ban(reason="Антирейд: Превентивный бан незарегистрированного бота")
            db["stats"]["preventive_bans"] += 1
            db["stats"]["total_bans"] += 1
            save_data(db)
            
            # Уведомление владельцу
            owner = await bot.fetch_user(OWNER_ID)
            if owner:
                await owner.send(f"🚨 **ПРЕДУПРЕЖДЕНИЕ О РЕЙДЕ** 🚨\nПопытка захода незарегистрированного бота: {member.name}. Бот был автоматически заблокирован.")
        except:
            pass

# --- ГИБРИДНЫЕ КОМАНДЫ ---

@bot.hybrid_command(name="help", description="Справочник по функционалу бота")
async def help_cmd(ctx):
    embed = discord.Embed(title="Справочник ROFL ANTIRAID", color=discord.Color.red())
    embed.add_field(name="?status", value="Статус бота и статистика", inline=False)
    embed.add_field(name="?scan", value="Поиск плохих ботов", inline=False)
    embed.add_field(name="?backup / ?restore <ID>", value="Создание и восстановление бекапов", inline=False)
    embed.add_field(name="?purge", value="Очистка канала", inline=False)
    embed.add_field(name="?lockdown / ?unlock", value="Блокировка/Разблокировка сервера", inline=False)
    embed.add_field(name="?trust / ?untrust @user", value="Управление доверенными лицами", inline=False)
    embed.add_field(name="?reset", value="Сброс до заводских настроек", inline=False)
    embed.add_field(name="?addbanword / ?delbanword / ?banwords", value="Управление банвордами", inline=False)
    await ctx.send(embed=embed)

@bot.hybrid_command(name="status", description="Выводит статус и статистику бота")
async def status_cmd(ctx):
    uptime = int(time.time() - bot.start_time)
    hours, remainder = divmod(uptime, 3600)
    minutes, seconds = divmod(remainder, 60)
    
    lockdown = "Включен 🔴" if not ctx.guild.default_role.permissions.send_messages else "Выключен 🟢"
    raid_mode = "Включен 🔴" if db.get("raid_mode", False) else "Выключен 🟢"
    
    webhooks = len(await ctx.guild.webhooks())
    trusted_count = len(db["trusted"])
    
    embed = discord.Embed(title="📊 Статус ROFL ANTIRAID", color=discord.Color.blue())
    embed.add_field(name="Аптайм", value=f"{hours}ч {minutes}м {seconds}с", inline=True)
    embed.add_field(name="Локдаун", value=lockdown, inline=True)
    embed.add_field(name="Рейд-мод", value=raid_mode, inline=True)
    embed.add_field(name="Людей на сервере", value=str(ctx.guild.member_count), inline=True)
    embed.add_field(name="Вебхуков", value=str(webhooks), inline=True)
    embed.add_field(name="В белом списке", value=str(trusted_count), inline=True)
    
    stats = db["stats"]
    embed.add_field(name="Превентивных банов", value=str(stats["preventive_bans"]), inline=True)
    embed.add_field(name="Всего банов", value=str(stats["total_bans"]), inline=True)
    embed.add_field(name="Удалено каналов", value=str(stats["deleted_channels"]), inline=True)
    embed.add_field(name="Удалено сообщений", value=str(stats["deleted_messages"]), inline=True)
    embed.add_field(name="Пережито рейдов", value=str(stats["total_raids"]), inline=True)
    
    await ctx.send(embed=embed)

@bot.hybrid_command(name="scan", description="Сканирование сервера на поиск опасных ботов")
@is_owner_or_trusted()
async def scan_cmd(ctx):
    suspicious = []
    for member in ctx.guild.members:
        if member.bot and member.id not in db["trusted"]:
            suspicious.append(member.mention)
    
    if suspicious:
        await ctx.send(f"⚠️ Найдены подозрительные боты не из белого списка:\n{', '.join(suspicious)}\nРекомендуется выдать им бан.")
    else:
        await ctx.send("✅ Сервер чист, подозрительных ботов не найдено.")

@bot.hybrid_command(name="backup", description="Делает бекап сервера")
@is_owner_or_trusted()
async def backup_cmd(ctx):
    await ctx.send("⏳ Создаю бекап каналов и ролей...")
    backup_id = str(uuid.uuid4())[:8]
    
    backup_data = {
        "roles": [{"name": r.name, "color": r.color.value, "hoist": r.hoist, "mentionable": r.mentionable} for r in ctx.guild.roles if not r.is_default() and not r.is_bot_managed()],
        "channels": [{"name": c.name, "type": str(c.type), "category": c.category.name if c.category else None} for c in ctx.guild.channels]
    }
    
    db["backups"][backup_id] = backup_data
    save_data(db)
    await ctx.send(f"✅ Бекап успешно создан! ID: `{backup_id}`")

@bot.hybrid_command(name="restore", description="Восстанавливает состояние сервера из бекапа")
@is_owner_or_trusted()
async def restore_cmd(ctx, backup_id: str):
    if backup_id not in db["backups"]:
        return await ctx.send("❌ Бекап с таким ID не найден.")
    
    await ctx.send("⚠️ Начинаю процесс восстановления (это может занять время из-за лимитов Discord)...")
    data = db["backups"][backup_id]
    
    # Асинхронное удаление текущих каналов (максимально быстро)
    tasks = [channel.delete() for channel in ctx.guild.channels]
    await asyncio.gather(*tasks, return_exceptions=True)
    
    # Создание новых каналов из бекапа
    categories = {}
    for c in data["channels"]:
        if c["type"] == "category":
            cat = await ctx.guild.create_category(name=c["name"])
            categories[c["name"]] = cat
            
    for c in data["channels"]:
        cat = categories.get(c["category"])
        if c["type"] == "text":
            await ctx.guild.create_text_channel(name=c["name"], category=cat)
        elif c["type"] == "voice":
            await ctx.guild.create_voice_channel(name=c["name"], category=cat)
            
    # Запасной канал, чтобы не потерять сервер
    if not ctx.guild.text_channels:
        await ctx.guild.create_text_channel(name="system-restored")

@bot.hybrid_command(name="purge", description="Очищает канал от сообщений")
@is_owner_or_trusted()
async def purge_cmd(ctx, limit: int = 100):
    await ctx.channel.purge(limit=limit)
    await ctx.send(f"✅ Очищено {limit} сообщений.", delete_after=3)

@bot.hybrid_command(name="lockdown", description="Запрещает всем писать на сервере")
@is_owner_or_trusted()
async def lockdown_cmd(ctx):
    default_role = ctx.guild.default_role
    perms = default_role.permissions
    perms.send_messages = False
    await default_role.edit(permissions=perms, reason="Включен режим ЛОКДАУНА")
    
    db["raid_mode"] = True
    save_data(db)
    await ctx.send("🔒 **Режим ЛОКДАУНА активирован.** Обычные пользователи больше не могут отправлять сообщения.")

@bot.hybrid_command(name="unlock", description="Снимает режим локдауна")
@is_owner_or_trusted()
async def unlock_cmd(ctx):
    default_role = ctx.guild.default_role
    perms = default_role.permissions
    perms.send_messages = True
    await default_role.edit(permissions=perms, reason="Выключен режим ЛОКДАУНА")
    
    db["raid_mode"] = False
    save_data(db)
    await ctx.send("🔓 **Режим ЛОКДАУНА отключен.**")

@bot.hybrid_command(name="trust", description="Добавляет в белый список")
@is_owner_or_trusted()
async def trust_cmd(ctx, user: discord.User):
    if user.id not in db["trusted"]:
        db["trusted"].append(user.id)
        save_data(db)
        await ctx.send(f"✅ {user.mention} добавлен в доверенный список.")
    else:
        await ctx.send("Этот пользователь уже в списке.")

@bot.hybrid_command(name="untrust", description="Удаляет из белого списка")
@is_owner_or_trusted()
async def untrust_cmd(ctx, user: discord.User):
    if user.id == OWNER_ID:
        return await ctx.send("❌ Нельзя удалить владельца из белого списка!")
    if user.id in db["trusted"]:
        db["trusted"].remove(user.id)
        save_data(db)
        await ctx.send(f"✅ {user.mention} удален из доверенного списка.")
    else:
        await ctx.send("Этого пользователя нет в списке.")

@bot.hybrid_command(name="reset", description="Сброс настроек бота")
@is_owner_or_trusted()
async def reset_cmd(ctx):
    global db
    db = {
        "trusted": [OWNER_ID],
        "banwords": [],
        "backups": {},
        "stats": default_data["stats"],
        "raid_mode": False
    }
    save_data(db)
    await ctx.send("🔄 Настройки бота успешно сброшены к заводским.")

@bot.hybrid_command(name="addbanword", description="Добавляет банворд")
@is_owner_or_trusted()
async def addbanword_cmd(ctx, word: str):
    word = word.lower()
    if word not in db["banwords"]:
        db["banwords"].append(word)
        save_data(db)
        await ctx.send(f"✅ Слово `{word}` добавлено в черный список.")
    else:
        await ctx.send("Это слово уже есть в списке.")

@bot.hybrid_command(name="delbanword", description="Удаляет банворд")
@is_owner_or_trusted()
async def delbanword_cmd(ctx, word: str):
    word = word.lower()
    if word in db["banwords"]:
        db["banwords"].remove(word)
        save_data(db)
        await ctx.send(f"✅ Слово `{word}` удалено из черного списка.")
    else:
        await ctx.send("Этого слова нет в списке.")

@bot.hybrid_command(name="banwords", description="Список банвордов")
@is_owner_or_trusted()
async def banwords_cmd(ctx):
    if not db["banwords"]:
        await ctx.send("Список банвордов пуст.")
    else:
        await ctx.send(f"📜 Список банвордов: {', '.join(db['banwords'])}")

# --- ЗАПУСК БОТА ---
bot.run('', log_handler=None)