"""Testes isolados da persistência e recuperação do Euromilhões."""
from datetime import date, datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app import create_app
from app.tasks import models
from app.tasks.jobs.euromilhoes import processar_sorteio, reclamar_sorteio


@pytest.fixture
def runtime(tmp_path):
    app = create_app('testing')
    uri = f'sqlite:///{tmp_path}/tasks.db'
    models.limpar_cache()
    models.criar_esquema(uri)
    app.config['TASKS_DATABASE_URI'] = uri
    yield app, uri
    models.limpar_cache()


def test_entregas_sao_unicas_por_sorteio_utilizador_e_canal(runtime):
    _, uri = runtime
    with models.obter_sessao(uri) as sessao:
        entrega = models.EuromilhoesEntrega(
            data_sorteio=date(2026, 12, 1), user_id=7, canal='telegram',
            estado='confirmada', tentativas=1,
            atualizado_em=datetime.now(timezone.utc).replace(tzinfo=None))
        sessao.add(entrega)
        sessao.commit()
        assert sessao.query(models.EuromilhoesEntrega).count() == 1


def test_dados_do_euromilhoes_so_exist_em_tasks_db(runtime):
    _, uri = runtime
    engine = models.obter_engine(uri)
    with engine.connect() as conn:
        tabelas = engine.dialect.get_table_names(conn)
    assert 'euromilhoes_entregas' in tabelas
    assert 'euromilhoes_sorteios' in tabelas


def test_lease_expirada_pode_ser_reclamada_apos_reinicio(runtime):
    _, uri = runtime
    agora = datetime(2026, 12, 1, 8)
    with models.obter_sessao(uri) as sessao:
        sorteio = models.EuromilhoesSorteio(
            data_sorteio=date(2026, 12, 1), estado='processando',
            lease_owner='worker-antigo', lease_expira_em=agora - timedelta(seconds=1),
            atualizado_em=agora)
        sessao.add(sorteio)
        sessao.commit()
        assert sorteio.lease_expira_em < agora
    assert reclamar_sorteio(uri, date(2026, 12, 1), 'worker-novo', momento=agora)
    assert not reclamar_sorteio(uri, date(2026, 12, 1), 'worker-concorrente', momento=agora)


def test_workers_concorrentes_so_um_reclama_o_mesmo_sorteio(runtime):
    _, uri = runtime
    agora = datetime(2026, 12, 1, 8)
    with models.obter_sessao(uri) as sessao:
        sessao.add(models.EuromilhoesSorteio(
            data_sorteio=date(2026, 12, 1), estado='aguarda_resultados',
            atualizado_em=agora))
        sessao.commit()
    barreira = Barrier(2)

    def reclamar(worker_id):
        barreira.wait()
        return reclamar_sorteio(uri, date(2026, 12, 1), worker_id, momento=agora)

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(reclamar, ('worker-a', 'worker-b')))
    assert sum(resultados) == 1


def test_resultado_indisponivel_nao_consumo_reserva_e_define_nova_consulta(runtime, monkeypatch):
    app, uri = runtime
    agora_local = datetime(2026, 12, 1, 8, 0)
    monkeypatch.setattr('app.tasks.jobs.euromilhoes.task_models.agora',
                        lambda: datetime(2026, 12, 1, 7, 0))
    with app.app_context():
        estado = processar_sorteio(date(2026, 12, 1), None,
                                   agora_local=agora_local)
    assert estado == 'aguarda_resultados'
    with models.obter_sessao(uri) as sessao:
        linha = sessao.get(models.EuromilhoesSorteio, date(2026, 12, 1))
        assert linha.proxima_consulta == datetime(2026, 12, 1, 7, 15)
        assert linha.resultados_json is None
        assert sessao.query(models.EuromilhoesEntrega).count() == 0


def test_resultados_expiram_as_19_sem_criar_entregas(runtime):
    app, uri = runtime
    with app.app_context():
        estado = processar_sorteio(date(2026, 12, 1), None,
                                   agora_local=datetime(2026, 12, 1, 19, 0))
    assert estado == 'indisponivel_expirado'
    with models.obter_sessao(uri) as sessao:
        assert sessao.query(models.EuromilhoesEntrega).count() == 0


def test_falha_da_api_agenda_consulta_em_15_minutos_sem_reservar_execucao(runtime, monkeypatch):
    from app.tasks.jobs.euromilhoes import _agendar_consulta
    app, uri = runtime
    agora_db = datetime(2026, 12, 1, 7, 0)
    monkeypatch.setattr('app.tasks.jobs.euromilhoes.task_models.agora',
                        lambda: agora_db)
    with app.app_context():
        _agendar_consulta(date(2026, 12, 1), RuntimeError('timeout'),
                          agora_local=datetime(2026, 12, 1, 7, 0))
    with models.obter_sessao(uri) as sessao:
        linha = sessao.get(models.EuromilhoesSorteio, date(2026, 12, 1))
        assert linha.estado == 'aguarda_resultados'
        assert linha.proxima_consulta == agora_db + timedelta(minutes=15)
        assert sessao.query(models.TaskRun).count() == 0


def test_registo_de_entrega_persiste_estado_individual(runtime):
    from app.tasks.jobs.euromilhoes import _gravar_estado
    _, uri = runtime
    with models.obter_sessao(uri) as sessao:
        entrega = models.EuromilhoesEntrega(
            data_sorteio=date(2026, 12, 1), user_id=9, canal='email',
            estado='em_envio', tentativas=1,
            atualizado_em=datetime.now(timezone.utc).replace(tzinfo=None))
        sessao.add(entrega)
        sessao.commit()
        entrega_id = entrega.id
    _gravar_estado(uri, entrega_id, 'confirmada', 1, message_id='zoho-1')
    with models.obter_sessao(uri) as sessao:
        linha = sessao.get(models.EuromilhoesEntrega, entrega_id)
        assert linha.estado == 'confirmada'
        assert linha.message_id == 'zoho-1'


def test_jobs_registam_ids_unicos_e_agendamentos():
    from app.tasks import registry
    registry.descobrir()
    specs = {spec.id: spec for spec in registry.listar_tasks()}
    assert {'euromilhoes', 'combustiveis', 'pipeline_manha'} <= set(specs)
    assert specs['combustiveis'].agendamento.parametros == {
        'dias': ['tue'], 'hora': 7, 'minuto': 0}
    assert specs['pipeline_manha'].agendamento.parametros == {
        'hora': 7, 'minuto': 0}
    assert specs['euromilhoes'].agendamento.parametros['expressao'] == '*/5 7-19 * * tue,fri'


def test_pipeline_manha_preserva_ordem_e_continua_apos_falha(monkeypatch):
    from app.tasks.jobs import pipeline_manha
    from app.tasks.jobs import notificacoes
    from app.resumo_diario import services
    chamadas = []
    monkeypatch.setattr(services, 'obter_data_local', lambda: date(2026, 12, 1))
    monkeypatch.setattr(services, 'enviar_resumos_diarios',
                        lambda _data: (chamadas.append('resumo') or {3}))

    def tarefas(_data, recebidos):
        chamadas.append(('tarefas', recebidos))
        raise RuntimeError('falha simulada')

    def calendario(_data, recebidos):
        chamadas.append(('calendario', recebidos))

    monkeypatch.setattr(notificacoes, 'tarefa_tarefas', tarefas)
    monkeypatch.setattr(notificacoes, 'tarefa_calendario', calendario)
    with pytest.raises(RuntimeError, match='Falhas parciais'):
        pipeline_manha.executar_pipeline_manha()
    assert chamadas == ['resumo', ('tarefas', {3}), ('calendario', {3})]


def test_retry_entrega_esgota_apos_tres_tentativas(runtime):
    from app.tasks.jobs.euromilhoes import _gravar_estado
    _, uri = runtime
    with models.obter_sessao(uri) as sessao:
        entrega = models.EuromilhoesEntrega(
            data_sorteio=date(2026, 12, 1), user_id=11, canal='telegram',
            estado='em_envio', tentativas=2,
            atualizado_em=datetime.now(timezone.utc).replace(tzinfo=None))
        sessao.add(entrega)
        sessao.commit()
        entrega_id = entrega.id
    _gravar_estado(uri, entrega_id, 'incerta', 3, 'timeout', retry=True)
    with models.obter_sessao(uri) as sessao:
        linha = sessao.get(models.EuromilhoesEntrega, entrega_id)
        assert linha.estado == 'incerta_esgotada'
        assert linha.proxima_tentativa is None


def test_sorteio_parcial_terminal_nao_reabre_entregas_esgotadas(runtime):
    from app.tasks.jobs.euromilhoes import _existem_entregas_retomaveis
    _, uri = runtime
    data_sorteio = date(2026, 12, 1)
    with models.obter_sessao(uri) as sessao:
        sessao.add(models.EuromilhoesEntrega(
            data_sorteio=data_sorteio, user_id=31, canal='email',
            estado='incerta_esgotada', tentativas=3,
            atualizado_em=datetime.now(timezone.utc).replace(tzinfo=None)))
        sessao.commit()
    assert not _existem_entregas_retomaveis(uri, data_sorteio)


@pytest.mark.parametrize(('tentativas', 'espera'), [(1, 5), (2, 30)])
def test_retry_por_canal_persiste_intervalo(runtime, tentativas, espera):
    from app.tasks.jobs.euromilhoes import _gravar_estado
    _, uri = runtime
    with models.obter_sessao(uri) as sessao:
        entrega = models.EuromilhoesEntrega(
            data_sorteio=date(2026, 12, 1), user_id=20 + tentativas,
            canal='telegram', estado='em_envio', tentativas=tentativas,
            atualizado_em=datetime.now(timezone.utc).replace(tzinfo=None))
        sessao.add(entrega)
        sessao.commit()
        entrega_id = entrega.id
    antes = models.agora()
    _gravar_estado(uri, entrega_id, 'incerta', tentativas, 'timeout', retry=True)
    with models.obter_sessao(uri) as sessao:
        linha = sessao.get(models.EuromilhoesEntrega, entrega_id)
        diferenca = linha.proxima_tentativa - antes
        assert abs(diferenca.total_seconds() - espera * 60) < 1


def _criar_utilizador_e_jogo(app, data_sorteio, *, telegram=True, email=True):
    from app import db
    from app.auth.models import User
    from app.euromilhoes.models import Jogo
    from app.notifications.models import UserNotificationPreferences
    with app.app_context():
        db.create_all()
        user = User(username='euro-teste', email='euro@example.pt',
                    password_hash='hash', activo=True)
        db.session.add(user)
        db.session.flush()
        prefs = UserNotificationPreferences(
            user_id=user.id, notificar_resultados=True,
            telegram_activo=telegram, telegram_chat_id='123' if telegram else None,
            email_activo=email)
        jogo = Jogo(user_id=user.id, data_sorteio=data_sorteio,
                    numeros='1,2,3,4,5', estrelas='1,2')
        db.session.add_all([prefs, jogo])
        db.session.commit()
        return user.id


def test_canal_confirmado_nao_e_repetido_quando_outro_falha(runtime, monkeypatch):
    from app.tasks.jobs import euromilhoes
    from app.notifications import notification_service
    app, uri = runtime
    data_sorteio = date(2026, 12, 1)
    user_id = _criar_utilizador_e_jogo(app, data_sorteio)
    with models.obter_sessao(uri) as sessao:
        sessao.add_all([
            models.EuromilhoesEntrega(data_sorteio=data_sorteio, user_id=user_id,
                canal='telegram', estado='confirmada', tentativas=1,
                atualizado_em=datetime.now(timezone.utc).replace(tzinfo=None)),
            models.EuromilhoesEntrega(data_sorteio=data_sorteio, user_id=user_id,
                canal='email', estado='pendente', tentativas=0,
                atualizado_em=datetime.now(timezone.utc).replace(tzinfo=None)),
        ])
        sessao.commit()
    canais = []
    monkeypatch.setattr(notification_service, 'send',
        lambda **kw: (canais.append(kw['force_channel']) or {kw['force_channel']: True}))
    with app.app_context():
        euromilhoes._processar_entregas(
            data_sorteio, {'date': data_sorteio.isoformat(), 'numbers': [1, 2, 3, 4, 5],
                           'stars': [1, 2], 'prizes': []}, uri, datetime.utcnow())
    assert canais == ['email']


def test_aceitacao_externa_sem_confirmacao_local_fica_incerta(runtime, monkeypatch):
    from app.tasks.jobs import euromilhoes
    from app.notifications import notification_service
    app, uri = runtime
    data_sorteio = date(2026, 12, 1)
    user_id = _criar_utilizador_e_jogo(app, data_sorteio, email=False)
    with models.obter_sessao(uri) as sessao:
        entrega = models.EuromilhoesEntrega(
            data_sorteio=data_sorteio, user_id=user_id, canal='telegram',
            estado='pendente', tentativas=0,
            atualizado_em=datetime.now(timezone.utc).replace(tzinfo=None))
        sessao.add(entrega)
        sessao.commit()
        entrega_id = entrega.id
    monkeypatch.setattr(notification_service, 'send',
        lambda **_kw: {'telegram': True})
    gravar_original = euromilhoes._gravar_estado

    def falhar_confirmacao(uri_arg, id_arg, estado, *args, **kwargs):
        if estado == 'confirmada':
            raise RuntimeError('falha simulada após aceitação externa')
        return gravar_original(uri_arg, id_arg, estado, *args, **kwargs)

    monkeypatch.setattr(euromilhoes, '_gravar_estado', falhar_confirmacao)
    with app.app_context():
        euromilhoes._processar_entregas(
            data_sorteio, {'date': data_sorteio.isoformat(), 'numbers': [1, 2, 3, 4, 5],
                           'stars': [1, 2], 'prizes': []}, uri, datetime.utcnow())
    with models.obter_sessao(uri) as sessao:
        entrega = sessao.get(models.EuromilhoesEntrega, entrega_id)
        assert entrega.estado == 'incerta'
        assert entrega.tentativas == 1
        assert entrega.proxima_tentativa is not None
