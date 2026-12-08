"""Integração do backup no task registry, executor e histórico de tasks.db."""
import importlib
import json
import os
import sqlite3
from datetime import datetime, timezone

import pytest

from app import create_app
from app.services import backup_service
from app.tasks import models, registry
from app.tasks.executor import Executor

from tests.test_backup_service import _criar_bd


def _sha(caminho):
    import hashlib
    h = hashlib.sha256()
    with open(caminho, 'rb') as f:
        for bloco in iter(lambda: f.read(65536), b''):
            h.update(bloco)
    return h.hexdigest()


@pytest.fixture
def ambiente(tmp_path):
    app = create_app('testing')
    uri = f'sqlite:///{tmp_path}/tasks.db'
    app.config['TASKS_DATABASE_URI'] = uri
    app.config['PIPE_TASKS_ARMADO'] = '0'
    app.config['PIPE_BACKUP_DIR'] = str(tmp_path / 'backups')
    app.config['PIPE_BACKUP_DB_PATH'] = str(tmp_path / 'pipe.db')
    app.config['PIPE_BACKUP_DIARIOS'] = 14
    app.config['PIPE_BACKUP_SEMANAS'] = 8
    app.config['PIPE_BACKUP_MESES'] = 12
    _criar_bd(app.config['PIPE_BACKUP_DB_PATH'])
    models.limpar_cache()
    models.criar_esquema(uri)
    registry.limpar_registo()
    registry.descobrir()
    yield app, uri
    registry.limpar_registo()
    models.limpar_cache()


def _job():
    return importlib.import_module('app.tasks.jobs.backup_bd')


def test_tarefa_backup_registada_com_agendamento_as_03(ambiente):
    _app, _uri = ambiente
    spec = registry.obter_task('backup_bd')

    assert spec.categoria == 'sistema'
    assert spec.agendamento.tipo == 'diario'
    assert spec.agendamento.parametros == {'hora': 3, 'minuto': 0}
    assert spec.tentativas_max == 1
    assert spec.timeout_s >= 300


def test_backup_completo_regista_historico(ambiente):
    app, uri = ambiente
    with app.app_context():
        mensagem = _job().executar_backup_bd()

    assert 'Backup' in mensagem
    with models.obter_sessao(uri) as sessao:
        registos = sessao.query(models.BackupRegisto).all()
        assert len(registos) == 1
        registo = registos[0]
        assert registo.estado_criacao == 'sucesso'
        assert registo.integridade == 'ok'
        assert registo.restauro == 'ok'
        assert registo.valido is True
        assert registo.tamanho_bytes > 0
        assert registo.sha256 == _sha(registo.caminho)
        assert 'utilizadores' in registo.tabelas_json
        assert registo.retencao in ('executada', 'dry_run')
    assert os.path.exists(registo.caminho)


def test_falha_fica_registada_e_e_propagada(ambiente):
    app, uri = ambiente
    app.config['PIPE_BACKUP_DB_PATH'] = str(app.config['PIPE_BACKUP_DB_PATH']
                                            + '.ausente')

    with app.app_context():
        with pytest.raises(backup_service.ErroBackup):
            _job().executar_backup_bd()

    with models.obter_sessao(uri) as sessao:
        registo = sessao.query(models.BackupRegisto).one()
        assert registo.estado_criacao == 'falha'
        assert registo.valido is False
        assert registo.erro


def test_retencao_corre_apenas_depois_de_backup_valido(ambiente, monkeypatch):
    app, _uri = ambiente
    chamadas = []

    def retencao(*args, **kwargs):
        chamadas.append(True)
        return backup_service.PlanoRetencao(
            manter=[], eliminar=[], ignorados=[], erros=[],
            eliminados=[], dry_run=False)

    monkeypatch.setattr(_job().backup_service, 'aplicar_retencao', retencao)
    with app.app_context():
        _job().executar_backup_bd()
    assert chamadas == [True]

    app.config['PIPE_BACKUP_DB_PATH'] = str(app.config['PIPE_BACKUP_DB_PATH']
                                            + '.ausente')
    with app.app_context():
        with pytest.raises(backup_service.ErroBackup):
            _job().executar_backup_bd()
    assert chamadas == [True]


def test_falha_da_retencao_nao_invalida_o_backup(ambiente, monkeypatch):
    app, uri = ambiente

    def retencao(*_args, **_kwargs):
        raise OSError('disco indisponível')

    monkeypatch.setattr(_job().backup_service, 'aplicar_retencao', retencao)
    with app.app_context():
        mensagem = _job().executar_backup_bd()

    assert 'Backup' in mensagem
    with models.obter_sessao(uri) as sessao:
        registo = sessao.query(models.BackupRegisto).one()
        assert registo.valido is True
        assert registo.retencao == 'falha'
        assert 'disco indisponível' in registo.retencao_detalhe


def test_executor_executa_backup_desarmado_categoria_sistema(ambiente):
    """Com PIPE_TASKS_ARMADO=0, a tarefa categoria sistema (backup) executa."""
    app, uri = ambiente
    with app.app_context():
        resultado = Executor(uri).executar('backup_bd')

    assert resultado.estado == 'sucesso'
    assert resultado.execucao_id is not None
    assert os.path.exists(app.config['PIPE_BACKUP_DIR'])
    with models.obter_sessao(uri) as sessao:
        run = sessao.get(models.TaskRun, resultado.execucao_id)
        assert run.estado == 'sucesso'
        assert sessao.query(models.BackupRegisto).count() == 1


def test_executor_executa_backup_armado(ambiente):
    app, uri = ambiente
    app.config['PIPE_TASKS_ARMADO'] = '1'

    with app.app_context():
        resultado = Executor(uri).executar('backup_bd')

    assert resultado.estado == 'sucesso'
    assert resultado.execucao_id is not None
    with models.obter_sessao(uri) as sessao:
        run = sessao.get(models.TaskRun, resultado.execucao_id)
        assert run.estado == 'sucesso'
        assert 'Backup' in run.mensagem
        assert sessao.query(models.BackupRegisto).count() == 1


def test_restauro_com_falha_invalida_o_backup(ambiente, monkeypatch):
    app, uri = ambiente
    monkeypatch.setattr(
        _job().backup_service, 'testar_restauro',
        lambda *_args, **_kwargs: backup_service.ResultadoRestauro(
            False, 'falha simulada de restauro'))

    with app.app_context():
        with pytest.raises(backup_service.ErroBackup):
            _job().executar_backup_bd()

    with models.obter_sessao(uri) as sessao:
        registo = sessao.query(models.BackupRegisto).one()
        assert registo.estado_criacao == 'falha'
        assert registo.valido is False
        assert registo.restauro == 'falha'


def test_retencao_real_elimina_backups_antigos_registados(ambiente):
    app, uri = ambiente
    antigos = []
    for indice in range(5):
        quando = datetime(2024, 1, indice + 1, 3, 0, tzinfo=timezone.utc)
        resultado = backup_service.criar_backup(
            origem=app.config['PIPE_BACKUP_DB_PATH'],
            destino_dir=app.config['PIPE_BACKUP_DIR'], agora=quando)
        with models.obter_sessao(uri) as sessao:
            models.registar_backup(
                sessao, criado_em=quando.replace(tzinfo=None),
                ficheiro=resultado.nome, caminho=resultado.caminho,
                tamanho_bytes=resultado.tamanho_bytes,
                sha256=resultado.sha256,
                tabelas_json=json.dumps(resultado.tabelas),
                estado_criacao='sucesso', integridade='ok',
                restauro='ok', valido=True)
            sessao.commit()
        antigos.append(resultado)

    with app.app_context():
        _job().executar_backup_bd()

    for resultado in antigos:
        assert not os.path.exists(resultado.caminho)
    with models.obter_sessao(uri) as sessao:
        eliminados = sessao.query(models.BackupRegisto).filter(
            models.BackupRegisto.eliminado_em.isnot(None)).all()
        assert len(eliminados) == len(antigos)
        assert all(r.retencao_motivo for r in eliminados)
        recente = sessao.query(models.BackupRegisto).filter(
            models.BackupRegisto.eliminado_em.is_(None)).one()
        assert recente.valido is True
        assert os.path.exists(recente.caminho)


def test_esquema_tasks_cria_tabela_de_backups(ambiente):
    _app, uri = ambiente
    con = sqlite3.connect(uri.replace('sqlite:///', ''))
    try:
        tabelas = {linha[0] for linha in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()
    assert 'backup_registo' in tabelas


# ── Novos testes para backup_tasks_db ────────────────────────────────────────

def _job_tasks():
    return importlib.import_module('app.tasks.jobs.backup_tasks_db')


def test_tarefa_backup_tasks_registada_com_agendamento_as_0330(ambiente):
    _app, _uri = ambiente
    spec = registry.obter_task('backup_tasks_db')

    assert spec.categoria == 'sistema'
    assert spec.agendamento.tipo == 'diario'
    assert spec.agendamento.parametros == {'hora': 3, 'minuto': 30}
    assert spec.tentativas_max == 1
    assert spec.timeout_s >= 300


def test_backup_tasks_completo_regista_historico(ambiente, tmp_path):
    app, uri = ambiente
    # Configurar tasks.db separado
    tasks_db = str(tmp_path / 'tasks.db')
    import sqlite3
    con = sqlite3.connect(tasks_db)
    con.execute('CREATE TABLE test (id INTEGER PRIMARY KEY, v TEXT)')
    con.execute("INSERT INTO test (v) VALUES ('tasks-data')")
    con.commit()
    con.close()

    app.config['TASKS_DATABASE_URI'] = f'sqlite:///{tasks_db}'
    app.config['PIPE_BACKUP_TASKS_DB_PATH'] = tasks_db
    app.config['PIPE_BACKUP_TASKS_DIR'] = str(tmp_path / 'backups' / 'tasks')
    app.config['PIPE_BACKUP_TASKS_DIARIOS'] = 7
    app.config['PIPE_BACKUP_TASKS_SEMANAS'] = 4
    app.config['PIPE_BACKUP_TASKS_MESES'] = 6

    models.limpar_cache()
    models.criar_esquema(app.config['TASKS_DATABASE_URI'])

    with app.app_context():
        mensagem = _job_tasks().executar_backup_tasks_db()

    assert 'Backup' in mensagem
    with models.obter_sessao(uri) as sessao:
        registos = sessao.query(models.BackupRegisto).filter(
            models.BackupRegisto.ficheiro.like('tasks-%')).all()
        assert len(registos) == 1
        registo = registos[0]
        assert registo.estado_criacao == 'sucesso'
        assert registo.integridade == 'ok'
        assert registo.restauro == 'ok'
        assert registo.valido is True
        assert registo.tamanho_bytes > 0
        assert registo.sha256
        assert 'test' in registo.tabelas_json
        assert os.path.exists(registo.caminho)
        assert registo.ficheiro.startswith('tasks-')


def test_backup_tasks_falha_fica_registada_e_propagada(ambiente, tmp_path):
    app, uri = ambiente
    app.config['PIPE_BACKUP_TASKS_DB_PATH'] = str(tmp_path / 'ausente.db')

    with app.app_context():
        with pytest.raises(backup_service.ErroBackup):
            _job_tasks().executar_backup_tasks_db()

    with models.obter_sessao(uri) as sessao:
        registo = sessao.query(models.BackupRegisto).one()
        assert registo.estado_criacao == 'falha'
        assert registo.valido is False
        assert registo.erro


def test_backup_tasks_retencao_corre_apenas_depois_de_backup_valido(ambiente, monkeypatch, tmp_path):
    app, _uri = ambiente
    tasks_db = str(tmp_path / 'tasks.db')
    import sqlite3
    con = sqlite3.connect(tasks_db)
    con.execute('CREATE TABLE test (id INTEGER PRIMARY KEY)')
    con.commit()
    con.close()

    app.config['PIPE_BACKUP_TASKS_DB_PATH'] = tasks_db
    app.config['PIPE_BACKUP_TASKS_DIR'] = str(tmp_path / 'backups' / 'tasks')

    chamadas = []

    def retencao(*args, **kwargs):
        chamadas.append(True)
        return backup_service.PlanoRetencao(
            manter=[], eliminar=[], ignorados=[], erros=[],
            eliminados=[], dry_run=False)

    monkeypatch.setattr(_job_tasks().backup_service, 'aplicar_retencao', retencao)
    with app.app_context():
        _job_tasks().executar_backup_tasks_db()
    assert chamadas == [True]

    # Com falha no backup, retenção não é chamada
    app.config['PIPE_BACKUP_TASKS_DB_PATH'] = str(tmp_path / 'ausente.db')
    with app.app_context():
        with pytest.raises(backup_service.ErroBackup):
            _job_tasks().executar_backup_tasks_db()
    assert chamadas == [True]


def test_backup_tasks_falha_retencao_nao_invalida_backup(ambiente, monkeypatch, tmp_path):
    app, uri = ambiente
    tasks_db = str(tmp_path / 'tasks.db')
    import sqlite3
    con = sqlite3.connect(tasks_db)
    con.execute('CREATE TABLE test (id INTEGER PRIMARY KEY)')
    con.commit()
    con.close()

    app.config['PIPE_BACKUP_TASKS_DB_PATH'] = tasks_db
    app.config['PIPE_BACKUP_TASKS_DIR'] = str(tmp_path / 'backups' / 'tasks')

    def retencao(*_args, **_kwargs):
        raise OSError('disco indisponível')

    monkeypatch.setattr(_job_tasks().backup_service, 'aplicar_retencao', retencao)
    with app.app_context():
        mensagem = _job_tasks().executar_backup_tasks_db()

    assert 'Backup' in mensagem
    with models.obter_sessao(uri) as sessao:
        registo = sessao.query(models.BackupRegisto).filter(
            models.BackupRegisto.ficheiro.like('tasks-%')).one()
        assert registo.valido is True
        assert registo.retencao == 'falha'
        assert 'disco indisponível' in registo.retencao_detalhe


def test_executor_executa_backup_tasks_desarmado_categoria_sistema(ambiente, tmp_path):
    """Com PIPE_TASKS_ARMADO=0, tarefa categoria sistema (backup_tasks) executa."""
    app, uri = ambiente
    tasks_db = str(tmp_path / 'tasks.db')
    import sqlite3
    con = sqlite3.connect(tasks_db)
    con.execute('CREATE TABLE test (id INTEGER PRIMARY KEY)')
    con.commit()
    con.close()

    app.config['TASKS_DATABASE_URI'] = f'sqlite:///{tasks_db}'
    app.config['PIPE_BACKUP_TASKS_DB_PATH'] = tasks_db
    app.config['PIPE_BACKUP_TASKS_DIR'] = str(tmp_path / 'backups' / 'tasks')
    models.limpar_cache()
    models.criar_esquema(app.config['TASKS_DATABASE_URI'])
    registry.limpar_registo()
    registry.descobrir()

    with app.app_context():
        resultado = Executor(uri).executar('backup_tasks_db')

    assert resultado.estado == 'sucesso'
    assert resultado.execucao_id is not None
    with models.obter_sessao(uri) as sessao:
        run = sessao.get(models.TaskRun, resultado.execucao_id)
        assert run.estado == 'sucesso'
        assert sessao.query(models.BackupRegisto).filter(
            models.BackupRegisto.ficheiro.like('tasks-%')).count() == 1
