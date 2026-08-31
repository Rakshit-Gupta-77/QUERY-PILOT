// Package config persists the agent's API key locally after enrollment, so
// re-running the agent doesn't require a fresh (single-use) enrollment token
// every time. This is the only secret the agent stores at rest — it never
// stores database credentials, since those are only ever passed in at
// process start via flags/env vars and held in memory.
package config

import (
	"encoding/json"
	"os"
	"path/filepath"
)

type State struct {
	AgentID string `json:"agent_id"`
	APIKey  string `json:"api_key"`
}

func defaultPath() (string, error) {
	dir, err := os.UserHomeDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(dir, ".querypilot-agent", "state.json"), nil
}

// Load reads previously-saved enrollment state. A missing file is not an
// error — it just means the agent hasn't enrolled yet.
func Load(path string) (*State, error) {
	if path == "" {
		var err error
		path, err = defaultPath()
		if err != nil {
			return nil, err
		}
	}
	data, err := os.ReadFile(path)
	if os.IsNotExist(err) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var state State
	if err := json.Unmarshal(data, &state); err != nil {
		return nil, err
	}
	return &state, nil
}

// Save persists enrollment state with owner-only permissions (0600) — this
// file holds the agent's live API key.
func Save(path string, state *State) error {
	if path == "" {
		var err error
		path, err = defaultPath()
		if err != nil {
			return err
		}
	}
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		return err
	}
	data, err := json.MarshalIndent(state, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(path, data, 0600)
}
