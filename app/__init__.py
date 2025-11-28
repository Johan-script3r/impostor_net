# app/__init__.py

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_socketio import SocketIO # <-- NUEVA IMPORTACIÓN

# Inicializar extensiones fuera de la función
db = SQLAlchemy()
login_manager = LoginManager()
socketio = SocketIO() # <-- INICIALIZACIÓN DE SOCKETIO


def create_app():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = 'tu_clave_super_secreta_aqui'
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///site.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # Inicializar las extensiones con la app
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'main.login' 
    login_manager.login_message_category = 'error'

    # INICIALIZAR SOCKETIO CON LA APP
    socketio.init_app(app) # <-- VINCULACIÓN

    from . import models
    from .models import User
    
    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # Importar Blueprints y Rutas
    from .routes import main as main_blueprint
    app.register_blueprint(main_blueprint)
    
    # IMPORTAR Y REGISTRAR EVENTOS DE SOCKETIO
    from . import socket_events # <-- NUEVA IMPORTACIÓN DE EVENTOS

    with app.app_context():
        db.create_all()

    return app