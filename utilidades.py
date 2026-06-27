# utilidades.py
# Este archivo se ejecutará al iniciar el bot. Agrega aquí nuevos comandos sin tocar main.py.

import discord
from discord.ext import commands
from discord import app_commands
import asyncio

# ⚠️ IMPORTANTE: Importamos el bot desde tu archivo principal
from main import bot

# ==========================================
# 📋 EJEMPLO DE NUEVA FUNCIONALIDAD: COMANDO DE PRUEBA
# ==========================================
@bot.tree.command(name="ping", description="🏓 Verifica si el bot está respondiendo")
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(f"🏓 Pong! Latencia: {round(bot.latency * 1000)}ms", ephemeral=True)

# ==========================================
# 📋 COMANDO: /estado_servidor (Solo Super Admin)
# ==========================================
@bot.tree.command(name="estado_servidor", description="📊 Ver cantidad de canales y miembros (Super Admin)")
@app_commands.describe()
async def estado_servidor(interaction: discord.Interaction):
    # Verificamos si es Super Admin (podemos importar la función o copiarla)
    if interaction.user.id != 1519390175623381234: # SUPER_ADMIN_ID
        await interaction.response.send_message("❌ Solo Super Admin.", ephemeral=True)
        return
    
    guild = interaction.guild
    total_miembros = guild.member_count
    total_canales = len(guild.channels)
    
    embed = discord.Embed(title="📊 Estado del Servidor", color=discord.Color.purple())
    embed.add_field(name="👥 Miembros", value=str(total_miembros), inline=True)
    embed.add_field(name="📁 Canales Totales", value=str(total_canales), inline=True)
    embed.set_footer(text="Sistema LFG WoW")
    
    await interaction.response.send_message(embed=embed, ephemeral=True)


# ==========================================
# 🚀 ACTIVACIÓN DEL ARCHIVO
# ==========================================
# Esta función se ejecutará automáticamente cuando importes el archivo.
# No olvides agregar esta línea al FINAL de tu main.py
async def setup():
    print("✅ Archivo 'utilidades.py' cargado correctamente. Nuevos comandos disponibles.")

# Si estás ejecutando este archivo directamente, no hará nada. 
# La magia ocurre cuando desde main.py haces: import utilidades