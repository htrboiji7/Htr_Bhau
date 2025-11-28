import os
import logging
import asyncio
from datetime import datetime, timedelta
from threading import Thread
from flask import Flask
from pymongo import MongoClient
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ContextTypes,
)

app_web = Flask('')

@app_web.route('/')
def home():
    return "I am alive"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app_web.run(host='0.0.0.0', port=port)

def keep_alive():
    t = Thread(target=run_web)
    t.start()

BOT_TOKEN = os.getenv("BOT_TOKEN")
MONGO_URI = os.getenv("MONGO_URI")
ADMINS = [1849178309, 8286480139]
REQUIRED_CHANNELS = ["Cric_Fantast07", "Htr_Edits", "Paisa_Looterss", "KaalBomber"]

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

if not MONGO_URI:
    logging.error("MONGO_URI is missing! Bot will fail to connect to database.")
    client = None
    db = None
    users = None
else:
    client = MongoClient(MONGO_URI)
    db = client["telegram_bot"]
    users = db["users"]

user_state = {}

def get_user_doc(user_id: int):
    if users is None: return {}
    doc = users.find_one({"user_id": user_id})
    if not doc:
        doc = {
            "user_id": user_id,
            "points": 0,
            "referrals": 0,
            "last_bonus": None,
            "referred_by": None,
            "joined_at": datetime.utcnow(),
        }
        users.insert_one(doc)
    return doc

async def is_joined_all(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    for ch in REQUIRED_CHANNELS:
        try:
            member = await context.bot.get_chat_member(f"@{ch}", user_id)
            if member.status in ("left", "kicked"):
                return False
        except Exception as e:
            logging.warning(f"Could not check membership for {ch}: {e}")
            return False
    return True

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = user.id

    if context.args and users is not None:
        try:
            raw = context.args[0]
            if raw.startswith("ref_"):
                ref_id = int(raw.split("_", 1)[1])
            else:
                ref_id = int(raw)
            
            if ref_id != uid:
                ref_doc = users.find_one({"user_id": ref_id})
                existing_user = users.find_one({"user_id": uid})
                
                if ref_doc and not existing_user:
                    users.update_one({"user_id": ref_id}, {"$inc": {"points": 1, "referrals": 1}})
                    new_doc = {
                        "user_id": uid,
                        "points": 0,
                        "referrals": 0,
                        "last_bonus": None,
                        "referred_by": ref_id,
                        "joined_at": datetime.utcnow(),
                    }
                    users.insert_one(new_doc)
        except Exception as e:
            logging.error(f"Referral error: {e}")

    if users is not None:
        get_user_doc(uid)

    joined = await is_joined_all(uid, context)
    if not joined:
        buttons = [[InlineKeyboardButton(f"Join {ch}", url=f"https://t.me/{ch}")] for ch in REQUIRED_CHANNELS]
        buttons.append([InlineKeyboardButton("I HAVE JOINED ✅", callback_data="verify")])
        await update.message.reply_text(
            "🛑 Please join all required channels to use this bot.",
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        return

    menu = [
        [InlineKeyboardButton("💣 Start Bombing", callback_data="bomb")],
        [InlineKeyboardButton("➕ Refer / Invite", callback_data="refer")],
        [InlineKeyboardButton("👤 My Stats", callback_data="stats")],
        [InlineKeyboardButton("🎁 Daily Bonus", callback_data="bonus")],
        [InlineKeyboardButton("🔧 Admin Panel", callback_data="admin")],
    ]
    if uid not in ADMINS:
        menu = [row for row in menu if row[0].callback_data != "admin"]

    await update.message.reply_text("Welcome — Simulation Bot (Simulation Only)", reply_markup=InlineKeyboardMarkup(menu))

async def help_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "/start - open menu\n"
        "/help - show this help\n"
        "/stats - show your stats\n"
        "/credits - show your points\n"
        "/refer - your referral link\n"
        "/top - top referrers\n"
    )
    await update.message.reply_text(text)

async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    doc = get_user_doc(uid)
    await update.message.reply_text(
        f"Points: {doc.get('points',0)}\nReferrals: {doc.get('referrals',0)}\nReferred by: {doc.get('referred_by')}"
    )

async def credits_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    doc = get_user_doc(uid)
    await update.message.reply_text(f"Your points: {doc.get('points',0)}")

async def refer_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    bot = await context.bot.get_me()
    bot_username = bot.username
    link = f"https://t.me/{bot_username}?start=ref_{uid}"
    await update.message.reply_text(f"Your referral link:\n{link}")

async def top_referrers(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if users is None: return
    top = list(users.find().sort("referrals", -1).limit(10))
    lines = [f"{i+1}. {u.get('user_id')} → {u.get('referrals',0)}" for i, u in enumerate(top)]
    if not lines:
        await update.message.reply_text("No referrers yet.")
    else:
        await update.message.reply_text("Top referrers:\n" + "\n".join(lines))

async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id

    if q.data == "verify":
        if await is_joined_all(uid, context):
            await q.edit_message_text("✅ Verification successful! Loading menu...")
            await start(update, context) 
        else:
            await q.edit_message_text("❌ You still haven't joined all channels. Please join and click verify again.")
        return

    if q.data == "bomb":
        user_state[uid] = "awaiting_number"
        await q.edit_message_text("Enter 10 digit target number (no country code):")
        return

    if q.data == "refer":
        await refer_cmd(update, context)
        return

    if q.data == "stats":
        await stats_cmd(update, context)
        return

    if q.data == "bonus":
        doc = get_user_doc(uid)
        last = doc.get("last_bonus")
        now = datetime.utcnow()
        if last and (now - last) < timedelta(hours=24):
            remaining = timedelta(hours=24) - (now - last)
            hrs = remaining.seconds // 3600
            mins = (remaining.seconds % 3600) // 60
            await q.edit_message_text(f"⛔ Bonus claimed recently. Try after {hrs}h {mins}m")
            return
        users.update_one({"user_id": uid}, {"$inc": {"points": 2}, "$set": {"last_bonus": now}}, upsert=True)
        await q.edit_message_text("🎁 You received 2 points! Come back after 24h.")
        return

    if q.data == "admin":
        if uid not in ADMINS:
            await q.edit_message_text("❌ You are not admin.")
            return
        await q.edit_message_text(
            "Admin commands available:\n/addcredits <user_id> <points>\n/setpoints <user_id> <points>\n/broadcast <message>"
        )
        return

async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not update.message or not update.message.text:
        return
        
    text = update.message.text.strip()

    if user_state.get(uid) == "awaiting_number":
        if not text.isdigit() or len(text) != 10:
            await update.message.reply_text("❌ Enter a valid 10-digit number.")
            return
        
        user_state[uid] = None
        
        if users is not None:
            users.update_one({"user_id": uid}, {"$inc": {"points": 1}}, upsert=True)
        
        status_msg = await update.message.reply_text(f"💣 Bombing started on {text}")
        
        for p in ("10%", "35%", "60%", "90%", "100%"):
            await asyncio.sleep(1)
            try:
                await status_msg.edit_text(f"💣 Bombing started on {text}\n💥 Progress: {p}")
            except Exception:
                pass
                
        await update.message.reply_text("✔ Completed (Simulation Only)")
        return

async def addcredits(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid not in ADMINS or users is None: return
    if not context.args or len(context.args) != 2:
        await update.message.reply_text("Usage: /addcredits <user_id> <points>")
        return
    try:
        target = int(context.args[0])
        pts = int(context.args[1])
    except ValueError:
        await update.message.reply_text("Invalid number format.")
        return
    users.update_one({"user_id": target}, {"$inc": {"points": pts}}, upsert=True)
    await update.message.reply_text(f"✅ Added {pts} points to {target}.")

async def setpoints(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid not in ADMINS or users is None: return
    if not context.args or len(context.args) != 2:
        await update.message.reply_text("Usage: /setpoints <user_id> <points>")
        return
    try:
        target = int(context.args[0])
        pts = int(context.args[1])
    except ValueError:
        await update.message.reply_text("Invalid number format.")
        return
    users.update_one({"user_id": target}, {"$set": {"points": pts}}, upsert=True)
    await update.message.reply_text(f"✅ Set points of {target} to {pts}.")

async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid not in ADMINS or users is None: return
    msg = " ".join(context.args)
    if not msg:
        await update.message.reply_text("Usage: /broadcast <message>")
        return
    
    await update.message.reply_text("Starting broadcast...")
    cnt = 0
    cursor = users.find({}, {"user_id": 1})
    
    for u in cursor:
        try:
            await context.bot.send_message(u["user_id"], msg)
            cnt += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await update.message.reply_text(f"Broadcast sent to {cnt} users.")

if __name__ == "__main__":
    if not BOT_TOKEN:
        print("Error: BOT_TOKEN is not set in environment variables.")

    keep_alive()

    if BOT_TOKEN:
        app = ApplicationBuilder().token(BOT_TOKEN).build()

        app.add_handler(CommandHandler("start", start))
        app.add_handler(CommandHandler("help", help_menu))
        app.add_handler(CommandHandler("stats", stats_cmd))
        app.add_handler(CommandHandler("credits", credits_cmd))
        app.add_handler(CommandHandler("refer", refer_cmd))
        app.add_handler(CommandHandler("top", top_referrers))
        app.add_handler(CommandHandler("addcredits", addcredits))
        app.add_handler(CommandHandler("setpoints", setpoints))
        app.add_handler(CommandHandler("broadcast", broadcast))
        
        app.add_handler(CallbackQueryHandler(on_callback))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))

        print("Bot is starting...")
        app.run_polling(drop_pending_updates=True)