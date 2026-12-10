-- Query copy of files kept in R2 (ADR 0007). Rebuild: scripts/state.sh pull && scripts/state.sh d1.
-- season is the start year (the directory name, e.g. 2026 for 2026/27).

-- site/data/history/<season>/forecasts/<slug>.json, with teams from site/data/matches/<slug>.json
CREATE TABLE IF NOT EXISTS football_receipts (
  competition TEXT NOT NULL,   -- site slug, e.g. premier-league
  fixture_id INTEGER NOT NULL,
  season INTEGER NOT NULL,
  kickoff TEXT NOT NULL,
  generated_at TEXT NOT NULL,  -- forecast origin
  home_id INTEGER,
  away_id INTEGER,
  home TEXT,
  away TEXT,
  p_home REAL,
  p_draw REAL,
  p_away REAL,
  body TEXT NOT NULL,          -- the receipt as published, JSON
  PRIMARY KEY (competition, fixture_id)
) WITHOUT ROWID;

-- data/odds/<season>/<code>.csv merged with <code>_prices.csv
CREATE TABLE IF NOT EXISTS football_odds_quotes (
  competition TEXT NOT NULL,   -- archive code, e.g. PL
  match_id TEXT NOT NULL,
  fetched_at TEXT NOT NULL,    -- equals observed_at
  season INTEGER NOT NULL,
  commence_time TEXT NOT NULL,
  home_team TEXT NOT NULL,
  away_team TEXT NOT NULL,
  body TEXT NOT NULL,          -- every non-empty column of both rows, JSON numbers where numeric
  PRIMARY KEY (competition, match_id, fetched_at)
) WITHOUT ROWID;

-- data/results/<season>/<code>.csv
CREATE TABLE IF NOT EXISTS football_european_results (
  espn_id TEXT PRIMARY KEY,
  competition TEXT NOT NULL,   -- EL or ECL
  season INTEGER NOT NULL,
  kickoff TEXT NOT NULL,
  stage TEXT NOT NULL,
  home_team TEXT NOT NULL,
  away_team TEXT NOT NULL,
  home_goals INTEGER NOT NULL,
  away_goals INTEGER NOT NULL,
  status TEXT NOT NULL,
  shootout_winner TEXT,
  fetched_at TEXT NOT NULL
) WITHOUT ROWID;

-- site/data/history/<season>/<slug>.json, one row per club, metric and date (values in percent)
CREATE TABLE IF NOT EXISTS football_history (
  competition TEXT NOT NULL,
  season INTEGER NOT NULL,
  club_id INTEGER NOT NULL,
  metric TEXT NOT NULL,        -- title, ucl, releg; top8 ... title for the Champions League
  date TEXT NOT NULL,
  club TEXT NOT NULL,
  value REAL NOT NULL,
  PRIMARY KEY (competition, season, club_id, metric, date)
) WITHOUT ROWID;

-- site/data/history/<season>/ratings/<YYYY-MM>.json, one row per club and run
CREATE TABLE IF NOT EXISTS football_rating_runs (
  as_of TEXT NOT NULL,         -- run origin
  club_id INTEGER NOT NULL,
  season INTEGER NOT NULL,
  cutoff TEXT NOT NULL,        -- latest result used
  rating REAL,
  attack REAL,
  defense REAL,
  PRIMARY KEY (as_of, club_id)
) WITHOUT ROWID;
