"""Registo central de tarefas (Task Registry) da Etapa 1.

O registo tem de permitir ao scheduler descobrir tarefas automaticamente,
validar os metadados no momento do `@task` e rejeitar ids duplicados.
"""
import pytest

from app.tasks import registry
from app.tasks.registry import (
    ErroRegisto,
    TaskSpec,
    descobrir,
    listar_tasks,
    obter_task,
    task,
)
from app.tasks.schedules import diario


@pytest.fixture(autouse=True)
def limpar_registo():
    """Cada teste parte de um registo vazio (o registo é global)."""
    registry.limpar_registo()
    yield
    registry.limpar_registo()


def test_task_decorador_regista_e_devolve_a_funcao():
    @task(id='t_registo', nome='Tarefa de registo',
          descricao='Uma descrição', categoria='teste')
    def minha():
        return 'ok'

    assert minha() == 'ok'
    spec = obter_task('t_registo')
    assert isinstance(spec, TaskSpec)
    assert spec.funcao is minha
    assert spec.nome == 'Tarefa de registo'
    assert spec.descricao == 'Uma descrição'
    assert spec.categoria == 'teste'
    # Opcionais com os valores por omissão da especificação
    assert spec.agendamento is None
    assert spec.timeout_s == 300.0
    assert spec.tentativas_max == 1
    assert spec.activa is True
    assert spec.manual is True


def test_id_por_omissao_e_o_nome_da_funcao():
    @task(nome='Sem id')
    def tarefa_do_sistema():
        pass

    assert obter_task('tarefa_do_sistema').nome == 'Sem id'


def test_id_invalido_e_rejeitado():
    with pytest.raises(ErroRegisto) as erro:
        @task(id='Mau-Id', nome='Inválida')
        def mau():
            pass

    assert 'identificador' in str(erro.value).lower()


def test_nome_em_branco_e_rejeitado():
    with pytest.raises(ErroRegisto):
        @task(id='t_sem_nome', nome='   ')
        def sem_nome():
            pass


def test_id_duplicado_e_rejeitado():
    @task(id='t_duplicada', nome='Primeira')
    def primeira():
        pass

    with pytest.raises(ErroRegisto) as erro:
        @task(id='t_duplicada', nome='Segunda')
        def segunda():
            pass

    assert 'já registada' in str(erro.value)


def test_timeout_invalido_e_rejeitado():
    with pytest.raises(ErroRegisto) as erro:
        @task(id='t_timeout', nome='Timeout', timeout_s=0)
        def sem_timeout():
            pass

    assert 'timeout' in str(erro.value).lower()


def test_tentativas_invalidas_sao_rejeitadas():
    with pytest.raises(ErroRegisto) as erro:
        @task(id='t_tentativas', nome='Tentativas', tentativas_max=0)
        def sem_tentativas():
            pass

    assert 'tentativas' in str(erro.value).lower()


def test_agendamento_invalido_e_rejeitado_no_registo():
    # Agendamento montado directamente (sem passar pelas fábricas validadas)
    agendamento = registry.Agendamento('diario', {'hora': 99})

    with pytest.raises(ErroRegisto) as erro:
        @task(id='t_agendamento', nome='Agendamento', agendamento=agendamento)
        def com_agendamento():
            pass

    assert 'agendamento' in str(erro.value).lower()


def test_agendamento_valido_fica_na_especificacao():
    @task(id='t_diaria', nome='Diária', agendamento=diario(hora=7))
    def diaria():
        pass

    spec = obter_task('t_diaria')
    assert spec.agendamento.tipo == 'diario'
    assert spec.agendamento.parametros == {'hora': 7, 'minuto': 0}


def test_obter_task_desconhecida_levanta():
    with pytest.raises(ErroRegisto) as erro:
        obter_task('t_inexistente')

    assert 'desconhecida' in str(erro.value)


def test_listar_tasks_devolve_as_registadas_por_ordem():
    @task(id='t_b', nome='B')
    def b():
        pass

    @task(id='t_a', nome='A')
    def a():
        pass

    assert [s.id for s in listar_tasks()] == ['t_a', 't_b']


def test_descobrir_importa_o_pacote_de_jobs(tmp_path, monkeypatch):
    """A descoberta automática importa o pacote e regista as tarefas."""
    pacote = tmp_path / 'jobs_pipe_teste'
    pacote.mkdir()
    (pacote / '__init__.py').write_text(
        'from app.tasks.registry import task\n'
        '@task(id=\'t_descoberta\', nome=\'Descoberta\')\n'
        'def t_descoberta():\n'
        '    pass\n',
        encoding='utf-8')
    monkeypatch.syspath_prepend(str(tmp_path))

    registadas = descobrir('jobs_pipe_teste')

    assert 't_descoberta' in [s.id for s in registadas]


def test_descobrir_pacote_predefinido_regista_jobs():
    # A descoberta predefinida importa os jobs de negócio da Etapa 3.
    ids = {spec.id for spec in descobrir()}
    assert {'euromilhoes', 'combustiveis', 'pipeline_manha'} <= ids
