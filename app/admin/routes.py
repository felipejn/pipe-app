import secrets
from datetime import datetime, timedelta

from flask import render_template, redirect, url_for, flash, request, current_app
from flask_login import login_required, current_user

from app import db
from app.admin import admin
from app.admin.decorators import admin_required
from app.admin.models import AdminEmailMessage
from app.auth.models import User, Convite
from app.partilha.models import PartilhaRecurso
from app.notifications.channels.email import EmailChannel
from app.notifications.email_templates import compor_email


LIMITE_ASSUNTO_EMAIL_ADMIN = 250
LIMITE_CORPO_EMAIL_ADMIN = 10000
LIMITE_HISTORICO_EMAIL_ADMIN = 100
LIMITE_EMAIL_ADMIN_POR_HORA = 5


def _canal_email_admin():
    return EmailChannel(
        client_id=current_app.config.get('ZOHO_CLIENT_ID'),
        client_secret=current_app.config.get('ZOHO_CLIENT_SECRET'),
        refresh_token=current_app.config.get('ZOHO_REFRESH_TOKEN'),
        account_id=current_app.config.get('ZOHO_ACCOUNT_ID'),
        remetente=current_app.config.get('ZOHO_FROM_EMAIL'),
        dc=current_app.config.get('ZOHO_DC', 'eu'),
    )


def _enviar_email_admin(utilizador, assunto, corpo, chave, criado_por_id,
                        reenvio_de_id=None):
    """Regista a tentativa antes do pedido externo, para preservar incerteza."""
    existente = AdminEmailMessage.query.filter_by(
        chave_idempotencia=chave).first()
    if existente:
        flash('Este pedido já foi processado; não foi enviado novamente.', 'info')
        return existente

    inicio_janela = datetime.utcnow() - timedelta(hours=1)
    envios_na_janela = AdminEmailMessage.query.filter(
        AdminEmailMessage.criado_em >= inicio_janela
    ).count()
    if envios_na_janela >= LIMITE_EMAIL_ADMIN_POR_HORA:
        flash('Limite de cinco tentativas por hora atingido. Aguarda antes de enviar outro email.', 'erro')
        return None

    assunto_email, texto_email, html_email = compor_email(
        'email_admin', {'assunto': assunto, 'texto': corpo})

    registo = AdminEmailMessage(
        destinatario_id=utilizador.id,
        destinatario_username=utilizador.username,
        destinatario_email=utilizador.email,
        assunto=assunto,
        corpo=corpo,
        estado='a_enviar',
        criado_por_id=criado_por_id,
        chave_idempotencia=chave,
        reenvio_de_id=reenvio_de_id,
    )
    db.session.add(registo)
    db.session.commit()

    canal = _canal_email_admin()
    try:
        sucesso = canal.enviar(
            utilizador, assunto_email, texto_email, html=html_email)
        estado = 'aceite' if sucesso else getattr(canal, 'ultimo_estado', 'falhou')
        resultado = getattr(canal, 'ultimo_resultado', {}) or {}
        motivo = resultado.get('erro') if not sucesso else None
        message_id = resultado.get('message_id') if sucesso else None
    except Exception as erro:
        current_app.logger.error(
            'Excepção inesperada no email administrativo: %s', type(erro).__name__)
        estado, motivo, message_id = 'incerto', type(erro).__name__, None

    if estado not in ('aceite', 'falhou', 'incerto'):
        estado = 'incerto'
    registo.estado = estado
    registo.motivo = str(motivo)[:500] if motivo else None
    registo.message_id = str(message_id)[:128] if message_id else None
    db.session.commit()

    if estado == 'aceite':
        flash('O Zoho aceitou o email. A entrega na caixa do destinatário não é confirmada por esta resposta.', 'sucesso')
    elif estado == 'incerto':
        flash('Não foi possível confirmar o resultado. O destinatário pode ter recebido o email; verifica antes de reenviar.', 'aviso')
    elif '429' in (motivo or ''):
        flash('O Zoho limitou temporariamente o envio. Aguarda antes de tentar novamente.', 'erro')
    else:
        flash('O Zoho recusou o envio. Consulta o histórico e tenta novamente quando estiver resolvido.', 'erro')
    return registo


# ── Dashboard ──────────────────────────────────────────────────────────────

@admin.route('/')
@login_required
@admin_required
def dashboard():
    """Painel principal de administração."""
    total_utilizadores = User.query.count()
    utilizadores_activos = User.query.filter_by(activo=True).count()
    total_admins = User.query.filter_by(is_admin=True).count()

    ultimos_utilizadores = (
        User.query.order_by(User.data_criacao.desc()).limit(5).all()
    )

    return render_template(
        'admin/dashboard.html',
        total_utilizadores=total_utilizadores,
        utilizadores_activos=utilizadores_activos,
        total_admins=total_admins,
        ultimos_utilizadores=ultimos_utilizadores,
    )

# ── Utilizadores ───────────────────────────────────────────────────────────

@admin.route('/utilizadores')
@login_required
@admin_required
def utilizadores():
    """Lista todos os utilizadores."""
    todos = User.query.order_by(User.data_criacao.desc()).all()
    return render_template('admin/utilizadores.html', utilizadores=todos)


@admin.route('/emails')
@login_required
@admin_required
def emails():
    """Compõe um email pontual e consulta os envios anteriores."""
    destinatarios = User.query.filter_by(activo=True).order_by(User.username).all()
    historico = AdminEmailMessage.query.order_by(
        AdminEmailMessage.criado_em.desc(), AdminEmailMessage.id.desc()
    ).limit(LIMITE_HISTORICO_EMAIL_ADMIN).all()
    return render_template(
        'admin/emails.html', destinatarios=destinatarios, historico=historico,
        chave_idempotencia=secrets.token_urlsafe(24), valores={}, erro=None,
        limite_envios_hora=LIMITE_EMAIL_ADMIN_POR_HORA,
    )


@admin.route('/emails/enviar', methods=['POST'])
@login_required
@admin_required
def enviar_email_admin():
    """Envia uma mensagem para um único utilizador activo."""
    valores = {
        'destinatario_id': request.form.get('destinatario_id', ''),
        'assunto': request.form.get('assunto', '').strip(),
        'corpo': request.form.get('corpo', '').strip(),
    }
    chave = request.form.get('chave_idempotencia', '').strip()
    erro = None
    if request.form.get('confirmar') != '1':
        erro = 'Confirma o destinatário antes de enviar.'
    elif len(chave) < 8 or len(chave) > 64:
        erro = 'Actualiza a página antes de enviar.'
    elif not valores['assunto'] or len(valores['assunto']) > LIMITE_ASSUNTO_EMAIL_ADMIN:
        erro = f'O assunto é obrigatório e pode ter até {LIMITE_ASSUNTO_EMAIL_ADMIN} caracteres.'
    elif not valores['corpo'] or len(valores['corpo']) > LIMITE_CORPO_EMAIL_ADMIN:
        erro = f'A mensagem é obrigatória e pode ter até {LIMITE_CORPO_EMAIL_ADMIN} caracteres.'

    destinatario = None
    try:
        destinatario_id = int(valores['destinatario_id'])
    except (TypeError, ValueError):
        destinatario_id = None
    if erro is None:
        destinatario = User.query.filter_by(id=destinatario_id, activo=True).first()
        if not destinatario:
            erro = 'Selecciona um utilizador activo.'

    if erro:
        destinatarios = User.query.filter_by(activo=True).order_by(User.username).all()
        historico = AdminEmailMessage.query.order_by(
            AdminEmailMessage.criado_em.desc(), AdminEmailMessage.id.desc()
        ).limit(LIMITE_HISTORICO_EMAIL_ADMIN).all()
        return render_template(
            'admin/emails.html', destinatarios=destinatarios,
            historico=historico, chave_idempotencia=secrets.token_urlsafe(24),
            valores=valores, erro=erro,
            limite_envios_hora=LIMITE_EMAIL_ADMIN_POR_HORA,
        ), 400

    _enviar_email_admin(
        destinatario, valores['assunto'], valores['corpo'], chave, current_user.id)
    return redirect(url_for('admin.emails'))


@admin.route('/emails/<int:email_id>/reenviar', methods=['GET', 'POST'])
@login_required
@admin_required
def reenviar_email_admin(email_id):
    """Confirma e cria uma nova tentativa para um envio anterior."""
    original = AdminEmailMessage.query.get_or_404(email_id)
    utilizador = User.query.filter_by(id=original.destinatario_id, activo=True).first()
    if not utilizador:
        flash('O destinatário já não tem uma conta activa; não é possível reenviar.', 'erro')
        return redirect(url_for('admin.emails'))

    if request.method == 'GET':
        return render_template(
            'admin/email_reenviar.html', original=original, utilizador=utilizador,
            chave_idempotencia=secrets.token_urlsafe(24),
        )

    chave = request.form.get('chave_idempotencia', '').strip()
    if request.form.get('confirmar') != '1' or len(chave) < 8 or len(chave) > 64:
        flash('Confirma o reenvio antes de continuar. Nenhum email foi enviado.', 'erro')
        return redirect(url_for('admin.emails'))

    _enviar_email_admin(
        utilizador, original.assunto, original.corpo, chave, current_user.id,
        reenvio_de_id=original.id,
    )
    return redirect(url_for('admin.emails'))


@admin.route('/utilizadores/<int:user_id>/toggle-activo', methods=['POST'])
@login_required
@admin_required
def toggle_activo(user_id):
    """Activa ou desactiva um utilizador."""
    user = User.query.get_or_404(user_id)

    if user.id == current_user.id:
        flash('Não podes desactivar a tua própria conta.', 'erro')
        return redirect(url_for('admin.utilizadores'))

    user.activo = not user.activo
    db.session.commit()

    estado = 'activado' if user.activo else 'desactivado'
    flash(f'Utilizador {user.username} {estado}.', 'sucesso')
    return redirect(url_for('admin.utilizadores'))


@admin.route('/utilizadores/<int:user_id>/toggle-admin', methods=['POST'])
@login_required
@admin_required
def toggle_admin(user_id):
    """Promove ou rebaixa um utilizador a admin."""
    user = User.query.get_or_404(user_id)

    if user.id == current_user.id:
        flash('Não podes alterar o teu próprio estatuto de admin.', 'erro')
        return redirect(url_for('admin.utilizadores'))

    user.is_admin = not user.is_admin
    db.session.commit()

    estado = 'promovido a admin' if user.is_admin else 'removido de admin'
    flash(f'Utilizador {user.username} {estado}.', 'sucesso')
    return redirect(url_for('admin.utilizadores'))


@admin.route('/utilizadores/<int:user_id>/apagar', methods=['POST'])
@login_required
@admin_required
def apagar_utilizador(user_id):
    """Apaga um utilizador e todos os dados associados."""
    user = User.query.get_or_404(user_id)

    if user.id == current_user.id:
        flash('Não podes apagar a tua própria conta.', 'erro')
        return redirect(url_for('admin.utilizadores'))

    username = user.username
    PartilhaRecurso.query.filter(
        db.or_(
            PartilhaRecurso.dono_id == user.id,
            PartilhaRecurso.utilizador_id == user.id,
        )
    ).delete(synchronize_session=False)
    db.session.delete(user)
    db.session.commit()

    flash(f'Utilizador {username} apagado.', 'sucesso')
    return redirect(url_for('admin.utilizadores'))


# ── Convites ───────────────────────────────────────────────────────────────

@admin.route('/convites')
@login_required
@admin_required
def convites():
    """Lista todos os convites, com estado (activo/usado/expirado)."""
    todos = Convite.query.order_by(Convite.criado_em.desc()).all()
    return render_template('admin/convites.html', convites=todos)


@admin.route('/convites/gerar', methods=['POST'])
@login_required
@admin_required
def gerar_convite():
    """Gera um novo convite para um email."""
    dados = request.get_json()
    email = dados.get('email', '').strip().lower()
    enviar_email = dados.get('enviar_email', False)

    if not email or '@' not in email:
        return {'erro': 'Email inválido.'}, 400

    token = secrets.token_urlsafe(32)
    convite = Convite(
        token=token,
        email=email,
        criado_por=current_user.id,
        expira_em=datetime.utcnow() + timedelta(days=7),
    )
    db.session.add(convite)
    db.session.commit()

    link = url_for('auth.registo_com_convite', token=token, _external=True)

    if enviar_email:
        try:
            canal = EmailChannel(
                client_id=current_app.config.get('ZOHO_CLIENT_ID'),
                client_secret=current_app.config.get('ZOHO_CLIENT_SECRET'),
                refresh_token=current_app.config.get('ZOHO_REFRESH_TOKEN'),
                account_id=current_app.config.get('ZOHO_ACCOUNT_ID'),
                remetente=current_app.config.get('ZOHO_FROM_EMAIL'),
                dc=current_app.config.get('ZOHO_DC', 'eu'),
            )

            # Criar objecto utilizador simulado com o email do convite
            class _Destinatario:
                email = convite.email
                username = 'convidado'

            current_app.logger.info(f'Enviando convite por email para {convite.email}')
            enviado = canal.enviar_template(
                _Destinatario(), 'convite', {'link': link})
            res = getattr(canal, 'ultimo_resultado', None) or {}

            if enviado:
                convite.email_message_id = (
                    str(res['message_id']) if res.get('message_id') else None)
                convite.email_estado = 'enviado'
                db.session.commit()
                return {'sucesso': True, 'link': link, 'email_enviado': True,
                        'message_id': convite.email_message_id}

            convite.email_estado = 'falhou'
            db.session.commit()
            return {'erro': 'Falha no envio pelo Zoho Mail.', 'link': link}, 500

        except Exception as e:
            current_app.logger.error('Excepção ao enviar convite por email: %s', type(e).__name__)
            convite.email_estado = 'falhou'
            db.session.commit()
            return {'erro': 'Erro ao enviar email. Tenta novamente.', 'link': link}, 500

    return {'sucesso': True, 'link': link, 'email_enviado': False}


@admin.route('/convites/<int:convite_id>/revogar', methods=['POST'])
@login_required
@admin_required
def revogar_convite(convite_id):
    """Revoga um convite não utilizado."""
    convite = Convite.query.get_or_404(convite_id)

    if convite.usado:
        flash('Não é possível revogar um convite já utilizado.', 'erro')
        return redirect(url_for('admin.convites'))

    convite.usado = True
    convite.usado_em = datetime.utcnow()
    db.session.commit()

    flash(f'Convite para {convite.email} revogado.', 'sucesso')
    return redirect(url_for('admin.convites'))
