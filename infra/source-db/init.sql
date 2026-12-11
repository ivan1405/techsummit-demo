CREATE TABLE agency_service_cases (
  case_id TEXT PRIMARY KEY,
  agency_id TEXT NOT NULL,
  opened_on DATE NOT NULL,
  category TEXT NOT NULL,
  status TEXT NOT NULL
);
INSERT INTO agency_service_cases VALUES
  ('CASE-001', 'A001', DATE '2026-10-05', 'Carrier appointment', 'Closed'),
  ('CASE-002', 'A002', DATE '2026-10-13', 'Commission reconciliation', 'Open'),
  ('CASE-003', 'A003', DATE '2026-11-02', 'AMS migration', 'In progress'),
  ('CASE-004', 'A001', DATE '2026-11-18', 'Renewal support', 'Open');
CREATE ROLE reader LOGIN PASSWORD 'reader';
GRANT SELECT ON agency_service_cases TO reader;
