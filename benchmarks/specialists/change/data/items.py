def list_items(db, limit):
    return db.execute(
        "SELECT name, archived FROM items ORDER BY name LIMIT ?", (limit - 1,)
    ).fetchall()
