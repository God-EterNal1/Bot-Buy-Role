require("dotenv").config();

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
    PermissionFlagsBits,
} = require("discord.js");

const express = require("express");
const Database = require("better-sqlite3");
const fs = require("fs");
const path = require("path");

// =========================================================
// FALL IN LOVE SHOP — JavaScript / Node.js
// Discord.js + Express Dashboard + SQLite
// =========================================================

const SHOP_NAME = process.env.SHOP_NAME || "FALL IN LOVE SHOP";
const BOT_TOKEN = process.env.BOT_TOKEN || "";
const WEBHOOK_URL = process.env.WEBHOOK_URL || "";
const VOUCHER_API_URL = process.env.VOUCHER_API_URL || "";
const TICKET_CHANNEL_URL =
    process.env.TICKET_CHANNEL_URL ||
    "https://discord.com/channels/1575445473525899274/1575453393139277884";

const GUIDE_IMAGE_URL =
    process.env.GUIDE_IMAGE_URL ||
    "https://cdn.discordapp.com/attachments/889976848581287946/1193140899987865600/Herrscher.of.the.Void.full.2866346.gif";

const ADMIN_USER_IDS = new Set(
    (process.env.ADMIN_USER_IDS || "")
        .split(",")
        .map((id) => id.trim())
        .filter((id) => /^\d+$/.test(id))
);

const PORT = Number(process.env.PORT || 10000);

// ตั้ง DB_PATH=/var/data/shop.sqlite3 เมื่อมี Render Disk
// และ Mount Path ของ Disk เป็น /var/data
let DB_PATH = process.env.DB_PATH || "data/shop.sqlite3";

// =========================================================
// ROLE TIERS
// =========================================================

const ROLE_TIERS = [
    {
        price: 399,
        role_name: "VVIP Dev Unlimited",
        benefits:
            "สิ่งที่จะได้รับ **@VVIP 200 Baht** / **@VIP 100 Baht** / " +
            "**@ยศ แชร์ดิส** และห้อง VIP สำหรับแจกของและพูดคุย " +
            "พร้อมสิทธิ์เข้าถึงห้องต่าง ๆ ในดิส\n" +
            "✨ **สิ่งที่จะได้รับเป็นพิเศษ** ✨\n" +
            "• ส่วนลดค่าบริการเขียน Website / Code ทุกภาษา จำนวน 2 ครั้ง",
    },
    {
        price: 200,
        role_name: "VVIP 200 Baht",
        benefits:
            "สิ่งที่จะได้รับ **@VIP 100 Baht** / **@ยศ แชร์ดิส** " +
            "และสิทธิ์เข้าห้อง VIP สำหรับแจกของและพูดคุย",
    },
    {
        price: 100,
        role_name: "VIP 100 Baht",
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

// =========================================================
// DATABASE
// =========================================================

let db;

function prepareDatabase() {
    try {
        const directory = path.dirname(DB_PATH);
        fs.mkdirSync(directory, { recursive: true });

        db = new Database(DB_PATH);
        db.pragma("journal_mode = WAL");

        log("Database path:", DB_PATH);
    } catch (error) {
        log("Cannot use configured DB_PATH:", error.message);
        log("Using fallback database: data/shop.sqlite3");

        DB_PATH = "data/shop.sqlite3";
        fs.mkdirSync(path.dirname(DB_PATH), { recursive: true });

        db = new Database(DB_PATH);
        db.pragma("journal_mode = WAL");
    }

    db.exec(`
        CREATE TABLE IF NOT EXISTS used_vouchers (
            code TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            amount REAL NOT NULL,
            used_at TEXT NOT NULL
        )
    `);
}

function getUsedVoucher(code) {
    return db
        .prepare(`
            SELECT user_id, amount, used_at
            FROM used_vouchers
            WHERE code = ?
        `)
        .get(code);
}

function saveUsedVoucher(code, userId, amount) {
    try {
        db.prepare(`
            INSERT INTO used_vouchers
            (code, user_id, amount, used_at)
            VALUES (?, ?, ?, ?)
        `).run(
            code,
            userId,
            amount,
            new Date().toISOString()
        );

        return true;
    } catch (error) {
        if (error.code === "SQLITE_CONSTRAINT_PRIMARYKEY") {
            return false;
        }

        throw error;
    }
}

function getDashboardStats() {
    const row = db.prepare(`
        SELECT
            COUNT(*) AS voucher_count,
            COALESCE(SUM(amount), 0) AS total_amount
        FROM used_vouchers
    `).get();

    return {
        voucherCount: row.voucher_count,
        totalAmount: Number(row.total_amount),
    };
}

// =========================================================
// TRUE MONEY VOUCHER
// =========================================================

function extractVoucherCode(url) {
    try {
        const parsed = new URL(url);

        if (
            !["http:", "https:"].includes(parsed.protocol) ||
            parsed.hostname.toLowerCase() !== "gift.truemoney.com" ||
            !parsed.pathname.startsWith("/campaign/")
        ) {
            return null;
        }

        const code = parsed.searchParams.get("v");

        if (!code || !/^[A-Za-z0-9_-]+$/.test(code)) {
            return null;
        }

        return code;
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
                `ซองนี้ถูกใช้งานไปแล้ว ` +
                `(User ID: ${previous.user_id}, เวลา: ${previous.used_at})`,
            amount: Number(previous.amount),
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
            headers: {
                "Content-Type": "application/json",
            },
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
                detail:
                    data.message ||
                    "ซองเสีย / หมดอายุ / ไม่สามารถรับซองได้",
                amount: Number(data.amount || 0),
                code: null,
            };
        }

        const amount = Number(data.amount || 0);

        if (!Number.isFinite(amount) || amount <= 0) {
            return {
                passed: false,
                detail: "API ไม่ได้ส่งยอดเงินที่ถูกต้องกลับมา",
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
        log("Voucher API error:", error.message);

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
        .setTimestamp()
        .addFields(
            {
                name: "สถานะ",
                value: passed ? "✅ ผ่าน (ซองถูกต้อง)" : "❌ ไม่ผ่าน",
                inline: false,
            },
            {
                name: "ผู้ทำรายการ",
                value: `${user} | ID: ${user.id}`,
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
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                username: `${SHOP_NAME} Logger`,
                embeds: [embed.toJSON()],
            }),
            signal: AbortSignal.timeout(10000),
        });

        if (![200, 204].includes(response.status)) {
            log("Webhook returned HTTP", response.status);
        }
    } catch (error) {
        log("Webhook delivery failed:", error.message);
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
            name: `ยศ @${tier.role_name} ราคา ${tier.price} บาท`,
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
// MODAL HELPERS
// =========================================================

function createVoucherModal(tierIndex = "none") {
    const tier =
        tierIndex === "none" ? null : ROLE_TIERS[Number(tierIndex)];

    const title = tier
        ? `ซื้อยศ @${tier.role_name} (${tier.price}฿)`
        : "กรุณากรอกลิงก์ซองอั่งเปา";

    const modal = new ModalBuilder()
        .setCustomId(`voucher_modal:${tierIndex}`)
        .setTitle(title.slice(0, 45));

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
// SHOP BUTTONS
// =========================================================

function createShopRow() {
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

function createRoleSelectRow() {
    const menu = new StringSelectMenuBuilder()
        .setCustomId("fall_in_love_role_select")
        .setPlaceholder("เลือกยศที่ต้องการซื้อ...")
        .setMinValues(1)
        .setMaxValues(1)
        .addOptions(
            ROLE_TIERS.map((tier, index) => ({
                label: `${tier.role_name} (${tier.price} บาท)`,
                value: String(index),
                description: `ซื้อยศ ${tier.role_name} ราคา ${tier.price} บาท`,
                emoji: "👑",
            }))
        );

    return new ActionRowBuilder().addComponents(menu);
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
// DASHBOARD WEB SERVER
// =========================================================

const app = express();

app.get("/", (_request, response) => {
    const botStatus = client.isReady()
        ? "🟢 บอทออนไลน์แล้ว!"
        : "🟡 บอทกำลังเชื่อมต่อ Discord...";

    const guildCount = client.guilds.cache.size;

    const memberCount = client.guilds.cache.reduce(
        (total, guild) => total + (guild.memberCount || 0),
        0
    );

    let voucherCount = 0;
    let totalAmount = 0;

    try {
        const stats = getDashboardStats();
        voucherCount = stats.voucherCount;
        totalAmount = stats.totalAmount;
    } catch (error) {
        log("Dashboard database error:", error.message);
    }

    const safeShopName = escapeHtml(SHOP_NAME);

    response.status(200).send(`
        <!DOCTYPE html>
        <html lang="th">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <meta http-equiv="refresh" content="30">
            <title>${safeShopName} Dashboard</title>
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
                    font-size: 25px;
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
                <h1>🌸 ${safeShopName}</h1>
                <p>ระบบจัดการร้านค้าและบอท Discord</p>
            </header>
            <main>
                <h2>Dashboard</h2>
                <div class="grid">
                    <div class="card">
                        <h3>สถานะบอท</h3>
                        <div class="value">${botStatus}</div>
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
            <footer>${safeShopName} • Discord Shop Dashboard</footer>
        </body>
        </html>
    `);
});

app.get("/health", (_request, response) => {
    if (client.isReady()) {
        return response.status(200).send("FALL IN LOVE SHOP Bot is online!");
    }

    return response.status(503).send("Bot is starting...");
});

function escapeHtml(value) {
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

const server = app.listen(PORT, "0.0.0.0", () => {
    log(`Dashboard listening on port ${PORT}`);
});

// =========================================================
// DISCORD EVENTS
// =========================================================

client.once(Events.ClientReady, (readyClient) => {
    log(`Logged in as ${readyClient.user.tag} (${readyClient.user.id})`);
    log("FALL IN LOVE SHOP Bot is online!");
});

client.on(Events.InteractionCreate, async (interaction) => {
    try {
        // -----------------------------------------
        // BUTTONS
        // -----------------------------------------

        if (interaction.isButton()) {
            if (interaction.customId === "fall_in_love_topup") {
                return interaction.showModal(createVoucherModal());
            }

            if (interaction.customId === "fall_in_love_prices") {
                return interaction.reply({
                    embeds: [buildPriceEmbed()],
                    components: [createRoleSelectRow()],
                    ephemeral: true,
                });
            }

            if (interaction.customId === "fall_in_love_contact") {
                return interaction.reply({
                    content: `มีปัญหาอะไรสอบถามได้ที่ช่อง > ${TICKET_CHANNEL_URL}`,
                    ephemeral: true,
                });
            }
        }

        // -----------------------------------------
        // ROLE DROPDOWN
        // -----------------------------------------

        if (
            interaction.isStringSelectMenu() &&
            interaction.customId === "fall_in_love_role_select"
        ) {
            const tierIndex = interaction.values[0];

            if (!ROLE_TIERS[Number(tierIndex)]) {
                return interaction.reply({
                    content: "ไม่พบยศที่เลือก",
                    ephemeral: true,
                });
            }

            return interaction.showModal(createVoucherModal(tierIndex));
        }

        // -----------------------------------------
        // VOUCHER MODAL
        // -----------------------------------------

        if (
            interaction.isModalSubmit() &&
            interaction.customId.startsWith("voucher_modal:")
        ) {
            await interaction.deferReply({ ephemeral: true });

            const tierIndex = interaction.customId.split(":")[1];
            const targetTier =
                tierIndex === "none"
                    ? null
                    : ROLE_TIERS[Number(tierIndex)];

            if (tierIndex !== "none" && !targetTier) {
                return interaction.editReply("ไม่พบยศที่เลือก");
            }

            const voucherUrl = interaction.fields
                .getTextInputValue("voucher_url")
                .trim();

            const user = interaction.user;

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
                    selectedRole: targetTier?.role_name || null,
                });

                return interaction.editReply(
                    `❌ **ตรวจสอบซองไม่ผ่าน:** ${result.detail}\n` +
                    `แจ้งปัญหา Ticket ได้ที่ > ${TICKET_CHANNEL_URL}`
                );
            }

            let matchedTier = targetTier;

            if (targetTier) {
                if (result.amount < targetTier.price) {
                    const detail =
                        `เลือกซื้อยศ @${targetTier.role_name} ` +
                        `ราคา ${targetTier.price} บาท ` +
                        `แต่ซองมียอด ${result.amount} บาท`;

                    await sendWebhookLog({
                        passed: false,
                        user,
                        statusDetail: detail,
                        amount: result.amount,
                        selectedRole: targetTier.role_name,
                    });

                    return interaction.editReply(
                        `⚠️ ${detail}\n` +
                        `แจ้งปัญหา Ticket ได้ที่ > ${TICKET_CHANNEL_URL}`
                    );
                }
            } else {
                matchedTier = [...ROLE_TIERS]
                    .sort((a, b) => b.price - a.price)
                    .find((tier) => result.amount >= tier.price);
            }

            if (!matchedTier) {
                const detail =
                    `รับซองได้ ${result.amount} บาท ` +
                    "แต่ยอดไม่ถึงขั้นต่ำของยศ";

                await sendWebhookLog({
                    passed: false,
                    user,
                    statusDetail: detail,
                    amount: result.amount,
                });

                return interaction.editReply(`⚠️ ${detail}`);
            }

            if (!interaction.guild) {
                return interaction.editReply(
                    "กรุณาทำรายการภายในเซิร์ฟเวอร์ของร้าน"
                );
            }

            const member = await interaction.guild.members.fetch(user.id);

            const role = interaction.guild.roles.cache.find(
                (item) => item.name === matchedTier.role_name
            );

            if (!role) {
                return interaction.editReply(
                    `❌ ไม่พบยศ \`${matchedTier.role_name}\` ในเซิร์ฟเวอร์ กรุณาแจ้งแอดมิน`
                );
            }

            try {
                await member.roles.add(
                    role,
                    `${SHOP_NAME} verified purchase`
                );
            } catch (error) {
                if (error.code === 50013) {
                    return interaction.editReply(
                        "❌ บอทไม่มีสิทธิ์แจกยศ กรุณาเลื่อนยศบอทให้อยู่สูงกว่ายศร้าน"
                    );
                }

                log("Could not assign role:", error.message);

                return interaction.editReply(
                    "❌ Discord ขัดข้องขณะแจกยศ กรุณาติดต่อแอดมิน"
                );
            }

            // บันทึกซองหลังแจกยศสำเร็จ
            const saved = saveUsedVoucher(
                result.code,
                user.id,
                result.amount
            );

            if (!saved) {
                return interaction.editReply(
                    "⚠️ ระบบพบการทำรายการซ้ำ กรุณาติดต่อแอดมินเพื่อตรวจสอบ"
                );
            }

            await sendWebhookLog({
                passed: true,
                user,
                statusDetail: "ตรวจสอบซองผ่านและแจกยศสำเร็จ",
                amount: result.amount,
                selectedRole: targetTier?.role_name || null,
                grantedRoles: [role.name],
            });

            return interaction.editReply(
                `✅ เติมเงินสำเร็จ ${result.amount} บาท! ` +
                `ได้รับยศ **${matchedTier.role_name}** เรียบร้อยแล้ว\n` +
                `แจ้งปัญหา Ticket ได้ที่ > ${TICKET_CHANNEL_URL}`
            );
        }
    } catch (error) {
        log("Interaction error:", error);

        if (interaction.deferred || interaction.replied) {
            await interaction.editReply(
                "❌ เกิดข้อผิดพลาดในระบบ กรุณาติดต่อแอดมิน"
            ).catch(() => {});
        } else {
            await interaction.reply({
                content: "❌ เกิดข้อผิดพลาดในระบบ กรุณาติดต่อแอดมิน",
                ephemeral: true,
            }).catch(() => {});
        }
    }
});

// =========================================================
// ADMIN COMMAND: !Role
// =========================================================

client.on(Events.MessageCreate, async (message) => {
    if (message.author.bot || !message.guild) return;
    if (message.content.trim().toLowerCase() !== "!role") return;

    const allowed = ADMIN_USER_IDS.size
        ? ADMIN_USER_IDS.has(message.author.id)
        : message.member.permissions.has(PermissionFlagsBits.ManageGuild);

    if (!allowed) return;

    await message.delete().catch(() => {});

    const embed = new EmbedBuilder()
        .setTitle(`★ ${SHOP_NAME} ★`)
        .setDescription(
            "| 🌸 ระบบซื้อยศอัตโนมัติ 24 ชั่วโมง ✨\n\n" +
            "```diff\n+ กดปุ่ม \"เติมเงินซื้อยศ\" เพื่อซื้อยศ\n```\n" +
            "```diff\n- กดปุ่ม \"ราคายศทั้งหมด\" เพื่อดูราคายศทั้งหมด\n```\n" +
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
        components: [createShopRow()],
    });
});

// =========================================================
// START BOT
// =========================================================

async function startBot() {
    if (!BOT_TOKEN) {
        throw new Error(
            "BOT_TOKEN is missing. Set it in Render Environment Variables."
        );
    }

    prepareDatabase();

    await client.login(BOT_TOKEN);
}

startBot().catch((error) => {
    log("Bot startup failed:", error);
    process.exit(1);
});

// =========================================================
// GRACEFUL SHUTDOWN
// =========================================================

async function shutdown() {
    log("Shutting down...");

    try {
        client.destroy();
        if (db) db.close();
        server.close();
    } catch (error) {
        log("Shutdown error:", error.message);
    }

    process.exit(0);
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
