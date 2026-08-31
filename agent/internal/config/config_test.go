package config

import (
	"path/filepath"
	"testing"
)

func TestLoadMissingFileReturnsNilNotError(t *testing.T) {
	state, err := Load(filepath.Join(t.TempDir(), "does-not-exist.json"))
	if err != nil {
		t.Fatalf("expected no error for a missing file, got: %v", err)
	}
	if state != nil {
		t.Fatalf("expected nil state for a missing file, got: %+v", state)
	}
}

func TestSaveThenLoadRoundTrips(t *testing.T) {
	path := filepath.Join(t.TempDir(), "state.json")
	original := &State{AgentID: "agent-1", APIKey: "qp_secret"}

	if err := Save(path, original); err != nil {
		t.Fatalf("Save: %v", err)
	}

	loaded, err := Load(path)
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if loaded == nil || loaded.AgentID != original.AgentID || loaded.APIKey != original.APIKey {
		t.Fatalf("expected %+v, got %+v", original, loaded)
	}
}
