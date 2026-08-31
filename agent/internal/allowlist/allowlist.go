// Package allowlist re-validates every SQL statement the agent is asked to
// run, independently of whatever the backend already checked server-side.
// The agent never trusts the backend blindly — this is the last line of
// defense before anything touches the customer's database (spec: strict
// operation allowlist, must not execute arbitrary Gemini-generated SQL).
//
// v1 only ever runs EXPLAIN over a single read-only SELECT/WITH statement.
// There is no mutating command type at all yet, so there is nothing here to
// gate behind a separate human-approval flag — see the backend's
// app/models/agent.go docstring for the CREATE INDEX extension this design
// leaves room for.
package allowlist

import (
	"fmt"
	"strings"
)

// IsReadOnlySelect reports whether sql is safe to wrap in EXPLAIN and run:
// exactly one statement, starting with SELECT or WITH after trimming
// whitespace and SQL comments, and containing no embedded statement
// terminator (which would indicate a second, unreviewed statement smuggled
// in after a semicolon).
func IsReadOnlySelect(sql string) error {
	stripped := stripComments(sql)
	trimmed := strings.TrimSpace(stripped)
	if trimmed == "" {
		return fmt.Errorf("empty statement")
	}

	body := strings.TrimRight(trimmed, ";")
	if strings.Contains(body, ";") {
		return fmt.Errorf("only a single statement is allowed")
	}

	upper := strings.ToUpper(body)
	if !strings.HasPrefix(upper, "SELECT") && !strings.HasPrefix(upper, "WITH") {
		return fmt.Errorf("only read-only SELECT/WITH statements are allowed, got: %.20s", trimmed)
	}

	// A crude substring check, not a real parser: it can reject a SELECT whose
	// own string literals happen to contain one of these words followed by a
	// space (e.g. a WHERE clause matching literal text "delete me"). That's an
	// acceptable false positive for a defense-in-depth check that runs after
	// the backend has already parsed and safety-classified the statement with
	// a real SQL parser — erring toward over-rejection here is the safe
	// direction, and it keeps this binary free of a full SQL grammar dependency.
	for _, forbidden := range []string{"INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "TRUNCATE ", "CREATE ", "GRANT ", "REVOKE "} {
		if strings.Contains(upper, forbidden) {
			return fmt.Errorf("statement contains a disallowed keyword: %s", strings.TrimSpace(forbidden))
		}
	}

	return nil
}

// stripComments removes -- line comments and /* */ block comments so a
// mutation hidden inside a comment-prefixed trick (e.g. "--\nDELETE ...")
// can't slip past the prefix check below it.
func stripComments(sql string) string {
	var b strings.Builder
	runes := []rune(sql)
	for i := 0; i < len(runes); i++ {
		if runes[i] == '-' && i+1 < len(runes) && runes[i+1] == '-' {
			for i < len(runes) && runes[i] != '\n' {
				i++
			}
			continue
		}
		if runes[i] == '/' && i+1 < len(runes) && runes[i+1] == '*' {
			i += 2
			for i+1 < len(runes) && !(runes[i] == '*' && runes[i+1] == '/') {
				i++
			}
			i++
			continue
		}
		b.WriteRune(runes[i])
	}
	return b.String()
}
