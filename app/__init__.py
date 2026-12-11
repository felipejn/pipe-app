import os
import secrets
from datetime import timedelta
from flask import Flask, app
from sqlalchemy import event
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, current_user
from flask_wtf.csrf import CSRFProtect
from flask_session import Session
from flask_cors import CORS
from app.extensions import limiter, migrate
from config import config, BASE_DIR

db = SQLAlchemy()


def _activar_foreign_keys_sqlite(dbapi_connection, connection_record):
    """Activa FKs apenas nas ligações SQLite da engine funcional."""
    cursor = dbapi_connection.cursor()
    cursor.execute('PRAGMA foreign_keys=ON')
    cursor.close()
login_manager = LoginManager()
csrf = CSRFProtect()

login_manager.login_view = 'auth.login'
login_manager.login_message = 'Por favor inicia sessão para aceder a esta página.'
login_manager.login_message_category = 'info'

def create_app(config_name='default'):
    app = Flask(__name__)
    app.config.from_object(config[config_name])
    if config_name == 'production' and not app.config.get('SECRET_KEY'):
        raise RuntimeError('SECRET_KEY tem de estar configurada em produção.')
    if not app.config.get('SECRET_KEY'):
        app.config['SECRET_KEY'] = secrets.token_hex(32)
    app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0

    # Configurações de sessão para PWA.
    # SESSION_COOKIE_SAMESITE / SESSION_COOKIE_SECURE vêm das classes de config
    # (Development: Lax/False; Production: None/True) — a extensão Chrome faz
    # pedidos cross-site e só recebe o cookie com SameSite=None (exige HTTPS),
    # pelo que não podem ser fixados aqui.
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
    app.config['REMEMBER_COOKIE_DURATION'] = timedelta(days=30)

    # Sessões server-side para o cofre (chave nunca no browser).
    # setdefault: a config carregada (ex.: TestingConfig) tem de poder fixar o
    # seu próprio SESSION_FILE_DIR — estes valores são lidos por Session(app)
    # logo a seguir e não podem ser sobrepostos.
    app.config.setdefault('SESSION_TYPE', 'filesystem')
    app.config.setdefault('SESSION_FILE_DIR', os.path.join(BASE_DIR, 'instance', 'flask_session'))
    app.config.setdefault('SESSION_FILE_THRESHOLD', 500)
    os.makedirs(app.config['SESSION_FILE_DIR'], exist_ok=True)
    Session(app)

    # Parse de COFRE_CORS_ORIGINS
    _cofre_origins_env = app.config.get('COFRE_CORS_ORIGINS', '')
    _cofre_origins = [o.strip() for o in _cofre_origins_env.split(',') if o.strip()] if _cofre_origins_env else []

    if _cofre_origins:
        CORS(app, resources={
            r"/passwords/api/cofre/*": {"origins": _cofre_origins, "supports_credentials": True},
            r"/passwords/api/csrf-token": {"origins": _cofre_origins, "supports_credentials": True},
        })

    # A engine funcional usa cinco segundos para aguardar locks SQLite.
    # A BD de tarefas cria a sua própria engine e mantém as PRAGMAs/opções
    # definidas em app.tasks.models, sem herdar esta configuração.
    if app.config['SQLALCHEMY_DATABASE_URI'].startswith('sqlite:'):
        opcoes_engine = dict(app.config.get('SQLALCHEMY_ENGINE_OPTIONS') or {})
        argumentos_ligacao = dict(opcoes_engine.get('connect_args') or {})
        argumentos_ligacao['timeout'] = 5
        opcoes_engine['connect_args'] = argumentos_ligacao
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = opcoes_engine

    # Inicializar extensões
    db.init_app(app)
    if app.config['SQLALCHEMY_DATABASE_URI'].startswith('sqlite:'):
        with app.app_context():
            engine_principal = db.engine
        if not event.contains(engine_principal, 'connect', _activar_foreign_keys_sqlite):
            event.listen(engine_principal, 'connect', _activar_foreign_keys_sqlite)
    migrate.init_app(app, db, render_as_batch=True)
    from app.inventario import models as _inventario_models  # noqa: F401
    login_manager.init_app(app)
    csrf.init_app(app)

    # Registar blueprints
    from app.auth import auth as auth_bp
    app.register_blueprint(auth_bp, url_prefix='/auth')

    from app.euromilhoes import euromilhoes as euro_bp
    app.register_blueprint(euro_bp, url_prefix='/euromilhoes')

    from app.settings import settings as settings_bp
    app.register_blueprint(settings_bp, url_prefix='/definicoes')

    from app.admin import admin as admin_bp
    app.register_blueprint(admin_bp, url_prefix='/admin')

    from app.admin.tarefas_agendadas import tarefas_agendadas as tarefas_agendadas_bp
    app.register_blueprint(tarefas_agendadas_bp)

    from app.tarefas import tarefas as tarefas_bp
    app.register_blueprint(tarefas_bp, url_prefix='/tarefas')

    from app.notas import notas as notas_bp
    app.register_blueprint(notas_bp, url_prefix='/notas')

    from app.passwords import bp as passwords_bp
    app.register_blueprint(passwords_bp, url_prefix='/passwords')

    from app.conversoes import bp as conversoes_bp
    app.register_blueprint(conversoes_bp, url_prefix='/conversoes')

    from app.cambio import bp as cambio_bp
    app.register_blueprint(cambio_bp, url_prefix='/cambio')

    from app.cores import bp as cores_bp
    app.register_blueprint(cores_bp, url_prefix='/cores')

    from app.assistente import assistente as assistente_bp
    app.register_blueprint(assistente_bp)

    from app.modulos import modulos_bp
    app.register_blueprint(modulos_bp)

    from app.inventario import bp as inventario_bp
    app.register_blueprint(inventario_bp)

    from app.calendario import calendario_bp
    app.register_blueprint(calendario_bp, url_prefix='/calendario')

    from app.partilha import partilha_bp
    app.register_blueprint(partilha_bp)

    from app.combustiveis import bp as combustiveis_bp
    app.register_blueprint(combustiveis_bp)

    from app.poupa_mais import bp as poupa_mais_bp
    app.register_blueprint(poupa_mais_bp)

    from app.meteorologia import bp as meteorologia_bp
    app.register_blueprint(meteorologia_bp)

    from app.resumo_diario import bp as resumo_diario_bp
    app.register_blueprint(resumo_diario_bp)

    # Limiter inicializado após blueprints — necessário para decoradores funcionarem
    limiter.init_app(app)

    # Registry de providers — carregar uma única vez no arranque da factory.
    from app.dashboard.registry import carregar_providers
    carregar_providers()

    # Security headers
    @app.after_request
    def security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; object-src 'none'; base-uri 'self'; "
            "frame-ancestors 'none'; form-action 'self'; "
            "script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self' data:; connect-src 'self'"
        )
        if app.config.get('SESSION_COOKIE_SECURE'):
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        return response

    # Rota raiz — redireciona para dashboard
    from flask import redirect, url_for
    from flask_login import login_required

    @app.route('/')
    @login_required
    def dashboard():
        from flask import render_template
        from app.modulos.models import get_modulos_ativos
        from app.modulos.config import MODULOS_DISPONIVEIS
        
        modulos_ativos_slugs = get_modulos_ativos(current_user.id)
        modulos_ativos = []
        for slug in modulos_ativos_slugs:
            if slug in MODULOS_DISPONIVEIS:
                info = MODULOS_DISPONIVEIS[slug]
                modulos_ativos.append({
                    'slug': slug,
                    'nome': info['nome'],
                    'icone': info['icone'],
                    'url_endpoint': info['url_endpoint'],
                    'descricao': info['descricao']
                })

        resumos = {}
        for slug in modulos_ativos_slugs:
            from app.dashboard.registry import DASHBOARD_PROVIDERS
            prov = DASHBOARD_PROVIDERS.get(slug)
            if prov is None:
                # Sem provider: card clássico, sem alteração do layout.
                continue
            try:
                r = prov.resumir(current_user.id)
            except Exception:  # falha isolada do provider
                r = {"estado": "indisponivel"}
                app.logger.warning(
                    "Provider %s falhou ao gerar resumo para o user %s: %s",
                    prov.slug, current_user.id, r.get("erro")
                    if isinstance(r, dict) and r.get("erro") else "",
                    exc_info=False)
            resumos[slug] = r

        return render_template('dashboard.html', modulos_ativos=modulos_ativos,
                               MODULOS_DISPONIVEIS=MODULOS_DISPONIVEIS,
                               resumos=resumos)

    with app.app_context():
        # Criar tabelas SOÓ em ambiente de testes (TestingConfig.TESTING = True).
        # Em dev/prod as tabelas existem via upgrade da migração de baseline.
        if app.config.get('TESTING'):
            from app.passwords.models import CofrePassword, CofreConfig
            from app.notifications.models import UserNotificationPreferences  # noqa: F401
            from app.tarefas.models import Lista, Tarefa, TagTarefa  # noqa: F401
            from app.notas.models import Nota, ItemChecklist, EtiquetaNota  # noqa: F401
            from app.conversoes.models import Conversao  # noqa: F401
            from app.auth.models import Convite  # noqa: F401
            from app.calendario.models import Evento  # noqa: F401
            from app.partilha.models import PartilhaRecurso  # noqa: F401
            from app.combustiveis.models import Posto, PrecoHistorico  # noqa: F401
            from app.meteorologia.models import LocalizacaoMeteorologia  # noqa: F401
            from app.resumo_diario.models import ConfiguracaoResumoDiario  # noqa: F401
            db.create_all()

        # Seed idempotente da linha EstadoAtualizacaoCombustiveis(id=1).
        # Mantido fora do create_all (que agora só corre em testes) para que o
        # arranque em dev/prod nunca rebente numa BD sem upgrade nem crie a linha
        # duas vezes. A existência da tabela é checada antes de qualquer acesso.
        try:
            from sqlalchemy import inspect
            worker_isolado = os.environ.get('PIPE_TASKS_WORKER_PROCESS') == '1'
            if not worker_isolado and inspect(db.engine).has_table(
                    'combustiveis_estado_atualizacao'):
                from app.combustiveis.models import EstadoAtualizacaoCombustiveis
                if EstadoAtualizacaoCombustiveis.query.get(1) is None:
                    db.session.add(EstadoAtualizacaoCombustiveis(id=1))
                    db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.warning('Seed EstadoAtualizacaoCombustiveis ignorado (BD indisponível?)')

    return app
