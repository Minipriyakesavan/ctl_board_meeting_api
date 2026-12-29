"""RQ worker entrypoint. No queues defined yet (jobs arrive per-feature); this just
proves the worker container starts and can reach Redis.
"""

import os

from redis import Redis
from rq import Worker

if __name__ == "__main__":
    conn = Redis.from_url(os.environ["REDIS_URL"])
    Worker(["default"], connection=conn).work()
