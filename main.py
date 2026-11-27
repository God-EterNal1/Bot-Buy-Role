const {
  Client,
  GatewayIntentBits,
  ChannelType,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  EmbedBuilder,
  REST,
  Routes,
  SlashCommandBuilder,
  UserSelectMenuBuilder,
  ModalBuilder,
  TextInputBuilder,
  TextInputStyle,
  PermissionFlagsBits
} = require("discord.js");

const express = require("express");

// ======================================================
// 🌐 WEB SERVER
// ======================================================

const app = express();

app.get("/", (req, res) => {
  res.send("Bot is Online!");
});

app.listen(process.env.PORT || 3000, () => {
  console.log("Web Server is ready.");
});

import json
import os
import re
from datetime import datetime
import aiohttp
import nextcord
from nextcord import ButtonStyle, Embed, Interaction, SelectOption, TextInputStyle
from nextcord.ext import commands
from nextcord.ui import Modal, Select, TextInput, View


# ==================== ตั้งค่าหลัก ====================
BOT_TOKEN = ""
WEBHOOK_URL = "https://discord.com/api/webhooks/1575887912648572958/sTsYqfAjVoNA9rPc_4vHcE4RRbCnYd4PjuYjZpHR15yXQOu0HIHTsOrp3Bn_xBmfDylE"
TICKET_CHANNEL_URL = "https://discord.com/channels/1575445473525899274/1575453393139277884"
SHOP_NAME = "FALL IN LOVE SHOP"
ADMIN_USER_IDS = set()

GUIDE_IMAGE_URL = "https://cdn.discordapp.com/attachments/889976848581287946/1193140899987865600/Herrscher.of.the.Void.full.2866346.gif"

ROLE_TIERS = [
    {
        "price": 399,
        "role_name": "VVIP Dev Unlimited",
        "benefits": (
            "สิ่งที่จะได้รับ **@VVIP 200 Baht** / **@VIP 100 Baht** / **@ยศ แชร์ดิส** "
            "และก็ห้อง VIP สำหรับแจกของจุกๆเยอะมากจริงๆ และห้อง พูดคุย VIP และเห็นทุกห้องในดิส\n"
            "✨ **สิ่งที่จะได้รับเป็นพิเศษ** ✨\n"
            "• ราคาบริการ เขียน Website / Code ต่างๆ ทุกภาษา จะลดราคาให้ 2 ครั้งแบบ เป็น พิเศษ เลย จากราคา ปกติ ของ งาน"
        ),
    },
    {
        "price": 200,
        "role_name": "VVIP 200 Baht",
        "benefits": (
            "สิ่งที่จะได้รับ **@VIP 100 Baht** / **@ยศ แชร์ดิส** "
            "และก็เห็นห้อง VIP สำหรับ แจก ของจุกๆเยอะมากจริงๆ และห้อง พูดคุย VIP และเห็นเกือบ ทุกห้องในดิส"
        ),
    },
    {
        "price": 100,
        "role_name": "VIP 100 Baht",
        "benefits": (
            "สิ่งที่จะได้รับ **@ยศ แชร์ดิส** "
            "และก็เห็นห้อง VIP สำหรับแจกของจุกๆเยอะมากจริงๆ และห้อง พูดคุย VIP และเห็นเกือบ ทุกห้องในดิส"
        ),
    },
]

VOUCHER_API_URL = ""
# ====================================================

os.makedirs("data", exist_ok=True)
USED_VOUCHERS_FILE = "data/used_vouchers.json"


def load_used_vouchers() -> dict:
    if not os.path.exists(USED_VOUCHERS_FILE):
        return {}
    with open(USED_VOUCHERS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_used_vouchers(data: dict) -> None:
    with open(USED_VOUCHERS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def extract_voucher_code(url: str) -> str | None:
    cleaned = url.strip()
    pattern = r"^https?://gift\.truemoney\.com/campaign/\?(?:.*&)?v=([A-Za-z0-9_-]+)"
    match = re.match(pattern, cleaned)
    return match.group(1) if match else None


async def send_webhook_log(
    passed: bool,
    user: nextcord.Member | nextcord.User,
    voucher_url: str,
    status_detail: str,
    amount: int | float = 0,
    selected_role: str | None = None,
    granted_roles: list[str] | None = None,
) -> None:
    if not WEBHOOK_URL or WEBHOOK_URL.startswith("ใส่_"):
        return

    now_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    color = 0x2ECC71 if passed else 0xE74C3C
    result_text = "✅ ผ่าน (ซองถูกต้อง)" if passed else "❌ ไม่ผ่าน (ซองเสีย/ปลอม/ไม่ถูกต้อง)"

    embed = Embed(
        title=f"{SHOP_NAME} • แจ้งผลตรวจสอบซองอั่งเปา",
        color=color,
        timestamp=datetime.now(),
    )
    embed.add_field(name="สถานะการตรวจสอบ", value=f"**{result_text}**", inline=False)
    embed.add_field(
        name="ผู้ทำรายการ",
        value=f"{user.mention} (`{user.name}` | ID: `{user.id}`)",
        inline=False,
    )
    if selected_role:
        embed.add_field(name="ยศที่เลือกซื้อ", value=f"**@{selected_role}**", inline=True)
    embed.add_field(name="ยอดเงินที่ตรวจพบ", value=f"**{amount} บาท**", inline=True)
    embed.add_field(name="รายละเอียด", value=status_detail, inline=False)
    embed.add_field(name="ลิงก์ซองที่กรอก", value=f"```{voucher_url[:200]}```", inline=False)
    if granted_roles:
        embed.add_field(name="ยศที่ได้รับ", value=", ".join(granted_roles), inline=False)
    embed.set_footer(text=f"{SHOP_NAME} • {now_str}")

    payload = {
        "username": f"{SHOP_NAME} Logger",
        "embeds": [embed.to_dict()],
    }

    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(WEBHOOK_URL, json=payload, timeout=10) as resp:
                if resp.status not in (200, 204):
                    print(f"[Webhook Warning] Status {resp.status}")
        except Exception as e:
            print(f"[Webhook Error] {e}")


async def check_voucher_status(voucher_url: str, user_id: int) -> tuple[bool, str, float]:
    code = extract_voucher_code(voucher_url)
    if not code:
        return False, "รูปแบบลิงก์ซองอั่งเปาไม่ถูกต้องหรืออาจเป็นลิงก์ปลอม", 0.0

    used = load_used_vouchers()
    if code in used:
        prev = used[code]
        return (
            False,
            f"ซองนี้ถูกใช้งานไปแล้ว (โดย ID: {prev.get('user_id')} เมื่อ {prev.get('used_at')})",
            float(prev.get("amount", 0)),
        )

    if VOUCHER_API_URL:
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(
                    VOUCHER_API_URL,
                    json={"voucher_url": voucher_url, "code": code, "user_id": user_id},
                    timeout=15,
                ) as resp:
                    data = await resp.json()
                    if not data.get("valid"):
                        return (
                            False,
                            data.get("message", "ซองเสีย / หมดอายุ / ไม่สามารถรับซองได้"),
                            float(data.get("amount", 0)),
                        )
                    amount = float(data.get("amount", 0))
                    used[code] = {
                        "user_id": user_id,
                        "amount": amount,
                        "used_at": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
                    }
                    save_used_vouchers(used)
                    return True, "ซองแท้และตรวจสอบยอดเงินเรียบร้อย", amount
            except Exception as e:
                return False, f"เชื่อมต่อระบบเช็กซองไม่สำเร็จ: {e}", 0.0

    return (
        False,
        "ยังไม่ได้เชื่อมต่อ API เช็กซอง TrueMoney จริง (ระบบกันซองปลอม/ซองเสียไว้ก่อน)",
        0.0,
    )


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
            "ยิ่งยศสูงมากเท่าไหร่ ของที่จะได้รับใน VIP ZONE จะมากขึ้นตาม ยศที่ตัวเอง มี\n"
            "📌 ยศสูงมากจะมีของแถมจาก **@Fall in love** ให้ด้วยหลายอย่าง DM มาขอได้เลย หรือไม่ก็จะ ลดราคาเป็นพิเศษ"
        ),
        inline=False,
    )
    embed.set_footer(text=f"{SHOP_NAME} • เลือกยศจากเมนูด้านล่างเพื่อซื้อได้ทันที")
    return embed


class VoucherModal(Modal):
    def __init__(self, target_tier: dict | None = None):
        title = (
            f"💸 ซื้อยศ @{target_tier['role_name']} ({target_tier['price']}฿)"
            if target_tier
            else "💸 ( กรุณากรอกลิ้งค์ซองอั่งเปา )"
        )
        super().__init__(title=title[:45])
        self.target_tier = target_tier

        self.voucher_input = TextInput(
            label="( กรอกลิ้งค์ซองอั่งเปา 🧧 ) *",
            placeholder="https://gift.truemoney.com/campaign/?v=xxxxxxxxxxxxxxx",
            style=TextInputStyle.short,
            required=True,
            max_length=250,
        )
        self.add_item(self.voucher_input)

    async def callback(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=True)
        voucher_url = self.voucher_input.value.strip()
        user = interaction.user
        selected_role_name = self.target_tier["role_name"] if self.target_tier else None

        passed, detail, amount = await check_voucher_status(voucher_url, user.id)

        if not passed:
            await send_webhook_log(
                passed=False,
                user=user,
                voucher_url=voucher_url,
                status_detail=detail,
                amount=amount,
                selected_role=selected_role_name,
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
                    f"เลือกซื้อยศ @{self.target_tier['role_name']} ราคา {self.target_tier['price']} บาท "
                    f"แต่ซองมียอด {amount} บาท (ยอดไม่ถึง)"
                )
                await send_webhook_log(
                    passed=False,
                    user=user,
                    voucher_url=voucher_url,
                    status_detail=detail_msg,
                    amount=amount,
                    selected_role=selected_role_name,
                )
                await interaction.followup.send(
                    f"⚠️ {detail_msg}\n"
                    f"แจ้งปัญหา Ticket ได้ที่ > {TICKET_CHANNEL_URL}",
                    ephemeral=True,
                )
                return
            matched_tier = self.target_tier
        else:
            matched_tier = None
            for tier in sorted(ROLE_TIERS, key=lambda x: x["price"], reverse=True):
                if amount >= tier["price"]:
                    matched_tier = tier
                    break

        if not matched_tier:
            detail_msg = f"รับซองได้ {amount} บาท แต่มียอดไม่ถึงขั้นต่ำของยศใดๆ"
            await send_webhook_log(
                passed=False,
                user=user,
                voucher_url=voucher_url,
                status_detail=detail_msg,
                amount=amount,
                selected_role=selected_role_name,
            )
            await interaction.followup.send(
                f"⚠️ {detail_msg}\n"
                f"แจ้งปัญหา Ticket ได้ที่ > {TICKET_CHANNEL_URL}",
                ephemeral=True,
            )
            return

        granted_roles = []
        if interaction.guild and isinstance(user, nextcord.Member):
            role = nextcord.utils.get(interaction.guild.roles, name=matched_tier["role_name"])
            if role:
                try:
                    await user.add_roles(role, reason=f"{SHOP_NAME} Auto Role Purchase")
                    granted_roles.append(role.name)
                except nextcord.Forbidden:
                    detail_msg = "ยอดเงินผ่าน แต่บอทไม่มีสิทธิ์แจกยศ (เลื่อนยศบอทให้อยู่สูงกว่ายศที่ขาย)"
                    await send_webhook_log(
                        passed=False,
                        user=user,
                        voucher_url=voucher_url,
                        status_detail=detail_msg,
                        amount=amount,
                        selected_role=selected_role_name,
                    )
                    await interaction.followup.send(
                        f"⚠️ {detail_msg}\n"
                        f"แจ้งปัญหา Ticket ได้ที่ > {TICKET_CHANNEL_URL}",
                        ephemeral=True,
                    )
                    return

        await send_webhook_log(
            passed=True,
            user=user,
            voucher_url=voucher_url,
            status_detail=detail,
            amount=amount,
            selected_role=selected_role_name,
            granted_roles=granted_roles,
        )
        await interaction.followup.send(
            f"✅ เติมเงินสำเร็จ {amount} บาท! ได้รับยศ **{matched_tier['role_name']}** เรียบร้อยแล้ว\n"
            f"แจ้งปัญหา Ticket ได้ที่ > {TICKET_CHANNEL_URL}",
            ephemeral=True,
        )


class RoleSelectDropdown(Select):
    def __init__(self):
        options = [
            SelectOption(
                label=f"{tier['role_name']} ({tier['price']} บาท)",
                value=tier["role_name"],
                description=f"คลิกเพื่อซื้อยศ {tier['role_name']} ราคา {tier['price']} บาท",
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
        chosen_name = self.values[0]
        chosen_tier = next((t for t in ROLE_TIERS if t["role_name"] == chosen_name), None)
        await interaction.response.send_modal(VoucherModal(target_tier=chosen_tier))


class RoleSelectView(View):
    def __init__(self):
        super().__init__(timeout=180)
        self.add_item(RoleSelectDropdown())


class ShopView(View):
    def __init__(self):
        super().__init__(timeout=None)

    @nextcord.ui.button(
        label="เติมเงินซื้อยศ",
        style=ButtonStyle.primary,
        emoji="🎫",
        custom_id="fall_in_love_topup",
    )
    async def topup_button(self, button: nextcord.Button, interaction: Interaction):
        await interaction.response.send_modal(VoucherModal(target_tier=None))

    @nextcord.ui.button(
        label="ราคายศทั้งหมด",
        style=ButtonStyle.success,
        emoji="🛒",
        custom_id="fall_in_love_prices",
    )
    async def prices_button(self, button: nextcord.Button, interaction: Interaction):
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
    async def contact_button(self, button: nextcord.Button, interaction: Interaction):
        await interaction.response.send_message(
            f"มีปัญหาอะไรสอบถามได้ที่ช่อง > {TICKET_CHANNEL_URL}",
            ephemeral=True,
        )


intents = nextcord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix="!", intents=intents, case_insensitive=True)


@bot.event
async def on_ready():
    bot.add_view(ShopView())
    print(f"Starting {SHOP_NAME} Bot as {bot.user}")


@bot.command(name="Role")
async def role_menu(ctx: commands.Context):
    is_allowed = (
        ctx.author.id in ADMIN_USER_IDS
        if ADMIN_USER_IDS
        else (ctx.author.guild_permissions.manage_guild if ctx.guild else False)
    )
    if not is_allowed:
        return

    try:
        await ctx.message.delete()
    except Exception:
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
    embed.set_footer(text=f"{SHOP_NAME} | ระบบทำงานอัตโนมัติ")

    await ctx.send(embed=embed, view=ShopView())


if __name__ == "__main__":
    bot.run(BOT_TOKEN)
