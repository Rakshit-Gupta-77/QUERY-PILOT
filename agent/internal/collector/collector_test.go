package collector

import (
	"context"
	"database/sql"
	"testing"
)

// Runs against the same dev Postgres the backend's own test suite uses (see
// backend/tests/conftest.py) — a real database, not a mock, with
// pg_stat_statements enabled via shared_preload_libraries in docker-compose.yml.
const testConnString = "postgres://querypilot:querypilot@localhost:5442/querypilot?sslmode=disable"

func openTestDB(t *testing.T) *sql.DB {
	t.Helper()
	db, err := Open(testConnString)
	if err != nil {
		t.Fatalf("opening test database: %v", err)
	}
	t.Cleanup(func() { db.Close() })
	if err := db.PingContext(context.Background()); err != nil {
		t.Skipf("dev Postgres not reachable at %s, skipping: %v", testConnString, err)
	}
	return db
}

func TestPostgresVersion(t *testing.T) {
	db := openTestDB(t)
	version, err := PostgresVersion(context.Background(), db)
	if err != nil {
		t.Fatalf("PostgresVersion: %v", err)
	}
	if version == "" {
		t.Fatal("expected a non-empty version string")
	}
	t.Logf("connected to: %s", version)
}

func TestPgStatStatementsAvailable(t *testing.T) {
	db := openTestDB(t)
	// The dev docker-compose Postgres has shared_preload_libraries set for this —
	// see README "pg_stat_statements needs shared_preload_libraries set at the
	// Postgres server level". If it's not available in this environment (e.g. a
	// bare local Postgres without the extension preloaded), skip rather than fail.
	if !PgStatStatementsAvailable(context.Background(), db) {
		t.Skip("pg_stat_statements not available on this Postgres instance")
	}
}

func TestCollectQueryStats(t *testing.T) {
	db := openTestDB(t)
	if !PgStatStatementsAvailable(context.Background(), db) {
		t.Skip("pg_stat_statements not available on this Postgres instance")
	}

	// Generate at least one real, distinctive query so there's something to collect.
	if _, err := db.Exec("SELECT 1 AS collector_test_marker"); err != nil {
		t.Fatalf("seeding a query to collect: %v", err)
	}

	stats, err := CollectQueryStats(context.Background(), db)
	if err != nil {
		t.Fatalf("CollectQueryStats: %v", err)
	}
	if len(stats) == 0 {
		t.Fatal("expected at least one collected query stat")
	}
	for _, s := range stats {
		if s.Calls <= 0 {
			t.Errorf("expected calls > 0 for query %q, got %d", s.Query, s.Calls)
		}
	}
}

func TestExplainQueryRejectsMutation(t *testing.T) {
	db := openTestDB(t)
	_, _, _, err := ExplainQuery(context.Background(), db, "DELETE FROM pg_stat_statements")
	if err == nil {
		t.Fatal("expected ExplainQuery to reject a non-SELECT statement before ever touching the database")
	}
}

func TestExplainQueryRunsRealSelect(t *testing.T) {
	db := openTestDB(t)
	if _, err := db.Exec("CREATE TABLE IF NOT EXISTS collector_test_table (id serial primary key, name text)"); err != nil {
		t.Fatalf("creating test table: %v", err)
	}
	t.Cleanup(func() { db.Exec("DROP TABLE IF EXISTS collector_test_table") })
	if _, err := db.Exec("INSERT INTO collector_test_table (name) VALUES ('a'), ('b')"); err != nil {
		t.Fatalf("seeding test table: %v", err)
	}

	plan, planningMs, executionMs, err := ExplainQuery(context.Background(), db, "SELECT * FROM collector_test_table")
	if err != nil {
		t.Fatalf("ExplainQuery: %v", err)
	}
	if plan == nil {
		t.Fatal("expected a non-nil plan")
	}
	if _, ok := plan["Node Type"]; !ok {
		t.Errorf("expected plan to have a Node Type, got: %v", plan)
	}
	if planningMs <= 0 || executionMs < 0 {
		t.Errorf("expected real positive timings, got planning=%v execution=%v", planningMs, executionMs)
	}
}
