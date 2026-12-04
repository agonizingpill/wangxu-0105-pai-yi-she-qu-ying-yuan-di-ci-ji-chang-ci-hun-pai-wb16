CREATE TABLE cinema_halls(
  code TEXT PRIMARY KEY, label TEXT NOT NULL, seat_count INTEGER NOT NULL CHECK(seat_count BETWEEN 4 AND 500),
  route_family TEXT NOT NULL CHECK(route_family IN ('step_free','steps'))
);
CREATE TABLE licensed_films(
  code TEXT PRIMARY KEY,title TEXT NOT NULL, theme TEXT NOT NULL, minutes INTEGER NOT NULL CHECK(minutes BETWEEN 2 AND 150)
);
CREATE TABLE playback_rights(
  code TEXT PRIMARY KEY, film TEXT NOT NULL REFERENCES licensed_films(code),
  venue TEXT NOT NULL REFERENCES cinema_halls(code), opens INTEGER NOT NULL, expires INTEGER NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('valid','revoked')), version INTEGER NOT NULL DEFAULT 1,
  CHECK(opens<expires)
);
CREATE TABLE event_showings(
  code TEXT PRIMARY KEY, film TEXT NOT NULL REFERENCES licensed_films(code), active INTEGER,
  state TEXT NOT NULL DEFAULT 'open' CHECK(state IN ('open','withdrawn'))
);
CREATE TABLE showing_revisions(
  showing TEXT NOT NULL REFERENCES event_showings(code), version INTEGER NOT NULL CHECK(version>0),
  venue TEXT NOT NULL REFERENCES cinema_halls(code), permit TEXT NOT NULL REFERENCES playback_rights(code),
  starts INTEGER NOT NULL, ends INTEGER NOT NULL CHECK(ends>starts),
  volume_cap INTEGER NOT NULL CHECK(volume_cap BETWEEN 25 AND 100),
  moving_light INTEGER NOT NULL CHECK(moving_light IN (0,1)),
  intermission INTEGER NOT NULL CHECK(intermission IN (0,1)),
  arrangement TEXT NOT NULL CHECK(arrangement IN ('gentle','regular')),
  PRIMARY KEY(showing,version)
);
CREATE TABLE sensory_rechecks(
  code TEXT PRIMARY KEY, showing TEXT NOT NULL, version INTEGER NOT NULL, observed INTEGER NOT NULL,
  maximum_db INTEGER NOT NULL CHECK(maximum_db BETWEEN 15 AND 130), aisle_lux INTEGER NOT NULL CHECK(aisle_lux BETWEEN 0 AND 300),
  captions_verified INTEGER NOT NULL CHECK(captions_verified IN (0,1)),
  flashing_seen INTEGER NOT NULL CHECK(flashing_seen IN (0,1)),
  setup_ref TEXT NOT NULL UNIQUE, FOREIGN KEY(showing,version) REFERENCES showing_revisions(showing,version)
);
CREATE INDEX rechecks_by_version ON sensory_rechecks(showing,version,observed);
CREATE TABLE audience_profiles(
  code TEXT PRIMARY KEY, consent INTEGER NOT NULL CHECK(consent IN (0,1)), ceiling_db INTEGER NOT NULL CHECK(ceiling_db BETWEEN 25 AND 100),
  aisle_minimum INTEGER NOT NULL CHECK(aisle_minimum BETWEEN 0 AND 300),
  no_flash INTEGER NOT NULL CHECK(no_flash IN (0,1)), step_free INTEGER NOT NULL CHECK(step_free IN (0,1)),
  captions INTEGER NOT NULL CHECK(captions IN (0,1)), version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE audience_windows(
  audience TEXT NOT NULL REFERENCES audience_profiles(code), opens INTEGER NOT NULL, closes INTEGER NOT NULL,
  CHECK(opens<closes), PRIMARY KEY(audience,opens)
);
CREATE TABLE audience_themes(
  audience TEXT NOT NULL REFERENCES audience_profiles(code), theme TEXT NOT NULL, preference INTEGER NOT NULL CHECK(preference BETWEEN 1 AND 5),
  PRIMARY KEY(audience,theme)
);
CREATE TABLE preference_observations(
  receipt TEXT PRIMARY KEY, audience TEXT NOT NULL REFERENCES audience_profiles(code),
  theme TEXT NOT NULL, chosen INTEGER NOT NULL CHECK(chosen IN (0,1)),
  shortlist TEXT REFERENCES printed_shortlists(code), showing TEXT REFERENCES event_showings(code),
  UNIQUE(audience,shortlist,showing)
);
CREATE TABLE shortlist_drafts(
  code TEXT PRIMARY KEY, audience TEXT NOT NULL REFERENCES audience_profiles(code), as_of INTEGER NOT NULL, max_items INTEGER NOT NULL,
  fingerprint TEXT NOT NULL, options TEXT NOT NULL, disposition TEXT NOT NULL CHECK(disposition IN ('pending','published','discarded'))
);
CREATE TABLE printed_shortlists(
  code TEXT PRIMARY KEY, draft TEXT NOT NULL UNIQUE REFERENCES shortlist_drafts(code),
  audience TEXT NOT NULL REFERENCES audience_profiles(code), issued_at INTEGER NOT NULL, digest TEXT NOT NULL,
  proof_ref TEXT NOT NULL UNIQUE
);
CREATE TABLE shortlist_choices(
  short_code TEXT NOT NULL REFERENCES printed_shortlists(code), showing TEXT NOT NULL,
  version INTEGER NOT NULL, sensory_ref TEXT NOT NULL REFERENCES sensory_rechecks(code),
  assigned_rank INTEGER NOT NULL CHECK(assigned_rank>0),
  PRIMARY KEY(short_code,showing), FOREIGN KEY(showing,version) REFERENCES showing_revisions(showing,version)
);
CREATE TABLE shortlist_retractions(
  short_code TEXT PRIMARY KEY REFERENCES printed_shortlists(code), withdrawn_at INTEGER NOT NULL,
  reason TEXT NOT NULL, record_ref TEXT NOT NULL UNIQUE
);
CREATE TABLE meter_faults(
  code TEXT PRIMARY KEY, meter TEXT NOT NULL,
  recorded_at INTEGER NOT NULL, window_start INTEGER NOT NULL, window_end INTEGER NOT NULL,
  reason TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open' CHECK(state IN ('open','recalibrated')),
  CHECK(window_start<=window_end)
);
CREATE INDEX meter_faults_by_meter ON meter_faults(meter,window_start,window_end);
CREATE TABLE meter_recalibrations(
  code TEXT PRIMARY KEY, fault TEXT NOT NULL UNIQUE REFERENCES meter_faults(code),
  meter TEXT NOT NULL, passed_at INTEGER NOT NULL, record_ref TEXT NOT NULL UNIQUE
);
CREATE TABLE cinema_desk_events(
  id INTEGER PRIMARY KEY, subject TEXT NOT NULL, transition TEXT NOT NULL, detail TEXT NOT NULL
);
