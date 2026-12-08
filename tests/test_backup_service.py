"""Backups consistentes da BD funcional — testes isolados, sem BDs reais."""
import hashlib
import os
import sqlite3
import stat
from datetime import datetime, timezone

import pytest

from app.services import backup_service


def _sha(caminho):
    h = hashlib.sha256()
    with open(caminho, 'rb') as f:
        for bloco in iter(lambda: f.read(65536), b''):
            h.update(bloco)
    return h.hexdigest()


def _criar_bd(caminho, com_dados=True):
    con = sqlite3.connect(caminho)
    con.execute(
        'CREATE TABLE utilizadores (id INTEGER PRIMARY KEY, nome TEXT)')
    con.execute('CREATE TABLE tarefas (id INTEGER PRIMARY KEY, texto TEXT)')
    if com_dados:
        con.execute("INSERT INTO utilizadores (nome) VALUES ('ana')")
        con.execute("INSERT INTO tarefas (texto) VALUES ('teste')")
    con.commit()
    con.close()
    return caminho


@pytest.fixture
def origem(tmp_path):
    return _criar_bd(str(tmp_path / 'pipe.db'))


@pytest.fixture
def destino(tmp_path):
    return str(tmp_path / 'backups')


def test_backup_cria_copia_valida_sem_alterar_origem(origem, destino):
    sha_antes = _sha(origem)
    modo_antes = _modo_journal(origem)

    resultado = backup_service.criar_backup(origem=origem, destino_dir=destino)

    assert resultado.sucesso is True
    assert resultado.integridade == 'ok'
    assert resultado.tamanho_bytes == os.path.getsize(resultado.caminho)
    assert resultado.sha256 == _sha(resultado.caminho)
    assert {'utilizadores', 'tarefas'} <= set(resultado.tabelas)

    # A origem não é tocada e continua em journal_mode=delete (sem WAL).
    assert _sha(origem) == sha_antes
    assert _modo_journal(origem) == modo_antes == 'delete'
    assert not os.path.exists(origem + '-journal')
    assert not os.path.exists(origem + '-wal')

    con = sqlite3.connect(resultado.caminho)
    assert con.execute('SELECT nome FROM utilizadores').fetchone()[0] == 'ana'
    con.close()


def test_backup_com_ligacao_ativa_a_origem(origem, destino):
    ligacao = sqlite3.connect(origem)
    ligacao.execute("INSERT INTO tarefas (texto) VALUES ('ligação aberta')")
    ligacao.commit()

    try:
        resultado = backup_service.criar_backup(
            origem=origem, destino_dir=destino)
    finally:
        ligacao.close()

    assert resultado.sucesso is True
    con = sqlite3.connect(resultado.caminho)
    textos = [linha[0] for linha in con.execute('SELECT texto FROM tarefas')]
    con.close()
    assert 'ligação aberta' in textos


def test_integridade_deteta_copia_corrompida(origem, destino):
    resultado = backup_service.criar_backup(origem=origem, destino_dir=destino)
    with open(resultado.caminho, 'r+b') as f:
        f.truncate(64)

    verificacao = backup_service.verificar_existente(
        resultado.caminho, sha256=resultado.sha256)

    assert verificacao.sucesso is False
    assert verificacao.integridade == 'falha'
    assert verificacao.integridade_detalhe


def test_sha256_deteta_alteracao_posterior(origem, destino):
    resultado = backup_service.criar_backup(origem=origem, destino_dir=destino)
    with open(resultado.caminho, 'ab') as f:
        f.write(b'alteracao')

    assert backup_service.verificar_sha256(
        resultado.caminho, resultado.sha256) is False
    verificacao = backup_service.verificar_existente(
        resultado.caminho, sha256=resultado.sha256)
    assert verificacao.sucesso is False


def test_falha_na_copia_nao_deixa_temporarios(origem, destino, monkeypatch):
    def rebentar(*_args, **_kwargs):
        raise sqlite3.OperationalError('falha simulada de leitura')

    monkeypatch.setattr(backup_service, '_copiar_sqlite', rebentar)

    with pytest.raises(backup_service.ErroBackup):
        backup_service.criar_backup(origem=origem, destino_dir=destino)

    restantes = [n for n in os.listdir(destino) if n != '.pipe-backup.lock']
    assert restantes == []


def test_destino_existente_nao_e_substituido(origem, destino, monkeypatch):
    os.makedirs(destino, exist_ok=True)
    monkeypatch.setattr(backup_service, '_gerar_nome',
                        lambda _agora, prefixo='pipe': 'pipe-20260101T030000Z-aaaaaaaa.db')
    existente = os.path.join(destino, 'pipe-20260101T030000Z-aaaaaaaa.db')
    with open(existente, 'wb') as f:
        f.write(b'conteudo valido anterior')

    with pytest.raises(backup_service.ErroBackup):
        backup_service.criar_backup(origem=origem, destino_dir=destino)

    with open(existente, 'rb') as f:
        assert f.read() == b'conteudo valido anterior'
    temporarios = [n for n in os.listdir(destino) if n.startswith('.pipe-')]
    assert temporarios == ['.pipe-backup.lock']


def test_falta_de_espaco_e_tratada(origem, destino, monkeypatch):
    class Uso:
        free = 1
        total = 10
        used = 9

    monkeypatch.setattr(backup_service.shutil, 'disk_usage',
                        lambda _p: Uso())

    with pytest.raises(backup_service.ErroBackup, match='[Ee]spaço'):
        backup_service.criar_backup(origem=origem, destino_dir=destino)

    assert not os.path.exists(destino) or [
        n for n in os.listdir(destino) if not n.startswith('.')] == []


def test_temporarios_de_execucao_interrompida_sao_limpos(origem, destino):
    os.makedirs(destino, exist_ok=True)
    antigo = os.path.join(destino, '.pipe-incompleto.tmp')
    journal = antigo + '-journal'
    for caminho in (antigo, journal):
        with open(caminho, 'wb') as f:
            f.write(b'lixo')
        os.utime(caminho, (0, 0))

    backup_service.criar_backup(origem=origem, destino_dir=destino)

    assert not os.path.exists(antigo)
    assert not os.path.exists(journal)


def test_ficheiros_alheios_nao_sao_tocados(origem, destino):
    os.makedirs(destino, exist_ok=True)
    alheio = os.path.join(destino, 'pipe-before-migrations-20260101.db')
    nota = os.path.join(destino, 'nota.txt')
    with open(alheio, 'wb') as f:
        f.write(b'backup antigo')
    with open(nota, 'w') as f:
        f.write('não apagar')

    backup_service.criar_backup(origem=origem, destino_dir=destino)

    with open(alheio, 'rb') as f:
        assert f.read() == b'backup antigo'
    with open(nota) as f:
        assert f.read() == 'não apagar'


def test_permissoes_do_backup_sao_restritas(origem, destino):
    resultado = backup_service.criar_backup(origem=origem, destino_dir=destino)

    assert stat.S_IMODE(os.stat(resultado.caminho).st_mode) == 0o640
    assert stat.S_IMODE(os.stat(destino).st_mode) == 0o750


def test_origem_inexistente_falha_com_erro_claro(tmp_path, destino):
    with pytest.raises(backup_service.ErroBackup, match='não existe'):
        backup_service.criar_backup(
            origem=str(tmp_path / 'ausente.db'), destino_dir=destino)


def test_backup_bloqueado_por_outro_em_curso(origem, destino):
    os.makedirs(destino, exist_ok=True)
    with backup_service._lock_exclusivo(destino):
        with pytest.raises(backup_service.ErroBackup, match='em curso'):
            backup_service.criar_backup(
                origem=origem, destino_dir=destino)


def test_dois_backups_no_mesmo_segundo_tem_nomes_distintos(origem, destino):
    agora = datetime(2026, 12, 1, 3, 0, 0, tzinfo=timezone.utc)
    primeiro = backup_service.criar_backup(
        origem=origem, destino_dir=destino, agora=agora)
    segundo = backup_service.criar_backup(
        origem=origem, destino_dir=destino, agora=agora)

    assert primeiro.nome != segundo.nome
    assert os.path.exists(primeiro.caminho)
    assert os.path.exists(segundo.caminho)


def test_origem_padrao_deriva_de_uri_sqlite_absoluta(tmp_path, monkeypatch):
    monkeypatch.setenv('PIPE_BACKUP_DB_PATH', '')
    monkeypatch.setenv('SQLALCHEMY_DATABASE_URI',
                       f'sqlite:///{tmp_path}/pipe.db')
    assert backup_service.origem_padrao() == str(tmp_path / 'pipe.db')


def test_origem_padrao_rejeita_bd_em_memoria(monkeypatch):
    monkeypatch.setenv('PIPE_BACKUP_DB_PATH', '')
    monkeypatch.setenv('SQLALCHEMY_DATABASE_URI', 'sqlite:///:memory:')
    with pytest.raises(backup_service.ErroBackup, match='memória'):
        backup_service.origem_padrao()


def test_nome_do_backup_segue_padrao_estrito(origem, destino):
    resultado = backup_service.criar_backup(origem=origem, destino_dir=destino)
    assert backup_service.nome_valido(resultado.nome)
    for nome in ('pipe-before-migrations-20260101.db', 'nota.txt',
                 'pipe-20260101-030000.db', '.pipe-x.tmp'):
        assert not backup_service.nome_valido(nome)


# ── Novos testes para prefixo tasks e nomenclatura genérica ────────────────────

def test_nome_valido_generico_aceita_pipe_e_tasks(origem, destino):
    """nome_valido() com padrão genérico aceita ambos os prefixos."""
    resultado_pipe = backup_service.criar_backup(origem=origem, destino_dir=destino)
    assert backup_service.nome_valido(resultado_pipe.nome)

    resultado_tasks = backup_service.criar_backup(
        origem=origem, destino_dir=destino, prefixo='tasks')
    assert backup_service.nome_valido(resultado_tasks.nome)


def test_nome_valido_rejeita_invalido():
    """nome_valido_pipe() e nome_valido_tasks() rejeitam nomes fora do padrão estrito."""
    # Teste com validador estrito pipe
    invalidos_pipe = [
        'backup-20260101T030000Z-aaaaaaaa.db',
        'pipe-.db',
        'tasks-20260101T030000Z-aaaaaaaa.db',
        'pipe-20260101T030000.db',  # falta Z e hash
        'PIPE-20260101T030000Z-aaaaaaaa.db',  # maiúsculas
    ]
    for nome in invalidos_pipe:
        assert not backup_service.nome_valido_pipe(nome), f'pipe deveria rejeitar: {nome}'

    # Teste com validador estrito tasks
    invalidos_tasks = [
        'backup-20260101T030000Z-aaaaaaaa.db',
        'pipe-20260101T030000Z-aaaaaaaa.db',
        'tasks-',
        'tasks-20260101T030000.db',  # falta Z e hash
        'TASKS-20260101T030000Z-aaaaaaaa.db',  # maiúsculas
    ]
    for nome in invalidos_tasks:
        assert not backup_service.nome_valido_tasks(nome), f'tasks deveria rejeitar: {nome}'

    # Genérico rejeita prefixos não permitidos (apenas pipe e tasks)
    assert not backup_service.nome_valido('backup-20260101T030000Z-aaaaaaaa.db')


def test_gerar_nome_prefixo_pipe():
    """_gerar_nome(prefixo='pipe') gera nome com prefixo pipe."""
    agora = datetime(2026, 12, 8, 3, 30, 0, tzinfo=timezone.utc)
    nome = backup_service._gerar_nome(agora=agora, prefixo='pipe')
    assert nome.startswith('pipe-')
    assert len(nome) == len('pipe-YYYYMMDDTHHMMSSZ-xxxxxxxx.db')
    assert backup_service.nome_valido(nome, backup_service.PADRAO_FICHEIRO)


def test_gerar_nome_prefixo_tasks():
    """_gerar_nome(prefixo='tasks') gera nome com prefixo tasks."""
    agora = datetime(2026, 12, 8, 3, 30, 0, tzinfo=timezone.utc)
    nome = backup_service._gerar_nome(agora=agora, prefixo='tasks')
    assert nome.startswith('tasks-')
    assert len(nome) == len('tasks-YYYYMMDDTHHMMSSZ-xxxxxxxx.db')
    assert backup_service.nome_valido(nome, backup_service.PADRAO_FICHEIRO_TASKS)


def test_criar_backup_tasks_db_usa_prefixo_tasks(origem, destino):
    """criar_backup(prefixo='tasks') gera ficheiro tasks-*.db."""
    resultado = backup_service.criar_backup(
        origem=origem, destino_dir=destino, prefixo='tasks')
    assert resultado.sucesso is True
    assert resultado.nome.startswith('tasks-')
    assert backup_service.nome_valido_tasks(resultado.nome)
    assert os.path.exists(resultado.caminho)


def test_executar_backup_encaminha_prefixo(origem, destino, monkeypatch):
    """executar_backup() encaminha prefixo para criar_backup()."""
    chamados = []

    def mock_criar(origem, destino_dir, agora, prefixo='pipe'):
        chamados.append(prefixo)
        return backup_service.ResultadoBackup(
            sucesso=True, nome=f'{prefixo}-20261208T033000Z-aaaaaaaa.db',
            caminho=os.path.join(destino_dir, f'{prefixo}-20261208T033000Z-aaaaaaaa.db'),
            tamanho_bytes=100, sha256='x', integridade='ok', tabelas=['t'])

    monkeypatch.setattr(backup_service, 'criar_backup', mock_criar)
    monkeypatch.setattr(backup_service, 'testar_restauro',
                        lambda *a, **k: backup_service.ResultadoRestauro(True, 'ok', ['t']))

    backup_service.executar_backup(origem=origem, destino_dir=destino, prefixo='tasks')

    assert chamados == ['tasks']


def test_destino_tasks_padrao_respeita_env(tmp_path, monkeypatch):
    """destino_tasks_padrao() respeita PIPE_BACKUP_TASKS_DIR."""
    monkeypatch.setenv('PIPE_BACKUP_TASKS_DIR', '/custom/tasks/backups')
    assert backup_service.destino_tasks_padrao() == '/custom/tasks/backups'


def test_destino_tasks_padrao_fallback(monkeypatch, tmp_path):
    """Sem PIPE_BACKUP_TASKS_DIR, usa destino_padrao()/tasks."""
    monkeypatch.delenv('PIPE_BACKUP_TASKS_DIR', raising=False)
    monkeypatch.setenv('PIPE_BACKUP_DIR', str(tmp_path / 'backups'))
    # Reimportar para recarregar config
    import importlib
    importlib.reload(backup_service)
    assert backup_service.destino_tasks_padrao() == str(tmp_path / 'backups' / 'tasks')


def test_origem_tasks_padrao_resolve_uri(tmp_path, monkeypatch):
    """origem_tasks_padrao() resolve TASKS_DATABASE_URI."""
    monkeypatch.delenv('PIPE_BACKUP_TASKS_DB_PATH', raising=False)
    monkeypatch.setenv('TASKS_DATABASE_URI', f'sqlite:///{tmp_path}/tasks.db')
    import importlib
    importlib.reload(backup_service)
    assert backup_service.origem_tasks_padrao() == str(tmp_path / 'tasks.db')


def test_origem_tasks_padrao_rejeita_memoria(monkeypatch):
    """origem_tasks_padrao() rejeita BD em memória."""
    monkeypatch.delenv('PIPE_BACKUP_TASKS_DB_PATH', raising=False)
    monkeypatch.setenv('TASKS_DATABASE_URI', 'sqlite:///:memory:')
    import importlib
    importlib.reload(backup_service)
    with pytest.raises(backup_service.ErroBackup, match='memória'):
        backup_service.origem_tasks_padrao()


def test_limites_tasks_padrao_valores_padrao(monkeypatch):
    """limites_tasks_padrao() retorna defaults 7/4/6."""
    for var in ['PIPE_BACKUP_TASKS_DIARIOS', 'PIPE_BACKUP_TASKS_SEMANAS', 'PIPE_BACKUP_TASKS_MESES']:
        monkeypatch.delenv(var, raising=False)
    import importlib
    importlib.reload(backup_service)
    limites = backup_service.limites_tasks_padrao()
    assert limites.diarios == 7
    assert limites.semanas == 4
    assert limites.meses == 6


def _modo_journal(caminho):
    con = sqlite3.connect(caminho)
    try:
        return con.execute('PRAGMA journal_mode').fetchone()[0]
    finally:
        con.close()
