import psycopg2
import pymysql
import pandas as pd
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

    def select_by_sql(self, sql):
        """Run a SQL query and return a DataFrame."""
        data = pd.io.sql.read_sql(text(sql), con=self.conn)
        return data

    def insert_to_table(self, data, table_name, index=False, create=False):
        """Insert a DataFrame into a database table."""
        if create:
            data.to_sql(table_name, con=self.engine, index=index)
        else:
            data.to_sql(table_name, con=self.engine, if_exists="append", index=index)

    def execute_sql(self, sql):
        """Execute a SQL statement for inserts, updates, or maintenance tasks."""
        try:
            self.cursor.execute(sql)
            self.connection.commit()
        except Exception as exc:
            raise ValueError(f"SQL Error: {sql}") from exc

    def excute_sql(self, sql):
        """Backward-compatible alias for the misspelled execute method."""
        return self.execute_sql(sql)

    def create_all_orm(self, Base):
        """Create all ORM tables declared on a SQLAlchemy base."""
        Base.metadata.create_all(self.engine)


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
        self.connection = pymysql.connect(host=host, user=user, password=password, database=database)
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
        self.connection = psycopg2.connect(host=host, user=user, password=password, database=database)
        self.cursor = self.connection.cursor()
