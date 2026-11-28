require("dotenv").config();

const fs = require("fs");
const path = require("path");
const express = require("express");
const {
    Client,
    GatewayIntentBits,
    EmbedBuilder,
    ActionRowBuilder,
    ButtonBuilder,
    ButtonStyle,
    StringSelectMenuBuilder,
    ModalBuilder,
    TextInputBuilder,
    TextInputStyle,
    Events,
    PermissionsBitField,
} = require("discord.js");

// =========================================================
// FALL IN LOVE SHOP
// Node.js + Discord.js + Express Dashboard
// =========================================================

const SHOP_NAME = process.env.SHOP_NAME || "FALL IN LOVE SHOP";
const BOT_TOKEN = (process.env.BOT_TOKEN || "").trim();
const WEBHOOK_URL = (process.env.WEBHOOK_URL || "").trim();
const VOUCHER_API_URL = (process.env.VOUCHER_API_URL || "").trim();

const TICKET_CHANNEL_URL =
    process.env.TICKET_CHANNEL_URL ||
    "https://discord.com/channels/1575445473525899274/1575453393139277884";

const GUIDE_IMAGE_URL =
    process.env.GUIDE_IMAGE_URL ||
    "https://cdn.discordapp.com/attachments/889976848581287946/1193140899987865600/Herrscher.of.the.Void.full.2866346.gif";

const ONLINE_NOTICE_CHANNEL_ID =
    (process.env.ONLINE_NOTICE_CHANNEL_ID || "").trim();

const ADMIN_USER_IDS = new Set(
    (process.env.ADMIN_USER_IDS || "")
        .split(",")
        .map((id) => id.trim())
        .filter((id) => /^\d+$/.test(id))
);

const PORT = Number(process.env.PORT || 10000);

// Persistent Disk path example: DATA_DIR=/var/data
// Without DATA_DIR, data is stored in ./data
const DATA_DIR = process.env.DATA_DIR || path.join(__dirname, "data");
const DB_FILE = path.join(DATA_DIR, "shop.json");

const ROLE_TIERS = [
    {
        price: 399,
        roleName: "VVIP Dev Unlimited",
        benefits:
            "สิ่งที่จะได้รับ **@VVIP 200 Baht** / **@VIP 100 Baht** / " +
            "**@ยศ แชร์ดิส** และห้อง VIP สำหรับแจกของและพูดคุย " +
            "พร้อมสิทธิ์เข้าถึงห้องต่าง ๆ ในดิส\n" +
            "✨ **สิ่งที่จะได้รับเป็นพิเศษ** ✨\n" +
            "• ส่วนลดค่าบริการเขียน Website / Code ทุกภาษา จำนวน 2 ครั้ง",
    },
    {
        price: 200,
        roleName: "VVIP 200 Baht",
        benefits:
            "สิ่งที่จะได้รับ **@VIP 100 Baht** / **@ยศ แชร์ดิส** " +
            "และสิทธิ์เข้าห้อง VIP สำหรับแจกของและพูดคุย",
    },
    {
        price: 100,
        roleName: "VIP 100 Baht",
        benefits:
            "สิ่งที่จะได้รับ **@ยศ แชร์ดิส** " +
            "และสิทธิ์เข้าห้อง VIP สำหรับแจกของและพูดคุย",
    },
];

// =========================================================
// LOGGING
// =========================================================

function log(...args) {
    console.log(new Date().toISOString(), ...args);
}

function logError(...args) {
    console.error(new Date().toISOString(), ...args);
}

// =========================================================
// JSON DATABASE
// =========================================================

fs.mkdirSync(DATA_DIR, { recursive: true });

function readDatabase() {
    try {
        if (!fs.existsSync(DB_FILE)) {
            return { usedVouchers: [] };
        }

        const data = JSON.parse(fs.readFileSync(DB_FILE, "utf8"));

        if (!Array.isArray(data.usedVouchers)) {
            data.usedVouchers = [];
        }

        return data;
    } catch (error) {
        logError("Cannot read database:", error);
        return { usedVouchers: [] };
    }
}

function writeDatabase(data) {
    const tempFile = `${DB_FILE}.tmp`;

    fs.writeFileSync(tempFile, JSON.stringify(data, null, 2), "utf8");
    fs.renameSync(tempFile, DB_FILE);
}

function getUsedVoucher(code) {
    const database = readDatabase();

    return database.usedVouchers.find(
        (voucher) => voucher.code === code
    ) || null;
}

function saveUsedVoucher(code, userId, amount) {
    const database = readDatabase();

    if (database.usedVouchers.some((voucher) => voucher.code === code)) {
        return false;
    }

    database.usedVouchers.push({
        code,
        userId,
        amount,
        usedAt: new Date().toISOString(),
    });

    writeDatabase(database);
    return true;
}

function getDashboardStats() {
    const database = readDatabase();
    const vouchers = database.usedVouchers;

    const totalAmount = vouchers.reduce(
        (total, voucher) => total + Number(voucher.amount || 0),
        0
    );

    return {
        voucherCount: vouchers.length,
        totalAmount,
    };
}

// =========================================================
// TRUE MONEY VOUCHER
// =========================================================

function extractVoucherCode(voucherUrl) {
    try {
        const parsed = new URL(voucherUrl);

        if (
            parsed.hostname.toLowerCase() !== "gift.truemoney.com" ||
            !parsed.pathname.startsWith("/campaign/")
        ) {
            return null;
        }

        return parsed.searchParams.get("v");
    } catch {
        return null;
    }
}

async function checkVoucherStatus(voucherUrl, userId) {
    const code = extractVoucherCode(voucherUrl);

    if (!code) {
        return {
            passed: false,
            detail: "รูปแบบลิงก์ซองอั่งเปาไม่ถูกต้อง",
            amount: 0,
            code: null,
        };
    }

    const previous = getUsedVoucher(code);

    if (previous) {
        return {
            passed: false,
            detail:
                `ซองนี้ถูกใช้งานไปแล้ว (User ID: ${previous.userId}, ` +
                `เวลา: ${previous.usedAt})`,
            amount: Number(previous.amount || 0),
            code: null,
        };
    }

    if (!VOUCHER_API_URL) {
        return {
            passed: false,
            detail:
                "ยังไม่ได้ตั้งค่า VOUCHER_API_URL " +
                "จึงยังตรวจสอบซอง TrueMoney จริงไม่ได้",
            amount: 0,
            code: null,
        };
    }

    try {
        const response = await fetch(VOUCHER_API_URL, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                voucher_url: voucherUrl,
                code,
                user_id: userId,
            }),
            signal: AbortSignal.timeout(20000),
        });

        if (!response.ok) {
            return {
                passed: false,
                detail: `ระบบตรวจสอบซองตอบกลับ HTTP ${response.status}`,
                amount: 0,
                code: null,
            };
        }

        const data = await response.json();

        if (!data || typeof data !== "object") {
            return {
                passed: false,
                detail: "รูปแบบผลตรวจสอบไม่ถูกต้อง",
                amount: 0,
                code: null,
            };
        }

        if (!data.valid) {
            return {
                passed: false,
                detail: String(
                    data.message ||
                    "ซองเสีย / หมดอายุ / ไม่สามารถรับซองได้"
                ),
                amount: Number(data.amount || 0),
                code: null,
            };
        }

        const amount = Number(data.amount || 0);

        if (!Number.isFinite(amount) || amount <= 0) {
            return {
                passed: false,
                detail: "API ตรวจพบซอง แต่ไม่ได้ส่งยอดเงินที่ถูกต้องกลับมา",
                amount: 0,
                code: null,
            };
        }

        return {
            passed: true,
            detail: "ตรวจสอบซองผ่านจาก API",
            amount,
            code,
        };
    } catch (error) {
        logError("Voucher verifier error:", error);

        return {
            passed: false,
            detail: "เชื่อมต่อระบบตรวจสอบซองไม่สำเร็จ กรุณาลองใหม่ภายหลัง",
            amount: 0,
            code: null,
        };
    }
}

// =========================================================
// WEBHOOK LOG
// =========================================================

async function sendWebhookLog({
    passed,
    user,
    statusDetail,
    amount = 0,
    selectedRole = null,
    grantedRoles = [],
}) {
    if (!WEBHOOK_URL) return;

    const embed = new EmbedBuilder()
        .setTitle(`${SHOP_NAME} • แจ้งผลตรวจสอบซองอั่งเปา`)
        .setColor(passed ? 0x2ecc71 : 0xe74c3c)
        .setTimestamp(new Date())
        .addFields(
            {
                name: "สถานะ",
                value: passed ? "✅ ผ่าน (ซองถูกต้อง)" : "❌ ไม่ผ่าน",
                inline: false,
            },
            {
                name: "ผู้ทำรายการ",
                value: `${user} (ID: ${user.id})`,
                inline: false,
            },
            {
                name: "ยอดเงินที่ตรวจพบ",
                value: `**${amount} บาท**`,
                inline: true,
            },
            {
                name: "รายละเอียด",
                value: String(statusDetail).slice(0, 1024),
                inline: false,
            },
            {
                name: "ลิงก์ซอง",
                value: "(ซ่อนข้อมูลลิงก์เพื่อความปลอดภัย)",
                inline: false,
            }
        );

    if (selectedRole) {
        embed.addFields({
            name: "ยศที่เลือกซื้อ",
            value: `**@${selectedRole}**`,
            inline: true,
        });
    }

    if (grantedRoles.length) {
        embed.addFields({
            name: "ยศที่ได้รับ",
            value: grantedRoles.join(", "),
            inline: false,
        });
    }

    try {
        const response = await fetch(WEBHOOK_URL, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                username: `${SHOP_NAME} Logger`,
                embeds: [embed.toJSON()],
            }),
            signal: AbortSignal.timeout(10000),
        });

        if (!response.ok) {
            logError("Webhook returned HTTP", response.status);
        }
    } catch (error) {
        logError("Webhook delivery failed:", error);
    }
}

// =========================================================
// PRICE EMBED
// =========================================================

function buildPriceEmbed() {
    const embed = new EmbedBuilder()
        .setTitle(`🎁 ราคายศทั้งหมด • ${SHOP_NAME} 🎁`)
        .setColor(0xf39c12);

    for (const tier of ROLE_TIERS) {
        embed.addFields({
            name: `ยศ @${tier.roleName} ราคา ${tier.price} บาท`,
            value: tier.benefits,
            inline: false,
        });
    }

    embed.addFields({
        name: "⚡ ข้อเสนอพิเศษ",
        value:
            "ยิ่งยศสูง สิทธิประโยชน์ใน VIP ZONE ก็เพิ่มขึ้น\n" +
            "📌 ยศระดับสูงอาจได้รับของแถมหรือส่วนลดพิเศษจาก **@Fall in love**",
        inline: false,
    });

    embed.setFooter({
        text: `${SHOP_NAME} • เลือกยศจากเมนูด้านล่าง`,
    });

    return embed;
}

// =========================================================
// DISCORD CLIENT
// =========================================================

const client = new Client({
    intents: [
        GatewayIntentBits.Guilds,
        GatewayIntentBits.GuildMembers,
        GatewayIntentBits.GuildMessages,
        GatewayIntentBits.MessageContent,
    ],
});

// =========================================================
// SHOP MESSAGE COMPONENTS
// =========================================================

function buildShopButtons() {
    return new ActionRowBuilder().addComponents(
        new ButtonBuilder()
            .setCustomId("fall_in_love_topup")
            .setLabel("เติมเงินซื้อยศ")
            .setStyle(ButtonStyle.Primary)
            .setEmoji("🎫"),

        new ButtonBuilder()
            .setCustomId("fall_in_love_prices")
            .setLabel("ราคายศทั้งหมด")
            .setStyle(ButtonStyle.Success)
            .setEmoji("🛒"),

        new ButtonBuilder()
            .setCustomId("fall_in_love_contact")
            .setLabel("ติดต่อ")
            .setStyle(ButtonStyle.Secondary)
            .setEmoji("⚙️")
    );
}

function buildRoleSelectMenu() {
    const menu = new StringSelectMenuBuilder()
        .setCustomId("fall_in_love_role_select")
        .setPlaceholder("เลือกยศที่ต้องการซื้อ...")
        .setMinValues(1)
        .setMaxValues(1)
        .addOptions(
            ROLE_TIERS.map((tier) => ({
                label: `${tier.roleName} (${tier.price} บาท)`,
                value: tier.roleName,
                description: `ซื้อยศ ${tier.roleName} ราคา ${tier.price} บาท`,
                emoji: "👑",
            }))
        );

    return new ActionRowBuilder().addComponents(menu);
}

function buildVoucherModal(tier = null) {
    const modal = new ModalBuilder()
        .setCustomId(
            tier
                ? `fall_in_love_voucher_${tier.roleName}`
                : "fall_in_love_voucher_topup"
        )
        .setTitle(
            tier
                ? `ซื้อยศ ${tier.roleName} (${tier.price}฿)`.slice(0, 45)
                : "กรุณากรอกลิงก์ซองอั่งเปา"
        );

    const voucherInput = new TextInputBuilder()
        .setCustomId("voucher_url")
        .setLabel("ลิงก์ซองอั่งเปา TrueMoney")
        .setPlaceholder("https://gift.truemoney.com/campaign/?v=xxxxxxxx")
        .setStyle(TextInputStyle.Short)
        .setRequired(true)
        .setMaxLength(250);

    modal.addComponents(
        new ActionRowBuilder().addComponents(voucherInput)
    );

    return modal;
}

// =========================================================
// INTERACTION HANDLER
// =========================================================

client.on(Events.InteractionCreate, async (interaction) => {
    try {
        // -----------------------------
        // Shop buttons
        // -----------------------------
        if (interaction.isButton()) {
            if (interaction.customId === "fall_in_love_topup") {
                await interaction.showModal(buildVoucherModal());
                return;
            }

            if (interaction.customId === "fall_in_love_prices") {
                await interaction.reply({
                    embeds: [buildPriceEmbed()],
                    components: [buildRoleSelectMenu()],
                    ephemeral: true,
                });
                return;
            }

            if (interaction.customId === "fall_in_love_contact") {
                await interaction.reply({
                    content: `มีปัญหาอะไรสอบถามได้ที่ช่อง > ${TICKET_CHANNEL_URL}`,
                    ephemeral: true,
                });
                return;
            }
        }

        // -----------------------------
        // Role dropdown
        // -----------------------------
        if (
            interaction.isStringSelectMenu() &&
            interaction.customId === "fall_in_love_role_select"
        ) {
            const chosen = ROLE_TIERS.find(
                (tier) => tier.roleName === interaction.values[0]
            );

            if (!chosen) {
                await interaction.reply({
                    content: "ไม่พบยศที่เลือก",
                    ephemeral: true,
                });
                return;
            }

            await interaction.showModal(buildVoucherModal(chosen));
            return;
        }

        // -----------------------------
        // Voucher modal submit
        // -----------------------------
        if (
            interaction.isModalSubmit() &&
            (
                interaction.customId === "fall_in_love_voucher_topup" ||
                interaction.customId.startsWith("fall_in_love_voucher_")
            )
        ) {
            await interaction.deferReply({ ephemeral: true });

            const voucherUrl = interaction.fields
                .getTextInputValue("voucher_url")
                .trim();

            const user = interaction.user;

            let targetTier = null;

            if (interaction.customId !== "fall_in_love_voucher_topup") {
                const roleName = interaction.customId.replace(
                    "fall_in_love_voucher_",
                    ""
                );

                targetTier = ROLE_TIERS.find(
                    (tier) => tier.roleName === roleName
                ) || null;
            }

            const selectedRoleName = targetTier?.roleName || null;

            const result = await checkVoucherStatus(
                voucherUrl,
                user.id
            );

            if (!result.passed) {
                await sendWebhookLog({
                    passed: false,
                    user,
                    statusDetail: result.detail,
                    amount: result.amount,
                    selectedRole: selectedRoleName,
                });

                await interaction.editReply(
                    `❌ **ตรวจสอบซองไม่ผ่าน:** ${result.detail}\n` +
                    `แจ้งปัญหา Ticket ได้ที่ > ${TICKET_CHANNEL_URL}`
                );
                return;
            }

            let matchedTier = targetTier;

            if (targetTier) {
                if (result.amount < targetTier.price) {
                    const detail =
                        `เลือกซื้อยศ @${targetTier.roleName} ราคา ${targetTier.price} บาท ` +
                        `แต่ซองมียอด ${result.amount} บาท`;

                    await sendWebhookLog({
                        passed: false,
                        user,
                        statusDetail: detail,
                        amount: result.amount,
                        selectedRole: selectedRoleName,
                    });

                    await interaction.editReply(
                        `⚠️ ${detail}\nแจ้งปัญหา Ticket ได้ที่ > ${TICKET_CHANNEL_URL}`
                    );
                    return;
                }
            } else {
                matchedTier = [...ROLE_TIERS]
                    .sort((a, b) => b.price - a.price)
                    .find((tier) => result.amount >= tier.price) || null;
            }

            if (!matchedTier) {
                const detail =
                    `รับซองได้ ${result.amount} บาท แต่ยอดไม่ถึงขั้นต่ำของยศ`;

                await sendWebhookLog({
                    passed: false,
                    user,
                    statusDetail: detail,
                    amount: result.amount,
                });

                await interaction.editReply(`⚠️ ${detail}`);
                return;
            }

            if (!interaction.guild) {
                await interaction.editReply(
                    "กรุณาทำรายการภายในเซิร์ฟเวอร์ของร้าน"
                );
                return;
            }

            const member = await interaction.guild.members
                .fetch(user.id)
                .catch(() => null);

            if (!member) {
                await interaction.editReply(
                    "ไม่สามารถค้นหาสมาชิกในเซิร์ฟเวอร์ได้"
                );
                return;
            }

            const role = interaction.guild.roles.cache.find(
                (item) => item.name === matchedTier.roleName
            );

            if (!role) {
                await interaction.editReply(
                    `❌ ไม่พบยศ \`${matchedTier.roleName}\` ในเซิร์ฟเวอร์ กรุณาแจ้งแอดมิน`
                );
                return;
            }

            try {
                await member.roles.add(
                    role,
                    `${SHOP_NAME} verified purchase`
                );
            } catch (error) {
                logError("Could not assign role:", error);

                if (error.code === 50013) {
                    await interaction.editReply(
                        "❌ บอทไม่มีสิทธิ์แจกยศ กรุณาให้แอดมินเลื่อนยศบอทให้อยู่สูงกว่ายศร้าน"
                    );
                } else {
                    await interaction.editReply(
                        "❌ Discord ขัดข้องขณะแจกยศ กรุณาติดต่อแอดมิน"
                    );
                }

                return;
            }

            // บันทึกซองหลังจากแจกยศสำเร็จ
            const saved = saveUsedVoucher(
                result.code,
                user.id,
                result.amount
            );

            if (!saved) {
                logError("Voucher already claimed:", result.code);

                await interaction.editReply(
                    "⚠️ ระบบพบการทำรายการซ้ำ กรุณาติดต่อแอดมินเพื่อตรวจสอบ"
                );
                return;
            }

            await sendWebhookLog({
                passed: true,
                user,
                statusDetail: "ตรวจสอบซองผ่านและแจกยศสำเร็จ",
                amount: result.amount,
                selectedRole: selectedRoleName,
                grantedRoles: [role.name],
            });

            await interaction.editReply(
                `✅ เติมเงินสำเร็จ ${result.amount} บาท! ` +
                `ได้รับยศ **${matchedTier.roleName}** เรียบร้อยแล้ว\n` +
                `แจ้งปัญหา Ticket ได้ที่ > ${TICKET_CHANNEL_URL}`
            );
        }
    } catch (error) {
        logError("Interaction error:", error);

        if (interaction.isRepliable() && !interaction.replied && !interaction.deferred) {
            await interaction.reply({
                content: "เกิดข้อผิดพลาดระหว่างดำเนินการ กรุณาลองใหม่หรือติดต่อแอดมิน",
                ephemeral: true,
            }).catch(() => {});
        } else if (interaction.isRepliable() && interaction.deferred) {
            await interaction.editReply(
                "เกิดข้อผิดพลาดระหว่างดำเนินการ กรุณาลองใหม่หรือติดต่อแอดมิน"
            ).catch(() => {});
        }
    }
});

// =========================================================
// DASHBOARD
// =========================================================

const app = express();

app.get("/", (_req, res) => {
    const status = client.isReady()
        ? "🟢 ออนไลน์แล้ว!"
        : "🟡 กำลังเชื่อมต่อ";

    const guildCount = client.guilds.cache.size;

    const memberCount = client.guilds.cache.reduce(
        (total, guild) => total + (guild.memberCount || 0),
        0
    );

    const { voucherCount, totalAmount } = getDashboardStats();

    res.send(`<!DOCTYPE html>
<html lang="th">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="refresh" content="30">
    <title>${SHOP_NAME} Dashboard</title>
    <style>
        * { box-sizing: border-box; }
        body {
            margin: 0;
            min-height: 100vh;
            background: #fff1f5;
            color: #4a2535;
            font-family: Arial, sans-serif;
        }
        header {
            background: #e91e63;
            color: white;
            padding: 30px 20px;
            text-align: center;
        }
        main {
            max-width: 1000px;
            margin: 30px auto;
            padding: 0 20px;
        }
        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
        }
        .card {
            background: white;
            padding: 25px;
            border-radius: 15px;
            box-shadow: 0 4px 15px #00000010;
        }
        .value {
            font-size: 28px;
            font-weight: bold;
            color: #e91e63;
            margin-top: 15px;
        }
        footer {
            text-align: center;
            padding: 25px;
            color: #886875;
        }
    </style>
</head>
<body>
    <header>
        <h1>🌸 ${SHOP_NAME}</h1>
        <p>ระบบจัดการร้านค้าและบอท Discord</p>
    </header>
    <main>
        <h2>Dashboard</h2>
        <div class="grid">
            <div class="card">
                <h3>สถานะบอท</h3>
                <div class="value">${status}</div>
            </div>
            <div class="card">
                <h3>เซิร์ฟเวอร์ Discord</h3>
                <div class="value">${guildCount}</div>
            </div>
            <div class="card">
                <h3>สมาชิกทั้งหมด</h3>
                <div class="value">${memberCount.toLocaleString("th-TH")}</div>
            </div>
            <div class="card">
                <h3>ซองที่ใช้แล้ว</h3>
                <div class="value">${voucherCount.toLocaleString("th-TH")}</div>
            </div>
            <div class="card">
                <h3>ยอดเงินที่รับแล้ว</h3>
                <div class="value">${totalAmount.toLocaleString("th-TH", {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2
                })} บาท</div>
            </div>
        </div>
        <p style="margin-top:30px">ระบบอัปเดตข้อมูลอัตโนมัติทุก 30 วินาที</p>
    </main>
    <footer>${SHOP_NAME} • Discord Shop Dashboard</footer>
</body>
</html>`);
});

app.get("/health", (_req, res) => {
    if (client.isReady()) {
        return res.status(200).send(`${SHOP_NAME} Bot is online!`);
    }

    return res.status(503).send(`${SHOP_NAME} Bot is starting...`);
});

app.listen(PORT, "0.0.0.0", () => {
    log(`Dashboard listening on port ${PORT}`);
});

// =========================================================
// BOT ONLINE NOTICE
// =========================================================

let onlineNoticeSent = false;

client.once(Events.ClientReady, async (readyClient) => {
    log(`🟢 ${SHOP_NAME} บอทออนไลน์แล้ว!`);
    log(`Logged in as ${readyClient.user.tag} (${readyClient.user.id})`);

    if (onlineNoticeSent) return;
    onlineNoticeSent = true;

    if (!ONLINE_NOTICE_CHANNEL_ID) {
        log("ONLINE_NOTICE_CHANNEL_ID is empty; notice will only appear in Render Logs.");
        return;
    }

    try {
        const channel = await readyClient.channels.fetch(
            ONLINE_NOTICE_CHANNEL_ID
        );

        if (!channel || !channel.isTextBased()) {
            logError("Online notice channel not found or is not a text channel.");
            return;
        }

        await channel.send(`🟢 **${SHOP_NAME} บอทออนไลน์แล้ว!**`);
        log(`Online notice sent to channel ${ONLINE_NOTICE_CHANNEL_ID}`);
    } catch (error) {
        logError("Could not send online notice:", error);
    }
});

// =========================================================
// ADMIN COMMAND: !Role
// =========================================================

client.on(Events.MessageCreate, async (message) => {
    if (message.author.bot || !message.guild) return;
    if (message.content.trim().toLowerCase() !== "!role") return;

    const isAdmin = ADMIN_USER_IDS.size
        ? ADMIN_USER_IDS.has(message.author.id)
        : message.member.permissions.has(
            PermissionsBitField.Flags.ManageGuild
        );

    if (!isAdmin) return;

    await message.delete().catch(() => {});

    const embed = new EmbedBuilder()
        .setTitle(`★ ${SHOP_NAME} ★`)
        .setDescription(
            "| 🌸 ระบบซื้อยศอัตโนมัติ 24 ชั่วโมง ✨\n\n" +
            '```diff\n+ กดปุ่ม "เติมเงินซื้อยศ" เพื่อซื้อยศ\n```\n' +
            '```diff\n- กดปุ่ม "ราคายศทั้งหมด" เพื่อดูราคายศทั้งหมด\n```\n' +
            `แจ้งปัญหา Ticket ได้ที่ > ${TICKET_CHANNEL_URL}`
        )
        .setColor(0x2ecc71)
        .setFooter({
            text: `${SHOP_NAME} | ระบบทำงานอัตโนมัติ`,
        });

    if (GUIDE_IMAGE_URL) {
        embed.setImage(GUIDE_IMAGE_URL);
    }

    await message.channel.send({
        embeds: [embed],
        components: [buildShopButtons()],
    });
});

// =========================================================
// START
// =========================================================

if (!BOT_TOKEN) {
    throw new Error("BOT_TOKEN is missing. Set it in Render Environment Variables.");
}

client.login(BOT_TOKEN);
