"""Isolated local MySQL/Redis resources for cross-service tests; never logs credentials."""
import os
import re
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import pymysql
from redis import Redis

ROOT = Path(__file__).resolve().parents[1]


def local_config():
    values = {}
    env = ROOT / "backend/.env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
    source = (ROOT / "backend/src/main/resources/application.yml").read_text(encoding="utf-8")

    def get(key, default=""):
        match = re.search(r"\$\{" + re.escape(key) + r":([^}]*)\}", source)
        return os.environ.get(key, values.get(key, match.group(1) if match else default))

    return {key: get(key, fallback) for key, fallback in {
        "MYSQL_URL": "jdbc:mysql://127.0.0.1:3306/luxiango", "MYSQL_USER": "luxiango", "MYSQL_PASSWORD": "",
        "REDIS_HOST": "127.0.0.1", "REDIS_PORT": "6379", "REDIS_PASSWORD": "", "REDIS_DATABASE": "0"}.items()}


def usage_snapshot(config):
    endpoint = urlsplit(config["MYSQL_URL"].removeprefix("jdbc:"))
    with pymysql.connect(host=endpoint.hostname or "127.0.0.1", port=endpoint.port or 3306,
                         user=config["MYSQL_USER"], password=config["MYSQL_PASSWORD"],
                         database=endpoint.path.strip("/"), charset="utf8mb4") as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*),SUM(usage_status='reported'),MAX(model) FROM chat_request")
            return cursor.fetchone()


@contextmanager
def isolated_storage():
    config = local_config()
    endpoint = urlsplit(config["MYSQL_URL"].removeprefix("jdbc:"))
    database = "luxiango_test_" + uuid4().hex
    namespace = database + ":"
    connection = pymysql.connect(host=endpoint.hostname or "127.0.0.1", port=endpoint.port or 3306,
                                 user=config["MYSQL_USER"], password=config["MYSQL_PASSWORD"], charset="utf8mb4", autocommit=True)
    redis = Redis(host=config["REDIS_HOST"], port=int(config["REDIS_PORT"]), db=int(config["REDIS_DATABASE"]),
                  password=config["REDIS_PASSWORD"] or None, socket_connect_timeout=3, socket_timeout=3)
    created = False
    try:
        redis.ping()
        with connection.cursor() as cursor:
            cursor.execute(f"CREATE DATABASE `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        created = True
        authority = endpoint.netloc
        query = (endpoint.query + "&" if endpoint.query else "") + "allowPublicKeyRetrieval=true"
        yield {**config, "MYSQL_URL": f"jdbc:mysql://{authority}/{database}?{query}", "REDIS_NAMESPACE": namespace,
               "COOKIE_SECURE": "false", "ADMIN_BOOTSTRAP_PASSWORD": ""}
    finally:
        try:
            # Match and delete only this test's unique prefix. Do not use FLUSHDB.
            for key in redis.scan_iter(match=namespace + "*", count=200):
                redis.delete(key)
        finally:
            redis.close()
            try:
                if created:
                    assert re.fullmatch(r"luxiango_test_[a-f0-9]{32}", database)
                    with connection.cursor() as cursor:
                        cursor.execute(f"DROP DATABASE `{database}`")
            finally:
                connection.close()
