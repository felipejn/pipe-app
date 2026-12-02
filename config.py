import os
import tempfile
from dotenv import load_dotenv

# Carrega variáveis do ficheiro .env (se existir)
load_dotenv(os.path.join(os.path.abspath(os.path.dirname(__file__)), '.env'))

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _env_int(nome, omissao):
    try:
        return int(os.environ.get(nome, omissao))
    except (TypeError, ValueError):
        return omissao


class Config:
    # A nova infraestrutura fica desarmada por omissão. O worker desta etapa
    # também fixa explicitamente este valor a 0 no seu processo.
    PIPE_TASKS_ARMADO = os.environ.get('PIPE_TASKS_ARMADO', '0')

    # OpenWeather API
    OPENWEATHER_API_KEY = os.environ.get('OPENWEATHER_API_KEY')

    # Segurança
    SECRET_KEY = os.environ.get('SECRET_KEY')
    WTF_CSRF_ENABLED = True

    # Base de dados
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///' + os.path.join(BASE_DIR, 'instance', 'pipe.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Base de dados do sistema de tarefas (scheduler) — separada da funcional.
    # O worker e a futura API de administração partilham este caminho via
    # variável de ambiente; nunca toca em pipe.db.
    TASKS_DATABASE_URI = os.environ.get('TASKS_DATABASE_URI') or \
        'sqlite:///' + os.path.join(BASE_DIR, 'instance', 'tasks.db')

    # Backups da BD funcional (Etapa 4). No contentor, o diretório do host
    # /opt/pipe/backups é montado em /app/backups e indicado por
    # PIPE_BACKUP_DIR. A origem vazia significa «derivar de
    # SQLALCHEMY_DATABASE_URI».
    PIPE_BACKUP_DIR = os.environ.get('PIPE_BACKUP_DIR') or \
        os.path.join(BASE_DIR, 'instance', 'backups')
    PIPE_BACKUP_DB_PATH = os.environ.get('PIPE_BACKUP_DB_PATH') or ''
    PIPE_BACKUP_DIARIOS = _env_int('PIPE_BACKUP_DIARIOS', 14)
    PIPE_BACKUP_SEMANAS = _env_int('PIPE_BACKUP_SEMANAS', 8)
    PIPE_BACKUP_MESES = _env_int('PIPE_BACKUP_MESES', 12)
    PIPE_BACKUP_ESPACO_MINIMO_MB = _env_int(
        'PIPE_BACKUP_ESPACO_MINIMO_MB', 50)
    PIPE_BACKUP_TIMEOUT_S = _env_int('PIPE_BACKUP_TIMEOUT_S', 60)

    MAX_CONTENT_LENGTH = 55 * 1024 * 1024
    MAX_UPLOAD_TOTAL_BYTES = 50 * 1024 * 1024
    MAX_CSV_BYTES = 5 * 1024 * 1024
    MAX_CSV_ROWS = 5000

    # Notificações — Telegram
    TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN')

    # Notificações — Zoho Mail (API REST)
    ZOHO_CLIENT_ID = os.environ.get('ZOHO_CLIENT_ID')
    ZOHO_CLIENT_SECRET = os.environ.get('ZOHO_CLIENT_SECRET')
    ZOHO_REFRESH_TOKEN = os.environ.get('ZOHO_REFRESH_TOKEN')
    ZOHO_ACCOUNT_ID = os.environ.get('ZOHO_ACCOUNT_ID')
    ZOHO_FROM_EMAIL = os.environ.get('ZOHO_FROM_EMAIL')
    ZOHO_DC = os.environ.get('ZOHO_DC', 'eu')
    # URL pública usada por emails disparados fora de um pedido web (scheduled task).
    PIPE_PUBLIC_URL = (os.environ.get('PIPE_PUBLIC_URL')
                       or 'https://felipejn.pythonanywhere.com').rstrip('/')

    # Sessões
    SESSION_COOKIE_HTTPONLY = True
    # Lax por omissão (dev, HTTP). Nota: o Chrome trata os pedidos feitos por uma
    # extensão como same-site quando a extensão tem host permissions para o
    # destino (o manifest declara "<all_urls>"), pelo que os cookies Lax chegam à
    # extensão mesmo em desenvolvimento — é o que permite testar sem HTTPS. Em
    # produção passa a None explícito (ProductionConfig), que é a forma
    # documentada de autorizar um cookie cross-site e não depende dessa isenção.
    SESSION_COOKIE_SAMESITE = 'Lax'
    PERMANENT_SESSION_LIFETIME = 3600  # 1 hora

    # --- Cofre ---
    COFRE_KDF_ITERATIONS = 600000
    COFRE_SESSION_TIMEOUT = 900  # 15 minutos
    COFRE_CORS_ORIGINS = os.environ.get('COFRE_CORS_ORIGINS', '')  # "chrome-extension://abc123,chrome-extension://def456"

class DevelopmentConfig(Config):
    DEBUG = True
    SESSION_COOKIE_SECURE = False

class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True  # HTTPS obrigatório no PA
    # None explícito (em vez do Lax herdado): é a forma documentada de permitir
    # um cookie cross-site, sem depender da isenção de same-site que o Chrome
    # aplica a pedidos de extensões com host permissions. Exige Secure=True
    # (HTTPS), garantido acima. O CSRF continua protegido pelo token assinado do
    # Flask-WTF em todos os POSTs, incluindo os da extensão.
    SESSION_COOKIE_SAMESITE = 'None'
    PREFERRED_URL_SCHEME = 'https'

class TestingConfig(Config):
    """Configuração dos testes unitários — isolada da BD real.

    IMPORTANTE: tudo o que é lido em `create_app()` por `db.init_app()` e por
    `Session(app)` tem de estar definido AQUI. Configuração aplicada depois
    dessas chamadas não tem qualquer efeito (o engine do SQLAlchemy e a
    interface de sessão ficam fixados) — foi essa a causa de uma corrida de
    testes com `db.drop_all()` ter apagado todas as tabelas de
    `instance/pipe.db`.

    Usa SQLite em memória e sessões Flask-Session numa pasta temporária, pelo
    que nenhum teste escreve em `instance/`.
    """
    TESTING = True
    DEBUG = False
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'

    # BD de tarefas dos testes: memória — nenhum teste cria instance/tasks.db
    TASKS_DATABASE_URI = 'sqlite:///:memory:'

    # Backups dos testes: pasta temporária — nunca instance/backups real.
    PIPE_BACKUP_DIR = tempfile.mkdtemp(prefix='pipe-test-backups-')
    PIPE_BACKUP_DB_PATH = ''

    # Cofre — sem extensões Chrome autorizadas nos testes
    COFRE_CORS_ORIGINS = ''

    # Sessões server-side isoladas (nunca em instance/flask_session/)
    SESSION_TYPE = 'filesystem'
    SESSION_FILE_DIR = tempfile.mkdtemp(prefix='pipe-test-session-')


config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}
