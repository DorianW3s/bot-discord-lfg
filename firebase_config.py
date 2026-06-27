import firebase_admin
from firebase_admin import credentials, firestore
import os

class FirebaseDB:
    def __init__(self):
        # Prefijo FIJO para el bot de Discord
        self.PREFIJO = "dsc_"
        
        # Inicializar Firebase solo una vez
        if not firebase_admin._apps:
            cred = credentials.Certificate('serviceAccountKey.json')
            firebase_admin.initialize_app(cred)
        
        self.db = firestore.client()
        
        # Colecciones con prefijo dsc_ (NO se mezclaran con tu app)
        self.pedidos_ref = self.db.collection(f'{self.PREFIJO}pedidos')
        self.metodos_pago_ref = self.db.collection(f'{self.PREFIJO}metodos_pago')
        self.config_ref = self.db.collection(f'{self.PREFIJO}config')
        self.staff_ref = self.db.collection(f'{self.PREFIJO}staff')
        self.logs_ref = self.db.collection(f'{self.PREFIJO}logs')
    
    # ============ PEDIDOS ============
    async def crear_pedido(self, user_id, username, producto, cantidad, metodo_pago):
        pedido_data = {
            'user_id': str(user_id),
            'username': username,
            'producto': producto,
            'cantidad': int(cantidad),
            'metodo_pago': metodo_pago,
            'estado': 'pendiente',
            'comprobante_url': None,
            'notas': None,
            'fecha_creacion': firestore.SERVER_TIMESTAMP
        }
        
        doc_ref = self.pedidos_ref.document()
        doc_ref.set(pedido_data)
        
        # Guardar log
        await self.guardar_log('pedido_creado', user_id, f"Pedido {doc_ref.id} creado")
        
        return doc_ref.id
    
    async def obtener_pedidos_usuario(self, user_id):
        pedidos = self.pedidos_ref\
            .where('user_id', '==', str(user_id))\
            .order_by('fecha_creacion', direction=firestore.Query.DESCENDING)\
            .limit(10)\
            .stream()
        
        return [{**doc.to_dict(), 'id': doc.id} for doc in pedidos]
    
    async def obtener_pedido(self, pedido_id):
        doc = self.pedidos_ref.document(pedido_id).get()
        if doc.exists:
            return {**doc.to_dict(), 'id': doc.id}
        return None
    
    async def obtener_pedidos_pendientes(self):
        pedidos = self.pedidos_ref\
            .where('estado', 'in', ['pendiente', 'verificando'])\
            .order_by('fecha_creacion')\
            .stream()
        
        return [{**doc.to_dict(), 'id': doc.id} for doc in pedidos]
    
    async def actualizar_estado_pedido(self, pedido_id, estado, notas=None):
        update_data = {
            'estado': estado,
            'fecha_actualizacion': firestore.SERVER_TIMESTAMP
        }
        if notas:
            update_data['notas'] = notas
        
        self.pedidos_ref.document(pedido_id).update(update_data)
    
    async def subir_comprobante(self, pedido_id, url):
        self.pedidos_ref.document(pedido_id).update({
            'comprobante_url': url,
            'estado': 'verificando'
        })
    
    # ============ METODOS DE PAGO ============
    async def agregar_metodo_pago(self, nombre, descripcion, datos_pago):
        self.metodos_pago_ref.document().set({
            'nombre': nombre,
            'descripcion': descripcion,
            'datos_pago': datos_pago,
            'activo': True,
            'fecha_creacion': firestore.SERVER_TIMESTAMP
        })
    
    async def obtener_metodos_pago(self):
        metodos = self.metodos_pago_ref.where('activo', '==', True).stream()
        return [{**doc.to_dict(), 'id': doc.id} for doc in metodos]
    
    async def obtener_todos_metodos_pago(self):
        metodos = self.metodos_pago_ref.stream()
        return [{**doc.to_dict(), 'id': doc.id} for doc in metodos]
    
    async def toggle_metodo_pago(self, metodo_id, activo):
        self.metodos_pago_ref.document(metodo_id).update({'activo': activo})
    
    async def eliminar_metodo_pago(self, metodo_id):
        self.metodos_pago_ref.document(metodo_id).delete()
    
    # ============ CONFIGURACION ============
    async def guardar_config(self, clave, valor):
        self.config_ref.document(clave).set({'valor': valor})
    
    async def obtener_config(self, clave):
        doc = self.config_ref.document(clave).get()
        if doc.exists:
            return doc.to_dict().get('valor')
        return None
    
    # ============ STAFF ============
    async def agregar_staff(self, user_id, username, rol="staff"):
        self.staff_ref.document(str(user_id)).set({
            'username': username,
            'rol': rol,
            'fecha_agregado': firestore.SERVER_TIMESTAMP
        })
    
    async def es_staff(self, user_id):
        doc = self.staff_ref.document(str(user_id)).get()
        return doc.exists
    
    async def obtener_staff(self):
        staff = self.staff_ref.stream()
        return [{**doc.to_dict(), 'id': doc.id} for doc in staff]
    
    async def eliminar_staff(self, user_id):
        self.staff_ref.document(str(user_id)).delete()
    
    # ============ LOGS ============
    async def guardar_log(self, accion, user_id, descripcion):
        self.logs_ref.document().set({
            'accion': accion,
            'user_id': str(user_id),
            'descripcion': descripcion,
            'fecha': firestore.SERVER_TIMESTAMP
        })
    
    async def obtener_logs(self, limite=50):
        logs = self.logs_ref\
            .order_by('fecha', direction=firestore.Query.DESCENDING)\
            .limit(limite)\
            .stream()
        
        return [{**doc.to_dict(), 'id': doc.id} for doc in logs]