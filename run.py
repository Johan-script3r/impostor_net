from app.__init__ import create_app, socketio

app = create_app()

if __name__ == '__main__':
    # Usar debug=True solo en desarrollo
    app.run(debug=True, host='0.0.0.0', port=5000)