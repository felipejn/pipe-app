"""Jobs de negócio registados no scheduler do PIPE."""
from app.tasks.jobs import combustiveis, euromilhoes, pipeline_manha  # noqa: F401

TASK_MODULES = ('combustiveis', 'euromilhoes', 'pipeline_manha')
