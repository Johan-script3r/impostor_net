from flask import Blueprint, render_template, redirect, url_for, request, flash
from flask_login import login_user, logout_user, login_required, current_user
from .models import User, Room, db
from werkzeug.security import generate_password_hash
import random
import string

# Definir el Blueprint para organizar las rutas
main = Blueprint('main', __name__)

# --- RUTAS DE ACCESO ---

@main.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    return render_template('index.html') # Muestra Login/Register si no está logeado

@main.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
        
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('main.dashboard'))
        else:
            flash('Usuario o contraseña incorrectos.')

    return render_template('login.html')

@main.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
        
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        user = User.query.filter_by(username=username).first()
        if user:
            flash('El nombre de usuario ya existe.')
            return redirect(url_for('main.register'))

        new_user = User(username=username)
        new_user.set_password(password)
        
        db.session.add(new_user)
        db.session.commit()
        
        flash('Registro exitoso. ¡Puedes iniciar sesión!')
        return redirect(url_for('main.login'))

    return render_template('register.html')

@main.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('main.index'))

# --- RUTAS PRINCIPALES DEL JUEGO ---

@main.route('/dashboard')
@login_required
def dashboard():
    # Después de logearse: ofrece Crear o Unirse
    return render_template('dashboard.html', username=current_user.username)

@main.route('/create', methods=['GET', 'POST'])
@login_required
def create_room():
    if request.method == 'POST':
        # Captura de datos del formulario de configuración
        max_jugadores = int(request.form.get('max_jugadores'))
        num_impostores = int(request.form.get('num_impostores'))
        palabra_clave = request.form.get('palabra_clave')
        tiene_pista = 'tiene_pista' in request.form
        pista_impostores = request.form.get('pista_impostores') if tiene_pista else None
        
        # Validación básica
        if not (3 <= max_jugadores <= 15) or not (1 <= num_impostores <= 4) or num_impostores >= max_jugadores:
            flash("Configuración de jugadores/impostores inválida.")
            return redirect(url_for('main.create_room'))

        # Generar código de sala único
        code_chars = string.ascii_uppercase + string.digits
        room_code = ''.join(random.choice(code_chars) for i in range(6))
        
        # Crear la sala en la BD
        new_room = Room(
            room_code=room_code,
            host_id=current_user.id,
            max_jugadores=max_jugadores,
            num_impostores=num_impostores,
            palabra_clave=palabra_clave,
            tiene_pista=tiene_pista,
            pista_impostores=pista_impostores
        )
        db.session.add(new_room)
        db.session.commit()
        
        flash(f'Sala creada con éxito. Código: {room_code}')
        return redirect(url_for('main.lobby', room_code=room_code)) # Ir al Lobby

    return render_template('create_room.html')

@main.route('/join', methods=['GET', 'POST'])
@login_required
def join_room():
    if request.method == 'POST':
        room_code = request.form.get('room_code').upper()
        room = Room.query.filter_by(room_code=room_code).first()

        if room and room.estado == 'LOBBY':
            # **NOTA IMPORTANTE:** Aquí es donde necesitarás la lógica de SocketIO para
            # verificar cuántos jugadores hay ya y si la sala está llena.
            # Por ahora, solo redirigimos:
            return redirect(url_for('main.lobby', room_code=room_code))
        else:
            flash('Código de sala inválido o la partida ya ha iniciado.')

    return render_template('join_room.html')

@main.route('/lobby/<room_code>')
@login_required
def lobby(room_code):
    room = Room.query.filter_by(room_code=room_code).first()

    # Si la sala no se encuentra (Poco probable después de crearla, pero necesario)
    if not room:
        flash('La sala no existe o el código es incorrecto.', 'error')
        return redirect(url_for('main.dashboard')) # <--- Necesita un return

    # Si la partida ya inició (Esto asegura que la función siempre retorne algo)
    if room.estado == 'IN_GAME':
        return redirect(url_for('main.game', room_code=room_code))

    is_host = room.host_id == current_user.id
    
    # El caso de éxito, siempre devuelve algo
    return render_template('lobby.html', room=room, is_host=is_host)
    
@main.route('/game/<room_code>')
@login_required
def game(room_code):
    """Muestra la interfaz del juego."""
    room = Room.query.filter_by(room_code=room_code).first()

    if not room:
        flash('Sala no encontrada.', 'error')
        return redirect(url_for('main.dashboard'))
    
    if room.estado != 'IN_GAME':
        flash('La partida aún no ha comenzado.', 'error')
        return redirect(url_for('main.lobby', room_code=room_code))

    # **NOTA IMPORTANTE:**
    # La información específica del juego (rol, estado de la tarea) NO está en la BD
    # para el usuario. Esa información se enviará *por SocketIO* cuando cargue
    # el template y el cliente se una al canal de juego.

    return render_template('game.html', room=room, username=current_user.username)