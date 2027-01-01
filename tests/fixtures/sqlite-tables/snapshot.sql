-- A small GeoPackage-marked database with an AUTOINCREMENT internal sqlite_sequence table.
PRAGMA application_id = 1196444487;
CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT);
INSERT INTO items(name) VALUES ('kept');
