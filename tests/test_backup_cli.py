"""Compatibilidade do script manual de backup (scripts/backup_bd.py)."""
import os

from app.services import backup_service
from scripts import backup_bd as cli

from tests.test_backup_service import _criar_bd


def test_cli_cria_backup_consistente(tmp_path):
    origem = _criar_bd(str(tmp_path / 'pipe.db'))
    destino = str(tmp_path / 'backups')

    codigo = cli.main(['--origem', origem, '--dir', destino])

    assert codigo == 0
    ficheiros = [n for n in os.listdir(destino)
                 if backup_service.nome_valido(n)]
    assert len(ficheiros) == 1
    verificacao = backup_service.verificar_existente(
        os.path.join(destino, ficheiros[0]), testar_restauro_=True)
    assert verificacao.sucesso is True


def test_cli_nao_apaga_ficheiros_existentes(tmp_path):
    origem = _criar_bd(str(tmp_path / 'pipe.db'))
    destino = tmp_path / 'backups'
    destino.mkdir()
    antigo = destino / 'pipe-before-migrations-20200101.db'
    antigo.write_bytes(b'antigo')

    assert cli.main(['--origem', origem, '--dir', str(destino)]) == 0

    assert antigo.read_bytes() == b'antigo'


def test_cli_origem_inexistente_devolve_erro(tmp_path):
    codigo = cli.main([
        '--origem', str(tmp_path / 'ausente.db'),
        '--dir', str(tmp_path / 'backups')])
    assert codigo == 1


def test_cli_verificar_backup_valido(tmp_path):
    origem = _criar_bd(str(tmp_path / 'pipe.db'))
    destino = str(tmp_path / 'backups')
    assert cli.main(['--origem', origem, '--dir', destino]) == 0
    nome = next(n for n in os.listdir(destino)
                if backup_service.nome_valido(n))

    assert cli.main(['--verificar', os.path.join(destino, nome)]) == 0


def test_cli_verificar_backup_invalido(tmp_path):
    caminho = tmp_path / 'pipe-20200101T030000Z-aaaaaaaa.db'
    caminho.write_bytes(b'nao e sqlite')

    assert cli.main(['--verificar', str(caminho)]) == 1


# ── Novos testes para --origem tasks ────────────────────────────────────────

def test_cli_origem_tasks_cria_backup_tasks(tmp_path, monkeypatch):
    """CLI com --origem tasks cria backup com prefixo tasks-."""
    origem = _criar_bd(str(tmp_path / 'tasks.db'))
    destino = str(tmp_path / 'backups' / 'tasks')
    monkeypatch.setenv('PIPE_BACKUP_TASKS_DB_PATH', origem)
    monkeypatch.setenv('PIPE_BACKUP_TASKS_DIR', destino)

    codigo = cli.main(['--origem', 'tasks'])

    assert codigo == 0
    ficheiros = [n for n in os.listdir(destino)
                 if backup_service.nome_valido_tasks(n)]
    assert len(ficheiros) == 1
    assert ficheiros[0].startswith('tasks-')
    verificacao = backup_service.verificar_existente(
        os.path.join(destino, ficheiros[0]), testar_restauro_=True)
    assert verificacao.sucesso is True


def test_cli_origem_pipe_cria_backup_pipe(tmp_path, monkeypatch):
    """CLI com --origem pipe (default) cria backup com prefixo pipe-."""
    origem = _criar_bd(str(tmp_path / 'pipe.db'))
    destino = str(tmp_path / 'backups')
    monkeypatch.setenv('PIPE_BACKUP_DB_PATH', origem)
    monkeypatch.setenv('PIPE_BACKUP_DIR', destino)

    codigo = cli.main(['--origem', 'pipe'])

    assert codigo == 0
    ficheiros = [n for n in os.listdir(destino)
                 if backup_service.nome_valido_pipe(n)]
    assert len(ficheiros) == 1
    assert ficheiros[0].startswith('pipe-')


def test_cli_origem_invalida_devolve_erro(tmp_path):
    """CLI com --origem inválida devolve erro."""
    codigo = cli.main(['--origem', 'invalido', '--dir', str(tmp_path / 'backups')])
    assert codigo == 1
