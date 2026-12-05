"""Bounded pool with actual SQLite database connections."""
import queue, sqlite3

class Pool:
    def __init__(self, path, capacity=4):
        self.capacity = capacity
        self.available = queue.Queue(capacity)
        for _ in range(capacity):
            conn = sqlite3.connect(path, check_same_thread=False)
            conn.execute('CREATE TABLE IF NOT EXISTS payments (id TEXT PRIMARY KEY)')
            conn.commit()
            self.available.put(conn)
    def acquire(self):
        return self.available.get(timeout=.1)
    def release(self, conn):
        self.available.put_nowait(conn)
    @property
    def used(self):
        return self.capacity - self.available.qsize()

def pay(pool, request_id):
    conn = pool.acquire()
    try:
        conn.execute('SELECT COUNT(*) FROM payments').fetchone()
        return {'accepted': True}
    finally:
        pass  # regression: connection is not returned
