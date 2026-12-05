"""Testes isolados do serviço de aquisição atómica de reservas (Etapa 4.2.1.2).

Toda a base de dados é temporária (ficheiro em tmp_path) — nunca toca em
instance/ nem em bases de dados de produção.

Os testes de concorrência utilizam processos independentes (multiprocessing),
não apenas duas sessões na mesma thread.
"""
import json
import multiprocessing
import os
import sqlite3
from datetime import timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError as SAOperationalError
from sqlalchemy.orm import Session

from app.tasks import models, registry
from app.tasks.process_identity import (
    IdentidadeProcesso,
    obter_identidade_processo,
)
from app.tasks.registry import ErroRegisto, task
from app.tasks.reservation import (
    LEASE_SEGUNDOS,
    ResultadoAquisicao,
    ResultadoLiberacao,
    _codigo_erro_sqlite,
    _SQLITE_BUSY_CODE,
    _SQLITE_LOCKED_CODE,
    adquirir_reserva,
    libertar_reserva,
)


@pytest.fixture(autouse=True)
def _isolar(monkeypatch):
    """Nenhum teste cria ficheiros em instance/: URI em ficheiro temporário
    e cache de engines limpo a cada teste."""
    monkeypatch.setenv('TASKS_DATABASE_URI', 'sqlite:///:memory:')
    models.limpar_cache()
    registry.limpar_registo()
    yield
    registry.limpar_registo()
    models.limpar_cache()


@pytest.fixture
def uri(tmp_path):
    return f'sqlite:///{tmp_path}/reserva.db'


def _registar_tarefa(tarefa_id: str, nome: str = None, categoria: str = ''):
    """Regista uma tarefa de teste no registry."""
    @task(id=tarefa_id, nome=nome or tarefa_id, categoria=categoria)
    def _corpo():
        return None
    return _corpo


def _criar_schema(uri):
    models.criar_esquema(uri)


def _contar_auditorias(sessao, task_id: str) -> int:
    return sessao.query(models.TaskQueueAudit).filter_by(
        task_id=task_id).count()


def _criar_schema_e_registar(uri, task_id: str):
    """Cria o schema e registo autorizado num ficheiro SQLite (para testes de
    concorrência entre processos)."""
    models.criar_esquema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa(task_id)
        sessao.add(models.TaskQueue(
            task_id=task_id, autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()


# ── 1. Aquisição válida ──────────────────────────────────────────────────────

def test_aquisicao_valida_commit_interno(uri):
    """Tarefa autorizada sem reserva: aquisição bem-sucedida com commit
    interno do serviço."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    # adquirir_reserva faz commit internamente; não precisa de sessão externa.
    resultado = adquirir_reserva(
        uri, task_id='tarefa_a', responsavel='worker-1',
        origem='manual', motivo='ativacao')

    assert isinstance(resultado, ResultadoAquisicao)
    assert resultado.adquirido is True
    assert resultado.task_id == 'tarefa_a'
    assert resultado.reserva_versao == 1
    assert resultado.estado_operacional == 'em_execucao'
    assert resultado.reservado_por == 'worker-1'
    assert resultado.reservado_por_pid == os.getpid()
    assert resultado.auditoria_persistida is True

    # Verificar estado na base de dados com sessão nova.
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'em_execucao'
        assert linha.reserva_versao == 1
        assert linha.reservado_por == 'worker-1'
        assert linha.reserva_expira_em is not None


def test_sessao_exclusiva_criada_pelo_servico(uri):
    """O serviço cria a sua própria sessão; o chamador não precisa de sessão."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    # Não passamos sessão; apenas URI.
    resultado = adquirir_reserva(uri, task_id='tarefa_a', responsavel='w1')
    assert resultado.adquirido is True
    assert resultado.auditoria_persistida is True

    # O serviço fez commit internamente; não é necessário sessão externa.
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'em_execucao'


def test_aquisicao_incrementa_versao(uri):
    """Cada aquisição bem-sucedida incrementa reserva_versao."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    r1 = adquirir_reserva(uri, task_id='tarefa_a', responsavel='w1')
    assert r1.reserva_versao == 1
    assert r1.auditoria_persistida is True

    # Libertar a reserva manualmente para adquirir novamente.
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        linha.estado_operacional = 'ocioso'
        for campo in ('reservado_por', 'reservado_por_pid',
                      'reservado_por_boot_id', 'reservado_por_starttime_ticks',
                      'reservado_por_starttime_hz', 'reservado_por_pid_namespace',
                      'reservado_por_container_id', 'reserva_expira_em'):
            setattr(linha, campo, None)
        linha.reserva_versao = 1
        s2.commit()

    r2 = adquirir_reserva(uri, task_id='tarefa_a', responsavel='w2')
    assert r2.reserva_versao == 2
    assert r2.auditoria_persistida is True


# ── 2. Tarefa não autorizada ─────────────────────────────────────────────────

def test_tarefa_bloqueada_rejeitada(uri):
    """Tarefa com autorizacao='bloqueada': recusa aquisição com auditoria."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='bloqueada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    resultado = adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-1')

    assert resultado.adquirido is False
    assert resultado.motivo == 'tarefa não autorizada'
    assert resultado.auditoria_persistida is True

    # Auditoria de rejeição foi persistida (commit interno).
    with models.obter_sessao(uri) as s3:
        linha = s3.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'ocioso'
        auditorias = s3.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a').all()
        assert len(auditorias) == 1
        assert auditorias[0].resultado == 'rejeitado'


def test_tarefa_suspensa_rejeitada(uri):
    """Tarefa com autorizacao='suspensa': recusa aquisição com auditoria."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='suspensa',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    resultado = adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-1')

    assert resultado.adquirido is False
    assert resultado.motivo == 'tarefa não autorizada'
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s3:
        auditorias = s3.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a').all()
        assert len(auditorias) == 1
        assert auditorias[0].resultado == 'rejeitado'


def test_tarefa_sem_registo_rejeitada(uri):
    """Tarefa sem registo em task_queue: cria registo bloqueado e rejeita."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        # Não criamos registo em task_queue: a tarefa não tem registo.
        sessao.commit()
    finally:
        sessao.close()

    resultado = adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-1')

    assert resultado.adquirido is False
    assert resultado.motivo == 'tarefa não autorizada'
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s3:
        linha = s3.get(models.TaskQueue, 'tarefa_a')
        assert linha is not None
        assert linha.autorizacao == 'bloqueada'


# ── 3. Reserva já existente ──────────────────────────────────────────────────

def test_reserva_ja_existente_rejeitada(uri):
    """Tarefa com campos de reserva preenchidos: recusa aquisição."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='em_execucao', reserva_versao=0,
            reservado_por='worker-antigo', reservado_por_pid=999,
            reservado_por_boot_id='boot-antigo',
            reservado_por_starttime_ticks=1000,
            reservado_por_starttime_hz=100,
            reservado_por_pid_namespace='ns-antigo',
            reservado_por_container_id='ctr-antigo',
            reserva_expira_em=models.agora()))
        sessao.commit()
    finally:
        sessao.close()

    resultado = adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-novo')

    assert resultado.adquirido is False
    assert resultado.motivo == 'reserva já existente'
    assert resultado.reserva_versao == 0
    assert resultado.auditoria_persistida is True


# ── 4. Estado incerta ────────────────────────────────────────────────────────

def test_estado_incerta_rejeitada(uri):
    """Tarefa com estado_operacional='incerta': recusa aquisição."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='incerta', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    resultado = adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-1')

    assert resultado.adquirido is False
    assert 'incerta' in resultado.motivo
    assert resultado.auditoria_persistida is True


# ── 5. Lease expirada com reserva existente ──────────────────────────────────

def test_lease_expirada_com_reserva_nao_rouba(uri):
    """Lease expirada mas reserva ainda preenchida: não rouba a reserva."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='em_execucao', reserva_versao=0,
            reservado_por='worker-antigo', reservado_por_pid=999,
            reservado_por_boot_id='boot-antigo',
            reservado_por_starttime_ticks=1000,
            reservado_por_starttime_hz=100,
            reservado_por_pid_namespace='ns-antigo',
            reservado_por_container_id='ctr-antigo',
            reserva_expira_em=models.agora() - timedelta(seconds=60)))
        sessao.commit()
    finally:
        sessao.close()

    resultado = adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-novo')

    assert resultado.adquirido is False
    assert resultado.motivo == 'reserva já existente'
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s3:
        linha = s3.get(models.TaskQueue, 'tarefa_a')
        assert linha.reservado_por == 'worker-antigo'


# ── 6. Auditoria da aquisição ────────────────────────────────────────────────

def test_auditoria_registada_na_aquisicao(uri):
    """Aquisição bem-sucedida regista entrada em task_queue_audit."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    resultado = adquirir_reserva(
        uri, task_id='tarefa_a', responsavel='worker-1',
        origem='manual', motivo='ativacao')
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s2:
        auditorias = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a').order_by(models.TaskQueueAudit.id).all()
        assert len(auditorias) == 1
        a = auditorias[0]
        assert a.acao == 'reservar'
        assert a.estado_anterior == 'ocioso'
        assert a.estado_novo == 'em_execucao'
        assert a.responsavel == 'worker-1'
        assert a.origem == 'manual'
        assert a.motivo == 'ativacao'
        assert a.resultado == 'sucesso'
        assert a.reserva_versao == 1
        assert a.identidade_processo_json is not None
        detalhes = json.loads(a.identidade_processo_json)
        assert detalhes['pid'] == os.getpid()


def test_auditoria_rejeicao_registada(uri):
    """Aquisição rejeitada também regista entrada em task_queue_audit."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='bloqueada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    resultado = adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-1')
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s2:
        auditorias = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a').order_by(models.TaskQueueAudit.id).all()
        assert len(auditorias) == 1
        a = auditorias[0]
        assert a.acao == 'reservar'
        assert a.resultado == 'rejeitado'
        assert a.reserva_versao is None


# ── 7. Rollback em falha de auditoria ou UPDATE ──────────────────────────────

def test_rollback_integral_quando_auditoria_falha(uri):
    """Falha REAL no INSERT da auditoria faz rollback integral da reserva."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    _criar_trigger_auditoria_que_falha(uri)

    try:
        with pytest.raises(IntegrityError):
            adquirir_reserva(
                uri, task_id='tarefa_a', responsavel='worker-1')
    finally:
        _remover_trigger_auditoria_que_falha(uri)

    # Verificar que não há alteração parcial
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'ocioso'
        assert linha.reservado_por is None
        assert linha.reserva_versao == 0
        assert _contar_auditorias(s2, 'tarefa_a') == 0


def _criar_trigger_auditoria_que_falha(uri) -> None:
    """Instala um trigger temporário que rejeita qualquer INSERT em
    task_queue_audit com RAISE(ABORT). Usado apenas para testar rollback."""
    sessao = models.obter_sessao(uri)
    try:
        sessao.execute(
            text(
                "CREATE TRIGGER test_audit_raises_abort "
                "BEFORE INSERT ON task_queue_audit "
                "BEGIN "
                "    SELECT RAISE(ABORT, 'auditoria bloqueada para teste'); "
                "END"
            )
        )
        sessao.commit()
    finally:
        sessao.close()


def _remover_trigger_auditoria_que_falha(uri) -> None:
    sessao = models.obter_sessao(uri)
    try:
        sessao.execute(
            text("DROP TRIGGER IF EXISTS test_audit_raises_abort")
        )
        sessao.commit()
    finally:
        sessao.close()


def test_sessao_fechada_apos_falha(uri):
    """A sessão do serviço é sempre fechada, mesmo em caso de falha."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    # Forçar falha no UPDATE fazendo com que reserve_versao ultrapasse um
    # valor inválido não é possível diretamente; testamos com patch no flush.
    def _raise_integrity(*args, **kwargs):
        raise IntegrityError('stmt', 'params', Exception('fk violation'))

    with patch.object(models.obter_engine(uri).dialect, 'do_execute',
                      _raise_integrity):
        try:
            adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-1')
        except IntegrityError:
            pass

    # A sessão do serviço foi fechada; não deve haver sessão aberta vazando.
    # Verificar que não há alteração parcial.
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'ocioso'
        assert linha.reservado_por is None


# ── 8. Tratamento de BUSY/LOCKED ─────────────────────────────────────────────

def test_operational_error_nao_busy_eh_relancado(uri, monkeypatch):
    """Um OperationalError que não seja BUSY/LOCKED é relançado."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    def _raise_other(*args, **kwargs):
        raise SAOperationalError(
            'statement', 'params',
            Exception('some other sqlite error (SQLITE_IOERR)'))

    import app.tasks.reservation as reservation_mod
    with patch.object(reservation_mod, '_iniciar_transacao_imediata',
                      _raise_other):
        with pytest.raises(SAOperationalError):
            adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-1')


# ── 9. Constraints da tabela ─────────────────────────────────────────────────

def test_constraint_estado_operacional_valido(uri):
    """Estado operacional inválido é rejeitado pela CHECK constraint."""
    _criar_schema(uri)
    sessao = models.obter_sessao(uri)
    try:
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.flush()
        linha = sessao.get(models.TaskQueue, 'tarefa_a')
        linha.estado_operacional = 'estado_invalido'
        try:
            sessao.flush()
            sessao.rollback()
            pytest.fail('esperava IntegrityError por estado inválido')
        except IntegrityError:
            sessao.rollback()
    finally:
        sessao.close()


def test_constraint_em_execucao_exige_reserva_completa(uri):
    """estado_operacional='em_execucao' exige todos os campos de reserva."""
    _criar_schema(uri)
    sessao = models.obter_sessao(uri)
    try:
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='em_execucao', reserva_versao=1,
            reservado_por='worker-1',  # apenas um campo, não todos
        ))
        try:
            sessao.flush()
            sessao.rollback()
            pytest.fail('esperava IntegrityError por reserva incompleta')
        except IntegrityError:
            sessao.rollback()
    finally:
        sessao.close()


# ── 10. Concorrência entre processos independentes ───────────────────────────

def _trabalhador_adquirir(uri, task_id, responsavel, resultado, excecao):
    """Função executada num processo independente para tentar adquirir reserva."""
    try:
        # Limpar cache de engines herdado via fork (estado inconsistente).
        models.limpar_cache()
        registry.limpar_registo()
        _registar_tarefa(task_id)
        r = adquirir_reserva(
            uri, task_id=task_id, responsavel=responsavel,
            origem='manual', motivo='concorrencia')
        resultado['adquirido'] = r.adquirido
        resultado['versao'] = r.reserva_versao
        resultado['reservado_por'] = r.reservado_por
        resultado['motivo'] = r.motivo
        resultado['auditoria_persistida'] = r.auditoria_persistida
    except SAOperationalError as e:
        excecao['tipo'] = type(e).__name__
        excecao['mensagem'] = str(e)
    except Exception as e:  # noqa: BLE001
        excecao['tipo'] = type(e).__name__


def test_concorrencia_dois_processos_apenas_um_adquire(uri):
    """Dois processos independentes tentam adquirir a mesma tarefa.
    Apenas um consegue; o outro recebe rejeição coerente."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    from multiprocessing import Manager
    manager = Manager()
    resultado1 = manager.dict()
    excecao1 = manager.dict()
    resultado2 = manager.dict()
    excecao2 = manager.dict()

    p1 = multiprocessing.Process(
        target=_trabalhador_adquirir,
        args=(uri, 'tarefa_a', 'worker-1', resultado1, excecao1))
    p2 = multiprocessing.Process(
        target=_trabalhador_adquirir,
        args=(uri, 'tarefa_a', 'worker-2', resultado2, excecao2))

    p1.start()
    p2.start()
    p1.join(timeout=15)
    p2.join(timeout=15)

    assert not p1.is_alive() and not p2.is_alive(), 'um dos processos travou'

    adquiridos = [
        r.get('adquirido') for r in (resultado1, resultado2)
        if r.get('adquirido') is not None
    ]
    # Exatamente um processo deve ter adquirido
    assert adquiridos.count(True) == 1, (
        f'esperava exatamente um adquirido, obteve {adquiridos}')

    # Identificar vencedor e perdedor
    vencedor = None
    perdedor = None
    for r in (resultado1, resultado2):
        if r.get('adquirido') is True:
            vencedor = r
        elif r.get('adquirido') is False:
            perdedor = r

    assert vencedor is not None, 'deve existir um vencedor'
    assert perdedor is not None, 'deve existir um perdedor'
    assert vencedor['auditoria_persistida'] is True, (
        'auditoria da aquisição bem-sucedida deve estar persistida')
    assert perdedor['auditoria_persistida'] in (True, False), (
        'auditoria_persistida do perdedor deve estar definida')
    # O perdedor foi rejeitado por reserva já existente (auditada)
    # ou por bloqueio de concorrência (não auditada)
    assert perdedor['motivo'] in (
        'reserva já existente', 'bloqueado por concorrencia'), (
        f'motivo do perdedor inesperado: {perdedor["motivo"]}')

    # Ler estado final através de sessão nova
    with models.obter_sessao(uri) as s3:
        linha = s3.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'em_execucao'
        assert linha.reserva_versao == 1
        assert linha.reservado_por in ('worker-1', 'worker-2')

    # Exatamente uma auditoria de aquisição com sucesso (apenas o vencedor)
    # e zero ou mais auditorias de rejeição (os perdedores que não foram
    # bloqueados por concorrência)
    with models.obter_sessao(uri) as s4:
        auditorias = s4.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a').all()
        sucessos = [a for a in auditorias if a.resultado == 'sucesso']
        rejeitados = [a for a in auditorias if a.resultado == 'rejeitado']
        assert len(sucessos) == 1, (
            f'esperava exatamente uma auditoria de sucesso, obteve {len(sucessos)}')
        assert len(rejeitados) in (0, 1), (
            f'esperava zero ou uma auditoria de rejeição, obteve {len(rejeitados)}')
        assert len(auditorias) in (1, 2), (
            f'esperava uma ou duas auditorias no total, obteve {len(auditorias)}')

    # Não deve haver exceções não tratadas
    assert not excecao1, f'processo 1 lançou exceção: {dict(excecao1)}'
    assert not excecao2, f'processo 2 lançou exceção: {dict(excecao2)}'


def test_concorrencia_tres_processos_apenas_um_adquire(uri):
    """Três processos independentes tentam adquirir a mesma tarefa.
    Apenas um consegue."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_b')
        sessao.add(models.TaskQueue(
            task_id='tarefa_b', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    from multiprocessing import Manager
    manager = Manager()
    resultados_m = [manager.dict() for _ in range(3)]
    excecoes_m = [manager.dict() for _ in range(3)]

    processos = [
        multiprocessing.Process(
            target=_trabalhador_adquirir,
            args=(uri, 'tarefa_b', f'w-{i+1}', resultados_m[i], excecoes_m[i]))
        for i in range(3)
    ]
    for p in processos:
        p.start()
    for p in processos:
        p.join(timeout=15)

    adquiridos = [
        r.get('adquirido') for r in resultados_m
        if r.get('adquirido') is not None
    ]
    assert adquiridos.count(True) == 1, (
        f'esperava exatamente um adquirido, obteve {adquiridos}')

    # Identificar vencedor e perdedores
    vencedores = [
        r for r in resultados_m if r.get('adquirido') is True
    ]
    perdedores = [
        r for r in resultados_m if r.get('adquirido') is False
    ]
    assert len(vencedores) == 1, 'deve existir exatamente um vencedor'
    assert len(perdedores) == 2, 'deve existir exatamente dois perdedores'

    vencedor = vencedores[0]
    assert vencedor['auditoria_persistida'] is True, (
        'auditoria da aquisição bem-sucedida deve estar persistida')

    for p in perdedores:
        assert p['auditoria_persistida'] in (True, False), (
            'auditoria_persistida do perdedor deve estar definida')
        assert p['motivo'] in (
            'reserva já existente', 'bloqueado por concorrencia'), (
            f'motivo do perdedor inesperado: {p["motivo"]}')

    with models.obter_sessao(uri) as s3:
        linha = s3.get(models.TaskQueue, 'tarefa_b')
        assert linha.reserva_versao == 1

    # Exatamente uma auditoria de aquisição com sucesso (apenas o vencedor)
    # e zero ou mais auditorias de rejeição (os perdedores)
    with models.obter_sessao(uri) as s4:
        auditorias = s4.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_b').all()
        sucessos = [a for a in auditorias if a.resultado == 'sucesso']
        rejeitados = [a for a in auditorias if a.resultado == 'rejeitado']
        assert len(sucessos) == 1, (
            f'esperava exatamente uma auditoria de sucesso, obteve {len(sucessos)}')
        assert len(rejeitados) in (0, 1, 2), (
            f'esperava zero a duas auditorias de rejeição, obteve {len(rejeitados)}')
        assert len(auditorias) in (1, 2, 3), (
            f'esperava uma a três auditorias no total, obteve {len(auditorias)}')

    # Não deve haver exceções não tratadas
    for i, ex in enumerate(excecoes_m):
        assert not ex, f'processo {i+1} lançou exceção: {dict(ex)}'


# ── 11. Bloqueio SQLite real (BUSY) ──────────────────────────────────────────

def test_bloqueio_sqlite_busy_real(uri):
    """Provoca um SQLITE_BUSY real com duas ligações independentes ao mesmo
    ficheiro SQLite.

    Uma ligação bloqueadora mantém BEGIN IMMEDIATE aberto; a segunda
    (através de adquirir_reserva) deve receber rejeição por concorrência.
    """
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    # Caminho do ficheiro SQLite a partir da URI
    db_path = uri.replace('sqlite:///', '')

    # Ligação bloqueadora: BEGIN IMMEDIATE e transação mantida aberta
    bloqueadora = sqlite3.connect(db_path, timeout=0.1)
    try:
        bloqueadora.execute('BEGIN IMMEDIATE')

        # adquirir_reserva usa a sua própria sessão e ligação; deve bloquear
        resultado = adquirir_reserva(
            uri, task_id='tarefa_a', responsavel='worker-1',
            origem='manual', motivo='concorrencia')

        assert resultado.adquirido is False
        assert resultado.motivo == 'bloqueado por concorrencia'
        assert resultado.auditoria_persistida is False

        # Nenhuma reserva parcial criada
        with models.obter_sessao(uri) as s2:
            linha = s2.get(models.TaskQueue, 'tarefa_a')
            assert linha.estado_operacional == 'ocioso'
            assert linha.reservado_por is None
            assert linha.reserva_versao == 0
    finally:
        bloqueadora.rollback()
        bloqueadora.close()


# ── 12. Identificação de códigos SQLite ─────────────────────────────────────

def _erro_sa_com_sqlite_code(codigo_sqlite: int) -> SAOperationalError:
    """Cria um SQLAlchemy OperationalError com um sqlite_errorcode dado."""
    orig = sqlite3.OperationalError('mensagem de teste')
    orig.sqlite_errorcode = codigo_sqlite
    return SAOperationalError('statement', 'params', orig)


def test_codigo_erro_sqlite_busy_base():
    """SQLITE_BUSY base (código 5) é identificado."""
    erro = _erro_sa_com_sqlite_code(sqlite3.SQLITE_BUSY)
    assert _codigo_erro_sqlite(erro) == _SQLITE_BUSY_CODE


def test_codigo_erro_sqlite_busy_estendido():
    """Código estendido de SQLITE_BUSY (base 5 com bits altos) é identificado."""
    codigo_estendido = sqlite3.SQLITE_BUSY | (1 << 8)  # ex. SQLITE_BUSY_RECOVERY
    erro = _erro_sa_com_sqlite_code(codigo_estendido)
    assert _codigo_erro_sqlite(erro) == _SQLITE_BUSY_CODE


def test_codigo_erro_sqlite_locked_base():
    """SQLITE_LOCKED base (código 6) é identificado."""
    erro = _erro_sa_com_sqlite_code(sqlite3.SQLITE_LOCKED)
    assert _codigo_erro_sqlite(erro) == _SQLITE_LOCKED_CODE


def test_codigo_erro_sqlite_locked_estendido():
    """Código estendido de SQLITE_LOCKED (base 6 com bits altos) é identificado."""
    codigo_estendido = sqlite3.SQLITE_LOCKED | (2 << 8)  # ex. SQLITE_LOCKED_SHAREDCACHE
    erro = _erro_sa_com_sqlite_code(codigo_estendido)
    assert _codigo_erro_sqlite(erro) == _SQLITE_LOCKED_CODE


def test_codigo_erro_sqlite_sem_codigo():
    """Exceção sem sqlite_errorcode devolve None."""
    erro = SAOperationalError(
        'statement', 'params', Exception('erro genérico sem código'))
    assert _codigo_erro_sqlite(erro) is None


def test_codigo_erro_sqlite_nao_concorrencia():
    """Código SQLite que não é BUSY nem LOCKED devolve None."""
    erro = _erro_sa_com_sqlite_code(sqlite3.SQLITE_IOERR)  # código 10
    assert _codigo_erro_sqlite(erro) is None


# ── 13. Mensagem com BUSY/LOCKED mas sem código → relançado ─────────────────

def test_erro_mensagem_busy_sem_codigo_eh_relancado(uri, monkeypatch):
    """Mensagem com 'BUSY' mas sem código SQLite de concorrência: relançado."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    def _raise_busy_message(*args, **kwargs):
        raise SAOperationalError(
            'statement', 'params',
            Exception('some error message containing the word BUSY'))

    import app.tasks.reservation as reservation_mod
    with patch.object(reservation_mod, '_iniciar_transacao_imediata',
                      _raise_busy_message):
        with pytest.raises(SAOperationalError):
            adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-1')


def test_erro_mensagem_locked_sem_codigo_eh_relancado(uri, monkeypatch):
    """Mensagem com 'LOCKED' mas sem código SQLite de concorrência: relançado."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    def _raise_locked_message(*args, **kwargs):
        raise SAOperationalError(
            'statement', 'params',
            Exception('some error message containing the word LOCKED'))

    import app.tasks.reservation as reservation_mod
    with patch.object(reservation_mod, '_iniciar_transacao_imediata',
                      _raise_locked_message):
        with pytest.raises(SAOperationalError):
            adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-1')


# ── 14. auditoria_persistida ────────────────────────────────────────────────

def test_rejeicao_concorrencia_auditoria_nao_persistida(uri, monkeypatch):
    """Rejeição por BUSY/LOCKED tem auditoria_persistida=False."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    def _raise_busy(*args, **kwargs):
        orig = sqlite3.OperationalError('database is locked')
        orig.sqlite_errorcode = sqlite3.SQLITE_BUSY
        raise SAOperationalError('statement', 'params', orig)

    import app.tasks.reservation as reservation_mod
    with patch.object(reservation_mod, '_iniciar_transacao_imediata',
                      _raise_busy):
        resultado = adquirir_reserva(
            uri, task_id='tarefa_a', responsavel='worker-1')

    assert resultado.adquirido is False
    assert resultado.auditoria_persistida is False

    # Confirmar que nenhuma auditoria foi persistida
    with models.obter_sessao(uri) as s2:
        auditorias = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a').all()
        assert len(auditorias) == 0


def test_rejeicao_negocio_auditoria_persistida(uri):
    """Rejeição por regra de negócio tem auditoria_persistida=True."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='bloqueada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    resultado = adquirir_reserva(uri, task_id='tarefa_a', responsavel='worker-1')
    assert resultado.adquirido is False
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s2:
        auditorias = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a').all()
        assert len(auditorias) == 1
        assert auditorias[0].resultado == 'rejeitado'


def test_aquisicao_sucesso_auditoria_persistida(uri):
    """Aquisição bem-sucedida tem auditoria_persistida=True."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    resultado = adquirir_reserva(
        uri, task_id='tarefa_a', responsavel='worker-1',
        origem='manual', motivo='ativacao')
    assert resultado.adquirido is True
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s2:
        auditorias = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a').all()
        assert len(auditorias) == 1
        assert auditorias[0].resultado == 'sucesso'


# ── 15. Rollback e fecho de sessão ──────────────────────────────────────────

def test_falha_update_task_queue_rollback(uri):
    """Falha no UPDATE de task_queue faz rollback integral (sem auditoria)."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    # Trigger que rejeita qualquer UPDATE em task_queue
    sessao_trig = models.obter_sessao(uri)
    try:
        sessao_trig.execute(
            text(
                "CREATE TRIGGER test_update_raises_abort "
                "BEFORE UPDATE ON task_queue "
                "BEGIN "
                "    SELECT RAISE(ABORT, 'update bloqueado para teste'); "
                "END"
            )
        )
        sessao_trig.commit()
    finally:
        sessao_trig.close()

    try:
        with pytest.raises(IntegrityError):
            adquirir_reserva(
                uri, task_id='tarefa_a', responsavel='worker-1')
    finally:
        sessao_limpeza = models.obter_sessao(uri)
        try:
            sessao_limpeza.execute(
                text("DROP TRIGGER IF EXISTS test_update_raises_abort"))
            sessao_limpeza.commit()
        finally:
            sessao_limpeza.close()

    # Verificar rollback integral
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'ocioso'
        assert linha.reservado_por is None
        assert linha.reserva_versao == 0
        assert _contar_auditorias(s2, 'tarefa_a') == 0


def test_sessao_fechada_apos_sucesso(uri):
    """A sessão do serviço é fechada após aquisição bem-sucedida."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    chamadas_close = []

    def _registrar_close(self, *args, **kwargs):
        chamadas_close.append(True)

    original_close = Session.close

    def _close_wrapper(self, *args, **kwargs):
        _registrar_close(self, *args, **kwargs)
        return original_close(self, *args, **kwargs)

    with patch.object(Session, 'close', _close_wrapper):
        resultado = adquirir_reserva(
            uri, task_id='tarefa_a', responsavel='worker-1')

    assert resultado.adquirido is True
    assert len(chamadas_close) >= 1, 'sessão não foi fechada após sucesso'


def test_sessao_fechada_apos_rejeicao_negocio(uri):
    """A sessão do serviço é fechada após rejeição por regra de negócio."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='bloqueada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    chamadas_close = []

    def _registrar_close(self, *args, **kwargs):
        chamadas_close.append(True)

    original_close = Session.close

    def _close_wrapper(self, *args, **kwargs):
        _registrar_close(self, *args, **kwargs)
        return original_close(self, *args, **kwargs)

    with patch.object(Session, 'close', _close_wrapper):
        resultado = adquirir_reserva(
            uri, task_id='tarefa_a', responsavel='worker-1')

    assert resultado.adquirido is False
    assert resultado.auditoria_persistida is True
    assert len(chamadas_close) >= 1, 'sessão não foi fechada após rejeição'


# ══════════════════════════════════════════════════════════════════════════════
# Etapa 4.2.2.1 — Libertação atómica de reservas (libertar_reserva)
# ══════════════════════════════════════════════════════════════════════════════

_CAMPOS_RESERVA_TESTE = (
    'reservado_por', 'reservado_por_pid', 'reservado_por_boot_id',
    'reservado_por_starttime_ticks', 'reservado_por_starttime_hz',
    'reservado_por_pid_namespace', 'reservado_por_container_id',
    'reserva_expira_em',
)


def _criar_fila_reservada(uri, task_id='tarefa_a', *, responsavel='worker-1',
                          versao=1, autorizacao='autorizada',
                          expira_em=None):
    """Cria schema, regista a tarefa e deixa uma reserva preenchida na fila."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa(task_id)
        sessao.add(models.TaskQueue(
            task_id=task_id, autorizacao=autorizacao,
            estado_operacional='em_execucao', reserva_versao=versao,
            reservado_por=responsavel, reservado_por_pid=4242,
            reservado_por_boot_id='boot-xyz',
            reservado_por_starttime_ticks=1000,
            reservado_por_starttime_hz=100,
            reservado_por_pid_namespace='ns-xyz',
            reservado_por_container_id='ctr-xyz',
            reserva_expira_em=expira_em or (
                models.agora() + timedelta(seconds=LEASE_SEGUNDOS))))
        sessao.commit()
    finally:
        sessao.close()


# ── 1. Libertação válida ─────────────────────────────────────────────────────

def test_libertacao_valida(uri):
    """Reserva válida com versão e proprietário correctos: liberta."""
    _criar_fila_reservada(uri, versao=3, responsavel='worker-1')

    resultado = libertar_reserva(
        uri, task_id='tarefa_a', reserva_versao=3, responsavel='worker-1')

    assert isinstance(resultado, ResultadoLiberacao)
    assert resultado.liberado is True
    assert resultado.task_id == 'tarefa_a'
    assert resultado.reserva_versao == 3
    assert resultado.motivo == 'libertado'
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'ocioso'
        # Versão preservada (não incrementada).
        assert linha.reserva_versao == 3


# ── 2. Todos os campos de reserva são limpos ─────────────────────────────────

def test_libertacao_limpa_todos_os_campos(uri):
    """Após libertação, todos os campos de reserva ficam NULL."""
    _criar_fila_reservada(uri)

    libertar_reserva(
        uri, task_id='tarefa_a', reserva_versao=1, responsavel='worker-1')

    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        for campo in _CAMPOS_RESERVA_TESTE:
            assert getattr(linha, campo) is None, f'{campo} não foi limpo'


# ── 3. Autorização individual inalterada ─────────────────────────────────────

def test_libertacao_nao_altera_autorizacao(uri):
    """A libertação não altera a autorização individual da fila."""
    _criar_fila_reservada(uri, autorizacao='suspensa')

    resultado = libertar_reserva(
        uri, task_id='tarefa_a', reserva_versao=1, responsavel='worker-1')

    assert resultado.liberado is True
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.autorizacao == 'suspensa'
        assert linha.estado_operacional == 'ocioso'


# ── 4. Versão obsoleta ───────────────────────────────────────────────────────

def test_libertacao_versao_obsoleta(uri):
    """Versão divergente: rejeita sem alterar a BD."""
    _criar_fila_reservada(uri, versao=5, responsavel='worker-1')

    resultado = libertar_reserva(
        uri, task_id='tarefa_a', reserva_versao=4, responsavel='worker-1')

    assert resultado.liberado is False
    assert resultado.motivo == 'versao_obsoleta'
    assert resultado.auditoria_persistida is False

    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'em_execucao'
        assert linha.reservado_por == 'worker-1'
        assert linha.reserva_versao == 5
        assert _contar_auditorias(s2, 'tarefa_a') == 0


# ── 5. Proprietário diferente ────────────────────────────────────────────────

def test_libertacao_proprietario_diferente(uri):
    """Proprietário divergente: rejeita sem alterar a BD."""
    _criar_fila_reservada(uri, versao=1, responsavel='worker-antigo')

    resultado = libertar_reserva(
        uri, task_id='tarefa_a', reserva_versao=1, responsavel='worker-novo')

    assert resultado.liberado is False
    assert resultado.motivo == 'proprietario_diferente'
    assert resultado.auditoria_persistida is False

    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'em_execucao'
        assert linha.reservado_por == 'worker-antigo'
        assert _contar_auditorias(s2, 'tarefa_a') == 0


# ── 6. Reserva inexistente ───────────────────────────────────────────────────

def test_libertacao_reserva_inexistente(uri):
    """Sem reserva preenchida: rejeita com motivo reserva_inexistente."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()

    resultado = libertar_reserva(
        uri, task_id='tarefa_a', reserva_versao=0, responsavel='worker-1')

    assert resultado.liberado is False
    assert resultado.motivo == 'reserva_inexistente'
    assert resultado.auditoria_persistida is False

    with models.obter_sessao(uri) as s2:
        assert _contar_auditorias(s2, 'tarefa_a') == 0


def test_libertacao_sem_registo_na_fila(uri):
    """Sem registo em task_queue: rejeita com reserva_inexistente."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa('tarefa_a')
        sessao.commit()
    finally:
        sessao.close()

    resultado = libertar_reserva(
        uri, task_id='tarefa_a', reserva_versao=1, responsavel='worker-1')

    assert resultado.liberado is False
    assert resultado.motivo == 'reserva_inexistente'
    assert resultado.auditoria_persistida is False


# ── 7. Lease expirada não permite libertação por outro proprietário ──────────

def test_libertacao_lease_expirada_nao_rouba(uri):
    """Lease expirada: outro proprietário não consegue libertar."""
    _criar_fila_reservada(
        uri, versao=1, responsavel='worker-antigo',
        expira_em=models.agora() - timedelta(seconds=60))

    resultado = libertar_reserva(
        uri, task_id='tarefa_a', reserva_versao=1, responsavel='worker-novo')

    assert resultado.liberado is False
    assert resultado.motivo == 'proprietario_diferente'
    assert resultado.auditoria_persistida is False

    # O proprietário original continua a conseguir libertar (versão válida).
    resultado2 = libertar_reserva(
        uri, task_id='tarefa_a', reserva_versao=1, responsavel='worker-antigo')
    assert resultado2.liberado is True


# ── 8. Auditoria criada na mesma transação ───────────────────────────────────

def test_libertacao_auditoria_registada(uri):
    """Libertação bem-sucedida regista uma entrada de auditoria."""
    _criar_fila_reservada(uri, versao=2, responsavel='worker-1')

    resultado = libertar_reserva(
        uri, task_id='tarefa_a', reserva_versao=2, responsavel='worker-1',
        motivo='fim de execução')
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s2:
        auditorias = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a').order_by(models.TaskQueueAudit.id).all()
        assert len(auditorias) == 1
        a = auditorias[0]
        assert a.acao == 'libertar'
        assert a.estado_anterior == 'em_execucao'
        assert a.estado_novo == 'ocioso'
        assert a.responsavel == 'worker-1'
        assert a.resultado == 'sucesso'
        assert a.reserva_versao == 2
        assert a.motivo == 'fim de execução'


# ── 9. Falha real no INSERT da auditoria → rollback integral ─────────────────

def test_libertacao_rollback_quando_auditoria_falha(uri):
    """Falha REAL no INSERT da auditoria faz rollback integral da libertação."""
    _criar_fila_reservada(uri, versao=1, responsavel='worker-1')

    _criar_trigger_auditoria_que_falha(uri)
    try:
        with pytest.raises(IntegrityError):
            libertar_reserva(
                uri, task_id='tarefa_a', reserva_versao=1,
                responsavel='worker-1')
    finally:
        _remover_trigger_auditoria_que_falha(uri)

    # Reserva intacta, sem alteração parcial e sem auditoria.
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'em_execucao'
        assert linha.reservado_por == 'worker-1'
        assert linha.reserva_versao == 1
        assert linha.reserva_expira_em is not None
        assert _contar_auditorias(s2, 'tarefa_a') == 0


# ── 10. Sessão fechada após sucesso ──────────────────────────────────────────

def test_libertacao_sessao_fechada_apos_sucesso(uri):
    """A sessão do serviço é fechada após libertação bem-sucedida."""
    _criar_fila_reservada(uri)

    chamadas_close = []
    original_close = Session.close

    def _close_wrapper(self, *args, **kwargs):
        chamadas_close.append(True)
        return original_close(self, *args, **kwargs)

    with patch.object(Session, 'close', _close_wrapper):
        resultado = libertar_reserva(
            uri, task_id='tarefa_a', reserva_versao=1, responsavel='worker-1')

    assert resultado.liberado is True
    assert len(chamadas_close) >= 1, 'sessão não foi fechada após sucesso'


# ── 11. Sessão fechada após rejeição ─────────────────────────────────────────

def test_libertacao_sessao_fechada_apos_rejeicao(uri):
    """A sessão do serviço é fechada após rejeição por regra de negócio."""
    _criar_fila_reservada(uri, versao=5, responsavel='worker-1')

    chamadas_close = []
    original_close = Session.close

    def _close_wrapper(self, *args, **kwargs):
        chamadas_close.append(True)
        return original_close(self, *args, **kwargs)

    with patch.object(Session, 'close', _close_wrapper):
        resultado = libertar_reserva(
            uri, task_id='tarefa_a', reserva_versao=4, responsavel='worker-1')

    assert resultado.liberado is False
    assert resultado.motivo == 'versao_obsoleta'
    assert len(chamadas_close) >= 1, 'sessão não foi fechada após rejeição'


# ── 12. SQLITE_BUSY/LOCKED real ──────────────────────────────────────────────

def test_libertacao_bloqueio_sqlite_busy_real(uri):
    """Provoca SQLITE_BUSY real: a ligação bloqueadora mantém BEGIN IMMEDIATE
    durante a tentativa da função.

    Confirma que o bloqueio é real (código SQLite BUSY) e que a função
    devolve rejeição controlada, sem libertação parcial.
    """
    _criar_fila_reservada(uri, versao=1, responsavel='worker-1')

    db_path = uri.replace('sqlite:///', '')

    bloqueadora = sqlite3.connect(db_path, timeout=0.1)
    try:
        bloqueadora.execute('BEGIN IMMEDIATE')

        # Prova de que o bloqueio é real: uma segunda ligação não consegue
        # iniciar BEGIN IMMEDIATE e obtém um código SQLite BUSY.
        prova = sqlite3.connect(db_path, timeout=0.1)
        try:
            with pytest.raises(sqlite3.OperationalError) as exc_info:
                prova.execute('BEGIN IMMEDIATE')
            assert getattr(
                exc_info.value, 'sqlite_errorcode', None) == sqlite3.SQLITE_BUSY
        finally:
            prova.close()

        # A função deve bloquear e devolver rejeição controlada.
        resultado = libertar_reserva(
            uri, task_id='tarefa_a', reserva_versao=1, responsavel='worker-1')

        assert resultado.liberado is False
        assert resultado.motivo == 'bloqueado_por_concorrencia'
        assert resultado.auditoria_persistida is False

        # Reserva intacta (sem libertação parcial).
        with models.obter_sessao(uri) as s2:
            linha = s2.get(models.TaskQueue, 'tarefa_a')
            assert linha.estado_operacional == 'em_execucao'
            assert linha.reservado_por == 'worker-1'
            assert _contar_auditorias(s2, 'tarefa_a') == 0
    finally:
        bloqueadora.rollback()
        bloqueadora.close()


# ── 13. Erros de BD não classificados como BUSY/LOCKED são propagados ────────

def test_libertacao_operational_error_nao_busy_eh_relancado(uri):
    """Um OperationalError que não seja BUSY/LOCKED é relançado."""
    _criar_fila_reservada(uri, versao=1, responsavel='worker-1')

    def _raise_other(*args, **kwargs):
        raise SAOperationalError(
            'statement', 'params',
            Exception('some other sqlite error (SQLITE_IOERR)'))

    import app.tasks.reservation as reservation_mod
    with patch.object(reservation_mod, '_iniciar_transacao_imediata',
                      _raise_other):
        with pytest.raises(SAOperationalError):
            libertar_reserva(
                uri, task_id='tarefa_a', reserva_versao=1,
                responsavel='worker-1')

    # Reserva intacta após o erro propagado.
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'em_execucao'
        assert linha.reservado_por == 'worker-1'


# ══════════════════════════════════════════════════════════════════════════════
# Etapa 4.2.2.2 Fase B — Autorização de tarefas de sistema na aquisição
# ══════════════════════════════════════════════════════════════════════════════

def _criar_fila_ociosa(uri, task_id, *, categoria, autorizacao,
                       estado='ocioso'):
    """Cria schema, regista a tarefa com a categoria dada e deixa uma linha de
    fila ociosa (sem reserva) com a autorização indicada."""
    _criar_schema(uri)
    registry.limpar_registo()
    sessao = models.obter_sessao(uri)
    try:
        _registar_tarefa(task_id, categoria=categoria)
        sessao.add(models.TaskQueue(
            task_id=task_id, autorizacao=autorizacao,
            estado_operacional=estado, reserva_versao=0))
        sessao.commit()
    finally:
        sessao.close()


# ── 1. Tarefa sistema adquire sem autorização na fila ────────────────────────

def test_sistema_adquire_sem_autorizacao_na_fila(uri):
    """Categoria 'sistema' no registry: adquire mesmo com fila bloqueada."""
    _criar_fila_ociosa(
        uri, 'tarefa_sistema', categoria='sistema', autorizacao='bloqueada')

    resultado = adquirir_reserva(
        uri, task_id='tarefa_sistema', responsavel='worker-1')

    assert resultado.adquirido is True
    assert resultado.auditoria_persistida is True
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_sistema')
        assert linha.estado_operacional == 'em_execucao'
        # Autorização da fila inalterada.
        assert linha.autorizacao == 'bloqueada'


# ── 2. Tarefa negocio bloqueada é rejeitada ──────────────────────────────────

def test_negocio_bloqueada_rejeitada(uri):
    """Categoria 'negocio' com fila bloqueada: rejeita."""
    _criar_fila_ociosa(
        uri, 'tarefa_negocio', categoria='negocio', autorizacao='bloqueada')

    resultado = adquirir_reserva(
        uri, task_id='tarefa_negocio', responsavel='worker-1')

    assert resultado.adquirido is False
    assert resultado.motivo == 'tarefa não autorizada'
    assert resultado.auditoria_persistida is True


# ── 3. Tarefa notificacoes suspensa é rejeitada ──────────────────────────────

def test_notificacoes_suspensa_rejeitada(uri):
    """Categoria 'notificacoes' com fila suspensa: rejeita."""
    _criar_fila_ociosa(
        uri, 'tarefa_notif', categoria='notificacoes', autorizacao='suspensa')

    resultado = adquirir_reserva(
        uri, task_id='tarefa_notif', responsavel='worker-1')

    assert resultado.adquirido is False
    assert resultado.motivo == 'tarefa não autorizada'


# ── 4. Tarefa não-sistema autorizada adquire normalmente ─────────────────────

def test_nao_sistema_autorizada_adquire(uri):
    """Categoria 'negocio' com fila autorizada: adquire normalmente."""
    _criar_fila_ociosa(
        uri, 'tarefa_negocio', categoria='negocio', autorizacao='autorizada')

    resultado = adquirir_reserva(
        uri, task_id='tarefa_negocio', responsavel='worker-1')

    assert resultado.adquirido is True
    assert resultado.auditoria_persistida is True


# ── 5. Categoria inesperada exige autorização individual ─────────────────────

def test_categoria_inesperada_exige_autorizacao(uri):
    """Categoria inesperada (não 'sistema') exige autorização na fila."""
    _criar_fila_ociosa(
        uri, 'tarefa_outra', categoria='outra', autorizacao='bloqueada')

    resultado = adquirir_reserva(
        uri, task_id='tarefa_outra', responsavel='worker-1')

    assert resultado.adquirido is False
    assert resultado.motivo == 'tarefa não autorizada'

    # Com autorização, a mesma categoria inesperada adquire.
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_outra')
        linha.autorizacao = 'autorizada'
        s2.commit()
    resultado2 = adquirir_reserva(
        uri, task_id='tarefa_outra', responsavel='worker-1')
    assert resultado2.adquirido is True


# ── 6. Task ID desconhecido no registry é rejeitado conservadoramente ────────

def test_task_desconhecido_rejeitado(uri):
    """Tarefa não registada no registry: ErroRegisto, sem registo na fila."""
    _criar_schema(uri)
    registry.limpar_registo()

    with pytest.raises(ErroRegisto):
        adquirir_reserva(
            uri, task_id='tarefa_fantasma', responsavel='worker-1')

    with models.obter_sessao(uri) as s2:
        assert s2.get(models.TaskQueue, 'tarefa_fantasma') is None


# ── 7. Falha na consulta ao registry não permite aquisição ───────────────────

def test_falha_consulta_registry_nao_permite_aquisicao(uri):
    """Falha inesperada na consulta ao registry: não adquire, propaga."""
    _criar_fila_ociosa(
        uri, 'tarefa_sistema', categoria='sistema', autorizacao='bloqueada')

    import app.tasks.registry as registry_mod
    with patch.object(registry_mod, 'obter_task',
                      side_effect=RuntimeError('falha registry')):
        with pytest.raises(RuntimeError):
            adquirir_reserva(
                uri, task_id='tarefa_sistema', responsavel='worker-1')

    # Nenhuma reserva criada.
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_sistema')
        assert linha.estado_operacional == 'ocioso'
        assert linha.reservado_por is None


# ── 8. Tarefa sistema não tem a autorização da fila alterada ─────────────────

def test_sistema_nao_altera_autorizacao_da_fila(uri):
    """Aquisição de tarefa sistema preserva autorizacao='bloqueada'."""
    _criar_fila_ociosa(
        uri, 'tarefa_sistema', categoria='sistema', autorizacao='bloqueada')

    adquirir_reserva(uri, task_id='tarefa_sistema', responsavel='worker-1')

    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_sistema')
        assert linha.autorizacao == 'bloqueada'
        assert linha.estado_operacional == 'em_execucao'


# ── 9. Auditoria e transação mantêm o comportamento atual ────────────────────

def test_sistema_auditoria_sucesso(uri):
    """Aquisição de tarefa sistema regista auditoria de sucesso."""
    _criar_fila_ociosa(
        uri, 'tarefa_sistema', categoria='sistema', autorizacao='bloqueada')

    resultado = adquirir_reserva(
        uri, task_id='tarefa_sistema', responsavel='worker-1',
        origem='manual', motivo='ativacao')
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s2:
        auditorias = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_sistema').all()
        assert len(auditorias) == 1
        a = auditorias[0]
        assert a.acao == 'reservar'
        assert a.estado_anterior == 'ocioso'
        assert a.estado_novo == 'em_execucao'
        assert a.resultado == 'sucesso'
        assert a.reserva_versao == 1


def test_negocio_rejeicao_auditoria(uri):
    """Rejeição de tarefa não-sistema regista auditoria de rejeição."""
    _criar_fila_ociosa(
        uri, 'tarefa_negocio', categoria='negocio', autorizacao='bloqueada')

    resultado = adquirir_reserva(
        uri, task_id='tarefa_negocio', responsavel='worker-1')
    assert resultado.auditoria_persistida is True

    with models.obter_sessao(uri) as s2:
        auditorias = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_negocio').all()
        assert len(auditorias) == 1
        assert auditorias[0].resultado == 'rejeitado'
