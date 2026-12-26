import os
from functools import lru_cache
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

load_dotenv()

@lru_cache
def get_pool():
    url = os.environ.get('DATABASE_URL')
    if not url:
        raise RuntimeError('DATABASE_URL is required')
    pool = ConnectionPool(url, kwargs={'row_factory': dict_row}, min_size=1, max_size=10, open=False)
    pool.open(wait=True)
    return pool
