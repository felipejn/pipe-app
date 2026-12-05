"""Testes isolados da Etapa 1: modelo TaskQueue, TaskQueueAudit e triggers de
proteção da auditoria.

Toda a base de dados é temporária (memória ou ficheiro em tmp_path) — nunca
toca em instance/ nem em bases de dados de produção.
"""
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.tasks import models


@pytest.fixture(autouse=True)
def _isolar(monkeypatch):
    """Nenhum teste cria ficheiros em instance/: URI em memória por omissão
    e cache de engines limpo a cada teste."""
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


def _tabelas(engine):
    insp = inspect(engine)
    return set(insp.get_table_names())


def _triggers(engine):
    with engine.connect() as ligacao:
        rows = ligacao.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        ).fetchall()
    return {row[0] for row in rows}


def _reserva_completa() -> dict:
    return dict(
        reservado_por='worker-1',
        reservado_por_pid=1234,
        reservado_por_boot_id='boot-abc',
        reservado_por_starttime_ticks=5678,
        reservado_por_starttime_hz=100,
        reservado_por_pid_namespace='ns-1',
        reservado_por_container_id='ctr-1',
        reserva_expira_em=models.agora(),
    )


def _tarefa_base(task_id='t1', estado_operacional='ocioso', **extra):
    dados = dict(
        task_id=task_id,
        autorizacao='bloqueada',
        ordem_ativacao=1,
        estado_operacional=estado_operacional,
        reserva_versao=0,
        criado_em=models.agora(),
        atualizado_em=models.agora(),
    )
    dados.update(extra)
    return dados


# ── 1. Criação das duas tabelas ────────────────────────────────────────────

def test_esquema_cria_tabelas_fila(uri):
    models.criar_esquema(uri)
    tabelas = _tabelas(models.obter_engine(uri))
    assert 'task_queue' in tabelas
    assert 'task_queue_audit' in tabelas


def test_tabela_task_queue_tem_colunas_essenciais(uri):
    models.criar_esquema(uri)
    cols = {c['name'] for c in inspect(models.obter_engine(uri)).get_columns(
        'task_queue')}
    esperadas = {
        'task_id', 'autorizacao', 'ordem_ativacao', 'estado_operacional',
        'reserva_versao', 'reservado_por', 'reservado_por_pid',
        'reservado_por_boot_id', 'reservado_por_starttime_ticks',
        'reservado_por_starttime_hz', 'reservado_por_pid_namespace',
        'reservado_por_container_id', 'reserva_expira_em', 'criado_em',
        'atualizado_em',
    }
    assert esperadas <= cols


def test_tabela_task_queue_audit_tem_colunas_essenciais(uri):
    models.criar_esquema(uri)
    cols = {c['name'] for c in inspect(models.obter_engine(uri)).get_columns(
        'task_queue_audit')}
    esperadas = {
        'id', 'task_id', 'acao', 'estado_anterior', 'estado_novo',
        'ocorrido_em', 'responsavel', 'origem', 'motivo', 'resultado', 'erro',
        'execucao_id', 'reserva_versao', 'identidade_processo_json',
        'detalhes',
    }
    assert esperadas <= cols


# ── 2. Criação dos dois triggers ───────────────────────────────────────────

def test_triggers_auditoria_criados(uri):
    models.criar_esquema(uri)
    triggers = _triggers(models.obter_engine(uri))
    assert 'task_queue_audit_protege_update' in triggers
    assert 'task_queue_audit_protege_delete' in triggers


# ── 3. Inserção de uma tarefa válida em estado ocioso ──────────────────────

def test_inserir_tarefa_valida_ocioso(sessao):
    sessao.add(models.TaskQueue(**_tarefa_base('t1', 'ocioso')))
    sessao.commit()

    linha = sessao.get(models.TaskQueue, 't1')
    assert linha is not None
    assert linha.estado_operacional == 'ocioso'
    assert linha.autorizacao == 'bloqueada'
    assert linha.reserva_versao == 0


# ── 4. Rejeição de em_execucao sem reserva completa ────────────────────────

def test_em_execucao_sem_reserva_completa_rejeitada(sessao):
    sessao.add(models.TaskQueue(
        **_tarefa_base('t2', 'em_execucao', reservado_por='worker-1')))
    try:
        sessao.flush()
        sessao.rollback()
        pytest.fail('esperava IntegrityError por reserva incompleta')
    except IntegrityError:
        sessao.rollback()


# ── 5. Aceitação de em_execucao com reserva completa ───────────────────────

def test_em_execucao_com_reserva_completa_aceite(sessao):
    sessao.add(models.TaskQueue(
        **_tarefa_base('t3', 'em_execucao', reserva_versao=1, **_reserva_completa())))
    sessao.commit()
    assert sessao.get(models.TaskQueue, 't3').estado_operacional == 'em_execucao'


# ── 6. Aceitação de incerta com reserva completa ───────────────────────────

def test_incerta_com_reserva_completa_aceite(sessao):
    sessao.add(models.TaskQueue(
        **_tarefa_base('t4', 'incerta', reserva_versao=2, **_reserva_completa())))
    sessao.commit()
    assert sessao.get(models.TaskQueue, 't4').estado_operacional == 'incerta'


# ── 7. Aceitação de incerta com todos os campos vazios ─────────────────────

def test_incerta_com_todos_campos_vazios_aceite(sessao):
    sessao.add(models.TaskQueue(**_tarefa_base('t5', 'incerta')))
    sessao.commit()
    assert sessao.get(models.TaskQueue, 't5').estado_operacional == 'incerta'


# ── 8. Rejeição de incerta com reserva parcialmente preenchida ─────────────

def test_incerta_reserva_parcial_rejeitada(sessao):
    sessao.add(models.TaskQueue(
        **_tarefa_base('t6', 'incerta', reservado_por='worker-1')))
    try:
        sessao.flush()
        sessao.rollback()
        pytest.fail('esperava IntegrityError por reserva parcial em incerta')
    except IntegrityError:
        sessao.rollback()


# ── 9. Rejeição de estados não permitidos ──────────────────────────────────

def test_autorizacao_invalida_rejeitada(sessao):
    sessao.add(models.TaskQueue(
        **_tarefa_base('t7', 'ocioso', autorizacao='invalida')))
    try:
        sessao.flush()
        sessao.rollback()
        pytest.fail('esperava IntegrityError por autorização inválida')
    except IntegrityError:
        sessao.rollback()


def test_estado_operacional_invalido_rejeitado(sessao):
    sessao.add(models.TaskQueue(
        **_tarefa_base('t8', 'estado_inexistente')))
    try:
        sessao.flush()
        sessao.rollback()
        pytest.fail('esperava IntegrityError por estado operacional inválido')
    except IntegrityError:
        sessao.rollback()


# ── 10. Rejeição de UPDATE em task_queue_audit ─────────────────────────────

def test_update_audit_rejeitado(uri):
    models.criar_esquema(uri)
    with models.obter_sessao(uri) as sessao:
        sessao.add(models.TaskQueue(**_tarefa_base('t9', 'ocioso')))
        sessao.add(models.TaskQueueAudit(
            task_id='t9', acao='teste', estado_anterior=None,
            estado_novo='ocioso', ocorrido_em=models.agora(),
            responsavel='sistema', origem='auto', resultado='sucesso'))
        sessao.commit()
        audit_id = sessao.query(models.TaskQueueAudit).first().id

    with models.obter_sessao(uri) as sessao:
        registo = sessao.get(models.TaskQueueAudit, audit_id)
        registo.resultado = 'alterado'
        try:
            sessao.commit()
            sessao.rollback()
            pytest.fail('esperava IntegrityError por UPDATE na auditoria')
        except IntegrityError:
            sessao.rollback()


# ── 11. Rejeição de DELETE em task_queue_audit ─────────────────────────────

def test_delete_audit_rejeitado(uri):
    models.criar_esquema(uri)
    with models.obter_sessao(uri) as sessao:
        sessao.add(models.TaskQueue(**_tarefa_base('t10', 'ocioso')))
        sessao.add(models.TaskQueueAudit(
            task_id='t10', acao='teste', estado_anterior=None,
            estado_novo='ocioso', ocorrido_em=models.agora(),
            responsavel='sistema', origem='auto', resultado='sucesso'))
        sessao.commit()
        audit_id = sessao.query(models.TaskQueueAudit).first().id

    with models.obter_sessao(uri) as sessao:
        registo = sessao.get(models.TaskQueueAudit, audit_id)
        sessao.delete(registo)
        try:
            sessao.commit()
            sessao.rollback()
            pytest.fail('esperava IntegrityError por DELETE na auditoria')
        except IntegrityError:
            sessao.rollback()


# ── 12. Registos de auditoria permanecem intactos após tentativas ──────────

def test_registos_audit_permanecem_intactos(uri):
    models.criar_esquema(uri)
    with models.obter_sessao(uri) as sessao:
        sessao.add(models.TaskQueue(**_tarefa_base('t11', 'ocioso')))
        sessao.add(models.TaskQueueAudit(
            task_id='t11', acao='teste', estado_anterior=None,
            estado_novo='ocioso', ocorrido_em=models.agora(),
            responsavel='sistema', origem='auto', resultado='sucesso'))
        sessao.commit()
        audit_id = sessao.query(models.TaskQueueAudit).first().id

    # Tentativas falhadas de alterar e eliminar
    with models.obter_sessao(uri) as sessao:
        registo = sessao.get(models.TaskQueueAudit, audit_id)
        registo.resultado = 'alterado'
        try:
            sessao.commit()
        except IntegrityError:
            sessao.rollback()

    with models.obter_sessao(uri) as sessao:
        registo = sessao.get(models.TaskQueueAudit, audit_id)
        sessao.delete(registo)
        try:
            sessao.commit()
        except IntegrityError:
            sessao.rollback()

    with models.obter_sessao(uri) as sessao:
        registo = sessao.get(models.TaskQueueAudit, audit_id)
        assert registo is not None
        assert registo.resultado == 'sucesso'


# ── Inicialização idempotente do esquema ───────────────────────────────────

def test_criar_esquema_nao_duplica_estruturas(uri):
    models.criar_esquema(uri)
    modelos_antes = _tabelas(models.obter_engine(uri))
    triggers_antes = _triggers(models.obter_engine(uri))

    models.criar_esquema(uri)  # segunda chamada

    assert _tabelas(models.obter_engine(uri)) == modelos_antes
    assert _triggers(models.obter_engine(uri)) == triggers_antes

    # Os dados já inseridos sobrevivem à segunda inicialização
    with models.obter_sessao(uri) as sessao:
        sessao.add(models.TaskQueue(**_tarefa_base('t12', 'ocioso')))
        sessao.commit()
    models.criar_esquema(uri)
    with models.obter_sessao(uri) as sessao:
        assert sessao.get(models.TaskQueue, 't12') is not None


# ── PRAGMA foreign_keys=ON ─────────────────────────────────────────────────

def test_foreign_keys_ativo(uri):
    """foreign_keys=ON deve estar ativo em cada ligação da engine."""
    models.criar_esquema(uri)
    engine = models.obter_engine(uri)
    with engine.connect() as ligacao:
        valor = ligacao.exec_driver_sql('PRAGMA foreign_keys').scalar()
    assert valor == 1


# ── Defaults e atualização automática das datas ────────────────────────────

def test_datas_tem_default_e_atualizacao_automatica(uri):
    """criado_em/atualizado_em preenchem sozinhos; atualizado_em muda no update.
    As datas são omitidas na criação para validar o default do SQLAlchemy."""
    models.criar_esquema(uri)
    with models.obter_sessao(uri) as sessao:
        tarefa = models.TaskQueue(task_id='t_datas', estado_operacional='ocioso')
        sessao.add(tarefa)
        sessao.commit()
        assert tarefa.criado_em is not None
        assert tarefa.atualizado_em is not None
        primeiro_atualizado = tarefa.atualizado_em

    # Pequena pausa para garantir diferença de timestamp
    import time
    time.sleep(0.01)
    with models.obter_sessao(uri) as sessao:
        tarefa = sessao.get(models.TaskQueue, 't_datas')
        tarefa.estado_operacional = 'concluida'
        sessao.commit()
        sessao.refresh(tarefa)
        assert tarefa.atualizado_em > primeiro_atualizado
        assert tarefa.criado_em is not None  # criado_em não muda


# ── origem e resultado obrigatórios na auditoria ───────────────────────────

def test_origem_e_resultado_obrigatorios(uri):
    """O SQLite rejeita TaskQueueAudit sem origem nem resultado (NOT NULL)."""
    models.criar_esquema(uri)
    engine = models.obter_engine(uri)
    with models.obter_sessao(uri) as sessao:
        sessao.add(models.TaskQueue(**_tarefa_base('t_audit', 'ocioso')))
        sessao.commit()

    agora = models.agora()

    # Sem origem -> o SQLite rejeita pelo NOT NULL
    with engine.connect() as ligacao:
        try:
            ligacao.exec_driver_sql(
                "INSERT INTO task_queue_audit "
                "(task_id, acao, estado_anterior, estado_novo, ocorrido_em, "
                "responsavel, resultado) "
                "VALUES ('t_audit', 'teste', NULL, 'ocioso', ?, 'sistema', "
                "'sucesso')",
                (agora,))
            ligacao.commit()
            pytest.fail('esperava IntegrityError por falta de origem')
        except IntegrityError:
            ligacao.rollback()

    # Sem resultado -> o SQLite rejeita pelo NOT NULL
    with engine.connect() as ligacao:
        try:
            ligacao.exec_driver_sql(
                "INSERT INTO task_queue_audit "
                "(task_id, acao, estado_anterior, estado_novo, ocorrido_em, "
                "responsavel, origem) "
                "VALUES ('t_audit', 'teste', NULL, 'ocioso', ?, 'sistema', "
                "'auto')",
                (agora,))
            ligacao.commit()
            pytest.fail('esperava IntegrityError por falta de resultado')
        except IntegrityError:
            ligacao.rollback()


# ── Chave estrangeira da auditoria ─────────────────────────────────────────

def test_audit_task_id_inexistente_rejeitado(uri):
    """O SQLite rejeita TaskQueueAudit com task_id que não existe em
    task_queue (foreign_keys=ON)."""
    models.criar_esquema(uri)
    engine = models.obter_engine(uri)
    agora = models.agora()
    with engine.connect() as ligacao:
        try:
            ligacao.exec_driver_sql(
                "INSERT INTO task_queue_audit "
                "(task_id, acao, estado_anterior, estado_novo, ocorrido_em, "
                "responsavel, origem, resultado) "
                "VALUES ('t_inexistente', 'teste', NULL, 'ocioso', ?, "
                "'sistema', 'auto', 'sucesso')",
                (agora,))
            ligacao.commit()
            pytest.fail('esperava IntegrityError por task_id inexistente')
        except IntegrityError:
            ligacao.rollback()
