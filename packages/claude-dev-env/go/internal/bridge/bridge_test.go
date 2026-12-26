package bridge

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestTranslateToolCall(t *testing.T) {
	name, input := TranslateToolCall(map[string]any{
		"name": "run_command",
		"args": map[string]any{"CommandLine": "echo hi", "Cwd": "/repo"},
	})
	if name != "Bash" || input["command"] != "echo hi" || input["cwd"] != "/repo" {
		t.Fatalf("unexpected run_command translation: %q %+v", name, input)
	}

	name, input = TranslateToolCall(map[string]any{
		"name": "replace_file_content",
		"args": map[string]any{"TargetFile": "/a.py", "TargetContent": "old", "ReplacementContent": "new"},
	})
	if name != "Edit" || input["file_path"] != "/a.py" || input["old_string"] != "old" || input["new_string"] != "new" {
		t.Fatalf("unexpected replace_file_content translation: %q %+v", name, input)
	}
}

func TestDispatchPreservesShellArgumentsAndProjectEnvironment(t *testing.T) {
	t.Setenv("CLAUDE_CODE_REMOTE", "")
	project := t.TempDir()
	binDirectory := filepath.Join(project, "bin with spaces")
	if err := os.Mkdir(binDirectory, 0o755); err != nil {
		t.Fatal(err)
	}
	binary := filepath.Join(binDirectory, "cde-hooks")
	body := `#!/bin/sh
printf '%s (%s) in %s with remote <%s>' "$1" "$2" "$CLAUDE_PROJECT_DIR" "$CLAUDE_CODE_REMOTE" >&2
exit 2
`
	if err := os.WriteFile(binary, []byte(body), 0o755); err != nil {
		t.Fatal(err)
	}
	command := `"` + filepath.ToSlash(binary) + `" claude "argument with spaces"`
	result := runHookCommand(command, DefaultTimeout, map[string]any{}, project, "")
	if result.decision != "deny" || !strings.HasPrefix(result.reason, "claude (argument with spaces) in ") || !strings.HasSuffix(result.reason, " with remote <>") {
		t.Fatalf("unexpected verdict: %+v", result)
	}
}

func TestTimedOutHookDiscardsPartialOutput(t *testing.T) {
	command := `printf '%s' '{"decision":"block","reason":"partial output"}'; sleep 4 & wait`
	start := time.Now()
	result := runHookCommand(command, 1, nil, "", "")
	if result.decision != "allow" || result.reason != "" || result.context != "" {
		t.Fatalf("unexpected verdict: %+v", result)
	}
	if duration := time.Since(start); duration >= 3*time.Second {
		t.Fatalf("hook exceeded its deadline: %s", duration)
	}
}

func TestBridgeCommandTimeouts(t *testing.T) {
	settingsPath := filepath.Join(t.TempDir(), "settings.json")
	settings := `{"hooks":{"PreToolUse":[{"hooks":[{"command":"first"},{"command":"second","timeout":45},{"command":"third","timeout":99}]}]}}`
	if err := os.WriteFile(settingsPath, []byte(settings), 0o600); err != nil {
		t.Fatal(err)
	}
	commands := collectCommands(settingsPath, "PreToolUse", nil)
	if len(commands) != 3 || commands[0].timeout != 30 || commands[1].timeout != 45 || commands[2].timeout != 60 {
		t.Fatalf("unexpected command timeouts: %+v", commands)
	}
}
