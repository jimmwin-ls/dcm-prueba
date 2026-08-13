import os
import boto3
import psycopg2
from flask import Flask, request, jsonify
from flask_cors import CORS  # Para el bonus del frontend
from werkzeug.utils import secure_filename
import uuid
from datetime import datetime

app = Flask(__name__)
CORS(app)  # Habilita CORS para el frontend

# --- CONFIGURACIÓN DESDE VARIABLES DE ENTORNO ---
S3_BUCKET = os.environ.get('S3_BUCKET', 'dcm602-docs-tu-nombre')
REGION = os.environ.get('AWS_REGION', 'us-east-1')

# Credenciales de RDS desde variables de entorno
DB_HOST = os.environ.get('DB_HOST')
DB_NAME = os.environ.get('DB_NAME', 'documentos_db')
DB_USER = os.environ.get('DB_USER', 'admin')
DB_PASS = os.environ.get('DB_PASS')

# --- CONEXIÓN A RDS ---
def get_db_connection():
    return psycopg2.connect(
        host=DB_HOST,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASS
    )

# --- CREAR TABLA ---
def init_db():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('''
            CREATE TABLE IF NOT EXISTS documentos (
                id UUID PRIMARY KEY,
                folio TEXT,
                nombre TEXT,
                tipo TEXT,
                fecha TEXT,
                estado TEXT,
                s3_key TEXT
            )
        ''')
        conn.commit()
        cur.close()
        conn.close()
        print("✅ Base de datos inicializada correctamente")
    except Exception as e:
        print(f"❌ Error al inicializar la base de datos: {e}")

init_db()

# --- CLIENTE S3 (usa el rol IAM automáticamente) ---
s3 = boto3.client('s3', region_name=REGION)

# --- RUTAS DE LA API ---

@app.route('/documentos', methods=['POST'])
def crear_documento():
    data = request.get_json()
    doc_id = str(uuid.uuid4())
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO documentos (id, folio, nombre, tipo, fecha, estado, s3_key)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        ''', (doc_id, data.get('folio'), data.get('nombre'), data.get('tipo'),
              datetime.now().isoformat(), data.get('estado', 'pendiente'), None))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"id": doc_id, "mensaje": "Documento creado"}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/documentos/<doc_id>/subir', methods=['POST'])
def subir_archivo(doc_id):
    if 'file' not in request.files:
        return jsonify({"error": "No se envió archivo"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "Archivo vacío"}), 400

    try:
        filename = secure_filename(file.filename)
        s3_key = f"{doc_id}/{filename}"
        s3.upload_fileobj(file, S3_BUCKET, s3_key)

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('UPDATE documentos SET s3_key = %s WHERE id = %s', (s3_key, doc_id))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"mensaje": "Archivo subido", "s3_key": s3_key}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/documentos/<doc_id>', methods=['GET'])
def listar_un_documento(doc_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT id, folio, nombre, tipo, fecha, estado, s3_key FROM documentos WHERE id = %s', (doc_id,))
        row = cur.fetchone()
        cur.close()
        conn.close()
        if not row:
            return jsonify({"error": "No encontrado"}), 404
        return jsonify({
            "id": row[0],
            "folio": row[1],
            "nombre": row[2],
            "tipo": row[3],
            "fecha": row[4],
            "estado": row[5],
            "s3_key": row[6]
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/documentos', methods=['GET'])
def listar_todos():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT id, folio, nombre, tipo, fecha, estado, s3_key FROM documentos')
        rows = cur.fetchall()
        cur.close()
        conn.close()
        docs = [{"id": r[0], "folio": r[1], "nombre": r[2], "tipo": r[3],
                 "fecha": r[4], "estado": r[5], "s3_key": r[6]} for r in rows]
        return jsonify(docs)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/documentos/<doc_id>', methods=['PUT'])
def editar_documento(doc_id):
    data = request.get_json()
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('''
            UPDATE documentos
            SET folio = %s, nombre = %s, tipo = %s, estado = %s
            WHERE id = %s
        ''', (data.get('folio'), data.get('nombre'), data.get('tipo'), data.get('estado'), doc_id))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"mensaje": "Actualizado"}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/documentos/<doc_id>', methods=['DELETE'])
def borrar_documento(doc_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT s3_key FROM documentos WHERE id = %s', (doc_id,))
        row = cur.fetchone()
        if not row:
            cur.close()
            conn.close()
            return jsonify({"error": "No encontrado"}), 404
        s3_key = row[0]
        if s3_key:
            s3.delete_object(Bucket=S3_BUCKET, Key=s3_key)
        cur.execute('DELETE FROM documentos WHERE id = %s', (doc_id,))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"mensaje": "Eliminado"}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)