"""Config package initialization with PyMySQL compatibility."""
try:
    import pymysql

    pymysql.install_as_MySQLdb()
except ImportError:
    pass
