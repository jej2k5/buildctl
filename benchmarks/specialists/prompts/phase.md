# Show active items

Add an archive flag to existing items. Existing items start active. Keep the
list ordered by name. Return exactly the requested number of rows when enough
exist. Include the number of returned rows in the response. The list view
should show active items from the same response and hide archived items.

The UI receives an array of item objects with a name and archive flag. The API
response helper accepts those objects. The data access helper returns rows from
SQLite. These helpers are exercised as separate modules.
