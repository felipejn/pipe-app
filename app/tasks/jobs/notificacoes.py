"""Notificações diárias de tarefas e calendário, reutilizadas pelo legado."""
import logging
from datetime import datetime, timedelta

from app import db


def _descrever(resultado, canal='telegram'):
    if resultado is None:
        return 'não activo'
    if resultado is True:
        return 'ok'
    from app.notifications import notification_service
    motivo = notification_service.ultimo_erro(canal) or 'motivo não detalhado'
    return f'FALHOU ({motivo})'


def tarefa_tarefas(hoje, resumo_recebido=None):
    print(f'  [Tarefas] A verificar prazos...')

    from app.tarefas.models import Tarefa
    from app.auth.models import User
    from app.notifications import notification_service

    # Tarefas com prazo para HOJE ou já em atraso, não notificadas ainda hoje
    candidatas = Tarefa.query.filter(
        Tarefa.concluida == False,           # noqa: E712
        Tarefa.data_limite != None,          # noqa: E711
        Tarefa.data_limite <= hoje,          # vence hoje OU prazo ultrapassado
        db.or_(
            Tarefa.notificada_em == None,    # nunca notificada   # noqa: E711
            Tarefa.notificada_em < hoje,     # última notificação foi antes de hoje
        ),
    ).all()

    if not candidatas:
        print(f'  [Tarefas] Sem tarefas para notificar hoje.')
        return

    # Agrupar por utilizador
    por_user = {}
    for t in candidatas:
        por_user.setdefault(t.user_id, []).append(t)

    notificados = 0
    for user_id, lista in por_user.items():
        if resumo_recebido and user_id in resumo_recebido:
            continue
        # Query.get() é legado (aviso do SQLAlchemy 1.4+/2.0): Session.get().
        user = db.session.get(User, user_id)
        if not user or not user.activo:
            continue

        hoje_lista  = [t for t in lista if t.data_limite == hoje]
        atraso_lista = [t for t in lista if t.data_limite < hoje]

        # Secções da mensagem (cada uma só aparece se tiver itens)
        partes = []
        if hoje_lista:
            itens = '\n'.join(
                f'• {t.texto} (limite: {t.data_limite.strftime("%d/%m/%Y")})'
                for t in hoje_lista
            )
            partes.append(f'⏰ Vencem hoje ({len(hoje_lista)}):\n{itens}')
        if atraso_lista:
            itens = '\n'.join(
                f'• {t.texto} (limite: {t.data_limite.strftime("%d/%m/%Y")}, '
                f'{(hoje - t.data_limite).days} dia(s) de atraso)'
                for t in atraso_lista
            )
            partes.append(f'⚠ Em atraso ({len(atraso_lista)}):\n{itens}')

        n_hoje, n_atraso = len(hoje_lista), len(atraso_lista)
        if n_hoje and n_atraso:
            subject = (f'⏰ {n_hoje} tarefa{"s" if n_hoje > 1 else ""} com prazo hoje '
                       f'e {n_atraso} em atraso no PIPE')
        elif n_hoje:
            subject = f'⏰ {n_hoje} tarefa{"s" if n_hoje > 1 else ""} com prazo hoje no PIPE'
        else:
            subject = f'⚠ {n_atraso} tarefa{"s" if n_atraso > 1 else ""} em atraso no PIPE'

        body = (
            f'Olá {user.nome_apresentacao},\n\n'
            + '\n\n'.join(partes)
            + '\n\nAcede ao PIPE para concluir ou actualizar os prazos.'
        )

        try:
            res = notification_service.send(
                user=user, type='tarefa_lembrete',
                subject=subject, body=body,
                data={'total_hoje': n_hoje, 'total_atraso': n_atraso},
                email_template='tarefas',
                email_context={
                    'nome': user.nome_apresentacao,
                    'tarefas_hoje': [
                        {'texto': t.texto, 'data': t.data_limite.strftime('%d/%m/%Y')}
                        for t in hoje_lista],
                    'tarefas_atraso': [
                        {'texto': t.texto, 'data': t.data_limite.strftime('%d/%m/%Y'),
                         'dias': (hoje - t.data_limite).days}
                        for t in atraso_lista],
                    'total_hoje': n_hoje, 'total_atraso': n_atraso,
                })
        except Exception:
            db.session.rollback()
            logging.exception('[Tarefas] Falha ao notificar %s', user.username)
            continue
        print(f'  [Tarefas] {user.username}: hoje={n_hoje} atraso={n_atraso} '
              f'— telegram={_descrever(res.get("telegram"), "telegram")}  '
              f'email={_descrever(res.get("email"), "email")}')

        # Marcar com a data de hoje — amanhã, se ainda faltar, volta a notificar
        try:
            for t in lista:
                t.notificada_em = hoje
            db.session.commit()
        except Exception:
            db.session.rollback()
            logging.exception('[Tarefas] Falha ao registar avisos de %s', user.username)
            continue
        notificados += len(lista)

    print(f'  [Tarefas] {notificados} tarefa(s) notificada(s) em {len(por_user)} utilizador(es).')

def tarefa_calendario(hoje, resumo_recebido=None):
    print(f'  [Calendário] A verificar eventos...')

    from app.calendario.models import Evento
    from app.auth.models import User
    from app.notifications import notification_service

    amanha = hoje + timedelta(days=1)
    agora = datetime.now()

    eventos = Evento.query.filter(
        Evento.notificar == True,                      # noqa: E712
        db.or_(
            Evento.notificado_em == None,              # nunca notificado  # noqa: E711
            Evento.notificado_em < hoje,               # notificado antes de hoje
        ),
        db.or_(
            db.func.date(Evento.data_inicio) == amanha,        # → «Amanhã»
            db.and_(
                db.func.date(Evento.data_inicio) == hoje,      # → «Hoje»
                db.or_(
                    Evento.dia_inteiro == True,                # noqa: E712
                    Evento.data_inicio > agora,                # ainda não começou
                ),
            ),
        ),
    ).order_by(Evento.data_inicio).all()

    if not eventos:
        print(f'  [Calendário] Sem eventos para notificar.')
        return

    # Agrupar por utilizador
    por_user = {}
    for e in eventos:
        por_user.setdefault(e.user_id, []).append(e)

    def _linha(e):
        quando = 'dia inteiro' if e.dia_inteiro else f'às {e.data_inicio.strftime("%H:%M")}'
        local = f' — {e.localizacao}' if e.localizacao else ''
        return f'• {e.titulo} ({quando}){local}'

    def _dados_email(e):
        return {
            'titulo': e.titulo,
            'quando': 'dia inteiro' if e.dia_inteiro else f'às {e.data_inicio.strftime("%H:%M")}',
            'local': e.localizacao or '',
        }

    notificados = 0
    for user_id, lista in por_user.items():
        if resumo_recebido and user_id in resumo_recebido:
            continue
        # Query.get() é legado (aviso do SQLAlchemy 1.4+/2.0): Session.get().
        user = db.session.get(User, user_id)
        if not user or not user.activo:
            continue

        amanha_lista = [e for e in lista if e.data_inicio.date() == amanha]
        hoje_lista = [e for e in lista if e.data_inicio.date() == hoje]

        partes = []
        if amanha_lista:
            itens = '\n'.join(_linha(e) for e in amanha_lista)
            partes.append(f'📅 Amanhã ({len(amanha_lista)}):\n{itens}')
        if hoje_lista:
            itens = '\n'.join(_linha(e) for e in hoje_lista)
            partes.append(f'📅 Hoje ({len(hoje_lista)}):\n{itens}')

        n_a, n_h = len(amanha_lista), len(hoje_lista)
        if n_a and n_h:
            subject = f'📅 {n_a} evento{"s" if n_a > 1 else ""} amanhã e {n_h} hoje no PIPE'
        elif n_a:
            subject = f'📅 {n_a} evento{"s" if n_a > 1 else ""} amanhã no PIPE'
        else:
            subject = f'📅 {n_h} evento{"s" if n_h > 1 else ""} hoje no PIPE'

        body = (
            f'Olá {user.nome_apresentacao},\n\n'
            + '\n\n'.join(partes)
            + '\n\nAcede ao PIPE ao Calendário para ver os detalhes.'
        )

        try:
            res = notification_service.send(
                user=user, type='evento_lembrete',
                subject=subject, body=body,
                data={'total_amanha': n_a, 'total_hoje': n_h},
                email_template='eventos',
                email_context={
                    'nome': user.nome_apresentacao,
                    'eventos_amanha': [_dados_email(e) for e in amanha_lista],
                    'eventos_hoje': [_dados_email(e) for e in hoje_lista],
                    'total_amanha': n_a, 'total_hoje': n_h,
                })
        except Exception:
            db.session.rollback()
            logging.exception('[Calendário] Falha ao notificar %s', user.username)
            continue
        print(f'  [Calendário] {user.username}: amanhã={n_a} hoje={n_h} '
              f'— telegram={_descrever(res.get("telegram"), "telegram")}  '
              f'email={_descrever(res.get("email"), "email")}')

        # Um único campo cobre os dois avisos — amanhã passa a «hoje» e notifica
        try:
            for e in lista:
                e.notificado_em = hoje
            db.session.commit()
        except Exception:
            db.session.rollback()
            logging.exception('[Calendário] Falha ao registar avisos de %s', user.username)
            continue
        notificados += len(lista)

    print(f'  [Calendário] {notificados} evento(s) notificado(s) em {len(por_user)} utilizador(es).')
