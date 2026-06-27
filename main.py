# ⏰ SINCRONIZACIÓN AUTOMÁTICA DE HORA (previene errores de Firebase)
import subprocess, platform
if platform.system() == "Windows":
    try:
        print("⏰ Verificando hora del sistema...")
        subprocess.run(["w32tm", "/resync", "/force"], capture_output=True, timeout=10)
        print("✅ Hora sincronizada")
    except Exception as e:
        print(f"⚠️ No se pudo sincronizar la hora: {e}")
        try:
            print("🔄 Intentando método alternativo...")
            subprocess.run(["w32tm", "/config", "/syncfromflags:manual", "/manualpeerlist:time.windows.com"], capture_output=True)
            subprocess.run(["w32tm", "/config", "/update"], capture_output=True)
            subprocess.run(["w32tm", "/resync", "/force"], capture_output=True)
            print("✅ Hora sincronizada (método alternativo)")
        except:
            print("⚠️ Sincronización falló, pero el bot intentará iniciar igual")

import discord
from discord.ext import commands
from discord import app_commands
import os
from dotenv import load_dotenv
import traceback
import asyncio
from datetime import datetime, timedelta

# ⚡ Optimización para reducir latencia con Discord
discord.http.Route.BASE = "https://discord.com/api/v10"

load_dotenv()

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
bot = commands.Bot(command_prefix="!", intents=intents, case_insensitive=True)

CATEGORIA_ID = 1519488488326692895
SERVIDOR_ID  = 1519394991296741618
MUTE_ROLE_ID = 1519732638192107530
CANAL_NUEVOS_ID = 1519792658288218242
CANAL_PEDIDOS_ID = 1519394992399847638

# ============ IDs DE ROLES ============
SUPER_ADMIN_ID = 1519390175623381234
ADMIN_ROLE_ID  = 1519485337003626557
BOOSTER_ROLE_ID = 1519746377662599412
ADVERTISER_ROLE_ID = 1519747479728423155
NUEVO_ROLE_ID = 1519749307933134918

# ============ REGISTRO DE ACTIVIDAD ============
registro_actividad = []
usuarios_silenciados = {}
roles_antes_mute = {}

# ✅ NUEVO: Diccionario global de controladores activos
controladores_activos = {}

# ============ FIREBASE (MODO ASÍNCRONO NATIVO) ============
try:
    import firebase_admin
    from firebase_admin import credentials
    from firebase_admin import firestore_async as firestore

    if not firebase_admin._apps:
        cred = credentials.Certificate('serviceAccountKey.json')
        firebase_admin.initialize_app(cred)
    
    db_firestore = firestore.client()
    FB_LOGS = db_firestore.collection('dsc_logs_admin')
    FB_HISTORIAL = db_firestore.collection('dsc_historial_advertisers')
    FB_AUDITORIA = db_firestore.collection('dsc_auditoria_roles')  # ✅ NUEVO: Colección para auditoría de roles
    print("🔥 Firebase conectado en modo ASÍNCRONO para logs e historial")
except Exception as e:
    db_firestore = None
    FB_LOGS = None
    FB_HISTORIAL = None
    FB_AUDITORIA = None
    print(f"⚠️ Firebase no disponible: {e}")


# ============ FUNCIONES AUXILIARES ============
def formatear_dolares(valor):
    try:
        valor_limpio = str(valor).replace('$', '').replace(',', '').strip()
        numero = float(valor_limpio)
        return f"${numero:,.2f}"
    except:
        return f"${valor}"

def es_admin(interaction: discord.Interaction):
    if interaction.user.id == SUPER_ADMIN_ID:
        return True
    if ADMIN_ROLE_ID and interaction.guild:
        role = interaction.guild.get_role(ADMIN_ROLE_ID)
        if role and role in interaction.user.roles:
            return True
    return False

def es_super_admin(interaction: discord.Interaction):
    return interaction.user.id == SUPER_ADMIN_ID

def es_advertiser(interaction: discord.Interaction):
    if es_admin(interaction):
        return True
    if ADVERTISER_ROLE_ID and interaction.guild:
        role = interaction.guild.get_role(ADVERTISER_ROLE_ID)
        if role and role in interaction.user.roles:
            return True
    return False

def es_booster_o_superior(interaction: discord.Interaction):
    if es_admin(interaction) or es_advertiser(interaction):
        return True
    if BOOSTER_ROLE_ID and interaction.guild:
        role = interaction.guild.get_role(BOOSTER_ROLE_ID)
        if role and role in interaction.user.roles:
            return True
    return False

def esta_silenciado(user_id):
    if user_id in usuarios_silenciados:
        expira = usuarios_silenciados[user_id]
        if expira and datetime.now() < expira:
            return True
        else:
            del usuarios_silenciados[user_id]
            if user_id in roles_antes_mute:
                del roles_antes_mute[user_id]
    return False

def esta_baneado(user_id, guild):
    if guild:
        member = guild.get_member(user_id)
        if member:
            mute_role = guild.get_role(MUTE_ROLE_ID)
            if mute_role and mute_role in member.roles:
                if user_id not in usuarios_silenciados:
                    return True
    return False

def registrar_accion(accion, admin_id, admin_name, detalle):
    """Registra en memoria y en Firebase (segundo plano)"""
    registro_memoria = {
        "accion": accion,
        "admin_id": str(admin_id),
        "admin_name": admin_name,
        "detalle": detalle,
        "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    registro_actividad.append(registro_memoria)
    if len(registro_actividad) > 500:
        registro_actividad.pop(0)
    
    if FB_LOGS:
        async def guardar_firebase():
            try:
                registro_fb = {
                    "accion": accion,
                    "admin_id": str(admin_id),
                    "admin_name": admin_name,
                    "detalle": detalle,
                    "timestamp": firestore.SERVER_TIMESTAMP
                }
                await FB_LOGS.add(registro_fb)
            except Exception:
                pass
        try:
            asyncio.create_task(guardar_firebase())
        except:
            pass

# ✅ NUEVA FUNCIÓN: Registrar auditoría de roles en Firebase
async def registrar_auditoria_rol(usuario_id, usuario_nombre, rol_anterior, rol_nuevo, admin_id, admin_nombre, motivo="Cambio de rol"):
    """Registra cambios de rol en Firebase para auditoría"""
    if not FB_AUDITORIA:
        return
    try:
        registro = {
            "usuario_id": str(usuario_id),
            "usuario_nombre": usuario_nombre,
            "rol_anterior": rol_anterior,
            "rol_nuevo": rol_nuevo,
            "admin_id": str(admin_id),
            "admin_nombre": admin_nombre,
            "motivo": motivo,
            "timestamp": firestore.SERVER_TIMESTAMP
        }
        await FB_AUDITORIA.add(registro)
    except Exception as e:
        print(f"⚠️ No se pudo registrar auditoría: {e}")

async def guardar_historial_firebase(advertiser_id, pedido_data):
    if not FB_HISTORIAL:
        return
    try:
        doc_ref = FB_HISTORIAL.document(str(advertiser_id))
        await doc_ref.set(
            {
                "pedidos": firestore.ArrayUnion([pedido_data])
            },
            merge=True
        )
    except Exception as e:
        print(f"⚠️ No se pudo guardar historial en Firebase: {e}")

async def actualizar_estado_historial_firebase(advertiser_id, pedido_id, nuevo_estado):
    if not FB_HISTORIAL:
        return
    try:
        doc_ref = FB_HISTORIAL.document(str(advertiser_id))
        doc = await doc_ref.get()
        if doc.exists:
            data = doc.to_dict()
            pedidos = data.get("pedidos", [])
            for i, p in enumerate(pedidos):
                if p.get("id") == pedido_id:
                    pedidos[i]["estado"] = nuevo_estado
                    break
            await doc_ref.set({"pedidos": pedidos}, merge=True)
    except Exception as e:
        print(f"⚠️ No se pudo actualizar estado en Firebase: {e}")

async def notificar_cambio_rango(member, rol_nuevo, es_promocion=True):
    try:
        emojis = {"Admin": "🛡️", "Advertiser": "📢", "Booster": "💪", "Nuevo": "🌱"}
        descripciones = {
            "Admin": "Ahora puedes gestionar usuarios, pedidos y usar comandos de moderacion.",
            "Advertiser": "Ahora puedes crear pedidos y unirte como Booster.",
            "Booster": "Ahora puedes unirte a los pedidos disponibles.",
            "Nuevo": "Espera en #🌱-bienvenida-nuevos a que un Admin te asigne un rol."
        }
        emoji = emojis.get(rol_nuevo, "✅")
        descripcion = descripciones.get(rol_nuevo, "Tu rango ha sido actualizado.")
        titulo = f"{emoji} ¡Has sido promovido!" if es_promocion else f"{emoji} Tu rango ha cambiado"
        color = discord.Color.green() if es_promocion else discord.Color.orange()
        embed = discord.Embed(title=titulo, description=f"Ahora eres: **{rol_nuevo}**", color=color)
        embed.add_field(name="¿Qué puedes hacer ahora?", value=descripcion, inline=False)
        embed.set_footer(text="Sistema LFG WoW")
        await member.send(embed=embed)
    except Exception as e:
        print(f"No se pudo enviar DM a {member.name}: {e}")

# ✅ NUEVA FUNCIÓN: Expulsar usuario de todos los grupos activos
async def expulsar_de_todos_los_grupos(user_id, guild, admin_name="Sistema"):
    """Expulsa a un usuario de todos los grupos activos donde participe"""
    acciones = []
    
    for advertiser_id, controlador in list(controladores_activos.items()):
        for rol, lista in controlador.roles_dict.items():
            if user_id in lista:
                lista.remove(user_id)
                
                try:
                    user = await bot.fetch_user(user_id)
                    await controlador.canal_grupo.set_permissions(user, overwrite=None)
                except:
                    pass
                
                try:
                    user = await bot.fetch_user(user_id)
                    await controlador.canal_panel.set_permissions(user, overwrite=None)
                except:
                    pass
                
                try:
                    await controlador.canal_grupo.send(
                        f"⚠️ **{admin_name}** ha sido degradado y expulsado automáticamente del rol **{rol}**."
                    )
                except:
                    pass
                
                try:
                    await controlador.canal_panel.send(
                        f"🚫 **{admin_name}** fue degradado y expulsado automáticamente del rol **{rol}**.\n"
                        f"⏰ *Este mensaje se eliminará en 5 segundos...*"
                    )
                except:
                    pass
                
                await controlador.actualizar_mensaje_panel()
                await controlador.actualizar_mensaje_publico()
                
                acciones.append(f"Expulsado de '{controlador.mazmorra}' como {rol}")
                
                registrar_accion(
                    "EXPULSION_AUTOMATICA",
                    user_id,
                    admin_name,
                    f"Degradación - Expulsado de {controlador.mazmorra} como {rol}"
                )
    
    return acciones

# ✅ NUEVA FUNCIÓN: Quitar acceso a canales LFG
async def quitar_acceso_canales_lfg(member, guild):
    """Quita el acceso a todos los canales de la categoría LFG"""
    categoria = guild.get_channel(CATEGORIA_ID)
    if categoria:
        for canal in categoria.channels:
            try:
                await canal.set_permissions(member, overwrite=None)
            except:
                pass
    
    canal_nuevos = guild.get_channel(CANAL_NUEVOS_ID)
    if canal_nuevos:
        try:
            await canal_nuevos.set_permissions(member, view_channel=True, send_messages=False)
        except:
            pass


# ============ AUTO-BORRADO DE MENSAJES EN CANAL DE PEDIDOS ============
@bot.event
async def on_message(message):
    if message.author.bot:
        return
    if message.channel.id == CANAL_PEDIDOS_ID:
        try:
            await message.delete()
        except Exception:
            pass
        return

# ============ SISTEMA DE BIENVENIDA ============
@bot.event
async def on_member_join(member):
    try:
        nuevo_role = member.guild.get_role(NUEVO_ROLE_ID)
        if nuevo_role:
            await member.add_roles(nuevo_role, reason="Rol automatico para nuevos miembros")
            await notificar_cambio_rango(member, "Nuevo")
        canal_nuevos = member.guild.get_channel(CANAL_NUEVOS_ID)
        if canal_nuevos:
            embed = discord.Embed(title="🌱 Nuevo Miembro", description=f"**{member.mention}** ha entrado al servidor.\n\nEspera a que un Admin te asigne un rol.", color=discord.Color.green())
            embed.set_footer(text=f"ID: {member.id}")
            await canal_nuevos.send(embed=embed)
    except Exception as e:
        print(f"❌ Error al asignar rol a {member.name}: {e}")

# ============ SINCRONIZACION ============
@bot.event
async def setup_hook():
    guild = discord.Object(id=SERVIDOR_ID)
    bot.tree.copy_global_to(guild=guild)
    try:
        synced = await bot.tree.sync(guild=guild)
        print(f"✅ {len(synced)} comando(s) sincronizados en el servidor.")
    except Exception as e:
        print(f"❌ Error al sincronizar comandos: {e}")

def formatear_titulo(mazmorra, nivel, dif_key=""):
    titulo = f"{mazmorra.upper()}"
    if nivel:
        titulo += f" ┃ {nivel.upper()}"
    if dif_key:
        key = dif_key.strip()
        if not key.startswith("+"):
            key = f"+{key}"
        titulo += f" ┃ {key.upper()}"
    return titulo

# ============ COMANDO: /pedido ============
@bot.tree.command(name="pedido", description="Crear un nuevo grupo de mazmorra/raid (Advertiser+)")
@app_commands.describe(
    mazmorra="Nombre de la mazmorra o raid",
    nivel="Nivel de dificultad",
    dif_key="Nivel de la llave (ej: 5, 10, 15)",
    cut="Pago por participante en dolares (ej: 15000, 25000.50)",
    roles_necesarios="Que roles necesitas para el grupo?",
    descripcion="Informacion adicional (opcional)"
)
@app_commands.choices(nivel=[
    app_commands.Choice(name="Mitica+",  value="Mitica+"),
    app_commands.Choice(name="Mitica 0", value="Mitica 0"),
    app_commands.Choice(name="Heroico",  value="Heroico"),
    app_commands.Choice(name="Normal",   value="Normal"),
    app_commands.Choice(name="Raid",     value="Raid"),
])
@app_commands.choices(roles_necesarios=[
    app_commands.Choice(name="🛡️ Tank + 💚 Healer + ⚔️ DPS (3 roles)", value="tank,healer,dps"),
    app_commands.Choice(name="🛡️ Tank + 💚 Healer (2 roles)", value="tank,healer"),
    app_commands.Choice(name="🛡️ Tank + ⚔️ DPS (2 roles)", value="tank,dps"),
    app_commands.Choice(name="💚 Healer + ⚔️ DPS (2 roles)", value="healer,dps"),
    app_commands.Choice(name="🛡️ Solo Tank (1 rol)", value="tank"),
    app_commands.Choice(name="💚 Solo Healer (1 rol)", value="healer"),
    app_commands.Choice(name="⚔️ Solo DPS (1 rol)", value="dps"),
])
async def crear_pedido(
    interaction: discord.Interaction,
    mazmorra: str,
    nivel: str,
    dif_key: str = "",
    cut: str = "0.00",
    roles_necesarios: str = "tank,healer,dps",
    descripcion: str = None
):
    try:
        await interaction.response.defer(ephemeral=False)
    except Exception:
        return
    
    if interaction.channel.category_id == CATEGORIA_ID:
        await interaction.followup.send("❌ No puedes crear pedidos dentro de los canales de grupo.", ephemeral=True)
        return
    if not es_advertiser(interaction):
        await interaction.followup.send("❌ Necesitas el rol **Advertiser** para crear pedidos.", ephemeral=True)
        return
    if esta_silenciado(interaction.user.id):
        await interaction.followup.send("🔇 Estas silenciado.", ephemeral=True)
        return
    if esta_baneado(interaction.user.id, interaction.guild):
        await interaction.followup.send("🚫 Estas baneado.", ephemeral=True)
        return

    try:
        if descripcion is None: descripcion = "Sin descripcion"
        if dif_key:
            dif_key = dif_key.strip()
            if not dif_key.startswith("+"):
                dif_key = f"+{dif_key}"

        guild = interaction.guild
        categoria = guild.get_channel(CATEGORIA_ID)
        numero_grupo = str(interaction.id)[-4:]

        if len(categoria.channels) >= 50:
            await interaction.followup.send(
                "⚠️ **Límite de canales alcanzado (50/50)**\n"
                "Un admin debe limpiar canales viejos antes de crear nuevos pedidos.",
                ephemeral=True
            )
            return

        mute_role = guild.get_role(MUTE_ROLE_ID)
        advertiser_role = guild.get_role(ADVERTISER_ROLE_ID)
        admin_role = guild.get_role(ADMIN_ROLE_ID)

        overwrites_panel = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True),
        }
        if mute_role: overwrites_panel[mute_role] = discord.PermissionOverwrite(view_channel=False)
        if advertiser_role: overwrites_panel[advertiser_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        if admin_role: overwrites_panel[admin_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        super_admin_member = guild.get_member(SUPER_ADMIN_ID)
        if super_admin_member: overwrites_panel[super_admin_member] = discord.PermissionOverwrite(view_channel=True, send_messages=True)

        canal_panel = await guild.create_text_channel(name=f"panel-{numero_grupo}", category=categoria, overwrites=overwrites_panel, topic=f"Panel - {mazmorra} {nivel} {dif_key}")

        overwrites_grupo = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True),
        }
        if mute_role: overwrites_grupo[mute_role] = discord.PermissionOverwrite(view_channel=False)
        if advertiser_role: overwrites_grupo[advertiser_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        if admin_role: overwrites_grupo[admin_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        if super_admin_member: overwrites_grupo[super_admin_member] = discord.PermissionOverwrite(view_channel=True, send_messages=True)

        canal_grupo = await guild.create_text_channel(name=f"grupo-{numero_grupo}", category=categoria, overwrites=overwrites_grupo, topic=f"Chat - {mazmorra} {nivel} {dif_key} - Cut: {formatear_dolares(cut)}")

        roles_lista = roles_necesarios.split(",")
        roles_dict = {}
        for r in roles_lista:
            r = r.strip()
            if r == "tank": roles_dict["Tank"] = []
            elif r == "healer": roles_dict["Healer"] = []
            elif r == "dps": roles_dict["DPS"] = []

        controlador = ControladorPedido(interaction.user.id, mazmorra, nivel, dif_key, canal_panel, canal_grupo, cut, roles_dict, descripcion, numero_grupo)
        
        # ✅ REGISTRAR CONTROLADOR EN EL SISTEMA GLOBAL
        controladores_activos[interaction.user.id] = controlador

        titulo = formatear_titulo(mazmorra, nivel, dif_key)

        # EMBED PANEL
        embed_panel = discord.Embed(
            title=f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n     🎛️ {titulo}\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            description=f"💰 **CUT:** {formatear_dolares(cut)}\n"
                       f"📝 **DESCRIPCIÓN:** {descripcion.upper()}\n\n"
                       f"**GESTIONA TU GRUPO DESDE AQUÍ**\n"
                       f"────────────────────────────────────────",
            color=discord.Color.purple()
        )
        for rol_nombre in roles_dict.keys(): 
            embed_panel.add_field(name=f"{controlador.emoji_rol(rol_nombre).upper()}", value="`Vacante`", inline=True)
        embed_panel.set_footer(text=f"🆔:{numero_grupo}")

        vista_panel = VistaPanel(controlador)
        mensaje_panel = await canal_panel.send(content=f"🎛️ {interaction.user.mention} Panel exclusivo", embed=embed_panel, view=vista_panel)
        controlador.mensaje_panel = mensaje_panel
        controlador.vista_panel = vista_panel

        # EMBED GRUPO
        embed_grupo = discord.Embed(
            title=f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n     💬 {titulo}\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            description=f"👑 **LIDER:** {interaction.user.mention}\n"
                       f"💰 **CUT:** {formatear_dolares(cut)}\n"
                       f"📝 **DESCRIPCIÓN:** {descripcion.upper()}\n\n"
                       f"**COORDÍNENSE AQUÍ**\n"
                       f"────────────────────────────────────────",
            color=discord.Color.purple()
        )
        embed_grupo.set_footer(text=f"🆔:{numero_grupo}")
        await canal_grupo.send(content=f"💬 {interaction.user.mention} Bienvenidos!", embed=embed_grupo)

        # EMBED PÚBLICO
        embed_publico = discord.Embed(
            title=f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n     🔍 {titulo}\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            description=f"📢 **PUBLICADO POR:** {interaction.user.mention}\n"
                       f"💰 **CUT:** {formatear_dolares(cut)}\n"
                       f"📝 **DESCRIPCIÓN:** {descripcion.upper()}\n"
                       f"🔒 **ACCESO:** RECIBIRÁS INVITACIÓN AL SER APROBADO\n"
                       f"────────────────────────────────────────",
            color=discord.Color.purple()
        )
        embed_publico.add_field(name="📊 ESTADO", value="🟡 BUSCANDO GRUPO...", inline=False)
        for rol_nombre in roles_dict.keys(): 
            embed_publico.add_field(name=controlador.emoji_rol(rol_nombre).upper(), value="`Vacante`", inline=True)
        embed_publico.set_footer(text=f"🆔:{numero_grupo}")

        vista_publica = VistaPublica(controlador)
        await interaction.followup.send(embed=embed_publico, view=vista_publica)
        mensaje_publico = await interaction.original_response()
        controlador.mensaje_publico = mensaje_publico
        controlador.vista_publica = vista_publica

        # GUARDAR EN EL HISTORIAL DE FIREBASE
        pedido_data = {
            "id": numero_grupo,
            "mazmorra": mazmorra,
            "nivel": f"{nivel} {dif_key}",
            "cut": cut,
            "estado": "Activo",
            "panel_link": canal_panel.mention,
            "grupo_link": canal_grupo.mention,
            "timestamp_creacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        asyncio.create_task(guardar_historial_firebase(interaction.user.id, pedido_data))

        registrar_accion("CREAR PEDIDO", interaction.user.id, interaction.user.name, titulo)

    except Exception as e:
        print(f"Error al crear pedido: {e}")
        traceback.print_exc()
        try: 
            await interaction.followup.send("❌ Error al crear el pedido. Intenta de nuevo.", ephemeral=True)
        except: 
            pass


# ============ CONTROLADOR CENTRAL ============
class ControladorPedido:
    def __init__(self, advertiser_id, mazmorra, nivel, dif_key, canal_panel, canal_grupo, cut="0.00", roles_dict=None, descripcion="Sin descripcion", numero_grupo=None):
        self.advertiser_id = advertiser_id
        self.mazmorra = mazmorra
        self.nivel = nivel
        self.dif_key = dif_key
        self.canal_panel = canal_panel
        self.canal_grupo = canal_grupo
        self.cut = cut
        self.descripcion = descripcion
        self.id_grupo = numero_grupo
        self.roles_dict = roles_dict or {"Tank": [], "Healer": [], "DPS": []}
        self.roles_cerrados = {}
        self.pendientes = {}
        self.colas_activas = {}
        self.grupo_cerrado = False
        self.modo_edicion = False
        self.grupo_marcado_listo = False
        self.mensaje_panel = None
        self.vista_panel = None
        self.mensaje_publico = None
        self.vista_publica = None

    def emoji_rol(self, rol): return {"Tank": "🛡️ Tank", "Healer": "💚 Healer", "DPS": "⚔️ DPS"}.get(rol, rol)
    def _get_roles_list(self): return list(self.roles_dict.keys())

    async def _eliminar_mensaje(self, mensaje, segundos=5):
        await asyncio.sleep(segundos)
        try:
            await mensaje.delete()
        except:
            pass

    def _get_todos_boosters(self):
        todos = []
        for rol, lista in self.roles_dict.items():
            for uid in lista:
                todos.append((uid, rol))
        return todos

    async def _get_nombres_boosters(self, rol):
        lista = self.roles_dict.get(rol, [])
        if not lista: return "`Vacante`"
        max_mostrar = 20
        nombres = []
        for uid in lista[:max_mostrar]:
            try:
                user = await bot.fetch_user(uid)
                nombres.append(f"`{user.name}`")
            except:
                nombres.append(f"`{uid}`")
        resultado = ", ".join(nombres)
        if len(lista) > max_mostrar:
            extras = len(lista) - max_mostrar
            resultado += f"\n`+{extras} más`"
        return resultado

    async def mostrar_menu_expulsar(self, interaction: discord.Interaction):
        if interaction.user.id != self.advertiser_id and not es_admin(interaction):
            await interaction.response.send_message("❌ Solo el lider o admins.", ephemeral=True)
            return
        todos = self._get_todos_boosters()
        if not todos:
            await interaction.response.send_message("❌ No hay boosters para expulsar.", ephemeral=True)
            return
        options = []
        for uid, rol in todos[:25]:
            try:
                user = await bot.fetch_user(uid)
                label = f"{user.name} - {rol}"
            except:
                label = f"{uid} - {rol}"
            options.append(discord.SelectOption(label=label[:100], value=str(uid), description=f"Rol: {rol}"))
        select = VistaExpulsarBooster(self, options)
        await interaction.response.send_message("Selecciona el Booster a expulsar:", view=select, ephemeral=True)

    async def expulsar_booster(self, interaction: discord.Interaction, user_id: int):
        await interaction.response.defer(ephemeral=True)
        rol_expulsado = None
        for rol, lista in self.roles_dict.items():
            if user_id in lista:
                lista.remove(user_id)
                rol_expulsado = rol
                break
        if rol_expulsado:
            mensaje_extra = ""
            try:
                user = await bot.fetch_user(user_id)
                await self.canal_grupo.set_permissions(user, view_channel=False, send_messages=False, connect=False)
                await user.send(f"🚫 Has sido expulsado del grupo **{self.mazmorra}** por el lider.")
            except: pass
            try:
                user_expulsado = await bot.fetch_user(user_id)
                msg_confirmacion = await self.canal_panel.send(
                    f"🚫 **{interaction.user.mention}** expulsó a **{user_expulsado.name}** del rol **{rol_expulsado}**{mensaje_extra}\n"
                    f"⏰ *Este mensaje se eliminará en 5 segundos...*"
                )
                asyncio.create_task(self._eliminar_mensaje(msg_confirmacion, 5))
            except: pass
            await self.actualizar_mensaje_panel()
            await self.actualizar_mensaje_publico()
            registrar_accion("EXPULSAR BOOSTER", interaction.user.id, interaction.user.name, f"Usuario: {user_id} del rol {rol_expulsado}")
            try:
                await self.canal_grupo.send(f"⚠️ **{interaction.user.mention}** expulsó a un booster del rol **{rol_expulsado}**. Usa '🔓 Abrir {rol_expulsado}' para habilitar el rol en el canal público.")
            except: pass
        else:
            await interaction.followup.send("❌ No se encontró al booster.", ephemeral=True)

    async def cerrar_rol(self, interaction: discord.Interaction, rol: str):
        if interaction.user.id != self.advertiser_id and not es_admin(interaction):
            await interaction.response.send_message("❌ Solo el lider o admins.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        self.roles_cerrados[rol] = True
        usuarios_a_rechazar = []
        for uid, rol_pendiente in list(self.pendientes.items()):
            if rol_pendiente == rol:
                usuarios_a_rechazar.append(uid)
        for uid in usuarios_a_rechazar:
            if uid in self.colas_activas:
                datos = self.colas_activas.pop(uid)
                datos["vista"].marcar_como_rechazado()
                try:
                    await datos["msg"].edit(content=f"❌ **RECHAZADA** - El rol **{rol}** fue cerrado por el lider.", view=datos["vista"])
                except: pass
            del self.pendientes[uid]
            try:
                user = await bot.fetch_user(uid)
                await user.send(f"❌ Tu solicitud como **{rol}** en **{self.mazmorra}** fue rechazada porque el lider cerro el rol.")
            except: pass
        msg_confirmacion = await self.canal_panel.send(
            f"🔒 **{interaction.user.mention}** cerró el rol **{rol}**.\n"
            f"{len(usuarios_a_rechazar)} solicitudes pendientes rechazadas.\n"
            f"⏰ *Este mensaje se eliminará en 5 segundos...*"
        )
        asyncio.create_task(self._eliminar_mensaje(msg_confirmacion, 5))
        await self.actualizar_mensaje_panel()
        await self.actualizar_mensaje_publico()
        registrar_accion("CERRAR ROL", interaction.user.id, interaction.user.name, f"Rol: {rol} | {len(usuarios_a_rechazar)} solicitudes rechazadas")
        await self.actualizar_contador_panel()
        if self.vista_panel:
            await self.vista_panel._actualizar_boton_rol(interaction, rol)
        await interaction.followup.send(f"🔒 Rol **{rol}** cerrado correctamente.", ephemeral=True)

    async def abrir_rol(self, interaction: discord.Interaction, rol: str):
        if interaction.user.id != self.advertiser_id and not es_admin(interaction): 
            await interaction.response.send_message("❌ Solo el lider o admins.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        if rol in self.roles_cerrados: 
            del self.roles_cerrados[rol]
        msg_confirmacion = await self.canal_panel.send(
            f"🔓 **{interaction.user.mention}** reabrió el rol **{rol}**.\n"
            f"⏰ *Este mensaje se eliminará en 5 segundos...*"
        )
        asyncio.create_task(self._eliminar_mensaje(msg_confirmacion, 5))
        await self.actualizar_mensaje_panel()
        await self.actualizar_mensaje_publico()
        registrar_accion("ABRIR ROL", interaction.user.id, interaction.user.name, f"Rol: {rol}")
        if self.vista_panel:
            await self.vista_panel._actualizar_boton_rol(interaction, rol)
        await interaction.followup.send(f"🔓 Rol **{rol}** abierto correctamente. Los boosters ya pueden solicitarlo.", ephemeral=True)

    def rol_esta_cerrado(self, rol): return self.roles_cerrados.get(rol, False)

    async def crear_chat_temporal(self, interaction: discord.Interaction, rol: str):
        if self.grupo_cerrado and not self.modo_edicion: 
            await interaction.response.send_message("🔒 Grupo cerrado.", ephemeral=True)
            return
        if self.grupo_marcado_listo and not self.modo_edicion:
            await interaction.response.send_message("🔒 El grupo ya está listo y cerrado.", ephemeral=True)
            return
        if interaction.user.id == self.advertiser_id: 
            await interaction.response.send_message("ℹ️ Eres el lider.", ephemeral=True)
            return
        if esta_silenciado(interaction.user.id): 
            await interaction.response.send_message("🔇 Silenciado.", ephemeral=True)
            return
        if self.rol_esta_cerrado(rol): 
            await interaction.response.send_message(f"🔒 El rol {rol} esta cerrado.", ephemeral=True)
            return
        guild = interaction.guild
        categoria = guild.get_channel(CATEGORIA_ID)
        booster_user = interaction.user
        advertiser_user = await bot.fetch_user(self.advertiser_id)
        overwrites_chat = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            booster_user: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            advertiser_user: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True),
        }
        canal_chat = await guild.create_text_channel(name=f"chat-{str(interaction.id)[-4:]}", category=categoria, overwrites=overwrites_chat, topic=f"Chat - {booster_user.name} como {rol} - {self.mazmorra}")
        embed_chat = discord.Embed(title="💬 Chat de Negociacion", description=f"**{booster_user.mention}** quiere negociar como **{rol}**\n**Mazmorra:** {self.mazmorra} - {self.nivel} {self.dif_key}\n**Cut:** {formatear_dolares(self.cut)}\n\n⏰ **Este chat se eliminara en 5 minutos.**", color=discord.Color.purple())
        await canal_chat.send(content=f"{advertiser_user.mention} {booster_user.mention}", embed=embed_chat)
        async def eliminar_chat():
            await asyncio.sleep(300)
            try: await canal_chat.delete()
            except: pass
        asyncio.create_task(eliminar_chat())
        await interaction.response.send_message(f"💬 Chat creado como **{rol}**.\nVe a {canal_chat.mention}\n⏰ 5 minutos.", ephemeral=True)

    async def manejar_click(self, interaction: discord.Interaction, rol: str):
        try:
            if esta_silenciado(interaction.user.id): await interaction.response.send_message("🔇 Silenciado.", ephemeral=True); return
            if esta_baneado(interaction.user.id, interaction.guild): await interaction.response.send_message("🚫 Baneado.", ephemeral=True); return
            if not es_booster_o_superior(interaction): await interaction.response.send_message("❌ Necesitas rol **Booster** o superior.", ephemeral=True); return
            if self.grupo_cerrado and not self.modo_edicion: 
                await interaction.response.send_message("🔒 Grupo cerrado.", ephemeral=True); return
            if self.grupo_marcado_listo and not self.modo_edicion:
                await interaction.response.send_message("🔒 El grupo ya está listo y cerrado.", ephemeral=True); return
            if self.rol_esta_cerrado(rol): await interaction.response.send_message(f"🔒 El rol {rol} esta cerrado por el lider.", ephemeral=True); return
            if interaction.user.id == self.advertiser_id or es_admin(interaction): await interaction.response.send_message("ℹ️ Gestiona desde el panel.", ephemeral=True); return
            if rol in self.roles_dict and interaction.user.id in self.roles_dict[rol]:
                view = VistaSalirRol(self, interaction.user.id, rol)
                await interaction.response.send_message(f"✅ Ya estas como **{rol}**. ¿Salir?", view=view, ephemeral=True)
                return
            for r, lista in self.roles_dict.items():
                if interaction.user.id in lista:
                    view = VistaSalirRol(self, interaction.user.id, r)
                    await interaction.response.send_message(f"Ya estas como **{r}**. ¿Salir?", view=view, ephemeral=True)
                    return
            if interaction.user.id in self.pendientes:
                rol_pendiente = self.pendientes[interaction.user.id]
                datos = self.colas_activas.get(interaction.user.id)
                if datos: await interaction.response.send_message(f"⏳ En cola como **{rol_pendiente}**.", view=datos["vista"], ephemeral=True)
                else:
                    vista = VistaCancelarCola(self, interaction.user.id, rol_pendiente)
                    await interaction.response.send_message(f"⏳ En cola como **{rol_pendiente}**.", view=vista, ephemeral=True)
                return
            self.pendientes[interaction.user.id] = rol
            vista = VistaCancelarCola(self, interaction.user.id, rol)
            await interaction.response.send_message(f"📤 Solicitud enviada como **{rol}**.\nCut: {formatear_dolares(self.cut)}", view=vista, ephemeral=True)
            msg_ephemeral = await interaction.original_response()
            self.colas_activas[interaction.user.id] = {"vista": vista, "rol": rol, "msg": msg_ephemeral}
            await self.actualizar_contador_panel()
        except Exception as e: print(f"Error en click: {e}")

    async def editar_roles(self, interaction):
        if interaction.user.id != self.advertiser_id and not es_admin(interaction): 
            await interaction.response.send_message("❌ Solo lider o admins.", ephemeral=True)
            return
        self.modo_edicion = True
        for rol in self._get_roles_list():
            self.roles_cerrados[rol] = True
        if self.grupo_cerrado or self.grupo_marcado_listo:
            self.grupo_cerrado = False
            self.grupo_marcado_listo = False
        if self.vista_panel:
            mensaje = self.mensaje_panel
            self.vista_panel = VistaPanel(self)
            if mensaje:
                await mensaje.edit(view=self.vista_panel)
        await self.actualizar_mensaje_publico()
        await interaction.response.send_message(
            "🔓 **Modo Edición Activado.**\n\n"
            "🟡 El grupo está en **PAUSA** (visible en el canal público).\n"
            "🚫 **Todos los roles OCULTOS** en el canal público.\n"
            "✅ Usa los botones **'🔓 Abrir [Rol]'** (verdes) para mostrar roles en el canal público.\n"
            "⚠️ Puedes expulsar boosters y gestionar roles.\n"
            "🔄 **Cuando completes el grupo, presiona 'Grupo Listo' nuevamente.**",
            ephemeral=True
        )
        registrar_accion("EDITAR ROLES", interaction.user.id, interaction.user.name, "Modo edición - Todos los roles cerrados")

    async def cancelar_pedido(self, interaction):
        if interaction.user.id != self.advertiser_id and not es_admin(interaction): await interaction.response.send_message("❌ Solo lider o admins.", ephemeral=True); return
        view = VistaConfirmarCancelacion(self); await interaction.response.send_message("⚠️ **¿Cancelar pedido?**", view=view, ephemeral=True)

    async def ejecutar_cancelacion(self, admin_id=None, admin_name=None):
        # ✅ LIMPIAR CONTROLADOR DEL SISTEMA GLOBAL
        if self.advertiser_id in controladores_activos:
            del controladores_activos[self.advertiser_id]
        
        try:
            if admin_id:
                admin_user = await bot.fetch_user(admin_id)
                await admin_user.send("✅ Pedido cancelado correctamente.")
        except: pass
        for lista in self.roles_dict.values():
            for uid in lista:
                try: u = await bot.fetch_user(uid); await u.send(f"❌ Pedido **{self.mazmorra}** CANCELADO.")
                except: pass
        for uid in list(self.pendientes.keys()):
            try: u = await bot.fetch_user(uid); await u.send(f"❌ Pedido **{self.mazmorra}** CANCELADO.")
            except: pass
        try:
            embed_pub = self.mensaje_publico.embeds[0]
            embed_pub.title = f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n     ❌ CANCELADO\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
            embed_pub.set_field_at(0, name="📊 ESTADO", value="❌ CANCELADO", inline=False)
            embed_pub.color = discord.Color.red()
            await self.mensaje_publico.edit(embed=embed_pub, view=None)
        except: pass
        for canal in [self.canal_panel, self.canal_grupo]:
            try: await canal.delete()
            except: pass
        asyncio.create_task(actualizar_estado_historial_firebase(self.advertiser_id, self.id_grupo, "Cancelado"))
        if admin_id: registrar_accion("CANCELAR PEDIDO", admin_id, admin_name, self.mazmorra)

    async def marcar_grupo_listo(self, interaction):
        if interaction.user.id != self.advertiser_id and not es_admin(interaction): 
            await interaction.response.send_message("❌ Solo lider o admins.", ephemeral=True)
            return
        view = VistaConfirmarGrupoListo(self)
        await interaction.response.send_message("⚠️ **¿Estás seguro de que quieres marcar el grupo como LISTO?**\nEsto cerrará la cola de espera.", view=view, ephemeral=True)

    async def ejecutar_grupo_listo(self, admin_id=None, admin_name=None):
        self.grupo_cerrado = True
        self.grupo_marcado_listo = True
        self.modo_edicion = False
        for rol in self._get_roles_list():
            self.roles_cerrados[rol] = True
        for uid in list(self.pendientes.keys()):
            if uid in self.colas_activas:
                datos = self.colas_activas[uid]
                datos["vista"].marcar_como_cerrado()
                try: 
                    await datos["msg"].edit(content="🔒 Grupo cerrado.", view=datos["vista"])
                except: pass
        self.pendientes.clear()
        self.colas_activas.clear()
        total_boosters = sum(len(lista) for lista in self.roles_dict.values())
        msg_confirmacion = await self.canal_panel.send(
            f"✅ **{admin_name or 'Lider'}** marcó el grupo como **LISTO**\n"
            f"📊 **{total_boosters}** boosters confirmados\n"
            f"⏰ *Este mensaje se eliminará en 5 segundos...*"
        )
        asyncio.create_task(self._eliminar_mensaje(msg_confirmacion, 5))
        if self.mensaje_publico:
            try:
                embed_pub = self.mensaje_publico.embeds[0]
                embed_pub.title = f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n     🔵 EN PROCESO\n     {self.mazmorra.upper()} {self.nivel.upper()} {self.dif_key}\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
                embed_pub.set_field_at(0, name="📊 ESTADO", value=f"🔵 EN PROCESO — {total_boosters} BOOSTERS", inline=False)
                embed_pub.color = discord.Color.blue()
                await self.mensaje_publico.edit(embed=embed_pub, view=None)
            except: pass
        if self.vista_panel:
            self.vista_panel.establecer_estado_listo(True)
            if self.mensaje_panel:
                await self.mensaje_panel.edit(view=self.vista_panel)
        try: 
            await self.canal_grupo.send(embed=discord.Embed(
                title="✅ ¡Grupo Listo!", 
                description=f"Grupo cerrado.\n{total_boosters} boosters\nCut: {formatear_dolares(self.cut)}", 
                color=discord.Color.green()
            ))
        except: pass
        registrar_accion("GRUPO LISTO", admin_id or self.advertiser_id, admin_name or "Lider", f"{total_boosters} boosters")

    async def cerrar_grupo(self, interaction):
        if interaction.user.id != self.advertiser_id and not es_admin(interaction): await interaction.response.send_message("❌ Solo lider o admins.", ephemeral=True); return
        view = VistaConfirmarCerrarGrupo(self)
        await interaction.response.send_message("⚠️ **¿Estás seguro de que quieres CERRAR el grupo?**\nLos canales se eliminarán en 10 segundos.", view=view, ephemeral=True)

    async def ejecutar_cerrar_grupo(self, admin_id=None, admin_name=None):
        # ✅ LIMPIAR CONTROLADOR DEL SISTEMA GLOBAL
        if self.advertiser_id in controladores_activos:
            del controladores_activos[self.advertiser_id]
        
        try:
            for item in self.vista_panel.children: item.disabled = True
            await self.mensaje_panel.edit(view=self.vista_panel)
        except: pass
        try:
            await self.canal_grupo.send(embed=discord.Embed(title="🏁 Grupo Cerrado", description="Canales se eliminan en 10s...", color=discord.Color.red()))
            for canal in [self.canal_grupo, self.canal_panel]:
                for member in canal.members:
                    if member.id != bot.user.id:
                        try: await canal.set_permissions(member, overwrite=None)
                        except: pass
                await canal.set_permissions(canal.guild.default_role, view_channel=False)
        except: pass
        await asyncio.sleep(10)
        for canal in [self.canal_panel, self.canal_grupo]:
            try: await canal.delete()
            except: pass
        if self.mensaje_publico:
            try:
                embed_pub = self.mensaje_publico.embeds[0]
                titulo_completado = self.mazmorra.upper()
                if self.nivel:
                    titulo_completado += f" ┃ {self.nivel.upper()}"
                if self.dif_key:
                    key = self.dif_key.strip()
                    if not key.startswith("+"):
                        key = f"+{key}"
                    titulo_completado += f" ┃ {key.upper()}"
                embed_pub.title = f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n     ✅ COMPLETADO\n     {titulo_completado}\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
                embed_pub.set_field_at(0, name="📊 ESTADO", value="✅ COMPLETADO", inline=False)
                embed_pub.color = discord.Color.green()
                await self.mensaje_publico.edit(embed=embed_pub, view=None)
            except: pass
        asyncio.create_task(actualizar_estado_historial_firebase(self.advertiser_id, self.id_grupo, "Cerrado"))
        registrar_accion("CERRAR GRUPO", admin_id or self.advertiser_id, admin_name or "Lider", self.mazmorra)

    async def aprobar_booster(self, user_id, username, rol, admin_id=None, admin_name=None):
        if rol in self.roles_dict:
            if user_id not in self.roles_dict[rol]:
                self.roles_dict[rol].append(user_id)
        self.pendientes.pop(user_id, None)
        if user_id in self.colas_activas:
            datos = self.colas_activas.pop(user_id)
            datos["vista"].marcar_como_aprobado()
            try: 
                await datos["msg"].edit(
                    content=f"✅ **APROBADO** como **{rol}**.\n"
                            f"💰 Cut: {formatear_dolares(self.cut)}\n"
                            f"📣 Canal asignado: {self.canal_grupo.mention}",
                    view=datos["vista"]
                )
            except: pass
        try:
            booster_user = await bot.fetch_user(user_id)
            await self.canal_grupo.set_permissions(booster_user, view_channel=True, send_messages=True)
            await self.canal_grupo.send(embed=discord.Embed(title="✅ Booster Aprobado", description=f"**{booster_user.mention}** como **{rol}**\nCut: {formatear_dolares(self.cut)}", color=discord.Color.green()))
        except: pass
        try:
            admin_user = await bot.fetch_user(admin_id or self.advertiser_id)
            msg_confirmacion = await self.canal_panel.send(
                f"✅ **{admin_user.mention}** aprobó a **{username}** como **{rol}**\n"
                f"⏰ *Este mensaje se eliminará en 5 segundos...*"
            )
            asyncio.create_task(self._eliminar_mensaje(msg_confirmacion, 5))
        except: pass
        await self.actualizar_mensaje_panel()
        await self.actualizar_mensaje_publico()
        await self.actualizar_contador_panel()
        try:
            booster = await bot.fetch_user(user_id)
            await booster.send(embed=discord.Embed(title="✅ ¡APROBADO!", description=f"Aceptado como **{rol}** en **{self.mazmorra}**\nCut: {formatear_dolares(self.cut)}\nVe a {self.canal_grupo.mention}", color=discord.Color.green()))
        except: pass
        if admin_id: 
            registrar_accion("APROBAR BOOSTER", admin_id, admin_name, f"{username} como {rol}")

    async def rechazar_booster(self, user_id, username, rol, admin_id=None, admin_name=None):
        self.pendientes.pop(user_id, None)
        if user_id in self.colas_activas:
            datos = self.colas_activas.pop(user_id)
            datos["vista"].marcar_como_rechazado()
            try: 
                await datos["msg"].edit(content=f"❌ **RECHAZADA** como **{rol}**.", view=datos["vista"])
            except: pass
        try:
            booster = await bot.fetch_user(user_id)
            await booster.send(f"❌ Solicitud como **{rol}** en **{self.mazmorra}** rechazada.")
        except: pass
        try:
            admin_user = await bot.fetch_user(admin_id or self.advertiser_id)
            msg_confirmacion = await self.canal_panel.send(
                f"❌ **{admin_user.mention}** rechazó a **{username}** como **{rol}**\n"
                f"⏰ *Este mensaje se eliminará en 5 segundos...*"
            )
            asyncio.create_task(self._eliminar_mensaje(msg_confirmacion, 5))
        except: pass
        await self.actualizar_contador_panel()
        if admin_id: 
            registrar_accion("RECHAZAR BOOSTER", admin_id, admin_name, f"{username} como {rol}")

    async def salir_rol(self, user_id, rol):
        if rol in self.roles_dict and user_id in self.roles_dict[rol]:
            self.roles_dict[rol].remove(user_id)
            try:
                user = await bot.fetch_user(user_id)
                await self.canal_grupo.set_permissions(user, view_channel=False, send_messages=False, connect=False)
            except: pass
            await self.actualizar_mensaje_panel(); await self.actualizar_mensaje_publico()

    async def cancelar_cola(self, user_id, rol): 
        self.pendientes.pop(user_id, None); self.colas_activas.pop(user_id, None)
        await self.actualizar_contador_panel()

    async def actualizar_mensaje_panel(self):
        if not self.mensaje_panel: return
        try:
            embed = self.mensaje_panel.embeds[0]
            roles_lista = self._get_roles_list()
            embed.clear_fields()
            for rol in roles_lista:
                if self.rol_esta_cerrado(rol):
                    if not self.roles_dict.get(rol):
                        valor = "🔒 CERRADO"
                    else:
                        valor = f"🔒 CERRADO | {await self._get_nombres_boosters(rol)}"
                else:
                    valor = await self._get_nombres_boosters(rol)
                embed.add_field(name=self.emoji_rol(rol).upper(), value=valor, inline=True)
            total_boosters = sum(len(lista) for lista in self.roles_dict.values())
            lineas = embed.description.split("\n")
            nueva = []
            for l in lineas:
                if l.startswith("💰"): nueva.append(f"💰 **CUT:** {formatear_dolares(self.cut)}")
                elif l.startswith("📝"): nueva.append(f"📝 **DESCRIPCIÓN:** {self.descripcion.upper()}")
                elif "GESTIONA" in l or "Sin limite" in l or "Usa los botones" in l:
                    nueva.append(f"────────────────────────────────────────")
                else: nueva.append(l)
            embed.description = "\n".join(nueva)
            await self.mensaje_panel.edit(embed=embed, view=self.vista_panel)
        except: pass

    async def actualizar_contador_panel(self):
        if not self.mensaje_panel or not self.vista_panel:
            return
        try:
            total_pendientes = len(self.pendientes)
            for item in self.vista_panel.children:
                if getattr(item, 'custom_id', None) == 'btn_solicitudes':
                    item.label = f"📋 Solicitudes ({total_pendientes})"
                    item.disabled = (total_pendientes == 0)
                    await self.mensaje_panel.edit(view=self.vista_panel)
                    break
        except Exception as e:
            print(f"Error actualizando contador: {e}")

    async def actualizar_mensaje_publico(self):
        if not self.mensaje_publico: return
        try:
            embed = self.mensaje_publico.embeds[0]
            total_boosters = sum(len(lista) for lista in self.roles_dict.values())
            pend = f" ({len(self.pendientes)} EN COLA)" if self.pendientes else ""
            if self.modo_edicion:
                nuevo_valor_estado = f"🟡 EN PAUSA — {total_boosters} BOOSTERS"
                embed.color = discord.Color.gold()
                titulo_mazmorra = self.mazmorra.upper()
                if self.nivel:
                    titulo_mazmorra += f" ┃ {self.nivel.upper()}"
                if self.dif_key:
                    key = self.dif_key.strip()
                    if not key.startswith("+"):
                        key = f"+{key}"
                    titulo_mazmorra += f" ┃ {key.upper()}"
                embed.title = f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n     🟡 EN PAUSA\n     {titulo_mazmorra}\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
            elif self.grupo_cerrado:
                nuevo_valor_estado = f"🔒 GRUPO CERRADO — {total_boosters} BOOSTERS"
            else:
                nuevo_valor_estado = f"🟡 {total_boosters} BOOSTERS APROBADOS{pend}"
            if len(embed.fields) > 0:
                embed.set_field_at(0, name="📊 ESTADO", value=nuevo_valor_estado, inline=False)
            roles_lista = self._get_roles_list()
            for rol in roles_lista:
                nombre_campo = self.emoji_rol(rol).upper()
                if self.rol_esta_cerrado(rol):
                    if not self.roles_dict.get(rol):
                        valor = "🔒 CERRADO"
                    else:
                        valor = f"🔒 CERRADO | {await self._get_nombres_boosters(rol)}"
                else:
                    valor = await self._get_nombres_boosters(rol)
                encontrado = False
                for i, field in enumerate(embed.fields):
                    if field.name.strip() == nombre_campo.strip():
                        embed.set_field_at(i, name=nombre_campo, value=valor, inline=True)
                        encontrado = True
                        break
                if not encontrado:
                    embed.add_field(name=nombre_campo, value=valor, inline=True)
            lineas = embed.description.split("\n")
            nueva = []
            for l in lineas:
                if l.startswith("💰"):
                    nueva.append(f"💰 **CUT:** {formatear_dolares(self.cut)}")
                elif l.startswith("📝"):
                    nueva.append(f"📝 **DESCRIPCIÓN:** {self.descripcion.upper()}")
                elif "Acceso" in l:
                    pass
                else:
                    nueva.append(l)
            embed.description = "\n".join(nueva)
            if not self.modo_edicion:
                embed.color = discord.Color.purple()
            if not self.grupo_cerrado:
                nueva_vista = VistaPublica(self)
            else:
                nueva_vista = None
            self.vista_publica = nueva_vista
            await self.mensaje_publico.edit(embed=embed, view=nueva_vista)
        except Exception as e:
            print(f"Error actualizando mensaje público: {e}")

    async def aplicar_edicion(self, cut_nuevo, desc_nueva, admin_id=None, admin_name=None):
        self.cut = cut_nuevo
        self.descripcion = desc_nueva
        self.modo_edicion = False
        if self.grupo_marcado_listo:
            self.grupo_cerrado = True
            if self.vista_panel:
                self.vista_panel.establecer_estado_listo(True)
                if self.mensaje_panel:
                    await self.mensaje_panel.edit(view=self.vista_panel)
        await self.actualizar_mensaje_panel()
        await self.actualizar_mensaje_publico()
        try:
            canal_panel = self.canal_panel
            if canal_panel:
                await canal_panel.edit(topic=f"Panel - {self.mazmorra} {self.nivel} {self.dif_key} - Cut: {formatear_dolares(cut_nuevo)}")
        except: pass
        try:
            canal_grupo = self.canal_grupo
            if canal_grupo:
                await canal_grupo.edit(topic=f"Chat - {self.mazmorra} {self.nivel} {self.dif_key} - Cut: {formatear_dolares(cut_nuevo)}")
        except: pass
        try:
            if admin_id:
                admin_user = await bot.fetch_user(admin_id)
                await admin_user.send(f"✅ Pedido **{self.mazmorra}** editado.\nNuevo Cut: {formatear_dolares(cut_nuevo)}")
        except: pass
        if admin_id:
            registrar_accion("EDITAR PEDIDO", admin_id, admin_name, f"Cut: {cut_nuevo}")


# ============ COMANDO: /cambiarol (CON EXPULSIÓN AUTOMÁTICA AL DEGRADAR) ============
@bot.tree.command(name="cambiarol", description="🔄 Cambiar el rol de un usuario (Admin+)")
@app_commands.describe(usuario="Usuario a modificar", rol="Nuevo rol a asignar")
@app_commands.choices(rol=[
    app_commands.Choice(name="🛡️ Admin", value="admin"),
    app_commands.Choice(name="📢 Advertiser", value="advertiser"),
    app_commands.Choice(name="💪 Booster", value="booster"),
    app_commands.Choice(name="🌱 Nuevo (degradar)", value="nuevo"),
])
async def cambiar_rol(interaction: discord.Interaction, usuario: discord.User, rol: str):
    if not es_admin(interaction): 
        await interaction.response.send_message("❌ Solo admins.", ephemeral=True)
        return
    if interaction.user.id == usuario.id:
        await interaction.response.send_message("❌ No puedes cambiar tu propio rol.", ephemeral=True)
        return
    
    await interaction.response.defer(ephemeral=True)
    
    try:
        member = interaction.guild.get_member(usuario.id)
        if not member: 
            await interaction.followup.send("❌ Usuario no encontrado en el servidor.", ephemeral=True)
            return
        
        rol_actual = "Nuevo"
        for rid, nombre in [(ADMIN_ROLE_ID, "Admin"), (ADVERTISER_ROLE_ID, "Advertiser"), (BOOSTER_ROLE_ID, "Booster")]:
            role_check = interaction.guild.get_role(rid)
            if role_check and role_check in member.roles: 
                rol_actual = nombre
                break
        
        if rol == rol_actual.lower():
            await interaction.followup.send(f"ℹ️ **{usuario.mention}** ya tiene el rol **{rol_actual}**.", ephemeral=True)
            return
        
        # ✅ SI ES DEGRADACIÓN A "NUEVO": EXPULSAR DE TODOS LOS GRUPOS Y QUITAR ACCESO LFG
        acciones_expulsion = []
        if rol == "nuevo" and rol_actual in ["admin", "advertiser", "booster"]:
            # Expulsar de todos los grupos activos
            acciones_expulsion = await expulsar_de_todos_los_grupos(usuario.id, interaction.guild, usuario.name)
            
            # Quitar acceso a canales LFG
            await quitar_acceso_canales_lfg(member, interaction.guild)
            
            # Registrar auditoría en Firebase
            await registrar_auditoria_rol(
                usuario.id, usuario.name, rol_actual, "Nuevo",
                interaction.user.id, interaction.user.name,
                "Degradación con expulsión de grupos activos"
            )
        
        niveles = {"admin": 4, "advertiser": 3, "booster": 2, "nuevo": 1}
        es_promocion = niveles.get(rol, 1) > niveles.get(rol_actual.lower(), 0)
        
        if rol == "admin": role_id = ADMIN_ROLE_ID
        elif rol == "advertiser": role_id = ADVERTISER_ROLE_ID
        elif rol == "booster": role_id = BOOSTER_ROLE_ID
        else: role_id = NUEVO_ROLE_ID
        
        new_role = interaction.guild.get_role(role_id)
        if new_role: await member.add_roles(new_role)
        
        for rid in [ADMIN_ROLE_ID, ADVERTISER_ROLE_ID, BOOSTER_ROLE_ID, NUEVO_ROLE_ID]:
            if rid != role_id:
                role = interaction.guild.get_role(rid)
                if role and role in member.roles: 
                    await member.remove_roles(role)
        
        await notificar_cambio_rango(member, rol.capitalize(), es_promocion)
        accion = "PROMOVER" if es_promocion else "DEGRADAR"
        registrar_accion(accion, interaction.user.id, interaction.user.name, f"Usuario: {usuario.name} → {rol.capitalize()}")
        
        # Enviar resultado
        if es_promocion:
            mensaje = f"⬆️ **{usuario.mention}** promovido a **{rol.capitalize()}**."
        else:
            mensaje = f"⬇️ **{usuario.mention}** degradado a **{rol.capitalize()}**."
        
        if acciones_expulsion:
            mensaje += "\n\n⚠️ **Expulsado automáticamente de:**\n" + "\n".join(f"• {accion}" for accion in acciones_expulsion)
            mensaje += "\n\n🔒 El usuario solo tiene acceso a #🌱-bienvenida-nuevos"
        
        await interaction.followup.send(mensaje, ephemeral=True)
        
    except Exception as e:
        try: await interaction.followup.send(f"❌ Error al cambiar rol: {e}", ephemeral=True)
        except: pass


# ============ COMANDOS DE MODERACION ============
@bot.tree.command(name="ban", description="🚫 Banear permanentemente (Admin+)")
@app_commands.describe(usuario="Usuario a banear", razon="Razon")
async def ban_usuario(interaction: discord.Interaction, usuario: discord.User, razon: str = "Sin razon"):
    if not es_admin(interaction): await interaction.response.send_message("❌ Solo admins.", ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    try:
        member = interaction.guild.get_member(usuario.id)
        if member:
            mute_role = interaction.guild.get_role(MUTE_ROLE_ID)
            if mute_role:
                try: await member.add_roles(mute_role, reason=f"Ban: {razon}")
                except: pass
            await member.ban(reason=f"Baneado por {interaction.user.name}: {razon}", delete_message_days=0)
        else:
            await interaction.guild.ban(usuario, reason=f"Baneado por {interaction.user.name}: {razon}", delete_message_days=0)
        registrar_accion("BAN", interaction.user.id, interaction.user.name, f"Usuario: {usuario.name} | Razon: {razon}")
        await interaction.followup.send(f"🚫 **{usuario.mention}** baneado.", ephemeral=True)
    except Exception as e:
        try: await interaction.followup.send(f"❌ Error: {e}", ephemeral=True)
        except: pass

@bot.tree.command(name="unban", description="✅ Desbanear (Admin+)")
@app_commands.describe(usuario="Usuario a desbanear")
async def unban_usuario(interaction: discord.Interaction, usuario: discord.User):
    if not es_admin(interaction): await interaction.response.send_message("❌ Solo admins.", ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    try:
        try: await interaction.guild.unban(usuario, reason=f"Desbaneado por {interaction.user.name}")
        except: pass
        registrar_accion("UNBAN", interaction.user.id, interaction.user.name, f"Usuario: {usuario.name}")
        await interaction.followup.send(f"✅ **{usuario.mention}** desbaneado.", ephemeral=True)
    except Exception as e:
        try: await interaction.followup.send(f"❌ Error: {e}", ephemeral=True)
        except: pass

@bot.tree.command(name="mute", description="🔇 Silenciar con timeout + guardar roles (Admin+)")
@app_commands.describe(usuario="Usuario", minutos="Minutos (0=permanente)", razon="Razon")
async def mute_usuario(interaction: discord.Interaction, usuario: discord.User, minutos: int = 30, razon: str = "Sin razon"):
    if not es_admin(interaction): await interaction.response.send_message("❌ Solo admins.", ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    try:
        member = interaction.guild.get_member(usuario.id)
        if not member: await interaction.followup.send("❌ Usuario no encontrado.", ephemeral=True); return
        roles_guardados = []
        for rid in [BOOSTER_ROLE_ID, ADVERTISER_ROLE_ID]:
            role = interaction.guild.get_role(rid)
            if role and role in member.roles: roles_guardados.append(rid); await member.remove_roles(role, reason=f"Mute: {razon}")
        roles_antes_mute[usuario.id] = roles_guardados
        if minutos > 0:
            timeout_hasta = discord.utils.utcnow() + timedelta(minutes=minutos)
            try: await member.timeout(timeout_hasta, reason=f"Mute: {razon}")
            except: pass
        mute_role = interaction.guild.get_role(MUTE_ROLE_ID)
        if mute_role: await member.add_roles(mute_role, reason=f"Mute: {razon}")
        categoria = interaction.guild.get_channel(CATEGORIA_ID)
        if categoria:
            for canal in categoria.channels:
                try: await canal.set_permissions(member, overwrite=None)
                except: pass
        if minutos > 0: usuarios_silenciados[usuario.id] = datetime.now() + timedelta(minutes=minutos)
        else: usuarios_silenciados[usuario.id] = None
        registrar_accion("MUTE", interaction.user.id, interaction.user.name, f"Usuario: {usuario.name} | Min: {minutos}")
        await interaction.followup.send(f"🔇 **{usuario.mention}** silenciado {minutos} min.", ephemeral=True)
    except Exception as e:
        try: await interaction.followup.send(f"❌ Error: {e}", ephemeral=True)
        except: pass

@bot.tree.command(name="unmute", description="🔊 Quitar silencio y timeout (Admin+)")
@app_commands.describe(usuario="Usuario a desilenciar")
async def unmute_usuario(interaction: discord.Interaction, usuario: discord.User):
    if not es_admin(interaction): 
        await interaction.response.send_message("❌ Solo admins.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    try:
        member = interaction.guild.get_member(usuario.id)
        if not member:
            await interaction.followup.send("❌ Usuario no encontrado en el servidor.", ephemeral=True)
            return
        acciones_realizadas = []
        try:
            if member.timed_out_until:
                await member.timeout(None)
                acciones_realizadas.append("⏰ Timeout de Discord eliminado")
        except Exception as e:
            acciones_realizadas.append(f"⚠️ No se pudo quitar timeout: {e}")
        mute_role = interaction.guild.get_role(MUTE_ROLE_ID)
        if mute_role and mute_role in member.roles:
            try:
                await member.remove_roles(mute_role, reason="Unmute")
                acciones_realizadas.append("🔇 Rol MUTE eliminado")
            except Exception as e:
                acciones_realizadas.append(f"⚠️ No se pudo quitar rol MUTE: {e}")
        if usuario.id in roles_antes_mute:
            roles_guardados = roles_antes_mute[usuario.id].copy()
            for rid in roles_guardados:
                role = interaction.guild.get_role(rid)
                if role:
                    try:
                        await member.add_roles(role, reason="Unmute - Restaurando roles")
                        acciones_realizadas.append(f"✅ Rol {role.name} restaurado")
                    except:
                        pass
            if roles_guardados:
                rol_nombre = "Booster" if BOOSTER_ROLE_ID in roles_guardados else "Advertiser"
                await notificar_cambio_rango(member, rol_nombre, es_promocion=True)
            del roles_antes_mute[usuario.id]
        if usuario.id in usuarios_silenciados:
            del usuarios_silenciados[usuario.id]
            acciones_realizadas.append("📝 Registro interno limpiado")
        if acciones_realizadas:
            resultado = "✅ **Desilenciado correctamente:**\n" + "\n".join(f"• {accion}" for accion in acciones_realizadas)
        else:
            resultado = "ℹ️ El usuario no tenía restricciones activas."
        await interaction.followup.send(resultado, ephemeral=True)
        registrar_accion("UNMUTE", interaction.user.id, interaction.user.name, f"Usuario: {usuario.name}")
    except Exception as e:
        print(f"Error en /unmute: {e}")
        traceback.print_exc()
        try:
            await interaction.followup.send(f"❌ Error al desilenciar: {e}", ephemeral=True)
        except:
            pass

@bot.tree.command(name="check", description="🔍 Ver estado y roles (Admin+)")
@app_commands.describe(usuario="Usuario a verificar")
async def check_usuario(interaction: discord.Interaction, usuario: discord.User):
    if not es_admin(interaction): 
        await interaction.response.send_message("❌ Solo admins.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    try:
        member = interaction.guild.get_member(usuario.id)
        if not member:
            await interaction.followup.send("❌ Usuario no encontrado en el servidor.", ephemeral=True)
            return
        tiene_timeout = False
        tiempo_restante = None
        if hasattr(member, 'timed_out_until') and member.timed_out_until is not None:
            tiene_timeout = True
            tiempo_restante = member.timed_out_until
        elif hasattr(member, 'communication_disabled_until') and member.communication_disabled_until is not None:
            tiene_timeout = True
            tiempo_restante = member.communication_disabled_until
        mute_role = interaction.guild.get_role(MUTE_ROLE_ID)
        tiene_rol_mute = mute_role and mute_role in member.roles
        silenciado = esta_silenciado(usuario.id)
        baneado = tiene_rol_mute and not silenciado
        roles_usuario = []
        for rid, nombre in [(ADMIN_ROLE_ID, "Admin"), (ADVERTISER_ROLE_ID, "Advertiser"), (BOOSTER_ROLE_ID, "Booster"), (NUEVO_ROLE_ID, "Nuevo")]:
            role = interaction.guild.get_role(rid)
            if role and role in member.roles: 
                roles_usuario.append(nombre)
        roles_guardados = []
        if usuario.id in roles_antes_mute:
            for rid in roles_antes_mute[usuario.id]:
                role = interaction.guild.get_role(rid)
                if role: 
                    roles_guardados.append(role.name)
        embed = discord.Embed(title=f"🔍 Estado de {usuario.name}", color=discord.Color.blue())
        embed.add_field(name="👤 Usuario", value=f"{usuario.mention}\nID: `{usuario.id}`", inline=False)
        embed.add_field(name="🎭 Roles actuales", value=", ".join(roles_usuario) if roles_usuario else "❌ Ninguno", inline=False)
        if roles_guardados:
            embed.add_field(name="💾 Roles guardados (pre-mute)", value=", ".join(roles_guardados), inline=False)
        embed.add_field(name="📊 ESTADO DE RESTRICCIONES", value="━━━━━━━━━━━━━━━━━━━━━━", inline=False)
        if tiene_timeout:
            if tiempo_restante:
                tiempo_formateado = tiempo_restante.strftime("%Y-%m-%d %H:%M:%S")
                embed.add_field(name="⏰ Timeout de Discord", value=f"🟡 **ACTIVO**\nExpira: {tiempo_formateado}", inline=True)
            else:
                embed.add_field(name="⏰ Timeout de Discord", value="🟡 **ACTIVO**", inline=True)
        else:
            embed.add_field(name="⏰ Timeout de Discord", value="✅ Inactivo", inline=True)
        if tiene_rol_mute:
            embed.add_field(name="🔇 Rol MUTE", value="🔴 **Aplicado**", inline=True)
        else:
            embed.add_field(name="🔇 Rol MUTE", value="✅ No aplicado", inline=True)
        if silenciado:
            expira = usuarios_silenciados.get(usuario.id)
            if expira:
                embed.add_field(name="🤖 Silencio del Bot", value=f"🟡 **Activo**\nExpira: {expira.strftime('%Y-%m-%d %H:%M:%S')}", inline=True)
            else:
                embed.add_field(name="🤖 Silencio del Bot", value="🔴 **Permanente**", inline=True)
        else:
            embed.add_field(name="🤖 Silencio del Bot", value="✅ Inactivo", inline=True)
        if baneado:
            embed.add_field(name="🚫 Estado de Baneo", value="🔴 **BANEADO**", inline=True)
        else:
            embed.add_field(name="🚫 Estado de Baneo", value="✅ No baneado", inline=True)
        notas = []
        if tiene_timeout and not tiene_rol_mute:
            notas.append("⚠️ Timeout activo sin rol MUTE (aplicado manualmente)")
        if tiene_rol_mute and not silenciado:
            notas.append("⚠️ Tiene rol MUTE sin registro en el bot (baneo manual)")
        if silenciado and not tiene_timeout:
            notas.append("⚠️ Silenciado por el bot pero sin timeout de Discord")
        if notas:
            embed.add_field(name="📝 NOTAS", value="\n".join(notas), inline=False)
        embed.set_footer(text="💡 Timeout = aislamiento de Discord | Rol MUTE = rol del servidor | Silencio = sistema interno")
        await interaction.followup.send(embed=embed, ephemeral=True)
    except Exception as e:
        print(f"Error en /check: {e}")
        traceback.print_exc()
        try:
            await interaction.followup.send(f"❌ Error al verificar usuario: {e}", ephemeral=True)
        except:
            pass

@bot.tree.command(name="logs", description="📋 Registro de actividad (Super Admin)")
@app_commands.describe(admin="Filtrar por admin")
async def ver_logs(interaction: discord.Interaction, admin: discord.User = None):
    if not es_super_admin(interaction):
        await interaction.response.send_message("❌ Solo Super Admin.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    try:
        if FB_LOGS:
            query = FB_LOGS.order_by('timestamp', direction=firestore.Query.DESCENDING).limit(20)
            if admin:
                query = query.where('admin_id', '==', str(admin.id))
            docs = query.stream()
            logs_firebase = [{**doc.to_dict(), 'id': doc.id} for doc in docs]
        else:
            logs_firebase = []
        if not logs_firebase:
            logs_a_mostrar = registro_actividad
            if admin:
                logs_a_mostrar = [log for log in logs_a_mostrar if log["admin_id"] == str(admin.id)]
            logs_recientes = logs_a_mostrar[-20:]
        else:
            logs_recientes = logs_firebase
        if not logs_recientes:
            await interaction.followup.send("📋 No hay registros.", ephemeral=True)
            return
        embed = discord.Embed(title="📋 Registro de Actividad", color=discord.Color.purple())
        for log in reversed(logs_recientes[-20:]):
            ts = log.get('timestamp')
            if ts and hasattr(ts, 'strftime'):
                fecha = ts.strftime("%Y-%m-%d %H:%M:%S")
            else:
                fecha = log.get('fecha', 'Sin fecha')
            accion = log.get('accion', 'N/A')
            admin_name = log.get('admin_name', 'N/A')
            detalle = log.get('detalle', 'Sin detalle')
            embed.add_field(
                name=f"{fecha} - {accion}",
                value=f"**Admin:** {admin_name}\n**Detalle:** {detalle}",
                inline=False
            )
        embed.set_footer(text=f"🔥 Firebase | Total: {len(logs_recientes)} registros")
        await interaction.followup.send(embed=embed, ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"❌ Error al obtener logs: {e}", ephemeral=True)

class ModalEditarPedido(discord.ui.Modal, title="✏️ Editar Pedido"):
    def __init__(self, controlador): super().__init__(); self.controlador = controlador
    cut = discord.ui.TextInput(label="💵 Cut", placeholder="15000", required=False, max_length=20)
    descripcion = discord.ui.TextInput(label="📝 Descripcion", placeholder="...", required=False, max_length=200, style=discord.TextStyle.paragraph)
    async def on_submit(self, interaction):
        if interaction.user.id != self.controlador.advertiser_id and not es_admin(interaction): await interaction.response.send_message("❌ Solo lider o admins.", ephemeral=True); return
        cut_nuevo = self.cut.value or self.controlador.cut
        desc_nueva = self.descripcion.value or self.controlador.descripcion
        await self.controlador.aplicar_edicion(cut_nuevo, desc_nueva, interaction.user.id, interaction.user.name)
        await interaction.response.send_message("✅ Pedido actualizado.", ephemeral=True)


# ============ VISTAS ============
class VistaPanel(discord.ui.View):
    def __init__(self, controlador):
        super().__init__(timeout=None)
        self.controlador = controlador
        self._crear_botones_cerrar()
        self.add_item(discord.ui.Button(label="📋 Solicitudes (0)", style=discord.ButtonStyle.secondary, row=1, custom_id="btn_solicitudes", disabled=True))
        self.add_item(discord.ui.Button(label="➕ Añadir Rol", style=discord.ButtonStyle.primary, row=2, custom_id="btn_anadir_rol"))
        self.add_item(discord.ui.Button(label="🔓 Editar Roles", style=discord.ButtonStyle.success, row=4, custom_id="btn_editar_roles"))

    def _crear_botones_cerrar(self):
        for rol in self.controlador._get_roles_list():
            esta_cerrado = self.controlador.rol_esta_cerrado(rol)
            if esta_cerrado:
                label = f"🔓 Abrir {rol}"
                estilo = discord.ButtonStyle.success
            else:
                label = f"🔒 Cerrar {rol}"
                estilo = discord.ButtonStyle.gray
            boton = discord.ui.Button(label=label, style=estilo, row=0, custom_id=f"btn_cerrar_{rol}")
            boton.callback = self._crear_callback_cerrar(rol)
            self.add_item(boton)

    def _crear_callback_cerrar(self, rol):
        async def callback(i):
            if self.controlador.rol_esta_cerrado(rol):
                await self.controlador.abrir_rol(i, rol)
            else:
                await self.controlador.cerrar_rol(i, rol)
            await self._actualizar_boton_rol(i, rol)
        return callback

    async def _actualizar_boton_rol(self, interaction, rol):
        for item in self.children:
            if getattr(item, 'custom_id', None) == f"btn_cerrar_{rol}":
                esta_cerrado = self.controlador.rol_esta_cerrado(rol)
                if esta_cerrado:
                    item.label = f"🔓 Abrir {rol}"
                    item.style = discord.ButtonStyle.success
                else:
                    item.label = f"🔒 Cerrar {rol}"
                    item.style = discord.ButtonStyle.gray
                break
        try:
            if self.controlador.mensaje_panel:
                await self.controlador.mensaje_panel.edit(view=self)
        except:
            pass

    def establecer_estado_listo(self, bloqueado: bool):
        for item in self.children:
            if item.row == 0 or item.custom_id == "btn_anadir_rol" or item.custom_id == "btn_expulsar":
                item.disabled = bloqueado
        for item in self.children:
            if item.custom_id == "btn_grupo_listo":
                if bloqueado:
                    item.disabled = True
                    item.label = "✅ Hecho"
                    item.style = discord.ButtonStyle.gray
                else:
                    item.disabled = False
                    item.label = "✅ Grupo Listo"
                    item.style = discord.ButtonStyle.green

    @discord.ui.button(label="🚫 Expulsar Booster", style=discord.ButtonStyle.danger, row=3, custom_id="btn_expulsar")
    async def btn_expulsar(self, i, b): await self.controlador.mostrar_menu_expulsar(i)

    @discord.ui.button(label="✅ Grupo Listo", style=discord.ButtonStyle.green, row=3, custom_id="btn_grupo_listo")
    async def btn_grupo_listo(self, i, b): await self.controlador.marcar_grupo_listo(i)

    @discord.ui.button(label="🔒 Cerrar Grupo", style=discord.ButtonStyle.danger, row=4, custom_id="btn_cerrar")
    async def btn_cerrar(self, i, b): await self.controlador.cerrar_grupo(i)

    @discord.ui.button(label="❌ Cancelar Pedido", style=discord.ButtonStyle.gray, row=4, custom_id="btn_cancelar")
    async def btn_cancelar(self, i, b): await self.controlador.cancelar_pedido(i)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.data.get('custom_id') == 'btn_solicitudes':
            await self.mostrar_solicitudes(interaction)
        elif interaction.data.get('custom_id') == 'btn_anadir_rol':
            await self.mostrar_anadir_rol(interaction)
        elif interaction.data.get('custom_id') == 'btn_editar_roles':
            await self.mostrar_editar_roles(interaction)
        return True

    async def mostrar_solicitudes(self, interaction: discord.Interaction):
        if interaction.user.id != self.controlador.advertiser_id and not es_admin(interaction):
            await interaction.response.send_message("❌ Solo el lider o admins.", ephemeral=True)
            return
        pendientes = self.controlador.pendientes
        if not pendientes:
            await interaction.response.send_message("📋 No hay solicitudes pendientes en este momento.", ephemeral=True)
            return
        roles_agrupados = {"Tank": [], "Healer": [], "DPS": []}
        for uid, rol in pendientes.items():
            try:
                user = await bot.fetch_user(uid)
                nombre = user.name
            except:
                nombre = f"Usuario {str(uid)[-4:]}"
            if rol in roles_agrupados:
                roles_agrupados[rol].append((uid, nombre))
        total_solicitudes = len(pendientes)
        embed = discord.Embed(
            title="📋 SOLICITUDES PENDIENTES",
            description=f"**{total_solicitudes}** solicitudes pendientes. Selecciona un usuario para gestionar:",
            color=discord.Color.purple()
        )
        view = VistaGestionSolicitudes(self.controlador, roles_agrupados)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        mensaje_enviado = await interaction.original_response()
        view.mensaje_lista = mensaje_enviado

    async def mostrar_anadir_rol(self, interaction: discord.Interaction):
        if interaction.user.id != self.controlador.advertiser_id and not es_admin(interaction):
            await interaction.response.send_message("❌ Solo el lider o admins.", ephemeral=True)
            return
        await interaction.response.send_message("➕ Selecciona el rol que quieres añadir:", view=VistaAnadirRol(self.controlador), ephemeral=True)

    async def mostrar_editar_roles(self, interaction: discord.Interaction):
        if interaction.user.id != self.controlador.advertiser_id and not es_admin(interaction):
            await interaction.response.send_message("❌ Solo el lider o admins.", ephemeral=True)
            return
        await self.controlador.editar_roles(interaction)


class VistaAnadirRol(discord.ui.View):
    def __init__(self, controlador):
        super().__init__(timeout=60)
        self.controlador = controlador
        self.add_item(SelectAnadirRol(controlador))

class SelectAnadirRol(discord.ui.Select):
    def __init__(self, controlador):
        self.controlador = controlador
        roles_disponibles = ["Tank", "Healer", "DPS"]
        options = []
        for rol in roles_disponibles:
            if rol not in self.controlador._get_roles_list():
                options.append(discord.SelectOption(label=rol, value=rol, description=f"Añadir el rol {rol} al grupo"))
        if not options:
            options.append(discord.SelectOption(label="Todos los roles ya están añadidos", value="none", description="No hay roles disponibles para añadir"))
        super().__init__(placeholder="Selecciona un rol para añadir...", options=options, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.controlador.advertiser_id and not es_admin(interaction):
            await interaction.response.send_message("❌ Solo el lider o admins.", ephemeral=True)
            return
        rol_elegido = interaction.data["values"][0]
        if rol_elegido == "none":
            await interaction.response.send_message("ℹ️ Ya están todos los roles disponibles.", ephemeral=True)
            return
        if rol_elegido not in self.controlador.roles_dict:
            self.controlador.roles_dict[rol_elegido] = []
        await self.controlador.actualizar_mensaje_panel()
        await self.controlador.actualizar_mensaje_publico()
        self.controlador.vista_panel = VistaPanel(self.controlador)
        await self.controlador.mensaje_panel.edit(view=self.controlador.vista_panel)
        await interaction.response.send_message(f"✅ Rol **{rol_elegido}** añadido al grupo correctamente.", ephemeral=True)
        registrar_accion("AÑADIR ROL", interaction.user.id, interaction.user.name, f"Rol: {rol_elegido}")


# ============ VISTA DE SOLICITUDES ============
class VistaGestionSolicitudes(discord.ui.View):
    def __init__(self, controlador, roles_agrupados):
        super().__init__(timeout=180)
        self.controlador = controlador
        self.roles_agrupados = roles_agrupados
        self.pagina_actual = 0
        self.items_por_pagina = 20
        self.mensaje_lista = None
        self.orden_roles = ["Tank", "Healer", "DPS"]
        self.todas_solicitudes = []
        self.indices_roles = {}
        for rol in self.orden_roles:
            if rol in roles_agrupados and roles_agrupados[rol]:
                self.indices_roles[rol] = len(self.todas_solicitudes)
                for uid, nombre in roles_agrupados[rol]:
                    self.todas_solicitudes.append((uid, nombre, rol))
        self.total_paginas = max(1, (len(self.todas_solicitudes) + self.items_por_pagina - 1) // self.items_por_pagina)
        self._mostrar_pagina_actual()

    async def _reconstruir_datos_async(self):
        pendientes = self.controlador.pendientes
        nuevos_agrupados = {"Tank": [], "Healer": [], "DPS": []}
        nombres_existentes = {}
        for uid, nombre, rol in self.todas_solicitudes:
            if not nombre.startswith("Usuario "):
                nombres_existentes[uid] = nombre
        for uid, rol_pendiente in pendientes.items():
            if uid in nombres_existentes:
                nombre = nombres_existentes[uid]
            else:
                try:
                    user = await bot.fetch_user(uid)
                    nombre = user.name
                    nombres_existentes[uid] = nombre
                except:
                    nombre = f"Usuario {str(uid)[-4:]}"
            if rol_pendiente in nuevos_agrupados:
                nuevos_agrupados[rol_pendiente].append((uid, nombre))
        self.roles_agrupados = nuevos_agrupados
        self.todas_solicitudes = []
        for r in self.orden_roles:
            if r in self.roles_agrupados and self.roles_agrupados[r]:
                for uid, nombre in self.roles_agrupados[r]:
                    self.todas_solicitudes.append((uid, nombre, r))
        self.total_paginas = max(1, (len(self.todas_solicitudes) + self.items_por_pagina - 1) // self.items_por_pagina)
        if self.pagina_actual >= self.total_paginas:
            self.pagina_actual = max(0, self.total_paginas - 1)

    async def actualizar_lista(self):
        if not self.mensaje_lista:
            return
        await self._reconstruir_datos_async()
        self._mostrar_pagina_actual()
        total_solicitudes = len(self.controlador.pendientes)
        embed = self.mensaje_lista.embeds[0]
        embed.description = f"**{total_solicitudes}** solicitudes pendientes. Selecciona un usuario para gestionar:"
        try:
            await self.mensaje_lista.edit(embed=embed, view=self)
        except:
            pass

    def _mostrar_pagina_actual(self):
        self.clear_items()
        inicio = self.pagina_actual * self.items_por_pagina
        fin = inicio + self.items_por_pagina
        solicitudes_pagina = self.todas_solicitudes[inicio:fin]
        emojis_rol = {"Tank": "🛡️", "Healer": "💚", "DPS": "⚔️"}
        colores_rol = {"Tank": discord.ButtonStyle.blurple, "Healer": discord.ButtonStyle.green, "DPS": discord.ButtonStyle.red}
        fila_actual = 0
        botones_en_fila = 0
        rol_actual = None
        for uid, nombre, rol in solicitudes_pagina:
            if rol != rol_actual:
                rol_actual = rol
                total_rol = len(self.roles_agrupados.get(rol, []))
                fila_actual += 1
                botones_en_fila = 0
                if fila_actual > 4:
                    fila_actual = 4
                btn_separador = discord.ui.Button(
                    label=f"{emojis_rol.get(rol, '')} {rol} ({total_rol} solicitudes)",
                    style=discord.ButtonStyle.secondary, row=fila_actual, disabled=True
                )
                self.add_item(btn_separador)
                botones_en_fila = 1
            if botones_en_fila >= 5:
                fila_actual += 1
                botones_en_fila = 0
            if fila_actual > 4:
                fila_actual = 4
            emoji_rol = emojis_rol.get(rol, "👤")
            estilo_boton = colores_rol.get(rol, discord.ButtonStyle.gray)
            button = discord.ui.Button(label=f"{emoji_rol} {nombre[:14]}", style=estilo_boton, row=fila_actual)
            button.callback = self._crear_callback_gestion(uid, nombre, rol)
            self.add_item(button)
            botones_en_fila += 1
        if self.total_paginas > 1:
            fila_navegacion = min(fila_actual + 1, 4)
            btn_anterior = discord.ui.Button(label="◀️ Anterior", style=discord.ButtonStyle.blurple if self.pagina_actual > 0 else discord.ButtonStyle.gray, row=fila_navegacion, disabled=(self.pagina_actual == 0))
            btn_anterior.callback = self._callback_anterior
            self.add_item(btn_anterior)
            btn_pagina = discord.ui.Button(label=f"📄 {self.pagina_actual + 1}/{self.total_paginas}", style=discord.ButtonStyle.secondary, row=fila_navegacion, disabled=True)
            self.add_item(btn_pagina)
            btn_siguiente = discord.ui.Button(label="Siguiente ▶️", style=discord.ButtonStyle.blurple if self.pagina_actual < self.total_paginas - 1 else discord.ButtonStyle.gray, row=fila_navegacion, disabled=(self.pagina_actual >= self.total_paginas - 1))
            btn_siguiente.callback = self._callback_siguiente
            self.add_item(btn_siguiente)

    async def _callback_anterior(self, interaction: discord.Interaction):
        if self.pagina_actual > 0:
            self.pagina_actual -= 1
            self._mostrar_pagina_actual()
            await interaction.response.edit_message(view=self)

    async def _callback_siguiente(self, interaction: discord.Interaction):
        if self.pagina_actual < self.total_paginas - 1:
            self.pagina_actual += 1
            self._mostrar_pagina_actual()
            await interaction.response.edit_message(view=self)

    def _crear_callback_gestion(self, user_id, username, rol):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.controlador.advertiser_id and not es_admin(interaction):
                await interaction.response.send_message("❌ Solo el lider o admins pueden gestionar solicitudes.", ephemeral=True)
                return
            view = VistaAprobarRechazar(self.controlador, user_id, username, rol, self)
            await interaction.response.send_message(f"**{username}** solicita unirse como **{rol}**", view=view, ephemeral=True)
        return callback


class VistaAprobarRechazar(discord.ui.View):
    def __init__(self, controlador, user_id, username, rol, vista_lista=None):
        super().__init__(timeout=60)
        self.controlador = controlador
        self.user_id = user_id
        self.username = username
        self.rol = rol
        self.vista_lista = vista_lista

    @discord.ui.button(label="✅ Aprobar", style=discord.ButtonStyle.green)
    async def aprobar(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.controlador.advertiser_id and not es_admin(interaction):
            await interaction.response.send_message("❌ Solo el lider o admins.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        for child in self.children:
            child.disabled = True
        await interaction.edit_original_response(view=self)
        await self.controlador.aprobar_booster(self.user_id, self.username, self.rol, interaction.user.id, interaction.user.name)
        if self.vista_lista:
            await self.vista_lista.actualizar_lista()
        await interaction.followup.send(f"✅ **{self.username}** aprobado como **{self.rol}**.", ephemeral=True)

    @discord.ui.button(label="❌ Rechazar", style=discord.ButtonStyle.red)
    async def rechazar(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.controlador.advertiser_id and not es_admin(interaction):
            await interaction.response.send_message("❌ Solo el lider o admins.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        for child in self.children:
            child.disabled = True
        await interaction.edit_original_response(view=self)
        await self.controlador.rechazar_booster(self.user_id, self.username, self.rol, interaction.user.id, interaction.user.name)
        if self.vista_lista:
            await self.vista_lista.actualizar_lista()
        await interaction.followup.send(f"❌ **{self.username}** rechazado como **{self.rol}**.", ephemeral=True)


class VistaExpulsarBooster(discord.ui.View):
    def __init__(self, controlador, options):
        super().__init__(timeout=60)
        self.controlador = controlador
        self.add_item(self._crear_select(options))
    def _crear_select(self, options):
        select = discord.ui.Select(placeholder="Selecciona un Booster...", options=options)
        select.callback = self._callback
        return select
    async def _callback(self, interaction: discord.Interaction):
        user_id = int(interaction.data["values"][0])
        await self.controlador.expulsar_booster(interaction, user_id)


class VistaPublica(discord.ui.View):
    def __init__(self, controlador): super().__init__(timeout=None); self.controlador = controlador; self._crear_botones()
    def _crear_botones(self):
        estilos = {"Tank": discord.ButtonStyle.blurple, "Healer": discord.ButtonStyle.green, "DPS": discord.ButtonStyle.red}
        emojis = {"Tank": "🛡️ TANK", "Healer": "💚 HEALER", "DPS": "⚔️ DPS"}
        emojis_dm = {"Tank": "💬 TANK", "Healer": "💬 HEALER", "DPS": "💬 DPS"}
        self.botones_solicitud = {}
        self.botones_dm = {}
        for rol in self.controlador._get_roles_list():
            estilo = estilos.get(rol, discord.ButtonStyle.gray)
            if self.controlador.rol_esta_cerrado(rol):
                estilo = discord.ButtonStyle.gray
                label = f"🔒 {rol.upper()}"
            else:
                label = emojis.get(rol, rol.upper())
            boton = discord.ui.Button(label=label, style=estilo, row=0)
            boton.callback = self._crear_callback_solicitud(rol)
            self.add_item(boton)
            self.botones_solicitud[rol] = boton
            boton_dm = discord.ui.Button(label=emojis_dm.get(rol, f"💬 {rol.upper()}"), style=discord.ButtonStyle.gray, row=1)
            boton_dm.callback = self._crear_callback_dm(rol)
            self.add_item(boton_dm)
            self.botones_dm[rol] = boton_dm
    def _crear_callback_solicitud(self, rol):
        async def callback(i): await self.controlador.manejar_click(i, rol)
        return callback
    def _crear_callback_dm(self, rol):
        async def callback(i): await self.controlador.crear_chat_temporal(i, rol)
        return callback


class VistaConfirmarCancelacion(discord.ui.View):
    def __init__(self, controlador): super().__init__(timeout=60); self.controlador = controlador
    @discord.ui.button(label="✅ Si, Cancelar", style=discord.ButtonStyle.danger)
    async def confirmar(self, i, b):
        for child in self.children: child.disabled = True
        await i.response.edit_message(view=self)
        await self.controlador.ejecutar_cancelacion(i.user.id, i.user.name)
        try: await i.followup.send("✅ Cancelado.", ephemeral=True)
        except: pass
    @discord.ui.button(label="❌ No, Conservar", style=discord.ButtonStyle.secondary)
    async def cancelar(self, i, b):
        for child in self.children: child.disabled = True
        await i.response.edit_message(content="✅ Conservado.", view=None)


class VistaConfirmarGrupoListo(discord.ui.View):
    def __init__(self, controlador): super().__init__(timeout=60); self.controlador = controlador
    @discord.ui.button(label="✅ Si, Grupo Listo", style=discord.ButtonStyle.green)
    async def confirmar(self, i, b):
        for child in self.children: child.disabled = True
        await i.response.edit_message(view=self)
        await self.controlador.ejecutar_grupo_listo(i.user.id, i.user.name)
        await i.followup.send("✅ Grupo marcado como LISTO.", ephemeral=True)
    @discord.ui.button(label="❌ No, Cancelar", style=discord.ButtonStyle.secondary)
    async def cancelar(self, i, b):
        for child in self.children: child.disabled = True
        await i.response.edit_message(content="✅ Acción cancelada.", view=None)


class VistaConfirmarCerrarGrupo(discord.ui.View):
    def __init__(self, controlador): super().__init__(timeout=60); self.controlador = controlador
    @discord.ui.button(label="✅ Si, Cerrar Grupo", style=discord.ButtonStyle.danger)
    async def confirmar(self, i, b):
        for child in self.children: child.disabled = True
        await i.response.edit_message(view=self)
        await i.followup.send("✅ Cerrando grupo... Los canales se eliminarán en 10 segundos.", ephemeral=True)
        await self.controlador.ejecutar_cerrar_grupo(i.user.id, i.user.name)
    @discord.ui.button(label="❌ No, Conservar", style=discord.ButtonStyle.secondary)
    async def cancelar(self, i, b):
        for child in self.children: child.disabled = True
        await i.response.edit_message(content="✅ Acción cancelada.", view=None)


class VistaSalirRol(discord.ui.View):
    def __init__(self, controlador, user_id, rol): super().__init__(timeout=None); self.controlador = controlador; self.user_id = user_id; self.rol = rol
    @discord.ui.button(label="🚪 Salir del grupo", style=discord.ButtonStyle.red)
    async def salir(self, i, b):
        if i.user.id != self.user_id: await i.response.send_message("❌ No puedes.", ephemeral=True); return
        await self.controlador.salir_rol(self.user_id, self.rol)
        await i.response.edit_message(content=f"✅ Saliste de **{self.rol}**.", view=None)


class VistaCancelarCola(discord.ui.View):
    def __init__(self, controlador, user_id, rol): super().__init__(timeout=None); self.controlador = controlador; self.user_id = user_id; self.rol = rol; self.estado = "pendiente"
    @discord.ui.button(label="❌ Cancelar solicitud", style=discord.ButtonStyle.gray)
    async def btn_cancelar(self, i, b):
        if i.user.id != self.user_id: await i.response.send_message("❌ No puedes.", ephemeral=True); return
        if self.estado == "pendiente":
            await self.controlador.cancelar_cola(self.user_id, self.rol); self.estado = "cancelado"
            b.label = "❌ Cancelada"; b.disabled = True; await i.response.edit_message(view=self)
    def marcar_como_aprobado(self): self.estado = "aprobado"; self.btn_cancelar.label = "✅ Aprobada"; self.btn_cancelar.style = discord.ButtonStyle.green; self.btn_cancelar.disabled = True
    def marcar_como_rechazado(self): self.estado = "rechazado"; self.btn_cancelar.label = "❌ Rechazada"; self.btn_cancelar.style = discord.ButtonStyle.red; self.btn_cancelar.disabled = True
    def marcar_como_cerrado(self): self.estado = "cerrado"; self.btn_cancelar.label = "🔒 Cerrado"; self.btn_cancelar.style = discord.ButtonStyle.gray; self.btn_cancelar.disabled = True


# ============ COMANDO: /mis_pedidos ============
@bot.tree.command(name="mis_pedidos", description="📋 Ver tu historial de pedidos más recientes (Guardado en Firebase)")
async def mis_pedidos(interaction: discord.Interaction):
    if not es_advertiser(interaction):
        await interaction.response.send_message("❌ Solo Advertisers pueden ver su historial.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    try:
        if not FB_HISTORIAL:
            await interaction.followup.send("⚠️ Firebase no está disponible. No se puede recuperar el historial.", ephemeral=True)
            return
        doc_ref = FB_HISTORIAL.document(str(interaction.user.id))
        doc = await doc_ref.get()
        if not doc.exists:
            await interaction.followup.send("📭 Aún no has creado ningún pedido.", ephemeral=True)
            return
        data = doc.to_dict()
        pedidos = data.get("pedidos", [])
        if not pedidos:
            await interaction.followup.send("📭 Aún no has creado ningún pedido.", ephemeral=True)
            return
        pedidos_invertidos = list(reversed(pedidos))
        pedidos_recientes = pedidos_invertidos[:20]
        total_pedidos = len(pedidos)
        pedidos_activos = [p for p in pedidos_recientes if p.get('estado') == 'Activo']
        pedidos_inactivos = [p for p in pedidos_recientes if p.get('estado') != 'Activo']
        embed = discord.Embed(
            title=f"📋 Historial de Pedidos de {interaction.user.name}",
            description=f"Mostrando los **{len(pedidos_recientes)}** pedidos más recientes (de {total_pedidos} totales):\n\n💡 **Los pedidos más recientes están al final del mensaje**",
            color=discord.Color.purple()
        )
        if pedidos_inactivos:
            pedidos_inactivos_ordenados = list(reversed(pedidos_inactivos))
            embed.add_field(name="📋 HISTORIAL DE PEDIDOS", value="━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", inline=False)
            for p in pedidos_inactivos_ordenados:
                estado_emoji = {"Cerrado": "✅", "Completado": "✅", "Cancelado": "❌", "Listo": "🟡", "En Proceso": "🔵"}.get(p.get('estado'), "⚫")
                campo_valor = f"**Estado:** {estado_emoji} {p.get('estado', 'Desconocido')}\n**Mazmorra:** {p.get('mazmorra', 'N/A')} {p.get('nivel', '')}\n**Cut:** {formatear_dolares(p.get('cut', '0'))}\n**ID:** `{p.get('id', '???')}`\n🕒 **Creado:** {p.get('timestamp_creacion', 'Desconocido')}"
                embed.add_field(name=f"🆔:{p.get('id', '???')} - {p.get('mazmorra', 'N/A')}", value=campo_valor, inline=False)
        if pedidos_activos:
            pedidos_activos_ordenados = list(reversed(pedidos_activos))
            embed.add_field(name="🟢 PEDIDOS ACTIVOS (Más recientes abajo ⬇️)", value="━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", inline=False)
            for p in pedidos_activos_ordenados:
                campo_valor = f"**Mazmorra:** {p.get('mazmorra', 'N/A')} {p.get('nivel', '')}\n**Cut:** {formatear_dolares(p.get('cut', '0'))}\n**ID:** `{p.get('id', '???')}`\n"
                if p.get('panel_link'): campo_valor += f"📌 **Panel:** {p.get('panel_link')}\n"
                if p.get('grupo_link'): campo_valor += f"💬 **Grupo:** {p.get('grupo_link')}\n"
                campo_valor += f"🕒 **Creado:** {p.get('timestamp_creacion', 'Desconocido')}"
                embed.add_field(name=f"🆔:{p.get('id', '???')} - {p.get('mazmorra', 'N/A')}", value=campo_valor, inline=False)
        embed.set_footer(text="💡 Desplázate hacia abajo para ver tu pedido más reciente • Los links son clickeables")
        await interaction.followup.send(embed=embed, ephemeral=True)
    except Exception as e:
        print(f"Error en /mis_pedidos: {e}")
        traceback.print_exc()
        await interaction.followup.send(f"❌ Ocurrió un error al recuperar tu historial: {e}", ephemeral=True)


# ============ COMANDO SUPER ADMIN: LIMPIAR GRUPOS ============
@bot.tree.command(name="limpiar_grupos", description="🧹 Elimina grupos viejos y deja solo los últimos N (Super Admin)")
@app_commands.describe(cantidad="Cantidad de grupos a conservar (ej: 2)")
async def limpiar_grupos(interaction: discord.Interaction, cantidad: int = 2):
    if not es_super_admin(interaction):
        await interaction.response.send_message("❌ Solo Super Admin puede usar este comando.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    categoria = interaction.guild.get_channel(CATEGORIA_ID)
    if not categoria:
        await interaction.followup.send("❌ No se encontró la categoría de grupos.", ephemeral=True)
        return
    canales = categoria.channels
    if not canales:
        await interaction.followup.send("📭 No hay grupos en la categoría.", ephemeral=True)
        return
    grupos_dict = {}
    for canal in canales:
        if canal.name.startswith("panel-") or canal.name.startswith("grupo-"):
            numero = canal.name.split("-")[-1]
            if numero not in grupos_dict:
                grupos_dict[numero] = {"panel": None, "grupo": None}
            if canal.name.startswith("panel-"):
                grupos_dict[numero]["panel"] = canal
            else:
                grupos_dict[numero]["grupo"] = canal
    numeros_ordenados = sorted(grupos_dict.keys(), key=lambda x: int(x), reverse=True)
    eliminar = numeros_ordenados[cantidad:]
    if not eliminar:
        await interaction.followup.send(f"✅ Ya solo hay {len(numeros_ordenados)} grupos. No es necesario limpiar.", ephemeral=True)
        return
    contador_eliminados = 0
    for numero in eliminar:
        panel = grupos_dict[numero]["panel"]
        grupo = grupos_dict[numero]["grupo"]
        if panel:
            try: await panel.delete()
            except: pass
        if grupo:
            try: await grupo.delete()
            except: pass
        contador_eliminados += 1
        await asyncio.sleep(0.5)
    await interaction.followup.send(
        f"🧹 **Limpieza completada.**\n✅ Se conservaron los últimos **{cantidad}** grupos.\n❌ Se eliminaron **{contador_eliminados}** grupos antiguos.",
        ephemeral=True
    )


# ============ IMPORTAR ARCHIVO DE UTILIDADES ============
import utilidades


@bot.event
async def on_ready():
    print(f'✅ {bot.user} esta listo!')
    print('🎮 Sistema LFG WoW - Firebase No Bloqueante')
    print('📋 Comandos: /pedido /cambiarol /ban /unban /mute /unmute /check /logs /limpiar_grupos /mis_pedidos')

bot.run(os.getenv('DISCORD_TOKEN'))