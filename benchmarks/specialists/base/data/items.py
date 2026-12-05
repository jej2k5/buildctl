def list_items(db):
    return db.execute("SELECT name FROM items ORDER BY name").fetchall()
