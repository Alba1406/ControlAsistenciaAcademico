from flask import Flask, render_template, request, redirect, url_for, flash, g, send_file
import os
import sqlite3
from datetime import date
import csv
import io
import matplotlib
# Usar backend no interactivo para servidores
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from traceback import format_exc
import logging


app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'clave_secreta_asistencia')
DATABASE = os.environ.get('DATABASE_PATH', os.path.join(os.getcwd(), 'asistencia.db'))


# Configuración del logger
logging.basicConfig(filename='app.log', level=logging.ERROR)

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    with app.app_context():
        db = get_db()
        # Tabla de materias
        db.execute('''
            CREATE TABLE IF NOT EXISTS materias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                docente TEXT NOT NULL,
                grupo TEXT NOT NULL
            )
        ''')
        # Tabla de estudiantes
        db.execute('''
            CREATE TABLE IF NOT EXISTS estudiantes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                carrera TEXT NOT NULL,
                correo TEXT UNIQUE NOT NULL
            )
        ''')
        # Tabla de asistencias
        db.execute('''
            CREATE TABLE IF NOT EXISTS asistencias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                id_materia INTEGER NOT NULL,
                id_estudiante INTEGER NOT NULL,
                fecha DATE NOT NULL,
                presente BOOLEAN NOT NULL DEFAULT 1,
                FOREIGN KEY(id_materia) REFERENCES materias(id),
                FOREIGN KEY(id_estudiante) REFERENCES estudiantes(id),
                UNIQUE(id_materia, id_estudiante, fecha)
            )
        ''')
        db.commit()
        
#rutas principales
@app.route('/')
def index():
    db = get_db()
    asistencias = db.execute('''
        SELECT a.id, m.nombre AS materia, e.nombre AS estudiante, a.fecha, a.presente
        FROM asistencias a
        JOIN materias m ON a.id_materia = m.id
        JOIN estudiantes e ON a.id_estudiante = e.id
        ORDER BY a.fecha DESC, m.nombre, e.nombre
    ''').fetchall()
    return render_template('index.html', asistencias=asistencias)

#registrar asistencia
@app.route('/registrar', methods=['GET', 'POST'])
def registrar_asistencia():
    db = get_db()
    materias = db.execute('SELECT * FROM materias').fetchall()
    estudiantes = db.execute('SELECT * FROM estudiantes').fetchall()

    if request.method == 'POST':
        id_materia = request.form['materia']
        id_estudiante = request.form['estudiante']
        fecha = request.form['fecha'] or date.today().isoformat()
        presente = 1 if request.form.get('presente') == 'on' else 0

        try:
            db.execute('''
                INSERT INTO asistencias (id_materia, id_estudiante, fecha, presente)
                VALUES (?, ?, ?, ?)
            ''', (id_materia, id_estudiante, fecha, presente))
            db.commit()
            flash('Asistencia registrada correctamente.')
            return redirect(url_for('index'))
        except sqlite3.IntegrityError:
            flash('Ya se registró asistencia para este estudiante en esta materia y fecha.')

    return render_template('registrar_asistencia.html', materias=materias, estudiantes=estudiantes, hoy=date.today().isoformat())

#estadísticas de asistencia
@app.route('/estadisticas')
def estadisticas():
    db = get_db()
    # Ejemplo: asistencia por estudiante y materia
    stats = db.execute('''
        SELECT 
            e.nombre AS estudiante,
            m.nombre AS materia,
            COUNT(a.id) AS total_clases,
            SUM(a.presente) AS asistencias,
            ROUND(100.0 * SUM(a.presente) / COUNT(a.id), 2) AS porcentaje
        FROM estudiantes e
        JOIN asistencias a ON e.id = a.id_estudiante
        JOIN materias m ON a.id_materia = m.id
        GROUP BY e.id, m.id
        ORDER BY e.nombre, m.nombre
    ''').fetchall()
    return render_template('estadisticas.html', stats=stats)

#exportar datos de asistenciamj
@app.route('/exportar/csv')
def exportar_csv():
    db = get_db()
    asistencias = db.execute('''
        SELECT 
            m.nombre AS materia,
            e.nombre AS estudiante,
            a.fecha,
            CASE WHEN a.presente = 1 THEN 'Sí' ELSE 'No' END AS presente
        FROM asistencias a
        JOIN materias m ON a.id_materia = m.id
        JOIN estudiantes e ON a.id_estudiante = e.id
        ORDER BY a.fecha, m.nombre, e.nombre
    ''').fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Materia', 'Estudiante', 'Fecha', 'Presente'])
    for row in asistencias:
        writer.writerow(row)
    output.seek(0)

    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name='asistencias.csv'
    )

#exportar en pdf por materia
@app.route('/exportar/pdf/materia/<int:id_materia>')
def exportar_pdf_materia(id_materia):
    db = get_db()
    materia = db.execute('SELECT * FROM materias WHERE id = ?', (id_materia,)).fetchone()
    if not materia:
        flash('Materia no encontrada.')
        return redirect(url_for('index'))

    asistencias = db.execute('''
        SELECT e.nombre AS estudiante, a.fecha, a.presente
        FROM asistencias a
        JOIN estudiantes e ON a.id_estudiante = e.id
        WHERE a.id_materia = ?
        ORDER BY a.fecha DESC, e.nombre
    ''', (id_materia,)).fetchall()

    buffer = io.BytesIO()
    p = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter

    p.setFont("Helvetica-Bold", 14)
    p.drawString(40, height - 40, f"Asistencias - {materia['nombre']}")
    p.setFont("Helvetica", 10)
    y = height - 70
    p.drawString(40, y, "Estudiante")
    p.drawString(320, y, "Fecha")
    p.drawString(460, y, "Presente")
    y -= 18

    for row in asistencias:
        if y < 50:
            p.showPage()
            y = height - 40
            p.setFont("Helvetica", 10)
        p.drawString(40, y, row['estudiante'])
        p.drawString(320, y, str(row['fecha']))
        p.drawString(460, y, "Sí" if row['presente'] == 1 else "No")
        y -= 16

    p.save()
    buffer.seek(0)
    return send_file(buffer, mimetype='application/pdf', as_attachment=True, download_name=f'asistencias_{materia["nombre"]}.pdf')

@app.route('/estadisticas/materias.png')
def estadisticas_materias():
    db = get_db()
    try:
        data = db.execute('''
            SELECT m.nombre,
                   SUM(a.presente) AS asistencias,
                   COUNT(a.id) AS total
            FROM materias m
            LEFT JOIN asistencias a ON m.id = a.id_materia
            GROUP BY m.id
            ORDER BY m.nombre
        ''').fetchall()

        nombres = [row['nombre'] for row in data]
        porcentajes = []
        for row in data:
            total = row['total'] or 0
            asist = row['asistencias'] or 0
            pct = (asist / total * 100) if total > 0 else 0
            porcentajes.append(pct)

        # Si no hay materias, dibujar imagen informativa
        if not nombres:
            plt.figure(figsize=(6,2))
            plt.text(0.5, 0.5, 'No hay datos', ha='center', va='center', fontsize=14)
            plt.axis('off')
        else:
            plt.figure(figsize=(8, 4))
            bars = plt.bar(nombres, porcentajes, color='tab:blue')
            plt.ylim(0, 100)
            plt.ylabel('Porcentaje de asistencia')
            plt.title('Asistencia por materia')
            plt.xticks(rotation=45, ha='right')
            for bar, pct in zip(bars, porcentajes):
                plt.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1, f'{pct:.1f}%', ha='center', va='bottom', fontsize=9)
            plt.tight_layout()

        buf = io.BytesIO()
        plt.savefig(buf, format='png', dpi=150)
        plt.close()
        buf.seek(0)
        return send_file(buf, mimetype='image/png', as_attachment=False)
    except Exception as e:
        # Registrar error en logs para depuración
        logging.error("Error generando gráfica: %s\n%s", e, format_exc())
        # Fallback: imagen simple informativa
        plt.figure(figsize=(6,2))
        plt.text(0.5, 0.5, 'Error al generar gráfica', ha='center', va='center', fontsize=12, color='red')
        plt.axis('off')
        buf = io.BytesIO()
        plt.savefig(buf, format='png', dpi=150)
        plt.close()
        buf.seek(0)
        return send_file(buf, mimetype='image/png', as_attachment=False)

@app.route('/materias')
def listar_materias():
    db = get_db()
    materias = db.execute('SELECT * FROM materias ORDER BY nombre').fetchall()
    return render_template('materias.html', materias=materias)

@app.errorhandler(500)
def internal_error(e):
    logging.error("Error 500: %s\n%s", e, format_exc())
    return "Error interno del servidor. Revisa logs (app.log) para más detalles.", 500


if __name__ == '__main__':
    init_db()
    
    with app.app_context():
        db = get_db()
        if not db.execute('SELECT 1 FROM materias LIMIT 1').fetchone():
            db.executemany('INSERT INTO materias (nombre, docente, grupo) VALUES (?, ?, ?)',
                           [('Fisica 1', 'ing. López', '1TB'),
                            ('Calculo 1', 'ing. Mamani', '1TB'),
                            ('Introduccion a la Programacion', 'ing. Calle', '1TB'),
                            ('Historia Andina', 'Ing. Yujra', '1TB'),
                            ('Quimica', 'Ing. Martinez', '1TB'),
                            ('Algebra 1', 'Ing. Yujra', '1TB'),
                            ('Física 2', 'Ing. Torres', '2TA'),
                            ('Cálculo 2', 'Ing. Flores', '2TA'),
                            ('Programacion 1', 'Ing. Calle', '2TA'),
                            ('Sistemas Contables', 'Ing. Mamani', '2TA'),
                            ('Ingles Tecnico 1', 'Ing. Martinez', '2TA'),
                            ('Álgebra 2', 'Ing. Yujra', '2TA')])
        if not db.execute('SELECT 1 FROM estudiantes LIMIT 1').fetchone():
            db.executemany('INSERT INTO estudiantes (nombre, carrera, correo) VALUES (?, ?, ?)',
                           [('Ana Pérez', 'Ingeniería de Sistemas', 'ana@upea.bo'),
                            ('Juan Rodríguez', 'Ingeniería de Sistemas', 'juan@upea.bo'),
                            ('María López', 'Ingeniería de Sistemas', 'maria@upea.bo'),
                            ('Carlos Sánchez', 'Ingeniería de Sistemas', 'carlos@upea.bo'),
                            ('Luis Gómez', 'Ingeniería de Sistemas', 'luis@upea.bo')])
        db.commit()

    # Entorno para despliegue
    port = int(os.environ.get('PORT', 5000))
    host = os.environ.get('HOST', '0.0.0.0')
    debug = os.environ.get('FLASK_DEBUG', '0') == '1'
    app.run(host=host, port=port, debug=debug)
