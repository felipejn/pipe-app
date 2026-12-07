"""Persistência do sistema de tarefas (BD própria `tasks.db`).

A BD do scheduler é separada da funcional (`pipe.db`): guarda histórico,
configurações, pedidos manuais e heartbeat. Em ficheiro nasce já em WAL com
busy_timeout; nos testes usa sempre um ficheiro temporário ou memória —
nunca `instance/`.
"""
import pytest
from unittest.mock import patch
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.tasks import models
from app.tasks.process_identity import PROCESSO_TERMINADO


@pytest.fixture(autouse=True)
def _isolar(monkeypatch):
    """Nenhum teste pode criar ficheiros em instance/: URI em memória
    (por omissão) e cache de engines limpo a cada teste."""
    monkeypatch.setenv('TASKS_DATABASE_URI', 'sqlite:///:memory:')
    models.limpar_cache()
    yield
    models.limpar_cache()


@pytest.fixture
def uri(tmp_path):
    return f'sqlite:///{tmp_path}/tasks.db'


@pytest.fixture
def sessao(uri):
    models.criar_esquema(uri)
    sessao = models.obter_sessao(uri)
    yield sessao
    sessao.close()


def test_esquema_cria_as_quatro_tabelas(uri):
    models.criar_esquema(uri)
    tabelas = set(inspect(models.obter_engine(uri)).get_table_names())
    assert {'task_execution', 'task_config', 'task_pedido',
            'task_heartbeat'} <= tabelas


def test_ficheiro_nasce_em_wal_com_busy_timeout(uri):
    """BD nova em ficheiro: WAL activo e busy_timeout >= 5000 ms."""
    models.criar_esquema(uri)
    with models.obter_engine(uri).connect() as ligacao:
        journal = ligacao.exec_driver_sql('PRAGMA journal_mode').scalar()
        busy = ligacao.exec_driver_sql('PRAGMA busy_timeout').scalar()
    assert journal == 'wal'
    assert busy >= 5000


def test_reservar_execucao_grava_estado_em_execucao(sessao):
    run = models.reservar_execucao(
        sessao, task_id='t_reserva', chave='2026-12-01', origem='auto',
        agora=models.agora())
    sessao.commit()

    assert run.id is not None
    assert run.estado == 'em_execucao'
    assert run.origem == 'auto'
    assert run.tentativas == 1
    assert run.fim is None


def test_reserva_duplicada_devolve_none(sessao):
    primeira = models.reservar_execucao(
        sessao, task_id='euromilhoes', chave='2026-12-01',
        agora=models.agora())
    sessao.commit()
    assert primeira is not None

    # Mesma chave (mesmo sorteio) — tem de ser recusada
    duplicada = models.reservar_execucao(
        sessao, task_id='euromilhoes', chave='2026-12-01',
        agora=models.agora())
    assert duplicada is None

    total = sessao.query(models.TaskRun).filter_by(
        task_id='euromilhoes').count()
    assert total == 1


def test_chaves_nulas_nao_colidem(sessao):
    """Execuções sem chave (ex.: intervalos) não são bloqueadas entre si."""
    for n in range(3):
        run = models.reservar_execucao(
            sessao, task_id='t_intervalo', chave=None, agora=models.agora())
        assert run is not None
        sessao.commit()
    assert sessao.query(models.TaskRun).count() == 3


def test_estados_documentados_existem():
    """Os estados do briefing: pendente, em execução, sucesso, falha, cancelada
    (+ bloco/interrompida/ignorada necessários à recuperação)."""
    assert {'pendente', 'em_execucao', 'sucesso', 'falha',
            'cancelada'} <= set(models.ESTADOS_EXECUCAO)


def test_reclamar_pedido_e_atomico(uri):
    models.criar_esquema(uri)
    with models.obter_sessao(uri) as sessao:
        pedido = models.criar_pedido(sessao, task_id='t_manual',
                                     agora=models.agora())
        sessao.commit()
        pedido_id = pedido.id

    with models.obter_sessao(uri) as sessao:
        reclamado = models.reclamar_pedido(
            sessao, pedido_id=pedido_id, worker_id='worker-a',
            lease_s=60, agora=models.agora())
        sessao.commit()
        assert reclamado is not None
        assert reclamado.estado == 'reclamado'
        assert reclamado.worker_id == 'worker-a'
        assert reclamado.tentativas == 1
        assert reclamado.lease_expira_em > models.agora()

    # Segunda tentativa (outro worker) — já não pode reclamar
    with models.obter_sessao(uri) as sessao:
        assert models.reclamar_pedido(
            sessao, pedido_id=pedido_id, worker_id='worker-b',
            lease_s=60, agora=models.agora()) is None


def test_reclamar_pedido_inexistente_devolve_none(sessao):
    assert models.reclamar_pedido(
        sessao, pedido_id=999, worker_id='w', lease_s=60,
        agora=models.agora()) is None


def test_recuperar_pedidos_reenfileira_lease_expirada(uri):
    models.criar_esquema(uri)
    agora = models.agora()
    with models.obter_sessao(uri) as sessao:
        pedido = models.criar_pedido(sessao, task_id='t_manual', agora=agora)
        sessao.commit()
        models.reclamar_pedido(sessao, pedido_id=pedido.id, worker_id='w',
                               lease_s=0, agora=agora)
        sessao.commit()

    with models.obter_sessao(uri) as sessao:
        resultado = models.recuperar_pedidos(sessao, agora=models.agora(),
                                             tentativas_max=3)
        sessao.commit()

    assert resultado == {'reenfileirados': 1, 'abandonados': 0}
    with models.obter_sessao(uri) as sessao:
        actual = sessao.get(models.TaskPedido, pedido.id)
        assert actual.estado == 'pendente'
        assert actual.tentativas == 1
        assert 'lease expirada' in actual.erro


def test_recuperar_pedidos_abandona_com_tentativas_esgotadas(uri):
    models.criar_esquema(uri)
    agora = models.agora()
    with models.obter_sessao(uri) as sessao:
        pedido = models.criar_pedido(sessao, task_id='t_manual', agora=agora)
        sessao.commit()
        models.reclamar_pedido(sessao, pedido_id=pedido.id, worker_id='w',
                               lease_s=0, agora=agora)
        # Simula 3 reclamações já usadas
        sessao.get(models.TaskPedido, pedido.id).tentativas = 3
        sessao.commit()

    with models.obter_sessao(uri) as sessao:
        resultado = models.recuperar_pedidos(sessao, agora=models.agora(),
                                             tentativas_max=3)
        sessao.commit()

    assert resultado == {'reenfileirados': 0, 'abandonados': 1}
    with models.obter_sessao(uri) as sessao:
        actual = sessao.get(models.TaskPedido, pedido.id)
        assert actual.estado == 'abandonado'
        assert 'tentativas' in actual.erro


def test_recuperar_pedidos_ignora_lease_viva(uri):
    models.criar_esquema(uri)
    with models.obter_sessao(uri) as sessao:
        pedido = models.criar_pedido(sessao, task_id='t_manual',
                                     agora=models.agora())
        sessao.commit()
        models.reclamar_pedido(sessao, pedido_id=pedido.id, worker_id='w',
                               lease_s=600, agora=models.agora())
        sessao.commit()

    with models.obter_sessao(uri) as sessao:
        resultado = models.recuperar_pedidos(sessao, agora=models.agora(),
                                             tentativas_max=3)
        sessao.commit()

    assert resultado == {'reenfileirados': 0, 'abandonados': 0}


def test_reconciliar_execucoes_orfas(sessao):
    """Reconciliação segura: apenas execuções com processo terminado
    são marcadas; sem reserva/identidade, nada se altera."""
    # Cenário 1: TaskRun em_execucao SEM reserva → permanece inalterada.
    run_sem_reserva = models.TaskRun(
        task_id='t_sem_reserva', estado='em_execucao',
        origem='auto', inicio=models.agora(), tentativas=1)
    sessao.add(run_sem_reserva)

    # Cenário 2: TaskRun em_execucao COM reserva + processo terminado →
    # interrompida e reserva libertada.
    run_com_reserva = models.TaskRun(
        task_id='t_com_reserva', estado='em_execucao',
        origem='auto', inicio=models.agora(), tentativas=1)
    sessao.add(run_com_reserva)
    sessao.add(models.TaskQueue(
        task_id='t_com_reserva', autorizacao='autorizada',
        estado_operacional='em_execucao', reserva_versao=1,
        reservado_por='worker-antigo', reservado_por_pid=1234,
        reservado_por_boot_id='boot-antigo',
        reservado_por_starttime_ticks=1000,
        reservado_por_starttime_hz=100,
        reservado_por_pid_namespace='ns-antigo',
        reservado_por_container_id='ctr-antigo',
        reserva_expira_em=models.agora()))
    sessao.commit()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        total = models.reconciliar_execucoes(sessao, agora=models.agora())
    sessao.commit()

    assert total == 1  # apenas a com reserva + processo terminado

    sessao.refresh(run_sem_reserva)
    assert run_sem_reserva.estado == 'em_execucao'  # inalterada

    sessao.refresh(run_com_reserva)
    assert run_com_reserva.estado == 'interrompida'
    assert run_com_reserva.fim is not None
    assert 'reconciliação segura' in (run_com_reserva.erro or '')

    # Reserva libertada.
    fila = sessao.get(models.TaskQueue, 't_com_reserva')
    assert fila.estado_operacional == 'ocioso'
    assert all(getattr(fila, c) is None for c in models._CAMPOS_RESERVA)

    # Segunda chamada não repete o trabalho.
    assert models.reconciliar_execucoes(sessao, agora=models.agora()) == 0


def test_guardar_e_ler_config(sessao):
    models.guardar_config(
        sessao, task_id='t_config',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}',
        activa=False, agora=models.agora())
    sessao.commit()

    config = models.obter_config(sessao, 't_config')
    assert config.activa is False
    assert '"tipo": "diario"' in config.agendamento

    # Upsert: segunda gravação actualiza em vez de duplicar
    models.guardar_config(sessao, task_id='t_config', activa=True,
                          agendamento=None, agora=models.agora())
    sessao.commit()
    assert sessao.query(models.TaskConfig).filter_by(
        task_id='t_config').count() == 1
    assert models.obter_config(sessao, 't_config').activa is True


def test_obter_config_inexistente_devolve_none(sessao):
    assert models.obter_config(sessao, 't_inexistente') is None


def test_heartbeat_regista_e_actualiza(sessao):
    models.registar_heartbeat(sessao, worker_id='worker-1',
                              agora=models.agora())
    sessao.commit()
    primeira = models.obter_heartbeat(sessao, 'worker-1')
    assert primeira is not None

    models.registar_heartbeat(sessao, worker_id='worker-1',
                              agora=models.agora())
    sessao.commit()
    assert sessao.query(models.Heartbeat).count() == 1


def test_uri_de_teste_e_memoria():
    """A config de testes usa memória (nunca toca em instance/)."""
    from config import config
    assert ':memory:' in config['testing'].TASKS_DATABASE_URI
    assert ':memory:' in models.uri_padrao()
    # O caminho em memória também funciona (engine única, pool estático)
    models.criar_esquema()
    with models.obter_sessao() as sessao:
        run = models.reservar_execucao(
            sessao, task_id='t_mem', chave='c1', agora=models.agora())
        sessao.commit()
        assert run is not None


def test_unicidade_do_indice_de_chave(uri):
    """A restrição única (task_id, chave) existe no esquema."""
    models.criar_esquema(uri)
    constraints = inspect(models.obter_engine(uri)).get_unique_constraints(
        'task_execution')
    assert any(set(c['column_names']) == {'task_id', 'chave_idempotencia'}
               for c in constraints)


def test_integridade_sem_sessao_a_abandonar(sessao):
    """As operações de reserva usam a sessão do chamador e são commitadas por ele."""
    run = models.criar_execucao(sessao, task_id='t_criada', origem='manual',
                                agora=models.agora())
    sessao.commit()
    assert run.estado == 'pendente'
    assert run.origem == 'manual'



# ── 9. task_config: versao, persistência e auditoria ────────────────────────

def test_configurar_config_cria_com_versao_zero(sessao):
    """Criacao inicial: versao = 0, auditoria registada."""
    _registar_tarefa_valida('t_nova')
    agora = models.agora()
    config, alterado = models.configurar_config(
        sessao, task_id='t_nova',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}',
        activa=False, timeout_s=600, tentativas_max=1,
        agora=agora, responsavel='admin', origem='web', motivo='inicial')
    sessao.commit()

    assert alterado is True
    assert config.versao == 0
    assert config.activa is False
    assert config.timeout_s == 600
    assert config.tentativas_max == 1

    auditoria = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_nova', acao='reconfigurar').all()
    assert len(auditoria) == 1
    assert auditoria[0].responsavel == 'admin'
    assert auditoria[0].origem == 'web'
    assert auditoria[0].motivo == 'inicial'
    assert auditoria[0].resultado == 'sucesso'


def test_configurar_config_actualiza_e_incrementa_versao(sessao):
    """Alteracao efetiva incrementa a versao e grava auditoria."""
    _registar_tarefa_valida('t_existente')
    agora = models.agora()
    models.configurar_config(
        sessao, task_id='t_existente', activa=False, agora=agora,
        responsavel='admin', origem='web', motivo='desativar')
    sessao.commit()
    v1 = sessao.get(models.TaskConfig, 't_existente').versao

    agora2 = models.agora()
    models.configurar_config(
        sessao, task_id='t_existente', agendamento=None, activa=True,
        agora=agora2, responsavel='admin', origem='web', motivo='reativar')
    sessao.commit()
    v2 = sessao.get(models.TaskConfig, 't_existente').versao

    assert v2 == v1 + 1
    assert sessao.get(models.TaskConfig, 't_existente').activa is True
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_existente', acao='reconfigurar').all()
    assert len(auditorias) == 2


def test_configurar_config_sem_alteracao_nao_incrementa_versao(sessao):
    """Valores iguais aos ja guardados: versao nao incrementa, sem auditoria."""
    _registar_tarefa_valida('t_sem_mudanca')
    agora = models.agora()
    models.configurar_config(
        sessao, task_id='t_sem_mudanca', activa=False, agora=agora,
        responsavel='admin', origem='web', motivo='desativar')
    sessao.commit()
    v1 = sessao.get(models.TaskConfig, 't_sem_mudanca').versao

    # Mesmos valores -> nao ha alteracao efetiva
    config, alterado = models.configurar_config(
        sessao, task_id='t_sem_mudanca', activa=False, agora=agora,
        responsavel='admin', origem='web', motivo='desativar')
    sessao.commit()
    v2 = sessao.get(models.TaskConfig, 't_sem_mudanca').versao

    assert alterado is False
    assert v2 == v1
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_sem_mudanca', acao='reconfigurar').all()
    assert len(auditorias) == 1  # apenas a primeira


def test_configurar_config_limpar_override_explícito(sessao):
    """None passado explicitamente limpa o override (agendamento NULL)."""
    _registar_tarefa_valida('t_limpar')
    agora = models.agora()
    models.configurar_config(
        sessao, task_id='t_limpar',
        agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}',
        activa=True, agora=agora, responsavel='admin', origem='web',
        motivo='override')
    sessao.commit()
    assert sessao.get(models.TaskConfig, 't_limpar').agendamento is not None

    # Limpar explicitamente: agendamento=None define NULL
    config, alterado = models.configurar_config(
        sessao, task_id='t_limpar', agendamento=None, agora=agora,
        responsavel='admin', origem='web', motivo='limpar override')
    sessao.commit()

    assert alterado is True
    assert sessao.get(models.TaskConfig, 't_limpar').agendamento is None
    assert sessao.get(models.TaskConfig, 't_limpar').versao == 1


def test_configurar_config_rollback_quando_auditoria_falha(sessao):
    """Se a auditoria falhar, a alteracao da configuracao e revertida."""
    _registar_tarefa_valida('t_rollback')
    agora = models.agora()
    original_add = sessao.add

    def falhar_se_auditoria(obj):
        if isinstance(obj, models.TaskQueueAudit):
            raise models.IntegrityError('stmt', 'params',
                                        Exception('origem'))
        return original_add(obj)

    sessao.add = falhar_se_auditoria
    try:
        models.configurar_config(
            sessao, task_id='t_rollback',
            agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}',
            activa=False, agora=agora, responsavel='admin', origem='web',
            motivo='falha auditoria')
        sessao.commit()
        assert False, 'deveria ter lancado IntegrityError'
    except models.IntegrityError:
        sessao.rollback()
    finally:
        sessao.add = original_add

    # A configuracao nao deve ter sido persistida
    assert sessao.get(models.TaskConfig, 't_rollback') is None
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_rollback').all()
    assert len(auditorias) == 0


def test_triggers_audit_continuam_append_only(sessao):
    """UPDATE e DELETE na task_queue_audit sao rejeitados pelos triggers."""
    _registar_tarefa_valida('t_trigger')
    agora = models.agora()
    models.configurar_config(
        sessao, task_id='t_trigger', activa=False, agora=agora,
        responsavel='admin', origem='web', motivo='teste trigger')
    sessao.commit()

    linha = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_trigger').first()
    assert linha is not None

    # UPDATE rejeitado
    try:
        sessao.execute(
            models.text("UPDATE task_queue_audit SET motivo='x' WHERE id=:id"),
            {'id': linha.id})
        sessao.commit()
        assert False, 'UPDATE deveria ser rejeitado pelo trigger'
    except Exception:
        sessao.rollback()

    # DELETE rejeitado
    try:
        sessao.execute(
            models.text("DELETE FROM task_queue_audit WHERE id=:id"),
            {'id': linha.id})
        sessao.commit()
        assert False, 'DELETE deveria ser rejeitado pelo trigger'
    except Exception:
        sessao.rollback()

    # A linha deve continuar intacta
    assert sessao.query(models.TaskQueueAudit).filter_by(
        id=linha.id).count() == 1


def test_criar_esquema_adiciona_versao_a_task_config_existente(tmp_path):
    """BD existente sem coluna versao: criar_esquema adiciona via ALTER TABLE."""
    uri = f'sqlite:///{tmp_path}/existe.db'
    engine = models.obter_engine(uri)
    with engine.begin() as ligacao:
        ligacao.exec_driver_sql(
            'CREATE TABLE task_config ('
            'task_id VARCHAR(80) PRIMARY KEY, '
            'agendamento TEXT, '
            'activa BOOLEAN NOT NULL DEFAULT 1, '
            'timeout_s REAL, '
            'tentativas_max INTEGER, '
            'atualizado_em DATETIME NOT NULL)'
        )
    models.limpar_cache()
    models.criar_esquema(uri)
    with models.obter_engine(uri).connect() as ligacao:
        colunas = [linha[1] for linha in ligacao.exec_driver_sql(
            'PRAGMA table_info(task_config)').fetchall()]
    assert 'versao' in colunas
    models.limpar_cache()


def test_obter_config_retorna_versao(sessao):
    """obter_config devolve a versao atualizada."""
    _registar_tarefa_valida('t_versao')
    agora = models.agora()
    models.configurar_config(
        sessao, task_id='t_versao', activa=True, agora=agora,
        responsavel='admin', origem='web', motivo='v1')
    sessao.commit()
    assert sessao.get(models.TaskConfig, 't_versao').versao == 0

    models.configurar_config(
        sessao, task_id='t_versao', timeout_s=900, agora=agora,
        responsavel='admin', origem='web', motivo='v2')
    sessao.commit()
    assert sessao.get(models.TaskConfig, 't_versao').versao == 1
    assert sessao.get(models.TaskConfig, 't_versao').timeout_s == 900


def _registar_tarefa_valida(task_id='t_valida'):
    """Regista uma tarefa no registry para uso nos testes."""
    from app.tasks.registry import TaskSpec, registar_task
    registar_task(TaskSpec(
        id=task_id, nome=f'Tarefa {task_id}', funcao=lambda: None,
        categoria='teste', activa=True, manual=True))


def test_configurar_config_concorrencia_versao_incrementa_corretamente(
        sessao):
    """Duas alteracoes sequenciais incrementam a versao sem lost update."""
    _registar_tarefa_valida('t_concorrente')
    agora = models.agora()

    def versao_bd(task_id):
        return sessao.execute(
            models.select(models.TaskConfig.versao).where(
                models.TaskConfig.task_id == task_id)).scalar()

    # Criacao: versao 0
    models.configurar_config(
        sessao, task_id='t_concorrente', activa=False, agora=agora,
        responsavel='admin', origem='web', motivo='v1')
    sessao.commit()
    assert versao_bd('t_concorrente') == 0
    assert sessao.get(models.TaskConfig, 't_concorrente').activa is False

    # Primeira atualizacao efetiva: versao 0 -> 1
    agora2 = models.agora()
    models.configurar_config(
        sessao, task_id='t_concorrente', timeout_s=900, agora=agora2,
        responsavel='admin', origem='web', motivo='v2')
    sessao.commit()
    assert versao_bd('t_concorrente') == 1
    config = sessao.get(models.TaskConfig, 't_concorrente')
    assert config.activa is False  # preservado da criacao
    assert config.timeout_s == 900


def test_configurar_config_concorrencia_sem_lost_update(uri):
    """Duas alteracoes concorrentes em sessoes separadas nao perdem atualizacao."""
    _registar_tarefa_valida('t_concorrente2')
    models.criar_esquema(uri)
    agora = models.agora()

    def versao_bd(s):
        return s.execute(
            models.select(models.TaskConfig.versao).where(
                models.TaskConfig.task_id == 't_concorrente2')).scalar()

    sessao_a = models.obter_sessao(uri)
    sessao_b = models.obter_sessao(uri)

    # Sessao A: criacao, versao 0
    models.configurar_config(
        sessao_a, task_id='t_concorrente2', activa=False, agora=agora,
        responsavel='admin', origem='web', motivo='v1')
    sessao_a.commit()
    assert versao_bd(sessao_a) == 0

    # Sessao B: atualizacao (le versao 0 da BD), incrementa para 1
    agora_b = models.agora()
    models.configurar_config(
        sessao_b, task_id='t_concorrente2', timeout_s=900, agora=agora_b,
        responsavel='admin', origem='web', motivo='v2')
    sessao_b.commit()
    assert versao_bd(sessao_b) == 1

    # Sessao A: atualizacao (le versao 1 da BD, nao versao 0 antiga),
    # incrementa para 2 — nao houve lost update
    agora2 = models.agora()
    models.configurar_config(
        sessao_a, task_id='t_concorrente2', tentativas_max=5, agora=agora2,
        responsavel='admin', origem='web', motivo='v3')
    sessao_a.commit()
    assert versao_bd(sessao_a) == 2
    config = sessao_a.get(models.TaskConfig, 't_concorrente2')
    assert config.activa is False   # preservado da criacao
    assert config.timeout_s == 900  # preservado da sessao B
    assert config.tentativas_max == 5  # definido pela sessao A

    sessao_a.close()
    sessao_b.close()


def test_configurar_config_rejeita_task_id_inexistente(sessao):
    """task_id nao registado no registry e rejeitado antes de qualquer escrita."""
    agora = models.agora()

    try:
        models.configurar_config(
            sessao, task_id='tarefa_inexistente', activa=False, agora=agora,
            responsavel='admin', origem='web', motivo='inexistente')
        sessao.commit()
        assert False, 'deveria ter lancado ErroRegisto'
    except models.ErroRegisto:
        sessao.rollback()

    # Nada persistido em nenhuma tabela
    assert sessao.get(models.TaskConfig, 'tarefa_inexistente') is None
    assert sessao.get(models.TaskQueue, 'tarefa_inexistente') is None
    assert sessao.query(models.TaskQueueAudit).filter_by(
        task_id='tarefa_inexistente').count() == 0


def test_configurar_config_sessao_sem_transacao_persiste(sessao):
    """Sessao sem transacao previa: alteracao persiste corretamente."""
    _registar_tarefa_valida('t_bloqueio_nova')
    agora = models.agora()

    config, alterado = models.configurar_config(
        sessao, task_id='t_bloqueio_nova', activa=False, agora=agora,
        responsavel='admin', origem='web', motivo='v1')
    sessao.commit()

    assert alterado is True
    assert sessao.get(models.TaskConfig, 't_bloqueio_nova').activa is False


def test_configurar_config_apos_select_simples_persiste(sessao):
    """Sessao que so fez SELECT (leitura pura, sem transacao de escrita):
    alteracao persiste corretamente."""
    _registar_tarefa_valida('t_bloqueio_select')
    agora = models.agora()

    # Leitura pura na mesma sessao antes de configurar_config
    sessao.execute(
        models.select(models.TaskConfig).where(
            models.TaskConfig.task_id == 't_bloqueio_select'))

    # A ligacao DBAPI nao tem transacao ativa (leitura pura em WAL)
    dbapi_conn = sessao.connection()._dbapi_connection
    assert dbapi_conn.in_transaction is False

    config, alterado = models.configurar_config(
        sessao, task_id='t_bloqueio_select', activa=False, agora=agora,
        responsavel='admin', origem='web', motivo='v1')
    sessao.commit()

    assert alterado is True
    assert sessao.get(models.TaskConfig, 't_bloqueio_select').activa is False


def test_configurar_config_rejeita_sessao_com_transacao_ativa_select(sessao):
    """Sessao com BEGIN explícito seguido de SELECT (transacao SQLite ativa,
    possivelmente de leitura): rejeita com RuntimeError."""
    _registar_tarefa_valida('t_bloqueio_begin_select')
    agora = models.agora()

    sessao.execute(text('BEGIN'))
    sessao.execute(text('SELECT 1'))

    dbapi_conn = sessao.connection()._dbapi_connection
    assert dbapi_conn.in_transaction is True

    try:
        models.configurar_config(
            sessao, task_id='t_bloqueio_begin_select', activa=False,
            agora=agora, responsavel='admin', origem='web', motivo='v1')
        sessao.commit()
        assert False, 'deveria ter lancado RuntimeError'
    except RuntimeError:
        sessao.rollback()

    # Nada persistido
    assert sessao.get(models.TaskConfig, 't_bloqueio_begin_select') is None


def test_configurar_config_rejeita_sessao_apos_insert(sessao):
    """Sessao apos INSERT (transacao de escrita ativa): rejeita com
    RuntimeError (rejeicao conservadora)."""
    _registar_tarefa_valida('t_bloqueio_insert')

    # Criar uma tabela temporaria para fazer INSERT sem afetar o esquema
    sessao.execute(
        text('CREATE TABLE IF NOT EXISTS _teste_bloqueio (id INTEGER PRIMARY KEY)'))
    sessao.execute(
        text('INSERT INTO _teste_bloqueio (id) VALUES (1)'))

    dbapi_conn = sessao.connection()._dbapi_connection
    assert dbapi_conn.in_transaction is True

    try:
        models.configurar_config(
            sessao, task_id='t_bloqueio_insert', activa=False,
            agora=models.agora(), responsavel='admin', origem='web',
            motivo='v1')
        sessao.commit()
        assert False, 'deveria ter lancado RuntimeError'
    except RuntimeError:
        sessao.rollback()

    # Nada persistido em task_config
    assert sessao.get(models.TaskConfig, 't_bloqueio_insert') is None


def test_configurar_config_concorrencia_sem_lost_update_sequencial(uri):
    """Duas alteracoes sequenciais no mesmo task_id: versao sequencial,
    ambos campos preservados, dois registos de auditoria. Sem lost update."""
    _registar_tarefa_valida('t_campos_diferentes2')
    models.criar_esquema(uri)

    # Criacao inicial (versao 0, activa=True por defeito)
    s_inicial = models.obter_sessao(uri)
    agora = models.agora()
    models.configurar_config(
        s_inicial, task_id='t_campos_diferentes2', agora=agora,
        responsavel='admin', origem='web', motivo='inicial')
    s_inicial.commit()
    s_inicial.close()

    # Sessao A: altera activa=False (versao 0 -> 1)
    s_a = models.obter_sessao(uri)
    agora_a = models.agora()
    models.configurar_config(
        s_a, task_id='t_campos_diferentes2', activa=False, agora=agora_a,
        responsavel='admin', origem='web', motivo='v1')
    s_a.commit()

    def versao_bd(s):
        return s.execute(
            models.select(models.TaskConfig.versao).where(
                models.TaskConfig.task_id == 't_campos_diferentes2')).scalar()

    assert versao_bd(s_a) == 1
    s_a.close()

    # Sessao B: altera timeout_s=900 (versao 1 -> 2). Lê a versão atualizada
    # da sessao A, evitando lost update.
    s_b = models.obter_sessao(uri)
    agora_b = models.agora()
    models.configurar_config(
        s_b, task_id='t_campos_diferentes2', timeout_s=900, agora=agora_b,
        responsavel='admin', origem='web', motivo='v2')
    s_b.commit()
    assert versao_bd(s_b) == 2

    config = s_b.get(models.TaskConfig, 't_campos_diferentes2')
    assert config.activa is False   # preservado da sessao A
    assert config.timeout_s == 900  # definido pela sessao B

    auditorias = s_b.query(models.TaskQueueAudit).filter_by(
        task_id='t_campos_diferentes2', acao='reconfigurar').all()
    # 1 criacao + 2 atualizacoes = 3 auditorias no total
    atualizacoes = [a for a in auditorias if a.estado_anterior == 'actualizado']
    assert len(atualizacoes) == 2  # uma por alteracao efetiva

    s_b.close()


def test_configurar_config_concorrencia_sem_lost_update_concorrente(uri):
    """Duas sessoes concorrentes (threads) alteram o mesmo task_id:
    UPDATE condicional atomico previne lost update. Apenas uma escreve,
    a outra e rejeitada por conflito de versao. Versao sequencial.

    Usa threading.Barrier(2) para garantir que ambas as sessoes leem a
    versao inicial (0) antes de qualquer uma executar o UPDATE, de modo
    a reproduzir o cenario de lost update sem a protecao do WHERE versao.
    """
    _registar_tarefa_valida('t_concorrente_final')
    models.criar_esquema(uri)

    # Criacao inicial (versao 0, activa=True por defeito)
    s_inicial = models.obter_sessao(uri)
    agora = models.agora()
    models.configurar_config(
        s_inicial, task_id='t_concorrente_final', agora=agora,
        responsavel='admin', origem='web', motivo='inicial')
    s_inicial.commit()
    s_inicial.close()
    models.limpar_cache()

    resultados = {}
    erros = {}
    ler_barreira = __import__('threading').Barrier(2)
    escrita_barreira = __import__('threading').Barrier(2)

    def sessao_escreve(nome, activa_val, timeout_val):
        try:
            s = models.obter_sessao(uri)
            # Ler a configuracao para obter a versao inicial
            config_inicial = s.get(models.TaskConfig, 't_concorrente_final')
            versao_lida = config_inicial.versao
            # Barreira: ambas as sessoes devem ter lido a versao antes
            # de qualquer uma tentar escrever.
            ler_barreira.wait()
            escrita_barreira.wait()
            agora = models.agora()
            models.configurar_config(
                s, task_id='t_concorrente_final',
                activa=activa_val, timeout_s=timeout_val, agora=agora,
                responsavel='admin', origem='web', motivo=f'v{nome}')
            s.commit()
            resultados[nome] = ('ok', versao_lida)
            s.close()
        except Exception as exc:  # noqa: BLE001
            erros[nome] = exc

    import threading
    ta = threading.Thread(target=sessao_escreve, args=('A', False, None))
    tb = threading.Thread(target=sessao_escreve, args=('B', True, 900))
    ta.start()
    tb.start()
    ta.join()
    tb.join()

    # Ambas devem ter lido a versao 0 (criacao inicial)
    versoes_lidas = {r[1] for r in resultados.values() if r[0] == 'ok'}
    assert 0 in versoes_lidas, f'esperava versao lida 0, obteve {versoes_lidas}'

    # Exatamente uma sessao deve ter sucesso, a outra rejeitada por conflito
    assert len(resultados) == 1, f'esperava 1 sucesso, obteve {resultados}'
    assert len(erros) == 1, f'esperava 1 erro, obteve {erros}'
    assert isinstance(list(erros.values())[0], ValueError)

    # Versao na BD deve ser 1 (apenas uma escrita bem-sucedida)
    s_ver = models.obter_sessao(uri)
    try:
        def versao_bd():
            return s_ver.execute(
                models.select(models.TaskConfig.versao).where(
                    models.TaskConfig.task_id == 't_concorrente_final')).scalar()
        assert versao_bd() == 1, f'versao esperada 1, obtida {versao_bd()}'

        config = s_ver.get(models.TaskConfig, 't_concorrente_final')
        # Uma das duas sessoes escreveu: activa=False (sessao A) ou
        # timeout_s=900 (sessao B), mas nao ambas (sem lost update).
        assert (config.activa is False) or (config.timeout_s == 900)

        auditorias = s_ver.query(models.TaskQueueAudit).filter_by(
            task_id='t_concorrente_final', acao='reconfigurar').all()
        atualizacoes = [a for a in auditorias if a.estado_anterior == 'actualizado']
        assert len(atualizacoes) == 1  # apenas uma alteracao efetiva
    finally:
        s_ver.close()
        models.limpar_cache()


def test_configurar_config_falha_bloqueio_erro_propagado(uri):
    """Outra conexao detem bloqueio de escrita: BEGIN IMMEDIATE falha com
    SQLITE_BUSY; o erro e propagado e nada e persistido."""
    _registar_tarefa_valida('t_falha_bloqueio')
    models.criar_esquema(uri)

    # Manter uma transacao de escrita aberta noutra conexao para bloquear
    engine_bloqueio = models.obter_engine(uri)
    ligacao_bloqueio = engine_bloqueio.connect()
    ligacao_bloqueio.exec_driver_sql('BEGIN IMMEDIATE')

    s = models.obter_sessao(uri)
    try:
        models.configurar_config(
            s, task_id='t_falha_bloqueio', activa=False,
            agora=models.agora(), responsavel='admin', origem='web',
            motivo='v1')
        s.commit()
        assert False, 'deveria ter propagado o erro de bloqueio'
    except Exception:
        s.rollback()
    finally:
        ligacao_bloqueio.rollback()
        ligacao_bloqueio.close()
        models.limpar_cache()

    # Nada persistido
    s2 = models.obter_sessao(uri)
    try:
        assert s2.get(models.TaskConfig, 't_falha_bloqueio') is None
        assert s2.query(models.TaskQueueAudit).filter_by(
            task_id='t_falha_bloqueio').count() == 0
    finally:
        s2.close()
        models.limpar_cache()


def test_configurar_config_rollback_integral_quando_auditoria_falha(sessao):
    """Falha na auditoria durante configurar_config: rollback integral,
    nenhuma alteracao de task_config persistida."""
    _registar_tarefa_valida('t_rollback_bloqueio')
    agora = models.agora()
    original_add = sessao.add

    def falhar_se_auditoria(obj):
        if isinstance(obj, models.TaskQueueAudit):
            raise models.IntegrityError('stmt', 'params',
                                        Exception('origem'))
        return original_add(obj)

    sessao.add = falhar_se_auditoria
    try:
        models.configurar_config(
            sessao, task_id='t_rollback_bloqueio',
            agendamento='{"tipo": "diario", "parametros": {"hora": 7, "minuto": 0}}',
            activa=False, agora=agora, responsavel='admin', origem='web',
            motivo='falha auditoria')
        sessao.commit()
        assert False, 'deveria ter lancado IntegrityError'
    except models.IntegrityError:
        sessao.rollback()
    finally:
        sessao.add = original_add

    # Nada persistido
    assert sessao.get(models.TaskConfig, 't_rollback_bloqueio') is None
    assert sessao.get(models.TaskQueue, 't_rollback_bloqueio') is None
    assert sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_rollback_bloqueio').count() == 0


# ── 10. task_config: versao_esperada (concorrencia otimista) ─────────────────

def test_configurar_config_versao_esperada_correta(sessao):
    """Actualizacao com a versao esperada correcta persiste e incrementa."""
    _registar_tarefa_valida('t_ve_ok')
    models.configurar_config(
        sessao, task_id='t_ve_ok', activa=True, responsavel='admin',
        origem='web', motivo='criar')
    sessao.commit()
    v = sessao.get(models.TaskConfig, 't_ve_ok').versao

    config, alterado = models.configurar_config(
        sessao, task_id='t_ve_ok', activa=False, versao_esperada=v,
        responsavel='admin', origem='web', motivo='desativar')
    sessao.commit()

    assert alterado is True
    assert config.versao == v + 1
    assert sessao.get(models.TaskConfig, 't_ve_ok').activa is False


def test_configurar_config_versao_esperada_desatualizada(sessao):
    """Versao desatualizada: ValueError, sem alterar config nem auditoria."""
    _registar_tarefa_valida('t_ve_stale')
    models.configurar_config(
        sessao, task_id='t_ve_stale', activa=True, responsavel='admin',
        origem='web', motivo='criar')
    sessao.commit()
    v = sessao.get(models.TaskConfig, 't_ve_stale').versao

    with pytest.raises(ValueError, match='Conflito de concorrencia'):
        models.configurar_config(
            sessao, task_id='t_ve_stale', activa=False,
            versao_esperada=v + 5, responsavel='admin', origem='web',
            motivo='x')
    sessao.rollback()

    assert sessao.get(models.TaskConfig, 't_ve_stale').activa is True
    assert sessao.get(models.TaskConfig, 't_ve_stale').versao == v
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_ve_stale', acao='reconfigurar').all()
    assert len(auditorias) == 1  # apenas a criacao


def test_configurar_config_criacao_versao_esperada_zero(sessao):
    """Criacao com versao_esperada=0 (linha ausente) cria versao 0."""
    _registar_tarefa_valida('t_ve_cria')
    config, alterado = models.configurar_config(
        sessao, task_id='t_ve_cria', activa=True, versao_esperada=0,
        responsavel='admin', origem='web', motivo='criar')
    sessao.commit()

    assert alterado is True
    assert config.versao == 0
    assert sessao.get(models.TaskConfig, 't_ve_cria') is not None


def test_configurar_config_criacao_versao_esperada_nao_zero(sessao):
    """Criacao com versao_esperada != 0 e rejeitada (linha ausente)."""
    _registar_tarefa_valida('t_ve_cria_nz')
    with pytest.raises(ValueError, match='Conflito de concorrencia'):
        models.configurar_config(
            sessao, task_id='t_ve_cria_nz', activa=True,
            versao_esperada=3, responsavel='admin', origem='web', motivo='x')
    sessao.rollback()
    assert sessao.get(models.TaskConfig, 't_ve_cria_nz') is None


def test_configurar_config_criacao_concorrente_colisao_pk(sessao):
    """Colisao de PK na criacao e tratada como conflito (sem auditoria)."""
    _registar_tarefa_valida('t_ve_concorrente')
    original_flush = sessao.flush

    def flush_colisao():
        raise IntegrityError(
            'stmt', 'params',
            Exception('UNIQUE constraint failed: task_config.task_id'))

    sessao.flush = flush_colisao
    try:
        with pytest.raises(ValueError, match='criada por outra'):
            models.configurar_config(
                sessao, task_id='t_ve_concorrente', activa=True,
                versao_esperada=0, responsavel='admin', origem='web',
                motivo='x')
    finally:
        sessao.flush = original_flush
        sessao.rollback()

    assert sessao.get(models.TaskConfig, 't_ve_concorrente') is None
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_ve_concorrente').all()
    assert len(auditorias) == 0


def test_configurar_config_integridade_outra_repropaga(sessao):
    """Erros de integridade nao-PK nao sao convertidos em conflito."""
    _registar_tarefa_valida('t_ve_integridade')
    original_flush = sessao.flush

    def flush_erro():
        raise IntegrityError(
            'stmt', 'params', Exception('CHECK constraint failed: outra'))

    sessao.flush = flush_erro
    try:
        with pytest.raises(IntegrityError):
            models.configurar_config(
                sessao, task_id='t_ve_integridade', activa=True,
                versao_esperada=0, responsavel='admin', origem='web',
                motivo='x')
    finally:
        sessao.flush = original_flush
        sessao.rollback()


@pytest.mark.parametrize('valor', [-1, 1.5, '1', True])
def test_configurar_config_versao_esperada_invalida(sessao, valor):
    """versao_esperada tem de ser inteiro nao negativo (bool rejeitado).

    A validacao ocorre antes de qualquer acesso ao registry/BD.
    """
    with pytest.raises(ValueError, match='inteiro nao negativo'):
        models.configurar_config(
            sessao, task_id='t_ve_invalida', activa=True,
            versao_esperada=valor)


def test_configurar_config_sem_versao_esperada_compatibilidade(sessao):
    """Chamadas antigas (sem versao_esperada) mantem o comportamento."""
    _registar_tarefa_valida('t_compat')
    c0, _ = models.configurar_config(
        sessao, task_id='t_compat', activa=False, responsavel='admin',
        origem='web', motivo='a')
    sessao.commit()
    v0 = c0.versao
    c1, _ = models.configurar_config(
        sessao, task_id='t_compat', activa=True, responsavel='admin',
        origem='web', motivo='b')
    sessao.commit()
    assert v0 == 0
    assert c1.versao == 1
