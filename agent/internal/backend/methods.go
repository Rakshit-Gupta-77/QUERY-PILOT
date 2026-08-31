package backend

// Every JSON tag here must match the corresponding Pydantic schema field
// name exactly (app/schemas/agent.py) — this is the wire contract between
// the two, verified together at write time, not independently guessed.

type EnrollRequest struct {
	EnrollmentToken string `json:"enrollment_token"`
}

type EnrollResponse struct {
	AgentID string `json:"agent_id"`
	APIKey  string `json:"api_key"`
}

func (c *Client) Enroll(enrollmentToken string) (*EnrollResponse, error) {
	var out EnrollResponse
	if err := c.do("POST", "/api/v1/agent/enroll", "", EnrollRequest{EnrollmentToken: enrollmentToken}, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

type HeartbeatRequest struct {
	Version                   string `json:"version"`
	PostgresVersion           string `json:"postgres_version,omitempty"`
	PgStatStatementsAvailable bool   `json:"pg_stat_statements_available"`
}

func (c *Client) Heartbeat(req HeartbeatRequest) error {
	return c.do("POST", "/api/v1/agent/heartbeat", c.APIKey, req, nil)
}

type QueryStatItem struct {
	Query           string  `json:"query"`
	Calls           int64   `json:"calls"`
	TotalExecTimeMs float64 `json:"total_exec_time_ms"`
	MeanExecTimeMs  float64 `json:"mean_exec_time_ms"`
	MinExecTimeMs   float64 `json:"min_exec_time_ms"`
	MaxExecTimeMs   float64 `json:"max_exec_time_ms"`
	Rows            int64   `json:"rows"`
	SharedBlksHit   int64   `json:"shared_blks_hit"`
	SharedBlksRead  int64   `json:"shared_blks_read"`
}

type submitQueryStatsRequest struct {
	Stats []QueryStatItem `json:"stats"`
}

type SubmitQueryStatsResponse struct {
	IngestedCount int `json:"ingested_count"`
}

func (c *Client) SubmitQueryStats(stats []QueryStatItem) (*SubmitQueryStatsResponse, error) {
	var out SubmitQueryStatsResponse
	if err := c.do("POST", "/api/v1/agent/query-stats", c.APIKey, submitQueryStatsRequest{Stats: stats}, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

type Command struct {
	ID          string `json:"id"`
	CommandType string `json:"command_type"`
	SQLText     string `json:"sql_text"`
}

func (c *Client) ListCommands() ([]Command, error) {
	var out []Command
	if err := c.do("GET", "/api/v1/agent/commands", c.APIKey, nil, &out); err != nil {
		return nil, err
	}
	return out, nil
}

type CommandResult struct {
	Succeeded       bool           `json:"succeeded"`
	PlanJSON        map[string]any `json:"plan_json,omitempty"`
	PlanningTimeMs  *float64       `json:"planning_time_ms,omitempty"`
	ExecutionTimeMs *float64       `json:"execution_time_ms,omitempty"`
	Error           string         `json:"error,omitempty"`
}

func (c *Client) SubmitCommandResult(commandID string, result CommandResult) error {
	return c.do("POST", "/api/v1/agent/commands/"+commandID+"/result", c.APIKey, result, nil)
}
