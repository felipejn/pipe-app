"""Consulta e entrega resiliente dos resultados do Euromilhões.

Todo o estado adicional é guardado na BD tasks.db, nunca na BD funcional.
"""
import logging
import json
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError

from app.tasks import cron, task
from app.tasks import models as task_models

logger = logging.getLogger(__name__)
LISBOA = ZoneInfo('Europe/Lisbon')
HORA_INICIO_CONSULTA = 7
JANELA_RESULTADOS_HORAS = 12
INTERVALO_CONSULTA_MINUTOS = 15
MAX_TENTATIVAS_CANAL = 3
ESPERAS_RETRY_MINUTOS = (5, 30)
LEASE_MINUTOS = 10


@task(id='euromilhoes', nome='Euromilhões',
      descricao='Consulta resultados às terças e sextas e retoma entregas por canal.',
      categoria='notificacoes', agendamento=cron('*/5 7-19 * * tue,fri'),
      timeout_s=240, tentativas_max=1)
def executar_euromilhoes():
    agora_local = datetime.now(LISBOA)
    hoje = agora_local.date()
    if hoje.weekday() not in (1, 4):
        return 'Não é dia de sorteio.'
    uri = task_models.uri_padrao()
    with task_models.obter_sessao(uri) as sessao:
        registo = sessao.get(task_models.EuromilhoesSorteio, hoje)
        if registo and registo.estado == 'indisponivel_expirado':
            return registo.estado
        if registo and registo.estado == 'sucesso':
            return 'sorteio já processado'
        if (registo and registo.estado == 'falha_parcial'
                and not _existem_entregas_retomaveis(uri, hoje)):
            return 'falha parcial finalizada'
        if registo and registo.lease_expira_em and registo.lease_expira_em > task_models.agora():
            return 'sorteio reclamado por outro worker'
        if registo and registo.resultados_json and registo.estado in (
                'pendente_entregas', 'falha_parcial', 'falha', 'interrompida', 'processando'):
            sorteio_guardado = json.loads(registo.resultados_json)
            return processar_sorteio(hoje, sorteio_guardado, agora_local=agora_local)
        if registo and registo.proxima_consulta and registo.proxima_consulta > task_models.agora():
            # A agenda corre de 5 em 5 minutos para servir os retries dos
            # canais; a API de resultados é consultada apenas de 15 em 15.
            if registo.estado not in ('pendente_entregas', 'falha_parcial', 'falha', 'interrompida'):
                return 'consulta adiada até ' + registo.proxima_consulta.isoformat()
    from app.euromilhoes.api import obter_todos_sorteios
    try:
        todos = obter_todos_sorteios()
    except Exception as erro:
        _agendar_consulta(hoje, erro, agora_local=agora_local)
        raise
    sorteio = next((item for item in todos if item.get('date') == hoje.isoformat()), None)
    return processar_sorteio(hoje, sorteio, agora_local=agora_local)


def processar_sorteio(data_sorteio, sorteio, *, agora_local=None, worker_id='worker-euromilhoes'):
    """Processa um resultado; `None` significa que a API ainda não o publicou."""
    agora_local = agora_local or datetime.now(LISBOA)
    if agora_local.tzinfo is None:
        agora_local = agora_local.replace(tzinfo=LISBOA)
    uri = task_models.uri_padrao()
    momento = task_models.agora()
    inicio_janela = datetime.combine(
        data_sorteio, time(HORA_INICIO_CONSULTA, 0), tzinfo=LISBOA)
    limite = inicio_janela + timedelta(hours=JANELA_RESULTADOS_HORAS)
    with task_models.obter_sessao(uri) as sessao:
        linha = sessao.get(task_models.EuromilhoesSorteio, data_sorteio)
        if linha is None:
            linha = task_models.EuromilhoesSorteio(
                data_sorteio=data_sorteio, estado='aguarda_resultados',
                proxima_consulta=momento, atualizado_em=momento)
            sessao.add(linha)
            try:
                sessao.commit()
            except IntegrityError:
                sessao.rollback()
                linha = sessao.get(task_models.EuromilhoesSorteio, data_sorteio)
        if not sorteio:
            if agora_local >= limite:
                linha.estado = 'indisponivel_expirado'
                linha.proxima_consulta = None
                linha.erro = 'Resultados não publicados até às 19:00.'
            else:
                linha.estado = 'aguarda_resultados'
                linha.proxima_consulta = momento + timedelta(minutes=INTERVALO_CONSULTA_MINUTOS)
            linha.atualizado_em = momento
            sessao.commit()
            return linha.estado

    # Claim atómico: apenas um worker pode possuir a lease do sorteio.
    claimed = reclamar_sorteio(uri, data_sorteio, worker_id, momento=momento)
    if not claimed:
        return 'em_processamento'
    with task_models.obter_sessao(uri) as sessao:
        linha = sessao.get(task_models.EuromilhoesSorteio, data_sorteio)
        linha.proxima_consulta = None
        linha.resultados_json = json.dumps(sorteio, ensure_ascii=False)
        sessao.commit()

    try:
        _preparar_entregas(data_sorteio, sorteio, uri)
        _processar_entregas(data_sorteio, sorteio, uri, momento)
    except Exception:
        logger.exception('Falha ao processar o sorteio %s', data_sorteio)
        with task_models.obter_sessao(uri) as sessao:
            linha = sessao.get(task_models.EuromilhoesSorteio, data_sorteio)
            if linha:
                linha.estado = 'falha'
                linha.erro = 'Falha ao processar entregas; será retomado.'
                linha.lease_owner = None
                linha.lease_expira_em = None
                linha.atualizado_em = task_models.agora()
                sessao.commit()
        raise
    finally:
        with task_models.obter_sessao(uri) as sessao:
            linha = sessao.get(task_models.EuromilhoesSorteio, data_sorteio)
            if linha and linha.lease_owner == worker_id:
                pendentes = sessao.query(task_models.EuromilhoesEntrega).filter(
                    task_models.EuromilhoesEntrega.data_sorteio == data_sorteio,
                    task_models.EuromilhoesEntrega.estado.in_(
                        ('pendente', 'falhada', 'incerta', 'em_envio'))).count()
                esgotadas = sessao.query(task_models.EuromilhoesEntrega).filter(
                    task_models.EuromilhoesEntrega.data_sorteio == data_sorteio,
                    task_models.EuromilhoesEntrega.estado.in_(
                        ('falha_esgotada', 'incerta_esgotada'))).count()
                linha.estado = ('falha_parcial' if esgotadas else
                                'pendente_entregas' if pendentes else 'sucesso')
                linha.lease_owner = None
                linha.lease_expira_em = None
                linha.atualizado_em = task_models.agora()
                sessao.commit()
    return 'processado'


def _agendar_consulta(data_sorteio, erro=None, *, agora_local=None):
    uri = task_models.uri_padrao()
    momento = task_models.agora()
    agora_local = agora_local or datetime.now(LISBOA)
    if agora_local.tzinfo is None:
        agora_local = agora_local.replace(tzinfo=LISBOA)
    limite = datetime.combine(data_sorteio, time(HORA_INICIO_CONSULTA, 0),
                              tzinfo=LISBOA) + timedelta(
                                  hours=JANELA_RESULTADOS_HORAS)
    with task_models.obter_sessao(uri) as sessao:
        linha = sessao.get(task_models.EuromilhoesSorteio, data_sorteio)
        if linha is None:
            linha = task_models.EuromilhoesSorteio(
                data_sorteio=data_sorteio, estado='aguarda_resultados',
                atualizado_em=momento)
            sessao.add(linha)
        expirou = agora_local >= limite
        linha.proxima_consulta = (None if expirou else momento + timedelta(
            minutes=INTERVALO_CONSULTA_MINUTOS))
        linha.estado = 'indisponivel_expirado' if expirou else 'aguarda_resultados'
        linha.erro = str(erro)[:2000] if erro else None
        linha.atualizado_em = momento
        sessao.commit()


def _preparar_entregas(data_sorteio, sorteio, uri):
    from app.auth.models import User
    from app.euromilhoes.models import Jogo
    with task_models.obter_sessao(uri) as sessao:
        existentes = {(r.user_id, r.canal) for r in sessao.query(
            task_models.EuromilhoesEntrega).filter_by(data_sorteio=data_sorteio)}
        with __import__('flask').current_app.app_context():
            for user in User.query.filter_by(activo=True).all():
                prefs = user.notificacao_prefs
                if not prefs or not prefs.notificar_resultados:
                    continue
                if not Jogo.query.filter_by(user_id=user.id, data_sorteio=data_sorteio).first():
                    continue
                canais = []
                if prefs.telegram_activo and prefs.telegram_chat_id:
                    canais.append('telegram')
                if prefs.email_activo and user.email:
                    canais.append('email')
                for canal in canais:
                    if (user.id, canal) not in existentes:
                        sessao.add(task_models.EuromilhoesEntrega(
                            data_sorteio=data_sorteio, user_id=user.id, canal=canal,
                            estado='pendente', tentativas=0, atualizado_em=task_models.agora()))
            sessao.commit()


def _mensagem(user, data_sorteio, sorteio):
    from app.euromilhoes.api import verificar_acertos
    from app.euromilhoes.models import Jogo
    jogos = Jogo.query.filter_by(user_id=user.id, data_sorteio=data_sorteio).all()
    def formatar_premio(valor):
        if valor == 0:
            return '0 €'
        if valor >= 1_000_000:
            return f'{valor / 1_000_000:.1f}M €'
        if valor >= 1_000:
            return f'{valor / 1_000:.0f}K €'
        return f'{valor} €'

    linhas = [f'Sorteio de {data_sorteio.isoformat()}',
              'Números: ' + '  '.join(str(n).zfill(2) for n in sorteio.get('numbers', [])),
              'Estrelas: ' + '  '.join(str(n).zfill(2) for n in sorteio.get('stars', [])), '']
    total = 0
    resultados = []
    for jogo in jogos:
        numeros, estrelas = jogo.get_numeros(), jogo.get_estrelas()
        n_ac, e_ac, premio = verificar_acertos(numeros, estrelas, sorteio)
        resultados.append({'numeros': numeros, 'estrelas': estrelas,
                           'n_ac': n_ac, 'e_ac': e_ac, 'premio': premio})
        linhas.extend([f'Jogo: {"  ".join(str(n).zfill(2) for n in numeros)}  ★ {"  ".join(str(n).zfill(2) for n in estrelas)}',
                       f'Acertos: {n_ac} números  {e_ac} estrelas  — {formatar_premio(premio)}', ''])
        total += premio
    linhas.append(f'Total ganho: {formatar_premio(total)}' if total > 0
                  else 'Desta vez não foi. Boa sorte no próximo sorteio!')
    return '\n'.join(linhas), resultados


def _processar_entregas(data_sorteio, sorteio, uri, momento):
    from app import db
    from app.auth.models import User
    from app.notifications import notification_service
    from flask import current_app
    with current_app.app_context():
        with task_models.obter_sessao(uri) as sessao:
            entregas = sessao.query(task_models.EuromilhoesEntrega).filter(
                task_models.EuromilhoesEntrega.data_sorteio == data_sorteio,
                task_models.EuromilhoesEntrega.estado.in_(('pendente', 'falhada', 'incerta', 'em_envio')),
                or_(task_models.EuromilhoesEntrega.proxima_tentativa.is_(None),
                    task_models.EuromilhoesEntrega.proxima_tentativa <= momento)).all()
            ids = [(e.id, e.user_id, e.canal, e.tentativas) for e in entregas]
        for entrega_id, user_id, canal, tentativas in ids:
            with task_models.obter_sessao(uri) as sessao:
                registo_entrega = sessao.get(task_models.EuromilhoesEntrega,
                                             entrega_id)
                estado_anterior = registo_entrega.estado if registo_entrega else None
            if estado_anterior == 'em_envio' and tentativas >= MAX_TENTATIVAS_CANAL:
                _gravar_estado(uri, entrega_id, 'incerta_esgotada', tentativas,
                               'Limite de tentativas atingido; a aceitação externa é incerta.')
                continue
            user = db.session.get(User, user_id)
            if not user or not user.activo:
                _gravar_estado(uri, entrega_id, 'falha_esgotada', tentativas,
                               'Utilizador inexistente ou inactivo.')
                continue
            corpo, resultados = _mensagem(user, data_sorteio, sorteio)
            assunto = f'Resultados Euromilhões — {data_sorteio.isoformat()}'
            # `em_envio` encontrado após reinício significa resultado remoto
            # ambíguo: repetimos com risco de duplicação se o canal não tiver
            # chave de idempotência.
            _gravar_estado(uri, entrega_id, 'em_envio', tentativas + 1, None)
            try:
                resposta = notification_service.send(
                    user=user, type='resultado_euromilhoes', subject=assunto,
                    body=corpo, force_channel=canal,
                    email_template='resultados_euromilhoes' if canal == 'email' else None,
                    email_context={'nome': user.nome_apresentacao,
                                   'data': data_sorteio.isoformat(),
                                   'resultados': resultados})
                aceite = resposta.get(canal) is True
                instancia = notification_service._canais.get(canal)
                info = getattr(instancia, 'ultimo_resultado', {}) or {}
                estado_ext = getattr(instancia, 'ultimo_estado', None)
                if aceite:
                    estado = 'confirmada'
                elif estado_ext == 'incerto':
                    estado = 'incerta'
                else:
                    estado = 'falhada'
                _gravar_estado(uri, entrega_id, estado, tentativas + 1,
                               info.get('erro'), info.get('message_id'),
                               retry=not aceite)
            except Exception as erro:
                _gravar_estado(uri, entrega_id, 'incerta', tentativas + 1,
                               f'{type(erro).__name__}: {erro}', retry=True)
                logger.exception('Falha no envio %s para user_id=%s', canal, user_id)


def _gravar_estado(uri, entrega_id, estado, tentativas, erro=None,
                   message_id=None, retry=False):
    with task_models.obter_sessao(uri) as sessao:
        entrega = sessao.get(task_models.EuromilhoesEntrega, entrega_id)
        if entrega is None:
            return
        entrega.estado = estado
        entrega.tentativas = tentativas
        entrega.erro = erro
        entrega.message_id = str(message_id) if message_id is not None else entrega.message_id
        entrega.atualizado_em = task_models.agora()
        if retry and tentativas >= MAX_TENTATIVAS_CANAL:
            entrega.estado = 'incerta_esgotada' if estado == 'incerta' else 'falha_esgotada'
            entrega.proxima_tentativa = None
        elif retry:
            entrega.proxima_tentativa = task_models.agora() + timedelta(
                minutes=ESPERAS_RETRY_MINUTOS[min(tentativas - 1,
                                                  len(ESPERAS_RETRY_MINUTOS) - 1)])
        else:
            entrega.proxima_tentativa = None
        sessao.commit()


def reclamar_sorteio(uri, data_sorteio, worker_id, *, momento=None):
    """Claim transaccional usado também para verificar exclusão concorrente."""
    momento = momento or task_models.agora()
    with task_models.obter_sessao(uri) as sessao:
        stmt = update(task_models.EuromilhoesSorteio).where(
            task_models.EuromilhoesSorteio.data_sorteio == data_sorteio,
            or_(task_models.EuromilhoesSorteio.lease_expira_em.is_(None),
                task_models.EuromilhoesSorteio.lease_expira_em < momento),
            task_models.EuromilhoesSorteio.estado != 'sucesso',
        ).values(estado='processando', lease_owner=worker_id,
                 lease_expira_em=momento + timedelta(minutes=LEASE_MINUTOS),
                 atualizado_em=momento)
        ganhou = sessao.execute(stmt).rowcount == 1
        sessao.commit()
        return ganhou


def _existem_entregas_retomaveis(uri, data_sorteio):
    with task_models.obter_sessao(uri) as sessao:
        return sessao.query(task_models.EuromilhoesEntrega.id).filter(
            task_models.EuromilhoesEntrega.data_sorteio == data_sorteio,
            task_models.EuromilhoesEntrega.estado.in_(
                ('pendente', 'falhada', 'incerta', 'em_envio'))).first() is not None
