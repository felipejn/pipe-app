"""Cópia de segurança da base de dados SQLite do PIPE.

Uso:
    python scripts/backup_bd.py
    python scripts/backup_bd.py --dir /caminho/backups
    python scripts/backup_bd.py --verificar CAMINHO
    python scripts/backup_bd.py --origem tasks --dir /caminho/backups/tasks

Mantém o comando e o destino legado (`instance/backups`), mas delega no
serviço `app/services/backup_service.py`: a cópia passa a usar a API de backup
do SQLite em vez de `shutil.copy2` sobre a BD activa. A retenção GFS é
responsabilidade da tarefa `backup_bd` no worker; este script nunca elimina
ficheiros, para não apagar cópias manuais ou antigas.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import backup_service  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description='Cópia consistente da BD funcional do PIPE.')
    parser.add_argument('--origem', default=None,
                        help=('BD SQLite a copiar (por omissão, pipe.db). '
                              'Use "pipe" ou "tasks" para selecionar a BD predefinida.'))
    parser.add_argument('--dir', default=None,
                        help='Diretório de destino (por omissão, '
                             'instance/backups).')
    parser.add_argument('--sem-restauro', action='store_true',
                        help='Não executar o teste de restauro da cópia.')
    parser.add_argument('--verificar', default=None, metavar='CAMINHO',
                        help='Re-verificar um backup existente, sem copiar.')
    argumentos = parser.parse_args(argv)

    if argumentos.verificar:
        resultado = backup_service.verificar_existente(
            argumentos.verificar,
            testar_restauro_=not argumentos.sem_restauro)
        print(f'Backup: {resultado.caminho}')
        print(f'Integridade: {resultado.integridade} '
              f'({resultado.integridade_detalhe})')
        print(f'Restauro: {resultado.restauro} '
              f'({resultado.restauro_detalhe})')
        if resultado.erro:
            print(f'ERRO: {resultado.erro}', file=sys.stderr)
        return 0 if resultado.sucesso else 1

    # Determinar origem, destino e prefixo baseados em --origem
    origem_arg = argumentos.origem
    if origem_arg == 'tasks':
        origem = backup_service.origem_tasks_padrao()
        destino = backup_service.destino_tasks_padrao()
        prefixo = 'tasks'
    elif origem_arg == 'pipe':
        origem = backup_service.origem_padrao()
        destino = backup_service.destino_padrao()
        prefixo = 'pipe'
    else:
        # Caminho explícito ou None (usa origem_padrao)
        origem = origem_arg or backup_service.origem_padrao()
        destino = argumentos.dir or backup_service.destino_padrao()
        prefixo = 'pipe'

    if argumentos.dir:
        destino = argumentos.dir

    try:
        resultado = backup_service.executar_backup(
            origem=origem, destino_dir=destino,
            testar_restauro_=not argumentos.sem_restauro,
            prefixo=prefixo)
    except backup_service.ErroBackup as erro:
        print(f'ERRO: {erro}', file=sys.stderr)
        return 1

    print(f'Cópia criada: {resultado.caminho} '
          f'({resultado.tamanho_bytes} bytes)')
    print(f'Integridade: {resultado.integridade}; '
          f'SHA-256: {resultado.sha256}; restauro: {resultado.restauro}')
    print('Retenção gerida pela tarefa backup_bd; nenhum ficheiro eliminado.')
    return 0 if resultado.sucesso else 1


if __name__ == '__main__':
    sys.exit(main())
