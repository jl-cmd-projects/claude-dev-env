package dispatch

import (
	"os"
	"path/filepath"
	"testing"
)

func writeTestFile(t *testing.T, path, text string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(text), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestNeedsNestedToolHooks(t *testing.T) {
	homeDir := t.TempDir()
	t.Setenv("HOME", homeDir)
	t.Setenv("USERPROFILE", homeDir)
	parentDir := t.TempDir()
	alphaDir := filepath.Join(parentDir, "alpha")
	settingsPath := filepath.Join(alphaDir, ".claude", "settings.json")
	writeTestFile(t, filepath.Join(alphaDir, ".git", "HEAD"), "")
	writeTestFile(t, filepath.Join(parentDir, "root", ".git", "HEAD"), "")
	writeTestFile(t, filepath.Join(homeDir, ".claude", "state", "nested-project-hooks", "started", "alpha.reported"), "")
	bashOnly := `{"hooks":{"PreToolUse":[{"matcher":"Bash|Edit","hooks":[{"type":"command","command":"x"}]}]}}`
	everyTool := `{"hooks":{"PreToolUse":[{"hooks":[{"type":"command","command":"x"}]}]}}`
	openRepeat := `{"hooks":{"PreToolUse":[{"matcher":"mcp__.{,40}__send","hooks":[{"type":"command","command":"x"}]}]}}`
	lookbehind := `{"hooks":{"PreToolUse":[{"matcher":"(?<=x)Bash","hooks":[{"type":"command","command":"x"}]}]}}`

	lookahead := `{"hooks":{"PreToolUse":[{"matcher":"mcp__(?!a__(?:b|c)$).*__(b|c)","hooks":[{"type":"command","command":"x"}]}]}}`

	for _, each := range []struct {
		name, settings, session, tool, project string
		want                                   bool
	}{
		{"no matcher selects the tool", bashOnly, "started", "Read", parentDir, false},
		{"matcher selects the tool", bashOnly, "started", "Edit", parentDir, true},
		{"matcher needs the whole name", bashOnly, "started", "BashOutput", parentDir, false},
		{"repeat count Go reads as text", openRepeat, "started", "mcp__a__send", parentDir, true},
		{"absent matcher selects every tool", everyTool, "started", "Read", parentDir, true},
		{"pattern only Python reads", lookbehind, "started", "Read", parentDir, true},
		{"lookahead that cannot select the tool", lookahead, "started", "Read", parentDir, false},
		{"lookahead that can select the tool", lookahead, "started", "mcp__d__b", parentDir, true},
		{"unreadable settings", "{", "started", "Read", parentDir, true},
		{"checkout setup not reported", bashOnly, "fresh", "Read", parentDir, true},
		{"no session id", bashOnly, "", "Read", parentDir, true},
		{"sibling of a checkout root", bashOnly, "started", "Edit", filepath.Join(parentDir, "root"), true},
		{"quiet sibling of a checkout root", bashOnly, "started", "Read", filepath.Join(parentDir, "root"), false},
	} {
		t.Run(each.name, func(t *testing.T) {
			writeTestFile(t, settingsPath, each.settings)
			runner := &Runner{Env: map[string]string{"CLAUDE_PROJECT_DIR": each.project, "CLAUDE_CODE_REMOTE": "true"}}
			if got := runner.needsNestedToolHooks(each.tool, each.session); got != each.want {
				t.Fatalf("needsNestedToolHooks = %v, want %v", got, each.want)
			}
		})
	}
}
