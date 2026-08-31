package allowlist

import "testing"

func TestIsReadOnlySelect(t *testing.T) {
	cases := []struct {
		name    string
		sql     string
		wantErr bool
	}{
		{"plain select", "SELECT * FROM users WHERE id = 1", false},
		{"with clause", "WITH x AS (SELECT 1) SELECT * FROM x", false},
		{"lowercase select", "select id from users", false},
		{"trailing semicolon ok", "SELECT 1;", false},
		{"leading whitespace and comment", "-- get users\nSELECT * FROM users", false},

		{"empty", "", true},
		{"whitespace only", "   \n\t", true},
		{"delete", "DELETE FROM users", true},
		{"update", "UPDATE users SET name = 'x'", true},
		{"insert", "INSERT INTO users (name) VALUES ('x')", true},
		{"drop table", "DROP TABLE users", true},
		{"create index", "CREATE INDEX idx ON users (name)", true},
		{"multiple statements", "SELECT 1; DELETE FROM users", true},
		{"mutation hidden behind comment", "--\nDELETE FROM users", true},
		{"select then hidden mutation via comment trick", "SELECT 1 /* ; DELETE FROM users */", false},
		{"data-modifying CTE", "WITH x AS (DELETE FROM users RETURNING *) SELECT * FROM x", true},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			err := IsReadOnlySelect(tc.sql)
			if tc.wantErr && err == nil {
				t.Errorf("expected an error for %q, got nil", tc.sql)
			}
			if !tc.wantErr && err != nil {
				t.Errorf("expected no error for %q, got: %v", tc.sql, err)
			}
		})
	}
}
