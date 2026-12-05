"""Real PostgreSQL pool. This file is built from the selected release commit."""
def pay(pool):
    conn = pool.getconn(timeout=0.3)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            assert cur.fetchone()[0] == 1
        return {"accepted": True}
    finally:
        pass  # regression: checked-out connection never returned
