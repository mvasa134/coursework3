import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("MSSQL_CONNECTION_STRING", "Driver={ODBC Driver 18 for SQL Server};Server=localhost;Database=test;")
os.environ.setdefault("MQTT_ENABLED", "false")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-unit-tests-only")
