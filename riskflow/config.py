"""
riskflow global configuration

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
DOLPHINDB_HOST = os.getenv("DOLPHINDB_HOST", "localhost")
DOLPHINDB_PORT = int(os.getenv("DOLPHINDB_PORT", 8848))
DOLPHINDB_USER = os.getenv("DOLPHINDB_USER")
DOLPHINDB_PASSWORD = os.getenv("DOLPHINDB_PASSWORD")

# MySQL
MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", 3306))
MYSQL_USER = os.getenv("MYSQL_USER")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE")

# PostgreSQL
POSTGRESQL_HOST = os.getenv("POSTGRESQL_HOST", "localhost")
POSTGRESQL_PORT = int(os.getenv("POSTGRESQL_PORT", 5432))
POSTGRESQL_USER = os.getenv("POSTGRESQL_USER")
POSTGRESQL_PASSWORD = os.getenv("POSTGRESQL_PASSWORD")
POSTGRESQL_DATABASE = os.getenv("POSTGRESQL_DATABASE")

# Hive
HIVE_HOST = os.getenv("HIVE_HOST", "localhost")
HIVE_PORT = int(os.getenv("HIVE_PORT", 10000))
HIVE_DATABASE = os.getenv("HIVE_DATABASE")
HIVE_USER = os.getenv("HIVE_USER")
HIVE_PASSWORD = os.getenv("HIVE_PASSWORD")
HIVE_AUTH = os.getenv("HIVE_AUTH")

# Email
EMAIL_SERVER = os.getenv("EMAIL_SERVER")
EMAIL_PORT = os.getenv("EMAIL_PORT")
EMAIL_USERNAME = os.getenv("EMAIL_USERNAME")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
EMAIL_SENDER = os.getenv("EMAIL_SENDER")
EMAIL_RECEIVER = os.getenv("EMAIL_RECEIVER")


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
START = "1900-01-01"
PERIOD = 99999999
PERIODS = [30, 60, 90, 120, 180, 270, 360, 540, 720]
LAST = "last"
ALL = "all"
MIN_SAMPLE = 30  # minimum sample size for a node metric to count as reliable
MAX_PERCENT = 0.05  # default upper bound of the intercepted share in threshold selection

# Node settings
DEFAULT_NODE_WIDTH = 24
DEFAULT_ALPHA_PX_LENGTH = 8
NODE_CMAP_NAME = "rainbow"
# Node border colors are the single source of truth for utils.helpers.get_border_color.
ACCEPT_NODE_COLOR = "rgb(0, 250, 154)"  # MediumSpringGreen
REJECT_NODE_COLOR = "rgb(255, 20, 147)"  # DeepPink
BLOCK_NODE_COLOR = "rgb(0, 0, 255)"  # Blue
MANUAL_NODE_COLOR = "rgb(255, 127, 80)"  # Coral
GROUP_NODE_COLOR = "rgb(0, 0, 255)"  # Blue
DEFAULT_NODE_COLOR = "rgb(135, 206, 250)"  # LightSkyBlue
