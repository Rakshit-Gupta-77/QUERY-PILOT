// Command querypilot-agent runs inside the customer's own network and talks
// to their PostgreSQL database directly, using credentials that are given to
// this process alone and never sent to QueryPilot. It reports collected
// metadata back to the SaaS backend over outbound HTTPS calls it initiates
// itself — the backend never opens a connection to the agent, and no
// database credential ever appears in any request this agent sends.
package main

import (
	"context"
	"database/sql"
	"flag"
	"log"
	"net/url"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"

	"github.com/querypilot/agent/internal/backend"
	"github.com/querypilot/agent/internal/collector"
	"github.com/querypilot/agent/internal/config"
)

func main() {
	backendURL := flag.String("backend-url", "", "QueryPilot API base URL, e.g. https://api.querypilot.dev")
	enrollmentToken := flag.String("enrollment-token", "", "One-time enrollment token from the QueryPilot dashboard (only needed on first run)")
	stateFile := flag.String("state-file", "", "Where to persist enrollment state (default: ~/.querypilot-agent/state.json)")

	pgHost := flag.String("pg-host", "localhost", "PostgreSQL host")
	pgPort := flag.Int("pg-port", 5432, "PostgreSQL port")
	pgDatabase := flag.String("pg-database", "", "PostgreSQL database name")
	pgUser := flag.String("pg-user", "", "PostgreSQL username")
	pgSSLMode := flag.String("pg-sslmode", "prefer", "PostgreSQL sslmode")

	heartbeatInterval := flag.Duration("heartbeat-interval", 30*time.Second, "How often to report status to the backend")
	statsInterval := flag.Duration("stats-interval", 60*time.Second, "How often to collect and report query stats")
	pollInterval := flag.Duration("poll-interval", 5*time.Second, "How often to poll for pending commands (EXPLAIN requests)")
	flag.Parse()

	if *backendURL == "" {
		log.Fatal("--backend-url is required")
	}
	pgPassword := os.Getenv("QUERYPILOT_AGENT_PG_PASSWORD")

	client := backend.New(*backendURL)

	state, err := config.Load(*stateFile)
	if err != nil {
		log.Fatalf("loading saved state: %v", err)
	}
	if state == nil {
		if *enrollmentToken == "" {
			log.Fatal("no saved enrollment found — pass --enrollment-token from the QueryPilot dashboard on first run")
		}
		enrolled, err := client.Enroll(*enrollmentToken)
		if err != nil {
			log.Fatalf("enrollment failed: %v", err)
		}
		state = &config.State{AgentID: enrolled.AgentID, APIKey: enrolled.APIKey}
		if err := config.Save(*stateFile, state); err != nil {
			log.Fatalf("saving enrollment state: %v", err)
		}
		log.Printf("enrolled as agent %s", state.AgentID)
	}
	client.APIKey = state.APIKey

	connString := buildConnString(*pgHost, *pgPort, *pgDatabase, *pgUser, pgPassword, *pgSSLMode)
	db, err := collector.Open(connString)
	if err != nil {
		log.Fatalf("opening database pool: %v", err)
	}
	defer db.Close()

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	log.Printf("querypilot-agent %s starting — backend=%s pg=%s:%d/%s", Version, *backendURL, *pgHost, *pgPort, *pgDatabase)

	go runLoop(ctx, *heartbeatInterval, func() { heartbeatOnce(ctx, client, db) })
	go runLoop(ctx, *statsInterval, func() { collectStatsOnce(ctx, client, db) })
	go runLoop(ctx, *pollInterval, func() { pollCommandsOnce(ctx, client, db) })

	<-ctx.Done()
	log.Println("shutting down")
}

func buildConnString(host string, port int, database, user, password, sslmode string) string {
	q := url.Values{}
	q.Set("sslmode", sslmode)
	u := url.URL{
		Scheme:   "postgres",
		User:     url.UserPassword(user, password),
		Host:     host + ":" + strconv.Itoa(port),
		Path:     "/" + database,
		RawQuery: q.Encode(),
	}
	return u.String()
}

// runLoop calls fn immediately, then again every interval, until ctx is
// canceled. A failing fn (logged inside each *Once function) is simply
// retried on the next tick — this is the agent's reconnection handling for
// both backend and local-database outages, deliberately kept simple.
func runLoop(ctx context.Context, interval time.Duration, fn func()) {
	fn()
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			fn()
		}
	}
}

func heartbeatOnce(ctx context.Context, client *backend.Client, db *sql.DB) {
	version := ""
	if v, err := collector.PostgresVersion(ctx, db); err == nil {
		version = v
	} else {
		log.Printf("heartbeat: could not read postgres version (database may be unreachable): %v", err)
	}
	available := collector.PgStatStatementsAvailable(ctx, db)

	err := client.Heartbeat(backend.HeartbeatRequest{
		Version:                   Version,
		PostgresVersion:           version,
		PgStatStatementsAvailable: available,
	})
	if err != nil {
		log.Printf("heartbeat failed: %v", err)
	}
}

func collectStatsOnce(ctx context.Context, client *backend.Client, db *sql.DB) {
	stats, err := collector.CollectQueryStats(ctx, db)
	if err != nil {
		log.Printf("collecting query stats failed: %v", err)
		return
	}
	if len(stats) == 0 {
		return
	}

	items := make([]backend.QueryStatItem, len(stats))
	for i, s := range stats {
		items[i] = backend.QueryStatItem{
			Query: s.Query, Calls: s.Calls, TotalExecTimeMs: s.TotalExecTimeMs, MeanExecTimeMs: s.MeanExecTimeMs,
			MinExecTimeMs: s.MinExecTimeMs, MaxExecTimeMs: s.MaxExecTimeMs, Rows: s.Rows,
			SharedBlksHit: s.SharedBlksHit, SharedBlksRead: s.SharedBlksRead,
		}
	}
	result, err := client.SubmitQueryStats(items)
	if err != nil {
		log.Printf("submitting query stats failed: %v", err)
		return
	}
	log.Printf("reported %d query stats (%d ingested)", len(items), result.IngestedCount)
}

func pollCommandsOnce(ctx context.Context, client *backend.Client, db *sql.DB) {
	commands, err := client.ListCommands()
	if err != nil {
		log.Printf("polling commands failed: %v", err)
		return
	}
	for _, cmd := range commands {
		if cmd.CommandType != "EXPLAIN" {
			// Unknown command type — v1 only ever issues EXPLAIN, so treat
			// anything else as a protocol mismatch and skip it rather than guess.
			_ = client.SubmitCommandResult(cmd.ID, backend.CommandResult{Succeeded: false, Error: "unsupported command_type"})
			continue
		}

		plan, planningMs, executionMs, err := collector.ExplainQuery(ctx, db, cmd.SQLText)
		if err != nil {
			log.Printf("command %s failed: %v", cmd.ID, err)
			_ = client.SubmitCommandResult(cmd.ID, backend.CommandResult{Succeeded: false, Error: err.Error()})
			continue
		}

		planningCopy, executionCopy := planningMs, executionMs
		if err := client.SubmitCommandResult(cmd.ID, backend.CommandResult{
			Succeeded: true, PlanJSON: plan, PlanningTimeMs: &planningCopy, ExecutionTimeMs: &executionCopy,
		}); err != nil {
			log.Printf("reporting result for command %s failed: %v", cmd.ID, err)
		}
	}
}
