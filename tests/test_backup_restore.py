"""Teste de restauro de backups em BDs temporárias — nunca toca em pipe.db."""
import hashlib
import os
import sqlite3

from app.services import backup_service

from tests.test_backup_service import _criar_bd


def _sha(caminho):
    h = hashlib.sha256()
    with open(caminho, 'rb') as f:
        for bloco in iter(lambda: f.read(65536), b''):
            h.update(bloco)
    return h.hexdigest()


def _backup(tmp_path):
    origem = _criar_bd(str(tmp_path / 'pipe.db'))
    destino = str(tmp_path / 'backups')
    resultado = backup_service.criar_backup(
        origem=origem, destino_dir=destino)
    return origem, resultado


def test_restauro_abre_backup_numa_bd_temporaria(tmp_path):
    origem, resultado = _backup(tmp_path)
    sha_antes = _sha(origem)
    area = tmp_path / 'restauros'
    area.mkdir()

    restauro = backup_service.testar_restauro(
        resultado.caminho, sha256=resultado.sha256,
        tabelas_esperadas=resultado.tabelas, dir_temporario=str(area))

    assert restauro.ok is True
    assert {'utilizadores', 'tarefas'} <= set(restauro.tabelas)
    # Nada fica para trás e a origem não foi alterada.
    assert list(area.iterdir()) == []
    assert _sha(origem) == sha_antes


def test_restauro_deteta_tabelas_em_falta(tmp_path):
    _origem, resultado = _backup(tmp_path)
    area = tmp_path / 'restauros'
    area.mkdir()

    restauro = backup_service.testar_restauro(
        resultado.caminho, tabelas_esperadas=['utilizadores', 'inexistente'],
        dir_temporario=str(area))

    assert restauro.ok is False
    assert 'inexistente' in restauro.detalhe
    assert list(area.iterdir()) == []


def test_restauro_deteta_backup_corrompido(tmp_path):
    _origem, resultado = _backup(tmp_path)
    with open(resultado.caminho, 'r+b') as f:
        f.truncate(32)
    area = tmp_path / 'restauros'
    area.mkdir()

    restauro = backup_service.testar_restauro(
        resultado.caminho, dir_temporario=str(area))

    assert restauro.ok is False
    assert list(area.iterdir()) == []


def test_restauro_falha_se_sha_nao_corresponder(tmp_path):
    _origem, resultado = _backup(tmp_path)
    area = tmp_path / 'restauros'
    area.mkdir()

    restauro = backup_service.testar_restauro(
        resultado.caminho, sha256='0' * 64, dir_temporario=str(area))

    assert restauro.ok is False
    assert 'SHA' in restauro.detalhe
    assert list(area.iterdir()) == []


def test_restauro_nao_abre_a_bd_funcional(tmp_path):
    origem, resultado = _backup(tmp_path)
    # Se algo tentasse escrever na origem, o ficheiro mudava.
    antes = (os.path.getsize(origem), _sha(origem))

    backup_service.testar_restauro(resultado.caminho)

    assert (os.path.getsize(origem), _sha(origem)) == antes


def test_backup_restaurado_e_uma_bd_sqlite_utilizavel(tmp_path):
    _origem, resultado = _backup(tmp_path)
    area = tmp_path / 'restauros'
    area.mkdir()

    restauro = backup_service.testar_restauro(
        resultado.caminho, tabelas_esperadas=['utilizadores'],
        dir_temporario=str(area))

    assert restauro.ok is True
    # A operação interna de restauro deixa a BD temporária utilizável até a
    # apagar; validamos que o ficheiro do backup abre e devolve os dados.
    con = sqlite3.connect(resultado.caminho)
    try:
        assert con.execute(
            'SELECT nome FROM utilizadores').fetchone()[0] == 'ana'
    finally:
        con.close()
