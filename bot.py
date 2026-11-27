import os
import re
import asyncio
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Optional

import aiohttp
import nextcord
from aiohttp import web
from nextcord import ButtonStyle, Embed, Interaction, SelectOption, TextInputStyle
from nextcord.ext import commands
from nextcord.ui import Modal, Select, TextInput, View


# =========================================================
# FALL IN LOVE SHOP
# Render Web Service + GitHub + cron-job.org
# =========================================================

SHOP_NAME = os.getenv("SHOP_NAME", "FALL IN LOVE SHOP")
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").strip()
VOUCHER_API_URL = os.getenv("VOUCHER_API_URL", "").strip()

TICKET_CHANNEL_URL = os.getenv(
    "TICKET_CHANNEL_URL",
    "https://discord.com/channels/1575445473525899274/1575453393139277884",
)

GUIDE_IMAGE_URL = os.getenv(
    "GUIDE_IMAGE_URL",
    "https://cdn.discordapp.com/attachments/889976848581287946/1193140899987865600/Herrscher.of.the.Void.full.2866346.gif",
)

ADMIN_USER_IDS = {
    int(value.strip())
    for value in os.getenv("ADMIN_USER_IDS", "").split(",")
    if value.strip().isdigit()
}

# Render Web Service uses PORT automatically.
PORT = int(os.getenv("PORT", "10000"))
HOST = "0.0.0.0"

# Set this to a persistent disk path if using one.
DB_PATH = os.getenv("DB_PATH", "data/shop.sqlite3")


ROLE_TIERS = [
    {
        "price": 399,
        "role_name": "VVIP Dev Unlimited",
        "benefits": (
            "สิ่งที่จะได้รับ **@VVIP 200 Baht** / **@VIP 100 Baht** / **@ยศ แชร์ดิส** "
            "และห้อง VIP สำหรับแจกของและพูดคุย พร้อมสิทธิ์เข้าถึงห้องต่าง ๆ ในดิส\n"
            "✨ **สิ่งที่จะได้รับเป็นพิเศษ** ✨\n"
            "• ส่วนลดค่าบริการเขียน Website / Code ทุกภาษา จำนวน 2 ครั้ง"
        ),
    },
    {
        "price": 200,
        "role_name": "VVIP 200 Baht",
        "benefits": (
            "สิ่งที่จะได้รับ **@VIP 100 Baht** / **@ยศ แชร์ดิส** "
            "และสิทธิ์เข้าห้อง VIP สำหรับแจกของและพูดคุย"
        ),
    },
    {
        "price": 100,
        "role_name": "VIP 100 Baht",
        "benefits": (
            "สิ่งที่จะได้รับ **@ยศ แชร์ดิส** "
            "และสิทธิ์เข้าห้อง VIP สำหรับแจกของและพูดคุย"
        ),
    },
]


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

log = logging.getLogger("fall-in-love-shop")

os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)

db_lock = asyncio.Lock()

health_runner = None
health_site = None
health_server_started = False


# =========================================================
# DATABASE
# =========================================================

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS used_vouchers (
                code TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                used_at TEXT NOT NULL
            )
        """)
        conn.commit()


def get_used_voucher(code: str):
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT user_id, amount, used_at FROM used_vouchers WHERE code = ?",
            (code,),
        ).fetchone()

    if not row:
        return None

    return {
        "user_id": row[0],
        "amount": row[1],
        "used_at": row[2],
    }


def save_used_voucher(code: str, user_id: int, amount: float) -> bool:
    """Save voucher only once."""

    if not code:
        return False

    with sqlite3.connect(DB_PATH) as conn:
        try:
            conn.execute(
                """
                INSERT INTO used_vouchers
                (code, user_id, amount, used_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    code,
                    user_id,
                    amount,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
            return True

        except sqlite3.IntegrityError:
            return False


# =========================================================
# VOUCHER
# =========================================================

def extract_voucher_code(url: str) -> Optional[str]:
    cleaned = url.strip()

    match = re.fullmatch(
        r"https?://gift\.truemoney\.com/campaign/\?(?:[^#]*&)?v=([A-Za-z0-9_-]+)(?:&[^#]*)?",
        cleaned,
        flags=re.IGNORECASE,
    )

    return match.group(1) if match else None


async def check_voucher_status(voucher_url: str, user_id: int):
    code = extract_voucher_code(voucher_url)

    if not code:
        return False, "รูปแบบลิงก์ซองอั่งเปาไม่ถูกต้อง", 0.0, None

    async with db_lock:
        previous = get_used_voucher(code)

        if previous:
            return (
                False,
                f"ซองนี้ถูกใช้งานไปแล้ว (User ID: {previous['user_id']}, เวลา: {previous['used_at']})",
                float(previous["amount"]),
                None,
            )

        if not VOUCHER_API_URL:
            return (
                False,
                "ยังไม่ได้ตั้งค่า VOUCHER_API_URL จึงยังตรวจสอบซอง TrueMoney จริงไม่ได้",
                0.0,
                None,
            )

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    VOUCHER_API_URL,
                    json={
                        "voucher_url": voucher_url,
                        "code": code,
                        "user_id": user_id,
                    },
                    timeout=aiohttp.ClientTimeout(total=20),
                ) as response:

                    if response.status != 200:
                        return (
                            False,
                            f"ระบบตรวจสอบซองตอบกลับ HTTP {response.status}",
                            0.0,
                            None,
                        )

                    data = await response.json(content_type=None)

            if not isinstance(data, dict) or not data.get("valid"):
                message = (
                    data.get("message", "ซองเสีย / หมดอายุ / ไม่สามารถรับซองได้")
                    if isinstance(data, dict)
                    else "รูปแบบผลตรวจสอบไม่ถูกต้อง"
                )

                amount = (
                    float(data.get("amount", 0) or 0)
                    if isinstance(data, dict)
                    else 0.0
                )

                return False, str(message), amount, None

            amount = float(data.get("amount", 0) or 0)

            if amount <= 0:
                return (
                    False,
                    "API ตรวจพบซอง แต่ไม่ได้ส่งยอดเงินที่ถูกต้องกลับมา",
                    amount,
                    None,
                )

            return True, "ตรวจสอบซองผ่านจาก API", amount, code

        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
            log.warning("Voucher verifier error: %s", exc)

            return (
                False,
                "เชื่อมต่อระบบตรวจสอบซองไม่สำเร็จ กรุณาลองใหม่ภายหลัง",
                0.0,
                None,
            )


# =========================================================
# WEBHOOK LOG
# =========================================================

async def send_webhook_log(
    passed: bool,
    user,
    voucher_url: str,
    status_detail: str,
    amount: float = 0,
    selected_role: Optional[str] = None,
    granted_roles: Optional[list] = None,
):
    if not WEBHOOK_URL:
        return

    result_text = "✅ ผ่าน (ซองถูกต้อง)" if passed else "❌ ไม่ผ่าน"

    embed = Embed(
        title=f"{SHOP_NAME} • แจ้งผลตรวจสอบซองอั่งเปา",
        color=0x2ECC71 if passed else 0xE74C3C,
        timestamp=datetime.now(timezone.utc),
    )

    embed.add_field(name="สถานะ", value=result_text, inline=False)

    embed.add_field(
        name="ผู้ทำรายการ",
        value=f"{user.mention} (`{user}` | ID: `{user.id}`)",
        inline=False,
    )

    if selected_role:
        embed.add_field(
            name="ยศที่เลือกซื้อ",
            value=f"**@{selected_role}**",
            inline=True,
        )

    embed.add_field(
        name="ยอดเงินที่ตรวจพบ",
        value=f"**{amount:g} บาท**",
        inline=True,
    )

    embed.add_field(
        name="รายละเอียด",
        value=status_detail[:1024],
        inline=False,
    )

    # Do not expose voucher URL/code in public logs.
    embed.add_field(
        name="ลิงก์ซอง",
        value="(ซ่อนข้อมูลลิงก์เพื่อความปลอดภัย)",
        inline=False,
    )

    if granted_roles:
        embed.add_field(
            name="ยศที่ได้รับ",
            value=", ".join(granted_roles),
            inline=False,
        )

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                WEBHOOK_URL,
                json={
                    "username": f"{SHOP_NAME} Logger",
                    "embeds": [embed.to_dict()],
                },
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:

                if response.status not in (200, 204):
                    log.warning(
                        "Webhook returned HTTP %s",
                        response.status,
                    )

    except Exception:
        log.exception("Webhook delivery failed")


# =========================================================
# PRICE EMBED
# =========================================================

def build_price_embed() -> Embed:
    embed = Embed(
        title=f"🎁 ราคายศทั้งหมด • {SHOP_NAME} 🎁",
        color=0xF39C12,
    )

    for tier in ROLE_TIERS:
        embed.add_field(
            name=f"ยศ @{tier['role_name']} ราคา {tier['price']} บาท",
            value=tier["benefits"],
            inline=False,
        )

    embed.add_field(
        name="⚡ ข้อเสนอพิเศษ",
        value=(
            "ยิ่งยศสูง สิทธิประโยชน์ใน VIP ZONE ก็เพิ่มขึ้น\n"
            "📌 ยศระดับสูงอาจได้รับของแถมหรือส่วนลดพิเศษจาก **@Fall in love**"
        ),
        inline=False,
    )

    embed.set_footer(
        text=f"{SHOP_NAME} • เลือกยศจากเมนูด้านล่าง"
    )

    return embed


# =========================================================
# VOUCHER MODAL
# =========================================================

class VoucherModal(Modal):
    def __init__(self, target_tier=None):
        title = (
            f"ซื้อยศ @{target_tier['role_name']} ({target_tier['price']}฿)"
            if target_tier
            else "กรุณากรอกลิงก์ซองอั่งเปา"
        )

        super().__init__(title=title[:45])

        self.target_tier = target_tier

        self.voucher_input = TextInput(
            label="ลิงก์ซองอั่งเปา TrueMoney",
            placeholder="https://gift.truemoney.com/campaign/?v=xxxxxxxx",
            style=TextInputStyle.short,
            required=True,
            max_length=250,
        )

        self.add_item(self.voucher_input)

    async def callback(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=True)

        voucher_url = self.voucher_input.value.strip()
        user = interaction.user

        selected_role_name = (
            self.target_tier["role_name"]
            if self.target_tier
            else None
        )

        passed, detail, amount, voucher_code = await check_voucher_status(
            voucher_url,
            user.id,
        )

        if not passed:
            await send_webhook_log(
                False,
                user,
                voucher_url,
                detail,
                amount,
                selected_role_name,
            )

            await interaction.followup.send(
                f"❌ **ตรวจสอบซองไม่ผ่าน:** {detail}\n"
                f"แจ้งปัญหา Ticket ได้ที่ > {TICKET_CHANNEL_URL}",
                ephemeral=True,
            )
            return

        if self.target_tier:
            if amount < self.target_tier["price"]:
                detail_msg = (
                    f"เลือกซื้อยศ @{self.target_tier['role_name']} ราคา "
                    f"{self.target_tier['price']} บาท แต่ซองมียอด {amount:g} บาท"
                )

                await send_webhook_log(
                    False,
                    user,
                    voucher_url,
                    detail_msg,
                    amount,
                    selected_role_name,
                )

                await interaction.followup.send(
                    f"⚠️ {detail_msg}\n"
                    f"แจ้งปัญหา Ticket ได้ที่ > {TICKET_CHANNEL_URL}",
                    ephemeral=True,
                )
                return

            matched_tier = self.target_tier

        else:
            matched_tier = next(
                (
                    tier
                    for tier in sorted(
                        ROLE_TIERS,
                        key=lambda item: item["price"],
                        reverse=True,
                    )
                    if amount >= tier["price"]
                ),
                None,
            )

        if not matched_tier:
            detail_msg = (
                f"รับซองได้ {amount:g} บาท "
                "แต่ยอดไม่ถึงขั้นต่ำของยศ"
            )

            await send_webhook_log(
                False,
                user,
                voucher_url,
                detail_msg,
                amount,
                selected_role_name,
            )

            await interaction.followup.send(
                f"⚠️ {detail_msg}",
                ephemeral=True,
            )
            return

        if not interaction.guild or not isinstance(user, nextcord.Member):
            await interaction.followup.send(
                "กรุณาทำรายการภายในเซิร์ฟเวอร์ของร้าน",
                ephemeral=True,
            )
            return

        role = nextcord.utils.get(
            interaction.guild.roles,
            name=matched_tier["role_name"],
        )

        if role is None:
            await interaction.followup.send(
                f"❌ ไม่พบยศ `{matched_tier['role_name']}` "
                "ในเซิร์ฟเวอร์ กรุณาแจ้งแอดมิน",
                ephemeral=True,
            )
            return

        try:
            await user.add_roles(
                role,
                reason=f"{SHOP_NAME} verified purchase",
            )

        except nextcord.Forbidden:
            await interaction.followup.send(
                "❌ บอทไม่มีสิทธิ์แจกยศ "
                "กรุณาให้แอดมินเลื่อนยศบอทให้อยู่สูงกว่ายศร้าน",
                ephemeral=True,
            )
            return

        except nextcord.HTTPException:
            log.exception("Could not assign role")

            await interaction.followup.send(
                "❌ Discord ขัดข้องขณะแจกยศ กรุณาติดต่อแอดมิน",
                ephemeral=True,
            )
            return

        async with db_lock:
            saved = save_used_voucher(
                voucher_code,
                user.id,
                amount,
            )

        if not saved:
            log.error(
                "Voucher %s was claimed concurrently after role assignment",
                voucher_code,
            )

            await interaction.followup.send(
                "⚠️ ระบบพบการทำรายการซ้ำ "
                "กรุณาติดต่อแอดมินเพื่อตรวจสอบ",
                ephemeral=True,
            )
            return

        await send_webhook_log(
            True,
            user,
            voucher_url,
            "ตรวจสอบซองผ่านและแจกยศสำเร็จ",
            amount,
            selected_role_name,
            [role.name],
        )

        await interaction.followup.send(
            f"✅ เติมเงินสำเร็จ {amount:g} บาท! "
            f"ได้รับยศ **{matched_tier['role_name']}** เรียบร้อยแล้ว\n"
            f"แจ้งปัญหา Ticket ได้ที่ > {TICKET_CHANNEL_URL}",
            ephemeral=True,
        )


# =========================================================
# ROLE SELECT
# =========================================================

class RoleSelectDropdown(Select):
    def __init__(self):
        options = [
            SelectOption(
                label=f"{tier['role_name']} ({tier['price']} บาท)",
                value=tier["role_name"],
                description=(
                    f"ซื้อยศ {tier['role_name']} "
                    f"ราคา {tier['price']} บาท"
                ),
                emoji="👑",
            )
            for tier in ROLE_TIERS
        ]

        super().__init__(
            custom_id="fall_in_love_role_select",
            placeholder="เลือกยศที่ต้องการซื้อ...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: Interaction):
        chosen = next(
            (
                tier
                for tier in ROLE_TIERS
                if tier["role_name"] == self.values[0]
            ),
            None,
        )

        if chosen is None:
            await interaction.response.send_message(
                "ไม่พบยศที่เลือก",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            VoucherModal(target_tier=chosen)
        )


class RoleSelectView(View):
    def __init__(self):
        super().__init__(timeout=180)
        self.add_item(RoleSelectDropdown())


# =========================================================
# SHOP BUTTONS
# =========================================================

class ShopView(View):
    def __init__(self):
        super().__init__(timeout=None)

    @nextcord.ui.button(
        label="เติมเงินซื้อยศ",
        style=ButtonStyle.primary,
        emoji="🎫",
        custom_id="fall_in_love_topup",
    )
    async def topup_button(self, button, interaction: Interaction):
        await interaction.response.send_modal(
            VoucherModal(target_tier=None)
        )

    @nextcord.ui.button(
        label="ราคายศทั้งหมด",
        style=ButtonStyle.success,
        emoji="🛒",
        custom_id="fall_in_love_prices",
    )
    async def prices_button(self, button, interaction: Interaction):
        await interaction.response.send_message(
            embed=build_price_embed(),
            view=RoleSelectView(),
            ephemeral=True,
        )

    @nextcord.ui.button(
        label="ติดต่อ",
        style=ButtonStyle.secondary,
        emoji="⚙️",
        custom_id="fall_in_love_contact",
    )
    async def contact_button(self, button, interaction: Interaction):
        await interaction.response.send_message(
            f"มีปัญหาอะไรสอบถามได้ที่ช่อง > {TICKET_CHANNEL_URL}",
            ephemeral=True,
        )


# =========================================================
# HEALTH SERVER FOR RENDER WEB SERVICE
# =========================================================

async def start_health_server():
    global health_runner
    global health_site
    global health_server_started

    if health_server_started:
        log.info("Health server already started")
        return

    app = web.Application()

    async def home(request):
        return web.json_response({
            "shop": SHOP_NAME,
            "service": "FALL IN LOVE SHOP",
            "status": "running",
            "discord_bot": "online" if bot.is_ready() else "connecting",
            "health": "/health",
            "ping": "/ping",
        })

    async def ping(request):
        # Render Health Check endpoint.
        # Always return 200 while the Web Service process is alive.
        return web.Response(
            text="FALL IN LOVE SHOP PONG",
            status=200,
        )

    async def health(request):
        bot_online = bot.is_ready()

        result = {
            "shop": SHOP_NAME,
            "status": "healthy" if bot_online else "starting",
            "discord_bot": "online" if bot_online else "offline",
            "bot_user": str(bot.user) if bot.user else None,
            "bot_id": bot.user.id if bot.user else None,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        return web.json_response(
            result,
            status=200 if bot_online else 503,
        )

    app.router.add_get("/", home)
    app.router.add_get("/ping", ping)
    app.router.add_get("/health", health)

    health_runner = web.AppRunner(app)
    await health_runner.setup()

    health_site = web.TCPSite(
        health_runner,
        host=HOST,
        port=PORT,
    )

    try:
        await health_site.start()
        health_server_started = True

        log.info(
            "Render Web Service listening on %s:%s",
            HOST,
            PORT,
        )

    except OSError:
        log.exception("Could not start Health Server")

        await health_runner.cleanup()

        health_runner = None
        health_site = None

        raise


# =========================================================
# DISCORD BOT
# =========================================================

class ShopBot(commands.Bot):
    async def setup_hook(self):
        init_db()

        # Persistent buttons survive bot restart.
        self.add_view(ShopView())

        # Start HTTP server before Discord gateway connection.
        await start_health_server()

        log.info("Persistent shop buttons registered")

    async def close(self):
        global health_runner
        global health_site
        global health_server_started

        log.info("Shutting down FALL IN LOVE SHOP")

        if health_runner is not None:
            await health_runner.cleanup()

        health_runner = None
        health_site = None
        health_server_started = False

        await super().close()


intents = nextcord.Intents.default()
intents.message_content = True
intents.members = True

bot = ShopBot(
    command_prefix="!",
    intents=intents,
    case_insensitive=True,
)


@bot.event
async def on_ready():
    log.info(
        "Logged in as %s (ID: %s)",
        bot.user,
        bot.user.id,
    )

    log.info("====================================")
    log.info("FALL IN LOVE SHOP ONLINE")
    log.info("Health Check: /health")
    log.info("Render Ping: /ping")
    log.info("====================================")


@bot.event
async def on_disconnect():
    log.warning("Discord Bot disconnected")


@bot.event
async def on_resumed():
    log.info("Discord Bot reconnected successfully")


# =========================================================
# ROLE COMMAND
# =========================================================

@bot.command(name="Role")
async def role_menu(ctx: commands.Context):
    allowed = (
        ctx.author.id in ADMIN_USER_IDS
        if ADMIN_USER_IDS
        else bool(
            ctx.guild
            and ctx.author.guild_permissions.manage_guild
        )
    )

    if not allowed:
        return

    try:
        await ctx.message.delete()
    except nextcord.HTTPException:
        pass

    embed = Embed(
        title=f"★ {SHOP_NAME} ★",
        description=(
            "| 🌸 ระบบซื้อยศอัตโนมัติ 24 ชั่วโมง ✨\n\n"
            '```diff\n+ กดปุ่ม "เติมเงินซื้อยศ" เพื่อซื้อยศ\n```\n'
            '```diff\n- กดปุ่ม "ราคายศทั้งหมด" เพื่อดูราคายศทั้งหมด\n```\n'
            f"แจ้งปัญหา Ticket ได้ที่ > {TICKET_CHANNEL_URL}"
        ),
        color=0x2ECC71,
    )

    if GUIDE_IMAGE_URL:
        embed.set_image(url=GUIDE_IMAGE_URL)

    embed.set_footer(
        text=f"{SHOP_NAME} | ระบบทำงานอัตโนมัติ"
    )

    await ctx.send(
        embed=embed,
        view=ShopView(),
    )


# =========================================================
# START
# =========================================================

if __name__ == "__main__":
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. "
            "Set it in Render Environment Variables."
        )

    log.info("Starting FALL IN LOVE SHOP Web Service")

    bot.run(BOT_TOKEN)
