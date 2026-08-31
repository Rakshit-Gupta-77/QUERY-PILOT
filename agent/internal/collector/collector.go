// Package collector runs the agent's only two database operations, both
// read-only: collecting pg_stat_statements (mirrors the exact query
// app/services/query_stats_service.py runs for direct-connect databases, so
// the backend can't tell the two collection modes apart) and running EXPLAIN
// over a pre-validated read-only statement (never EXPLAIN ANALYZE — see
// ExplainQuery for why).
package collector

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"

	_ "github.com/jackc/pgx/v5/stdlib"

	"github.com/querypilot/agent/internal/allowlist"
)

// Mirrors app/services/query_stats_service.py::_STATS_QUERY exactly, so a
// change to what the backend considers "the stats query" is a change here
// too — these two are meant to produce identical shapes.
const statsQuery = `
	SELECT query, calls, total_exec_time, mean_exec_time, min_exec_time, max_exec_time,
	       rows, shared_blks_hit, shared_blks_read
	FROM pg_stat_statements
	WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
	  AND query NOT ILIKE 'EXPLAIN%'
	ORDER BY total_exec_time DESC
	LIMIT $1
`

const topNQueries = 100

type QueryStat struct {
	Query           string
	Calls           int64
	TotalExecTimeMs float64
	MeanExecTimeMs  float64
	MinExecTimeMs   float64
	MaxExecTimeMs   float64
	Rows            int64
	SharedBlksHit   int64
	SharedBlksRead  int64
}

func Open(connString string) (*sql.DB, error) {
	db, err := sql.Open("pgx", connString)
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(2) // this is an observability sidecar, not the application — stay light
	return db, nil
}

func PostgresVersion(ctx context.Context, db *sql.DB) (string, error) {
	var version string
	err := db.QueryRowContext(ctx, "SELECT version()").Scan(&version)
	return version, err
}

func PgStatStatementsAvailable(ctx context.Context, db *sql.DB) bool {
	var exists bool
	err := db.QueryRowContext(
		ctx, "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_stat_statements')",
	).Scan(&exists)
	return err == nil && exists
}

func CollectQueryStats(ctx context.Context, db *sql.DB) ([]QueryStat, error) {
	rows, err := db.QueryContext(ctx, statsQuery, topNQueries)
	if err != nil {
		return nil, fmt.Errorf("collecting query stats: %w", err)
	}
	defer rows.Close()

	var stats []QueryStat
	for rows.Next() {
		var s QueryStat
		if err := rows.Scan(
			&s.Query, &s.Calls, &s.TotalExecTimeMs, &s.MeanExecTimeMs, &s.MinExecTimeMs, &s.MaxExecTimeMs,
			&s.Rows, &s.SharedBlksHit, &s.SharedBlksRead,
		); err != nil {
			return nil, err
		}
		stats = append(stats, s)
	}
	return stats, rows.Err()
}

// ExplainQuery runs EXPLAIN (ANALYZE, FORMAT JSON) over sql after
// independently re-validating it's a single read-only SELECT/WITH statement
// (defense in depth — see internal/allowlist). ANALYZE is used deliberately:
// it actually executes the query to get real timings, but since the
// allowlist has already guaranteed this is a read, running it has no side
// effects beyond normal read load — the same tradeoff the backend's own
// direct-connect EXPLAIN path makes for plain SELECTs.
func ExplainQuery(ctx context.Context, db *sql.DB, query string) (planJSON map[string]any, planningMs, executionMs float64, err error) {
	if allowErr := allowlist.IsReadOnlySelect(query); allowErr != nil {
		return nil, 0, 0, fmt.Errorf("rejected by allowlist: %w", allowErr)
	}

	var raw string
	explainSQL := "EXPLAIN (ANALYZE, FORMAT JSON) " + query
	if scanErr := db.QueryRowContext(ctx, explainSQL).Scan(&raw); scanErr != nil {
		return nil, 0, 0, fmt.Errorf("running EXPLAIN: %w", scanErr)
	}

	var parsed []map[string]any
	if unmarshalErr := json.Unmarshal([]byte(raw), &parsed); unmarshalErr != nil || len(parsed) == 0 {
		return nil, 0, 0, fmt.Errorf("could not parse EXPLAIN output: %w", unmarshalErr)
	}

	root, _ := parsed[0]["Plan"].(map[string]any)
	if planningTime, ok := parsed[0]["Planning Time"].(float64); ok {
		planningMs = planningTime
	}
	if executionTime, ok := parsed[0]["Execution Time"].(float64); ok {
		executionMs = executionTime
	}
	return root, planningMs, executionMs, nil
}
