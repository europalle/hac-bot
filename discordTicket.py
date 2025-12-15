import discord
from discord import app_commands
from discord.ext import commands
import json
import os

# --- CONFIGURATION STORAGE ---
CONFIG_FILE = "bot_config.json"

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return {}
    return {}

def save_config(config):
    with open(CONFIG_FILE, "w") as f:
        json.dump(config, f, indent=4)

bot_config = load_config()

# --- BOT SETUP ---
TOKEN = ""  # <--- PASTE YOUR TOKEN HERE
GUILD_ID =   # <--- PASTE YOUR SERVER ID HERE (Optional, for faster sync)

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

# --- ERROR HANDLER ---
# Catches "Missing Permissions" errors for non-admins
async def on_tree_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        await interaction.response.send_message("❌ **Access Denied:** You need Administrator permissions to use this.", ephemeral=True)
    else:
        # Print error to console for debugging, tell user generic error
        print(f"Error: {error}") 
        await interaction.response.send_message(f"⚠️ An error occurred: {str(error)}", ephemeral=True)

class TicketBot(discord.Client):
    def __init__(self):
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        self.tree.on_error = on_tree_error
        if GUILD_ID:
            guild = discord.Object(id=GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

bot = TicketBot()

# --- TICKET BUTTON VIEW ---
class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Apply Now", style=discord.ButtonStyle.danger, custom_id="create_ticket_btn")
    async def create_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        # 1. LOAD CONFIG
        app_cat_id = bot_config.get("app_category_id")
        review_cat_id = bot_config.get("review_category_id")
        staff_role_id = bot_config.get("staff_role_id")

        if not app_cat_id or not review_cat_id:
            await interaction.response.send_message("⚠️ Categories not set! Admin must run `/setup_tickets`.", ephemeral=True)
            return

        guild = interaction.guild
        app_category = guild.get_channel(app_cat_id)
        review_category = guild.get_channel(review_cat_id)
        staff_role = guild.get_role(staff_role_id) if staff_role_id else None

        if not app_category or not review_category:
             await interaction.response.send_message("⚠️ Configured categories missing. Run `/setup_tickets` again.", ephemeral=True)
             return

        # 2. PERMISSIONS
        # ---------------------------------------------------------
        
        # A. Setup Public Permissions (User + Bot + Staff)
        overwrites_public = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(read_messages=True)
        }
        
        # NEW: Add Staff to Public Channel
        if staff_role:
            overwrites_public[staff_role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)

        # B. Setup Private Permissions (Bot + Staff)
        overwrites_private = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            guild.me: discord.PermissionOverwrite(read_messages=True)
        }
        
        # Add Staff to Private Channel
        if staff_role:
            overwrites_private[staff_role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)

        # 3. CREATE CHANNELS
        public_channel = await guild.create_text_channel(
            name=f"app-{interaction.user.name}",
            category=app_category,
            overwrites=overwrites_public
        )

        review_channel = await guild.create_text_channel(
            name=f"review-{interaction.user.name}",
            category=review_category,
            overwrites=overwrites_private
        )

        # 4. SYNC & SEND
        await public_channel.edit(topic=f"LINKED_ID: {review_channel.id} | Applicant: {interaction.user.id}")
        await review_channel.edit(topic=f"LINKED_ID: {public_channel.id} | Applicant: {interaction.user.id}")

        await public_channel.send(f"Welcome {interaction.user.mention}! Please fill out your application here.")
        
        embed = discord.Embed(title="New Application", description=f"Applicant: {interaction.user.mention}", color=discord.Color.red())
        embed.add_field(name="Public Channel", value=public_channel.mention)
        if not staff_role:
            embed.set_footer(text="⚠️ Staff Role not set. Run /setup_role")
        await review_channel.send(embed=embed)

        await interaction.response.send_message(f"Ticket created! {public_channel.mention}", ephemeral=True)

# --- MODAL ---
class PanelModal(discord.ui.Modal, title="Customize Application Panel"):
    panel_title = discord.ui.TextInput(
        label="Panel Title",
        default=bot_config.get("panel_title", "Apply for Entry"),
        required=True, max_length=256
    )
    panel_desc = discord.ui.TextInput(
        label="Panel Description",
        default=bot_config.get("panel_desc", "Click the button below to start your application."),
        style=discord.TextStyle.paragraph,
        required=True, max_length=4000
    )

    async def on_submit(self, interaction: discord.Interaction):
        bot_config["panel_title"] = self.panel_title.value
        bot_config["panel_desc"] = self.panel_desc.value
        save_config(bot_config)
        await interaction.response.send_message("✅ Panel settings updated! Run `/panel` to post it.", ephemeral=True)

# --- SLASH COMMANDS (ALL ADMIN LOCKED) ---

@bot.tree.command(name="setup_role", description="Admin: Set the Staff role for tickets")
@app_commands.describe(role="The role that can see private review channels")
@app_commands.checks.has_permissions(administrator=True)
async def setup_role(interaction: discord.Interaction, role: discord.Role):
    bot_config["staff_role_id"] = role.id
    save_config(bot_config)
    await interaction.response.send_message(f"✅ **Staff Role Updated!**\nTickets will now add: {role.mention}", ephemeral=True)

@bot.tree.command(name="setup_panel", description="Admin: Customize panel text")
@app_commands.checks.has_permissions(administrator=True)
async def setup_panel(interaction: discord.Interaction):
    await interaction.response.send_modal(PanelModal())

@bot.tree.command(name="setup_tickets", description="Admin: Set category destinations")
@app_commands.describe(
    app_category="Category for User Interaction",
    review_category="Category for Private Staff Review",
    archive_category="Category for Closed Tickets"
)
@app_commands.checks.has_permissions(administrator=True)
async def setup_tickets(
    interaction: discord.Interaction, 
    app_category: discord.CategoryChannel, 
    review_category: discord.CategoryChannel, 
    archive_category: discord.CategoryChannel
):
    bot_config["app_category_id"] = app_category.id
    bot_config["review_category_id"] = review_category.id
    bot_config["archive_category_id"] = archive_category.id
    save_config(bot_config)
    
    await interaction.response.send_message(
        f"✅ **Categories Saved!**\n"
        f"📂 Apps: {app_category.name}\n"
        f"🔒 Reviews: {review_category.name}\n"
        f"🗄️ Archive: {archive_category.name}",
        ephemeral=True
    )

@bot.tree.command(name="panel", description="Admin: Send the application panel")
@app_commands.checks.has_permissions(administrator=True)
async def panel(interaction: discord.Interaction):
    p_title = bot_config.get("panel_title", "Apply for Entry")
    p_desc = bot_config.get("panel_desc", "Click the button below to start your application.")
    embed = discord.Embed(title=p_title, description=p_desc, color=discord.Color.red())
    await interaction.channel.send(embed=embed, view=TicketView())
    await interaction.response.send_message("Panel sent!", ephemeral=True)

@bot.tree.command(name="close", description="Close this ticket")
async def close(interaction: discord.Interaction):
    # This command is NOT admin locked so staff/users can close tickets
    archive_cat_id = bot_config.get("archive_category_id")
    if not archive_cat_id:
        await interaction.response.send_message("⚠️ Archive category not set!", ephemeral=True)
        return
    
    archive_category = interaction.guild.get_channel(archive_cat_id)
    if not archive_category:
         await interaction.response.send_message("⚠️ Archive category missing.", ephemeral=True)
         return

    current_channel = interaction.channel
    linked_channel = None

    if current_channel.topic and "LINKED_ID:" in current_channel.topic:
        try:
            parts = current_channel.topic.split("LINKED_ID: ")
            linked_id = int(parts[1].split()[0])
            linked_channel = interaction.guild.get_channel(linked_id)
        except:
            pass

    await interaction.response.defer()
    await current_channel.edit(category=archive_category, sync_permissions=True)
    await current_channel.send(f"🔒 Ticket closed by {interaction.user.mention}")

    if linked_channel:
        await linked_channel.edit(category=archive_category, sync_permissions=True)
        await linked_channel.send(f"🔒 Associated ticket closed by {interaction.user.mention}")

    await interaction.followup.send("Ticket archived.")

# --- RUN BOT ---
@bot.event
async def on_ready():
    bot.add_view(TicketView())
    print(f"Logged in as {bot.user}")

bot.run(TOKEN)