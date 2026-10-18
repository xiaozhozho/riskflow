import pandas as pd
import psycopg2
import pymysql
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from ..config import (
    MYSQL_DATABASE,
    MYSQL_HOST,
    MYSQL_PASSWORD,
    MYSQL_PORT,
    MYSQL_USER,
    POSTGRESQL_DATABASE,
    POSTGRESQL_HOST,
    POSTGRESQL_PASSWORD,
    POSTGRESQL_PORT,
    POSTGRESQL_USER,
)


class Database:
    """Base database helper for SQL read/write operations."""

    def __init__(self, host="", port=None, user="", password="", database="") -> None:
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.database = database

    def select_by_sql(self, sql, params=None, chunksize=None):
        """Run a SQL query and return a DataFrame (or an iterator when chunked).

        Args:
            sql: SQLAlchemy TextClause or string with named placeholders
                (e.g. ``text('select * from t where apply_date >= :start')``).
            params: mapping of bind parameters, e.g.
                ``{'start': '2024-01-01'}``. Always prefer params over
                f-string interpolation to avoid SQL injection.
            chunksize: when set, return an iterator of DataFrames with at
                most ``chunksize`` rows each for large backtest extracts.
        """
        query = text(sql) if isinstance(sql, str) else sql
        if chunksize is None:
            return pd.io.sql.read_sql(query, con=self.conn, params=params)
        return pd.io.sql.read_sql(query, con=self.conn, params=params, chunksize=chunksize)

    def insert_to_table(self, data, table_name, index=False, create=False):
        """Insert a DataFrame into a database table."""
        if create:
            data.to_sql(table_name, con=self.engine, index=index)
        else:
            data.to_sql(table_name, con=self.engine, if_exists="append", index=index)

    def execute_sql(self, sql, params=None):
        """Execute a SQL statement for inserts, updates, or maintenance tasks.

        Pass ``params`` (tuple/dict) for driver-level binding instead of
        formatting values into the string, e.g.
        ``db.execute_sql('insert into t (a) values (%s)', (value,))``.
        """
        try:
            self.cursor.execute(sql, params) if params is not None else self.cursor.execute(sql)
            self.connection.commit()
        except Exception as exc:
            raise ValueError(f"SQL Error: {sql}") from exc

    def create_all_orm(self, Base):
        """Create all ORM tables declared on a SQLAlchemy base."""
        Base.metadata.create_all(self.engine)

    def close(self):
        """Dispose connections held by this helper."""
        for attr in ("conn", "connection"):
            handle = getattr(self, attr, None)
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass
        engine = getattr(self, "engine", None)
        if engine is not None:
            try:
                engine.dispose()
            except Exception:
                pass

    def __enter__(self):
        """Enable ``with MySQL(...) as db`` usage."""
        return self

    def __exit__(self, exc_type, exc, tb):
        """Close connections on context exit."""
        self.close()
        return False


class MySQL(Database):
    """MySQL database helper."""

    def __init__(
        self,
        host=MYSQL_HOST,
        port=MYSQL_PORT,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        database=MYSQL_DATABASE,
    ) -> None:
        super().__init__(host=host, port=port, user=user, password=password, database=database)
        self.engine = create_engine(f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}")
        self.conn = self.engine.connect()
        self.session = sessionmaker(bind=self.engine)
        self.connection = pymysql.connect(
            host=host, user=user, password=password, database=database
        )
        self.cursor = self.connection.cursor()


class PostgreSQL(Database):
    """PostgreSQL database helper."""

    def __init__(
        self,
        host=POSTGRESQL_HOST,
        port=POSTGRESQL_PORT,
        user=POSTGRESQL_USER,
        password=POSTGRESQL_PASSWORD,
        database=POSTGRESQL_DATABASE,
    ) -> None:
        super().__init__(host=host, port=port, user=user, password=password, database=database)
        self.engine = create_engine(f"postgresql://{user}:{password}@{host}/{database}")
        self.conn = self.engine.connect()
        self.session = sessionmaker(bind=self.engine)
        self.connection = psycopg2.connect(
            host=host, user=user, password=password, database=database
        )
        self.cursor = self.connection.cursor()
