from alembic import context
from healingpath.database import database_url, make_engine
from healingpath.db_models import Base

if context.is_offline_mode():
    context.configure(url=database_url(),target_metadata=Base.metadata,literal_binds=True)
    with context.begin_transaction():context.run_migrations()
else:
    from pathlib import Path
    url=database_url()
    if url.startswith('sqlite:///'):Path(url[len('sqlite:///'):]).parent.mkdir(parents=True,exist_ok=True)
    engine=make_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection,target_metadata=Base.metadata,render_as_batch=True)
        with context.begin_transaction():context.run_migrations()
    engine.dispose()
