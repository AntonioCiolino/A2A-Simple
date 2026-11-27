CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY, spec_json TEXT NOT NULL, port INTEGER, status TEXT NOT NULL DEFAULT 'down',
  kind TEXT NOT NULL DEFAULT 'managed',  -- managed | external
  url TEXT);
CREATE TABLE IF NOT EXISTS bus_messages (
  id TEXT PRIMARY KEY, topic TEXT NOT NULL, key TEXT, payload TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'pending',  -- pending | in_flight | done | dead
  attempts INTEGER NOT NULL DEFAULT 0, not_before REAL NOT NULL DEFAULT 0, last_error TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL, ref_id TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS queue_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT, queue TEXT NOT NULL, payload TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS funds (account TEXT PRIMARY KEY, balance REAL);
CREATE TABLE IF NOT EXISTS results (message_id TEXT PRIMARY KEY, body TEXT);
