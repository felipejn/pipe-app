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
    # Validação prévia: evitar chamada à API quando não há trabalho útil.
    if not _existe_trabalho_pendente(uri, hoje):
        return 'Não há sorteios pendentes para verificar.'
    # Identificar todos os sorteios pendentes (data_sorteio <= hoje).
    datas_pendentes = _datas_sorteio_pendentes(uri, hoje)
    # Estado por sorteio (avaliação individual — nenhuma data bloqueia outra).
    estados_por_data: dict = {}
    precisa_api = False
    with task_models.obter_sessao(uri) as sessao:
        for data_sorteio in datas_pendentes:
            registo = sessao.get(task_models.EuromilhoesSorteio, data_sorteio)
            if registo is None:
                estados_por_data[data_sorteio] = {'precisa_api': True}
                precisa_api = True
                continue
            if registo.estado == 'indisponivel_expirado':
                estados_por_data[data_sorteio] = {'pular': True}
                continue
            if registo.estado == 'sucesso':
                tem_retomaveis = sessao.query(
                    task_models.EuromilhoesEntrega.id).filter(
                        task_models.EuromilhoesEntrega.data_sorteio == data_sorteio,
                        task_models.EuromilhoesEntrega.estado.in_(
                            ('pendente', 'falhada', 'incerta', 'em_envio'))).first() is not None
                if not tem_retomaveis:
                    estados_por_data[data_sorteio] = {'pular': True}
                    continue
                estados_por_data[data_sorteio] = {
                    'sorteio_usar': json.loads(registo.resultados_json)
                    if registo.resultados_json else None,
                    'precisa_api': registo.resultados_json is None,
                }
                if registo.resultados_json is None:
                    precisa_api = True
                continue
            if registo.lease_expira_em and registo.lease_expira_em > task_models.agora():
                estados_por_data[data_sorteio] = {'pular': True}
                continue
            if registo.resultados_json and registo.estado in (
                    'pendente_entregas', 'falha_parcial', 'falha', 'interrompida', 'processando'):
                estados_por_data[data_sorteio] = {
                    'sorteio_usar': json.loads(registo.resultados_json),
                    'precisa_api': False,
                }
                continue
            if registo.proxima_consulta and registo.proxima_consulta > task_models.agora():
                if registo.estado not in (
                        'pendente_entregas', 'falha_parcial', 'falha', 'interrompida'):
                    estados_por_data[data_sorteio] = {'pular': True}
                    continue
            # Sorteio sem resultados guardados: precisa de consulta à API.
            estados_por_data[data_sorteio] = {'precisa_api': True}
            precisa_api = True
    # Chamar a API uma única vez, se pelo menos um sorteio precisar de
    # resultados.
    sorteios_por_data: dict = {}
    if precisa_api:
        from app.euromilhoes.api import obter_todos_sorteios
        try:
            todos = obter_todos_sorteios()
        except Exception as erro:
            _agendar_consulta(hoje, erro, agora_local=agora_local)
            raise
        if todos:
            for item in todos:
                sorteios_por_data[item.get('date')] = item
    # Processar cada sorteio pendente individualmente; uma falha não impede
    # os restantes.
    resultados = []
    for data_sorteio in datas_pendentes:
        estado = estados_por_data.get(data_sorteio, {})
        if estado.get('pular'):
            continue
        sorteio_usar = estado.get('sorteio_usar')
        if sorteio_usar is None:
            sorteio_usar = sorteios_por_data.get(data_sorteio.isoformat())
        try:
            resultado = processar_sorteio(
                data_sorteio, sorteio_usar, agora_local=agora_local)
            resultados.append((data_sorteio, resultado))
        except Exception:
            logger.exception('Falha ao processar o sorteio %s', data_sorteio)
            resultados.append((data_sorteio, 'falha'))
    if resultados:
        return 'Processados {} sorteio(s).'.format(len(resultados))
    return 'Não há sorteios pendentes para verificar.'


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


def _datas_sorteio_pendentes(uri, hoje) -> list:
    """Devolve lista ordenada de datas de sorteio <= hoje que têm jogos submetidos.

    Consulta a BD funcional (Jogo.data_sorteio), nunca a API externa.
    """
    from flask import current_app
    from app import db
    from app.euromilhoes.models import Jogo
    with current_app.app_context():
        datas = db.session.query(Jogo.data_sorteio).filter(
            Jogo.data_sorteio <= hoje).distinct().all()
    return sorted([d[0] for d in datas])


def _existe_trabalho_pendente(uri, hoje) -> bool:
    """Devolve True se existe trabalho (verificação ou retoma de entregas)
    para sorteios com data_sorteio <= hoje. Não consulta a API externa."""
    from flask import current_app
    from app import db
    from app.euromilhoes.models import Jogo
    with current_app.app_context():
        datas = [d[0] for d in db.session.query(Jogo.data_sorteio).filter(
            Jogo.data_sorteio <= hoje).distinct().all()]
    if not datas:
        return False
    with task_models.obter_sessao(uri) as sessao:
        for data in datas:
            registo = sessao.get(task_models.EuromilhoesSorteio, data)
            if registo is None:
                return True
            if registo.resultados_json is None:
                return True
            if registo.estado not in ('sucesso', 'indisponivel_expirado'):
                return True
            if registo.estado == 'sucesso':
                tem_retomaveis = sessao.query(
                    task_models.EuromilhoesEntrega.id).filter(
                        task_models.EuromilhoesEntrega.data_sorteio == data,
                        task_models.EuromilhoesEntrega.estado.in_(
                            ('pendente', 'falhada', 'incerta', 'em_envio'))).first() is not None
                if tem_retomaveis:
                    return True
    return False
