from flask import request
from flask_socketio import join_room, leave_room, emit, close_room
from flask_login import current_user
from .__init__ import socketio
from .models import Room, db
import random
import string
from collections import Counter # <-- Importación necesaria para la votación

# El comentario con la estructura deseada:
"""
# Estructura de active_rooms para el estado de la partida:
{
    'ROOM_CODE': {
        'host_sid': 'socket_id_host',
        'players': { # Diccionario de jugadores por nombre de usuario
            'user1': {'sid': 'socket_id', 'role': 'TRIPULANTE', 'tasks_done': 0},
            # ...
        },
        'status': 'LOBBY' / 'IN_GAME' / 'VOTING' / 'FINISHED',
        'total_tasks': 5, 
        'tasks_completed': 0,
        'meeting_caller': None, 
        'votes': {} 
    }
}
"""

# Diccionario para mantener el estado en memoria (Inicialmente vacío)
active_rooms = {} 

@socketio.on('connect')
def handle_connect():
    """Maneja la conexión inicial de un cliente."""
    if not current_user.is_authenticated:
        return False

@socketio.on('join')
def handle_join(data):
    """Maneja cuando un usuario intenta unirse a una sala (LOBBY)."""
    room_code = data.get('room_code').upper()
    user_data = {'username': current_user.username, 'sid': request.sid}
    
    room = Room.query.filter_by(room_code=room_code).first()

    if not room or room.estado != 'LOBBY':
        emit('error', {'message': 'Sala no encontrada o la partida ya inició'}, room=request.sid)
        return

    # Si la sala no existe en active_rooms, la inicializamos en el formato de Lobby simple
    if room_code not in active_rooms:
        active_rooms[room_code] = []

    # 1. Verificar si la sala está llena 
    if len(active_rooms[room_code]) >= room.max_jugadores:
        emit('error', {'message': 'La sala está llena.'}, room=request.sid)
        return

    # 2. REVISIÓN: AGREGAR AL USUARIO A LA LISTA O ACTUALIZAR SU SID
    player_exists = False
    for player in active_rooms[room_code]:
        if player['username'] == current_user.username:
            # CLAVE: Si ya existe, actualiza el SID (por si recargó)
            player['sid'] = request.sid
            player_exists = True
            break
            
    if not player_exists:
        # Si es un jugador completamente nuevo, lo añadimos
        active_rooms[room_code].append(user_data)
        
    # CLAVE: join_room DEBE EJECUTARSE SIEMPRE
    join_room(room_code)
    
    # 3. Notificar a todos con DOBLE EMISIÓN
    player_list = [p['username'] for p in active_rooms[room_code]]
    
    # A. Enviar a todos los suscriptores (Notifica a los que ya estaban)
    emit('player_list_update', {'players': player_list}, room=room_code)

    # B. NECESARIO: Enviar explícitamente al socket que acaba de unirse o recargar
    emit('player_list_update', {'players': player_list}, room=request.sid)


@socketio.on('disconnect')
def handle_disconnect():
    username = current_user.username
    
    # Recorrer TODAS las salas para encontrar dónde estaba el jugador
    for code, state in active_rooms.items():
        # Lógica para salas en estado de LOBBY (lista) - ESTE BLOQUE ESTÁ BIEN
        if isinstance(state, list):
            updated_players = [p for p in state if p['sid'] != request.sid]
            
            if len(updated_players) < len(state): 
                active_rooms[code] = updated_players
                player_list = [p['username'] for p in active_rooms[code]]
                emit('player_list_update', {'players': player_list}, room=code)

        # Lógica para salas en estado de JUEGO (diccionario complejo)
        elif isinstance(state, dict) and 'players' in state:
            # **CLAVE:** Buscar al jugador a eliminar por su SID de la conexión que cerró.
            player_to_remove = None
            for uname, pdata in state['players'].items():
                if pdata['sid'] == request.sid: # ¡Buscar por el SID que se desconecta!
                    player_to_remove = uname
                    break
            
            if player_to_remove:
                # El jugador se elimina del estado activo del juego.
                del state['players'][player_to_remove] 

                player_list = list(state['players'].keys())
                emit('player_list_update', {'players': player_list}, room=code)


@socketio.on('start_game_request')
def handle_start_game(data):
    """Maneja la solicitud del Host para iniciar la partida."""
    room_code = data.get('room_code').upper()
    room = Room.query.filter_by(room_code=room_code).first()

    # 1. Validaciones
    if not room or room.host_id != current_user.id:
        emit('error', {'message': 'Solo el anfitrión puede iniciar la partida.'}, room=request.sid)
        return

    players_list_lobby = active_rooms.get(room_code)
    if not players_list_lobby or len(players_list_lobby) < 3:
        emit('error', {'message': 'Necesitas al menos 3 jugadores para iniciar.'}, room=request.sid)
        return

    # 2. Asignación de Roles e Inicialización del ESTADO COMPLEJO
    
    # Jugadores y sus SIDs
    player_usernames = [p['username'] for p in players_list_lobby]
    player_sids = {p['username']: p['sid'] for p in players_list_lobby}
    num_impostores = room.num_impostores
    
    impostor_usernames = random.sample(player_usernames, num_impostores)
    
    # 3. Inicializar el estado complejo de la sala
    new_room_state = {
        'host_sid': player_sids[current_user.username],
        'players': {},
        'status': 'IN_GAME',
        'total_tasks': len(player_usernames) - num_impostores, # Tareas totales igual a Tripulantes
        'tasks_completed': 0,
        'meeting_caller': None,
        'votes': {}
    }

    for username in player_usernames:
        role = 'IMPOSTOR' if username in impostor_usernames else 'TRIPULANTE'
        new_room_state['players'][username] = {
            'sid': player_sids[username],
            'role': role,
            'tasks_done': 0 if role == 'TRIPULANTE' else -1 # -1 para impostores
        }
        
    # Reemplazar la lista simple de lobby con el estado complejo
    active_rooms[room_code] = new_room_state
    
    # 4. Actualizar estado de la sala en la BD
    room.estado = 'IN_GAME'
    db.session.commit()

    # 5. Notificar a cada jugador su rol y a la sala la redirección
    
    # a. Mensaje de redirección a todos
    emit('game_start', {'url': f'/game/{room_code}'}, room=room_code)
    
    # b. Enviar rol a cada jugador
    for username, player_data in new_room_state['players'].items():
        role = player_data['role']
        pista = room.pista_impostores if role == 'IMPOSTOR' and room.tiene_pista else None
        
        emit('role_assignment', {
            'role': role,
            'word': room.palabra_clave,
            'impostor_hint': pista
        }, room=player_data['sid'])


@socketio.on('join_game')
def handle_join_game(data):
    """Maneja cuando un jugador se une al canal de juego y necesita su rol."""
    room_code = data.get('room_code').upper()
    username = current_user.username
    room_state = active_rooms.get(room_code)
    
    if not room_state or room_state.get('status') != 'IN_GAME':
        return 

    player_data = room_state['players'].get(username)
    room = Room.query.filter_by(room_code=room_code).first()

    if player_data and room:
        # 1. Actualizar SID por si el jugador recargó
        player_data['sid'] = request.sid
        join_room(room_code)
        
        # 2. Re-emitir el rol y la palabra
        role = player_data['role']
        pista = room.pista_impostores if role == 'IMPOSTOR' and room.tiene_pista else None
        
        emit('role_assignment', {
            'role': role,
            'word': room.palabra_clave,
            'impostor_hint': pista
        }, room=request.sid)

        # 3. Enviar progreso de tareas a la nueva conexión
        emit('task_update', {
            'completed': room_state['tasks_completed'],
            'total': room_state['total_tasks']
        }, room=request.sid)

        # 4. Si hay una votación activa, notificar para mostrar la UI
        if room_state['status'] == 'VOTING':
             player_list = list(room_state['players'].keys())
             emit('start_meeting', {
                 'caller': room_state['meeting_caller'], 
                 'players': player_list 
             }, room=request.sid)


# --- FUNCIÓN DE FINAL DE JUEGO ---
def handle_game_end(room_code, winner):
    """Maneja el final del juego y disuelve la sala."""
    room_state = active_rooms.pop(room_code, None)
    
    if room_state:
        room_db = Room.query.filter_by(room_code=room_code).first()
        if room_db:
            room_db.estado = 'FINISHED'
            db.session.commit()
            
        emit('game_end', {'winner': winner, 'message': f'¡El equipo {winner} ha ganado!'}, room=room_code)
        close_room(room_code)


# --- LÓGICA DE VICTORIA/DERROTA (Central) ---
def check_game_end(room_code):
    """Verifica si alguna condición de victoria/derrota se cumple."""
    room_state = active_rooms[room_code]
    
    tripulantes = [p for p in room_state['players'].values() if p['role'] == 'TRIPULANTE']
    impostores = [p for p in room_state['players'].values() if p['role'] == 'IMPOSTOR']
    
    num_tripulantes = len(tripulantes)
    num_impostores = len(impostores)

    # 1. Victoria por Tareas (Chequeado en handle_task_complete, pero se mantiene aquí la estructura)
    # if room_state['tasks_completed'] >= room_state['total_tasks']:
    #     handle_game_end(room_code, winner='TRIPULANTES')
    #     return True

    # 2. Victoria del Impostor (Número de tripulantes <= número de impostores)
    if num_tripulantes <= num_impostores:
        handle_game_end(room_code, winner='IMPOSTORES')
        return True
    
    # 3. Victoria del Tripulante (Todos los impostores han sido expulsados)
    if num_impostores == 0:
        handle_game_end(room_code, winner='TRIPULANTES')
        return True
        
    return False


# --- EVENTO DE TAREA COMPLETADA ---
@socketio.on('task_complete')
def handle_task_complete(data):
    """Maneja cuando un tripulante digita la palabra correctamente."""
    room_code = data.get('room_code').upper()
    username = current_user.username
    room_state = active_rooms.get(room_code)

    if not room_state or room_state['status'] != 'IN_GAME':
        return

    player_state = room_state['players'].get(username)

    if not player_state or player_state['role'] != 'TRIPULANTE':
        return

    if player_state['tasks_done'] < 1: # Solo permitimos que un tripulante complete UNA tarea
        player_state['tasks_done'] += 1
        room_state['tasks_completed'] += 1

        emit('task_update', {
            'username': username,
            'completed': room_state['tasks_completed'],
            'total': room_state['total_tasks']
        }, room=room_code)

        if room_state['tasks_completed'] >= room_state['total_tasks']:
            handle_game_end(room_code, winner='TRIPULANTES')


# --- EVENTO DE REPORTE (INICIO DE VOTACIÓN) ---
@socketio.on('report_meeting')
def handle_report_meeting(data):
    """Maneja el inicio de una reunión/fase de votación."""
    room_code = data.get('room_code').upper()
    room_state = active_rooms.get(room_code)

    if not room_state or room_state['status'] != 'IN_GAME':
        return

    room_state['status'] = 'VOTING'
    room_state['meeting_caller'] = current_user.username
    room_state['votes'] = {} 
    
    # Enviar la lista de jugadores activos para que el cliente muestre la UI de votación
    player_list = list(room_state['players'].keys())

    emit('start_meeting', {
        'caller': current_user.username,
        'message': f'{current_user.username} ha convocado una reunión.',
        'players': player_list # Lista de jugadores para votar
    }, room=room_code)


# --- EVENTO DE VOTACIÓN ---
@socketio.on('submit_vote')
def handle_submit_vote(data):
    """Maneja el voto de un jugador."""
    room_code = data.get('room_code').upper()
    target_username = data.get('target') 
    voter_username = current_user.username
    room_state = active_rooms.get(room_code)

    if not room_state or room_state['status'] != 'VOTING':
        return

    # 1. Registrar el voto
    room_state['votes'][voter_username] = target_username
    
    emit('vote_received', {'target': target_username}, room=request.sid)

    # 2. Verificar si todos los jugadores activos han votado
    num_active_players = len(room_state['players'])
    num_votes = len(room_state['votes'])

    if num_votes >= num_active_players:
        handle_voting_resolution(room_code)


# --- RESOLUCIÓN DE LA VOTACIÓN ---
def handle_voting_resolution(room_code):
    """Calcula y aplica el resultado de la votación."""
    room_state = active_rooms[room_code]
    votes_count = Counter(room_state['votes'].values())
    
    # 1. Determinar el expulsado (el más votado, excluyendo 'SKIP')
    # Eliminamos 'SKIP' del conteo para determinar la mayoría si aplica
    if 'SKIP' in votes_count:
        del votes_count['SKIP']
        
    most_voted, max_votes = votes_count.most_common(1)[0] if votes_count else ('SKIP', 0)
    
    num_players_voted = len(room_state['players']) # Total de jugadores que DEBERÍAN votar

    expulsed_player = None
    # Mayoría simple (más de la mitad de los jugadores activos)
    if max_votes > num_players_voted / 2: 
        expulsed_player = most_voted
    
    # 2. Notificar el resultado
    emit('meeting_results', {
        'expulsed': expulsed_player,
        'votes_summary': dict(votes_count),
        'message': f'¡{expulsed_player} ha sido expulsado!' if expulsed_player else 'Nadie fue expulsado por falta de mayoría.'
    }, room=room_code)

    # 3. Aplicar expulsión y verificar victoria
    if expulsed_player and expulsed_player != 'SKIP':
        if expulsed_player in room_state['players']:
            del room_state['players'][expulsed_player]
        
        # Después de la expulsión, chequear si el juego terminó
        if check_game_end(room_code):
            return

    # 4. Volver al juego
    room_state['status'] = 'IN_GAME'
    room_state['meeting_caller'] = None
    room_state['votes'] = {}