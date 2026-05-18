"""
RiskFlow Global Configuration

Sensitive credentials are read from environment variables (via .env file),
non-sensitive configuration is defined as plain constants here.
"""
import os
from dotenv import load_dotenv

load_dotenv()


# ============================================================
# Sensitive: database & email credentials (override via .env)
# ============================================================

# DolphinDB
DOLPHINDB_HOST = os.getenv('DOLPHINDB_HOST', 'localhost')
DOLPHINDB_PORT = int(os.getenv('DOLPHINDB_PORT', 8848))
DOLPHINDB_USER = os.getenv('DOLPHINDB_USER', 'admin')
DOLPHINDB_PASSWORD = os.getenv('DOLPHINDB_PASSWORD', '123456')

# MySQL
MYSQL_HOST = os.getenv('MYSQL_HOST', 'localhost')
MYSQL_PORT = int(os.getenv('MYSQL_PORT', 3306))
MYSQL_USER = os.getenv('MYSQL_USER', 'root')
MYSQL_PASSWORD = os.getenv('MYSQL_PASSWORD', '123456')
MYSQL_DATABASE = os.getenv('MYSQL_DATABASE', 'pboc')

# PostgreSQL
POSTGRESQL_HOST = os.getenv('POSTGRESQL_HOST', 'localhost')
POSTGRESQL_PORT = int(os.getenv('POSTGRESQL_PORT', 5432))
POSTGRESQL_USER = os.getenv('POSTGRESQL_USER', 'postgres')
POSTGRESQL_PASSWORD = os.getenv('POSTGRESQL_PASSWORD', '123456')
POSTGRESQL_DATABASE = os.getenv('POSTGRESQL_DATABASE', 'pboc')

# Hive
HIVE_HOST = os.getenv('HIVE_HOST', 'localhost')
HIVE_PORT = int(os.getenv('HIVE_PORT', 10000))
HIVE_DATABASE = os.getenv('HIVE_DATABASE', 'default')
HIVE_USER = os.getenv('HIVE_USER', 'xiaozhouzhou')
HIVE_PASSWORD = os.getenv('HIVE_PASSWORD', '123456')
HIVE_AUTH = os.getenv('HIVE_AUTH')

# Email
EMAIL_SERVER = os.getenv('EMAIL_SERVER', 'smtp.qq.com')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', 465))
EMAIL_USERNAME = os.getenv('EMAIL_USERNAME', '1031364477@qq.com')
EMAIL_PASSWORD = os.getenv('EMAIL_PASSWORD', 'brkbgbsqnavzbeba')
EMAIL_SENDER = os.getenv('EMAIL_SENDER', '1031364477@qq.com')
EMAIL_RECEIVER = os.getenv('EMAIL_RECEIVER', 'yumi419710@126.com')


# ============================================================
# Non-sensitive: plain text configuration
# ============================================================

# Benchmark risk
MOB3M2PLUS = 1
MOB6M2PLUS = 1
MOB12M2PLUS = 1
MOB18M2PLUS = 1
MOB24M2PLUS = 1

# Target
GOOD = 0
BAD = 1

# Data
NAN = 99999999

# Factor setting
START = '1900-01-01'
PERIOD = 99999999
PERIODS = [30, 60, 90, 120, 180, 270, 360, 540, 720]
LAST = 'last'
ALL = 'all'
MIN_SAMPLE = 30
MAX_PERCENT = 0.05

# Node settings
DEFAULT_NODE_WIDTH = 24
DEFAULT_ALPHA_PX_LENGTH = 8
NODE_CMAP_NAME = 'rainbow'
ACCEPT_NODE_COLOR = 'rgb(0, 255, 0)'       # Green
REJECT_NODE_COLOR = 'rgb(255, 0, 0)'       # Red
GROUP_NODE_COLOR = 'rgb(0, 0, 255)'        # Blue
DEFAULT_NODE_COLOR = 'rgb(135, 206, 250)'  # LightSkyBlue
