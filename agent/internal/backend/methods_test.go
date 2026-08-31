package backend

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestEnroll(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.URL.Path != "/api/v1/agent/enroll" {
			t.Errorf("unexpected request: %s %s", r.Method, r.URL.Path)
		}
		var body map[string]string
		json.NewDecoder(r.Body).Decode(&body)
		if body["enrollment_token"] != "tok123" {
			t.Errorf("expected enrollment_token=tok123, got %v", body)
		}
		json.NewEncoder(w).Encode(map[string]string{"agent_id": "agent-1", "api_key": "qp_abc"})
	}))
	defer server.Close()

	client := New(server.URL)
	result, err := client.Enroll("tok123")
	if err != nil {
		t.Fatalf("Enroll: %v", err)
	}
	if result.AgentID != "agent-1" || result.APIKey != "qp_abc" {
		t.Errorf("unexpected result: %+v", result)
	}
}

func TestHeartbeatSendsBearerAuthAndCorrectFields(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer qp_test" {
			t.Errorf("expected Bearer auth, got %q", r.Header.Get("Authorization"))
		}
		var body map[string]any
		json.NewDecoder(r.Body).Decode(&body)
		if body["version"] != "0.1.0" {
			t.Errorf("expected version field, got %v", body)
		}
		if _, ok := body["pg_stat_statements_available"]; !ok {
			t.Errorf("expected pg_stat_statements_available field, got %v", body)
		}
		w.WriteHeader(http.StatusNoContent)
	}))
	defer server.Close()

	client := New(server.URL)
	client.APIKey = "qp_test"
	err := client.Heartbeat(HeartbeatRequest{Version: "0.1.0", PostgresVersion: "PG 16", PgStatStatementsAvailable: true})
	if err != nil {
		t.Fatalf("Heartbeat: %v", err)
	}
}

func TestSubmitQueryStatsFieldNamesMatchBackendSchema(t *testing.T) {
	var captured map[string]any
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		json.NewDecoder(r.Body).Decode(&captured)
		json.NewEncoder(w).Encode(map[string]int{"ingested_count": 1})
	}))
	defer server.Close()

	client := New(server.URL)
	client.APIKey = "qp_test"
	result, err := client.SubmitQueryStats([]QueryStatItem{{
		Query: "SELECT 1", Calls: 5, TotalExecTimeMs: 10, MeanExecTimeMs: 2, MinExecTimeMs: 1, MaxExecTimeMs: 3,
		Rows: 5, SharedBlksHit: 100, SharedBlksRead: 2,
	}})
	if err != nil {
		t.Fatalf("SubmitQueryStats: %v", err)
	}
	if result.IngestedCount != 1 {
		t.Errorf("expected ingested_count=1, got %d", result.IngestedCount)
	}

	stats, _ := captured["stats"].([]any)
	if len(stats) != 1 {
		t.Fatalf("expected one stat item, got %v", captured)
	}
	item := stats[0].(map[string]any)
	// These exact keys are what app/schemas/agent.py::QueryStatItem expects.
	for _, key := range []string{"query", "calls", "total_exec_time_ms", "mean_exec_time_ms", "min_exec_time_ms", "max_exec_time_ms", "rows", "shared_blks_hit", "shared_blks_read"} {
		if _, ok := item[key]; !ok {
			t.Errorf("missing expected field %q in submitted stat item: %v", key, item)
		}
	}
}

func TestListCommandsAndSubmitResult(t *testing.T) {
	var resultCaptured map[string]any
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/api/v1/agent/commands":
			json.NewEncoder(w).Encode([]map[string]string{{"id": "cmd-1", "command_type": "EXPLAIN", "sql_text": "SELECT 1"}})
		case r.Method == http.MethodPost && r.URL.Path == "/api/v1/agent/commands/cmd-1/result":
			json.NewDecoder(r.Body).Decode(&resultCaptured)
			w.WriteHeader(http.StatusNoContent)
		default:
			t.Errorf("unexpected request: %s %s", r.Method, r.URL.Path)
		}
	}))
	defer server.Close()

	client := New(server.URL)
	client.APIKey = "qp_test"

	commands, err := client.ListCommands()
	if err != nil {
		t.Fatalf("ListCommands: %v", err)
	}
	if len(commands) != 1 || commands[0].ID != "cmd-1" || commands[0].SQLText != "SELECT 1" {
		t.Fatalf("unexpected commands: %+v", commands)
	}

	planningMs, executionMs := 1.5, 2.5
	err = client.SubmitCommandResult("cmd-1", CommandResult{
		Succeeded: true, PlanJSON: map[string]any{"Node Type": "Seq Scan"}, PlanningTimeMs: &planningMs, ExecutionTimeMs: &executionMs,
	})
	if err != nil {
		t.Fatalf("SubmitCommandResult: %v", err)
	}
	if resultCaptured["succeeded"] != true {
		t.Errorf("expected succeeded=true, got %v", resultCaptured)
	}
	plan, _ := resultCaptured["plan_json"].(map[string]any)
	if plan["Node Type"] != "Seq Scan" {
		t.Errorf("expected plan_json.Node Type = Seq Scan, got %v", resultCaptured["plan_json"])
	}
}

func TestErrorResponseIsSurfaced(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusUnauthorized)
		w.Write([]byte(`{"error":{"message":"Invalid agent API key"}}`))
	}))
	defer server.Close()

	client := New(server.URL)
	client.APIKey = "qp_bad"
	err := client.Heartbeat(HeartbeatRequest{Version: "0.1.0"})
	if err == nil {
		t.Fatal("expected an error for a 401 response")
	}
}
