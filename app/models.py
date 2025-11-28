from .__init__ import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

# --- MODELO DE USUARIO ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    
    # Relación con las salas creadas por el usuario
    rooms = db.relationship('Room', backref='host', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username}>'

# --- MODELO DE SALA ---
class Room(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_code = db.Column(db.String(6), unique=True, nullable=False) # Código para unirse (ej: ABC123)
    
    # Configuración del juego
    max_jugadores = db.Column(db.Integer, default=10)
    num_impostores = db.Column(db.Integer, default=1)
    palabra_clave = db.Column(db.String(255), nullable=False)
    tiene_pista = db.Column(db.Boolean, default=False)
    pista_impostores = db.Column(db.String(255), nullable=True)
    
    # Estado y Host
    estado = db.Column(db.String(50), default='LOBBY') # LOBBY, IN_GAME, FINISHED
    host_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    def __repr__(self):
        return f'<Room {self.room_code}>'