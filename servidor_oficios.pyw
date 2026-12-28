import http.server
import socketserver
import sqlite3
import json
import os
import base64
import shutil
import sys
from datetime import datetime

os.chdir(os.path.dirname(os.path.abspath(__file__)))
def _obter_porta(padrao):
    for i, arg in enumerate(sys.argv[1:], start=1):
        if arg == "--porta" and i + 1 < len(sys.argv):
            try:
                return int(sys.argv[i + 1])
            except Exception:
                pass
        elif arg.isdigit():
            return int(arg)
    env_p = os.environ.get("ESCRIBA_PORTA", "").strip()
    if env_p.isdigit():
        return int(env_p)
    return padrao

PORTA = _obter_porta(8086)
def _pasta_gravavel(pasta):
    try:
        teste = os.path.join(pasta, f".escriba_write_test_{os.getpid()}")
        with open(teste, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(teste)
        return True
    except Exception:
        return False


def _resolver_db_file(nome_db, nome_legado=None):
    pasta_app = os.getcwd()
    escolhido = nome_db
    if nome_legado and not os.path.exists(os.path.join(pasta_app, nome_db)) and os.path.exists(os.path.join(pasta_app, nome_legado)):
        escolhido = nome_legado
    if _pasta_gravavel(pasta_app):
        return escolhido
    data_dir = os.environ.get("ESCRIBA_DATA_DIR", "").strip()
    if not data_dir:
        base_local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        data_dir = os.path.join(base_local, "ESCRIBA_HUB", "dados", os.path.basename(pasta_app))
    os.makedirs(data_dir, exist_ok=True)
    dest_db = os.path.join(data_dir, escolhido)
    origem_db = os.path.join(pasta_app, escolhido)
    if not os.path.exists(dest_db) and os.path.exists(origem_db):
        try:
            import shutil
            shutil.copy2(origem_db, dest_db)
        except Exception:
            pass
    return dest_db

DB_FILE = _resolver_db_file("livro_oficios_dpsjn.db")


def init_db():
    conn = sqlite3.connect(DB_FILE, timeout=15.0)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS oficios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        numero INTEGER,
        ano INTEGER,
        data_oficio TEXT,
        destinatario TEXT,
        remetente TEXT,
        assunto TEXT,
        tipo_proc TEXT,
        num_proc TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS config (
        chave TEXT PRIMARY KEY,
        valor TEXT
    )""")
    conn.commit()
    conn.close()


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        rota = self.path.split("?", 1)[0]
        if rota == "/" or rota == "":
            self.path = "/interface_oficios.html"
            return super().do_GET()
        elif self.path.startswith("/api/dados"):
            conn = sqlite3.connect(DB_FILE, timeout=15.0)
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("SELECT * FROM oficios ORDER BY ano DESC, numero DESC")
            rows = [dict(r) for r in c.fetchall()]
            c.execute("SELECT valor FROM config WHERE chave='logo'")
            logo_row = c.fetchone()
            logo = logo_row["valor"] if logo_row else ""
            conn.close()
            self.responder_json({"oficios": rows, "logo": logo})
        else:
            return super().do_GET()

    def do_POST(self):
        rota = self.path.split("?", 1)[0]
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode("utf-8"))

        if rota == "/api/novo":
            ano_atual = datetime.now().year
            conn = sqlite3.connect(DB_FILE, timeout=15.0)
            c = conn.cursor()
            c.execute("SELECT MAX(numero) FROM oficios WHERE ano = ?", (ano_atual,))
            ultimo = c.fetchone()[0]
            proximo_num = (ultimo + 1) if (ultimo and ultimo >= 1000) else 1000
            c.execute(
                """INSERT INTO oficios
                (numero, ano, data_oficio, destinatario, remetente, assunto, tipo_proc, num_proc)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    proximo_num,
                    ano_atual,
                    body["data_oficio"],
                    body["destinatario"],
                    body["remetente"],
                    body["assunto"],
                    body["tipo_proc"],
                    body["num_proc"],
                ),
            )
            novo_id = c.lastrowid
            conn.commit()
            conn.close()
            self.responder_json({"status": "ok", "id": novo_id, "numero": proximo_num, "ano": ano_atual})

        elif rota == "/api/editar":
            conn = sqlite3.connect(DB_FILE, timeout=15.0)
            c = conn.cursor()
            if body.get("id"):
                c.execute(
                    """UPDATE oficios SET
                    data_oficio=?, destinatario=?, remetente=?, assunto=?, tipo_proc=?, num_proc=?
                    WHERE id=?""",
                    (
                        body["data_oficio"],
                        body["destinatario"],
                        body["remetente"],
                        body["assunto"],
                        body["tipo_proc"],
                        body["num_proc"],
                        body["id"],
                    ),
                )
            elif body.get("numero") and body.get("ano"):
                c.execute(
                    """UPDATE oficios SET
                    data_oficio=?, destinatario=?, remetente=?, assunto=?, tipo_proc=?, num_proc=?
                    WHERE numero=? AND ano=?""",
                    (
                        body["data_oficio"],
                        body["destinatario"],
                        body["remetente"],
                        body["assunto"],
                        body["tipo_proc"],
                        body["num_proc"],
                        int(body["numero"]),
                        int(body["ano"]),
                    ),
                )
            conn.commit()
            conn.close()
            self.responder_json({"status": "ok"})

        elif rota == "/api/importar_db":
            try:
                b64 = body.get("db_base64", "")
                if "," in b64:
                    b64 = b64.split(",", 1)[1]
                raw = base64.b64decode(b64)
                if not raw.startswith(b"SQLite format 3\x00"):
                    self.responder_json({"status": "erro", "mensagem": "O arquivo selecionado não é um banco SQLite (.db) válido."})
                    return
                tmp_path = DB_FILE + f".tmp_{os.getpid()}"
                with open(tmp_path, "wb") as f:
                    f.write(raw)
                chk_conn = sqlite3.connect(tmp_path, timeout=10.0)
                chk_res = chk_conn.execute("PRAGMA quick_check").fetchone()
                chk_conn.close()
                if not chk_res or str(chk_res[0]).lower() != "ok":
                    try: os.remove(tmp_path)
                    except Exception: pass
                    self.responder_json({"status": "erro", "mensagem": "Banco SQLite corrompido ou inválido."})
                    return
                if os.path.exists(DB_FILE):
                    bak_path = DB_FILE + f".bak_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                    try: shutil.copy2(DB_FILE, bak_path)
                    except Exception: pass
                shutil.copy2(tmp_path, DB_FILE)
                try: os.remove(tmp_path)
                except Exception: pass
                init_db()
                self.responder_json({"status": "ok", "destino": DB_FILE})
            except Exception as e:
                self.responder_json({"status": "erro", "mensagem": str(e)})
            return

        elif rota == "/api/excluir":
            conn = sqlite3.connect(DB_FILE, timeout=15.0)
            c = conn.cursor()
            c.execute("DELETE FROM oficios WHERE id=?", (body["id"],))
            conn.commit()
            conn.close()
            self.responder_json({"status": "ok"})

        elif rota == "/api/logo":
            conn = sqlite3.connect(DB_FILE, timeout=15.0)
            c = conn.cursor()
            c.execute(
                "INSERT OR REPLACE INTO config (chave, valor) VALUES ('logo', ?)",
                (body["logo"],),
            )
            conn.commit()
            conn.close()
            self.responder_json({"status": "ok"})

    def responder_json(self, dados):
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(dados).encode("utf-8"))


init_db()
class ReusableThreadingTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True

with ReusableThreadingTCPServer(("0.0.0.0", PORTA), Handler) as httpd:
    httpd.serve_forever()
