import pytest

from ginus.persistence.app_db.tool_executions import ToolExecutions
from ginus.persistence.database import write_transaction
from ginus.storage import bootstrap_database


@pytest.fixture
def execution_store(tmp_path_factory):
    path = tmp_path_factory.mktemp("app_data") / "app.sqlite3"
    bootstrap_database(path)
    with write_transaction(path) as db:
        db.execute("INSERT INTO providers VALUES ('p','P','url','[]',1,'t','t')")
        db.execute(
            "INSERT INTO workspaces VALUES ('w','W','root','id','available','t')"
        )
        db.execute("""INSERT INTO sessions VALUES
            ('s','w','p','agent','model','title','[]','active','t','t',NULL)""")
        db.execute("""INSERT INTO runs VALUES
            ('r','s','u','running',NULL,'model','agent','t','t')""")
    return ToolExecutions(path)
