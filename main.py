import os
import re
import asyncio
import logging
import sqlite3
import html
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
# GitHub + Render Web Service + Dashboard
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

# ตั้ง DB_PATH=/var/data/shop.sqlite3 เฉพาะเมื่อ Render Disk
# ผูกไว้ที่ Mount Path /var/data แล้วเท่านั้น
DB_PATH = os.getenv("DB_PATH", "data/shop.sqlite3")
PORT = int(os.getenv("PORT", "10000"))


# =========================================================
# ROLE TIERS
# =========================================================

ROLE_TIERS = [
    {
        "price": 399,
        "role_name": "VVIP Dev Unlimited",
        "benefits": (
            "สิ่งที่จะได้รับ **@VVIP 200 Baht** / **@VIP 100 Baht** / "
            "**@ยศ แชร์ดิส** และห้อง VIP สำหรับแจกของและพูดคุย "
            "พร้อมสิทธิ์เข้าถึงห้องต่าง ๆ ในดิส\n"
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


# =========================================================
# LOGGING
# =========================================================

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

log = logging.getLogger("fall-in-love-shop")
db_lock = asyncio.Lock()


# =========================================================
# DATABASE
# =========================================================

def prepare_database_path():
    """
    เตรียมโฟลเดอร์ฐานข้อมูล
    หาก DB_PATH ที่กำหนดไว้เขียนไม่ได้ จะใช้ data/shop.sqlite3 แทน
    """

    global DB_PATH

    try:
        parent = os.path.dirname(DB_PATH) or "."
        os.makedirs(parent, exist_ok=True)

        # ตรวจสอบว่าเปิด/สร้างไฟล์ฐานข้อมูลได้จริง
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("SELECT 1")

        log.info("Database path: %s", DB_PATH)

    except (OSError, sqlite3.Error) as exc:
        fallback_path = "data/shop.sqlite3"

        log.warning(
            "Cannot use DB_PATH=%s (%s). Falling back to %s",
            DB_PATH,
            exc,
            fallback_path,
        )

        DB_PATH = fallback_path
        os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)

        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("SELECT 1")

        log.info("Fallback database path: %s", DB_PATH)


def init_db():
    prepare_database_path()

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
            """
            SELECT user_id, amount, used_at
            FROM used_vouchers
            WHERE code = ?
            """,
            (code,),
        ).fetchone()

    if not row:
        return None

    return {
        "user_id": row[0],
        "amount": row[1],
        "used_at": row[2],
    }


def save_used_voucher(
    code: str,
    user_id: int,
    amount: float,
) -> bool:
    """บันทึกซองที่ใช้แล้ว โดยอนุญาตให้บันทึกได้เพียงครั้งเดียว"""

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


def get_dashboard_stats():
    with sqlite3.connect(DB_PATH) as conn:
        voucher_count = conn.execute(
            "SELECT COUNT(*) FROM used_vouchers"
        ).fetchone()[0]

        total_amount = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM used_vouchers"
        ).fetchone()[0]

    return voucher_count, float(total_amount)


# =========================================================
# TRUE MONEY VOUCHER
# =========================================================

def extract_voucher_code(url: str) -> Optional[str]:
    cleaned = url.strip()

    match = re.fullmatch(
        r"https?://gift\.truemoney\.com/campaign/"
        r"\?(?:[^#]*&)?v=([A-Za-z0-9_-]+)(?:&[^#]*)?",
        cleaned,
        flags=re.IGNORECASE,
    )

    return match.group(1) if match else None


async def check_voucher_status(
    voucher_url: str,
    user_id: int,
):
    code = extract_voucher_code(voucher_url)

    if not code:
        return False, "รูปแบบลิงก์ซองอั่งเปาไม่ถูกต้อง", 0.0, None

    async with db_lock:
        previous = get_used_voucher(code)

    if previous:
        return (
            False,
            "ซองนี้ถูกใช้งานไปแล้ว "
            f"(User ID: {previous['user_id']}, "
            f"เวลา: {previous['used_at']})",
            float(previous["amount"]),
            None,
        )

    if not VOUCHER_API_URL:
        return (
            False,
            "ยังไม่ได้ตั้งค่า VOUCHER_API_URL "
            "จึงยังตรวจสอบซอง TrueMoney จริงไม่ได้",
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

        if not isinstance(data, dict):
            return False, "รูปแบบผลตรวจสอบไม่ถูกต้อง", 0.0, None

        if not data.get("valid"):
            message = data.get(
                "message",
                "ซองเสีย / หมดอายุ / ไม่สามารถรับซองได้",
            )
            amount = float(data.get("amount", 0) or 0)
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

    embed.add_field(
        name="สถานะ",
        value=result_text,
        inline=False,
    )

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

    # ไม่ส่งลิงก์ซองจริงไปยัง Webhook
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
            "📌 ยศระดับสูงอาจได้รับของแถมหรือส่วนลดพิเศษ "
            "จาก **@Fall in love**"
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
            f"ซื้อยศ @{target_tier['role_name']} "
            f"({target_tier['price']}฿)"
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

        passed, detail, amount, voucher_code = (
            await check_voucher_status(voucher_url, user.id)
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
                    f"เลือกซื้อยศ @{self.target_tier['role_name']} "
                    f"ราคา {self.target_tier['price']} บาท "
                    f"แต่ซองมียอด {amount:g} บาท"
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

        if (
            not interaction.guild
            or not isinstance(user, nextcord.Member)
        ):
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

        # บันทึกซองหลังจากแจกยศสำเร็จ
        async with db_lock:
            saved = save_used_voucher(
                voucher_code,
                user.id,
                amount,
            )

        if not saved:
            log.error(
                "Voucher %s was claimed concurrently",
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
            f"ได้รับยศ **{matched_tier['role_name']}** "
            "เรียบร้อยแล้ว\n"
            f"แจ้งปัญหา Ticket ได้ที่ > {TICKET_CHANNEL_URL}",
            ephemeral=True,
        )


# =========================================================
# ROLE SELECT DROPDOWN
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
# DISCORD BOT
# =========================================================

intents = nextcord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents,
    case_insensitive=True,
)


# =========================================================
# DASHBOARD WEB SERVER
# =========================================================

async def start_health_server():
    app = web.Application()

    async def dashboard(_request):
        bot_status = (
            "🟢 บอทออนไลน์แล้ว!"
            if bot.is_ready()
            else "🟡 บอทกำลังเชื่อมต่อ Discord..."
        )

        guild_count = len(bot.guilds)
        member_count = sum(
            guild.member_count or 0
            for guild in bot.guilds
        )

        try:
            voucher_count, total_amount = get_dashboard_stats()
        except (sqlite3.Error, OSError):
            log.exception("Cannot read dashboard database")
            voucher_count, total_amount = 0, 0.0

        safe_shop_name = html.escape(SHOP_NAME)
        safe_bot_status = html.escape(bot_status)

        page = f"""
        <!DOCTYPE html>
        <html lang="th">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport"
                  content="width=device-width, initial-scale=1">
            <meta http-equiv="refresh" content="30">
            <title>{safe_shop_name} Dashboard</title>

            <style>
                * {{ box-sizing: border-box; }}

                body {{
                    margin: 0;
                    min-height: 100vh;
                    background: #fff1f5;
                    color: #4a2535;
                    font-family: Arial, sans-serif;
                }}

                header {{
                    background: #e91e63;
                    color: white;
                    padding: 30px 20px;
                    text-align: center;
                }}

                main {{
                    max-width: 1000px;
                    margin: 30px auto;
                    padding: 0 20px;
                }}

                .grid {{
                    display: grid;
                    grid-template-columns:
                        repeat(auto-fit, minmax(200px, 1fr));
                    gap: 20px;
                }}

                .card {{
                    background: white;
                    padding: 25px;
                    border-radius: 15px;
                    box-shadow: 0 4px 15px #00000010;
                }}

                .value {{
                    font-size: 26px;
                    font-weight: bold;
                    color: #e91e63;
                    margin-top: 15px;
                }}

                footer {{
                    text-align: center;
                    padding: 25px;
                    color: #886875;
                }}
            </style>
        </head>

        <body>
            <header>
                <h1>🌸 {safe_shop_name}</h1>
                <p>ระบบจัดการร้านค้าและบอท Discord</p>
            </header>

            <main>
                <h2>Dashboard</h2>

                <div class="grid">
                    <div class="card">
                        <h3>สถานะบอท</h3>
                        <div class="value">{safe_bot_status}</div>
                    </div>

                    <div class="card">
                        <h3>เซิร์ฟเวอร์ Discord</h3>
                        <div class="value">{guild_count}</div>
                    </div>

                    <div class="card">
                        <h3>สมาชิกทั้งหมด</h3>
                        <div class="value">{member_count:,}</div>
                    </div>

                    <div class="card">
                        <h3>ซองที่ใช้แล้ว</h3>
                        <div class="value">{voucher_count:,}</div>
                    </div>

                    <div class="card">
                        <h3>ยอดเงินที่รับแล้ว</h3>
                        <div class="value">{total_amount:,.2f} บาท</div>
                    </div>
                </div>

                <p style="margin-top:30px">
                    ระบบอัปเดตข้อมูลอัตโนมัติทุก 30 วินาที
                </p>
            </main>

            <footer>
                {safe_shop_name} • Discord Shop Dashboard
            </footer>
        </body>
        </html>
        """

        return web.Response(
            text=page,
            content_type="text/html",
        )

    async def health(_request):
        if bot.is_ready():
            return web.Response(
                text="FALL IN LOVE SHOP Bot is online!",
                status=200,
            )

        return web.Response(
            text="Bot is starting...",
            status=503,
        )

    app.router.add_get("/", dashboard)
    app.router.add_get("/health", health)

    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(
        runner,
        host="0.0.0.0",
        port=PORT,
    )

    await site.start()

    log.info("Dashboard listening on port %s", PORT)


# =========================================================
# BOT EVENTS
# =========================================================

@bot.event
async def on_ready():
    log.info(
        "Logged in as %s (ID: %s)",
        bot.user,
        bot.user.id,
    )


# =========================================================
# ADMIN COMMAND: !Role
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
# START BOT
# =========================================================

class ShopBot(commands.Bot):

    async def setup_hook(self):
        # เตรียมฐานข้อมูลก่อนเริ่มบอท
        init_db()

        # ลงทะเบียนปุ่มถาวร
        self.add_view(ShopView())

        # เปิดหน้า Dashboard
        await start_health_server()

        log.info("Persistent shop buttons registered")


# ใช้ ShopBot ที่มี setup_hook สำหรับ Dashboard
bot = ShopBot(
    command_prefix="!",
    intents=intents,
    case_insensitive=True,
)


if __name__ == "__main__":
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. "
            "Set it in Render Environment Variables."
        )

    bot.run(BOT_TOKEN)
