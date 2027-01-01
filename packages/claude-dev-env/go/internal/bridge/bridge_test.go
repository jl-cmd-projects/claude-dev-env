package bridge

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"runtime"
	"strconv"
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

func TestMCPCallsReachHooksUnderTheirClaudeNames(t *testing.T) {
	const create = "mcp__github__create_pull_request"
	input := map[string]any{"owner": "o", "repo": "r"}
	lazy := func(server, tool string, arguments any) map[string]any {
		return map[string]any{"ServerName": server, "ToolName": tool, "Arguments": arguments}
	}
	for _, each := range []struct {
		rawName  string
		args     map[string]any
		wantName string
	}{
		{"call_mcp_tool", lazy("github-mcp-server", "create_pull_request", input), create},
		{"call_mcp_tool", lazy("github", "create_pull_request", `{"owner":"o","repo":"r"}`), create},
		{"call_mcp_tool", lazy("mod-deck_drawer", "mod_deck_banner", input), "mcp__mod-deck_drawer__mod_deck_banner"},
		{"mcp_my_github-mcp_create_pull_request", input, create},
		{"mcp_github_work_create_pull_request", input, create},
		{"mcp_github.com_create_pull_request", input, create},
		{"mcp_ado_repo_create_pull_request", input, "mcp_ado_repo_create_pull_request"},
		{create, input, create},
	} {
		name, got := TranslateToolCall(map[string]any{"name": each.rawName, "args": each.args})
		if name != each.wantName || !reflect.DeepEqual(got, input) {
			t.Fatalf("%s translated to %q %+v", each.rawName, name, got)
		}
	}
}

func TestEveryPublicGitHubToolFamilyIsTranslated(t *testing.T) {
	for _, tool := range []string{
		"actions_get", "custom_properties_write", "discussion_comment_write", "find_duplicate",
		"github_support_docs_search", "hide_issue_comment", "repository_ruleset_read", "reprioritize_sub_issue",
		"set_issue_fields", "ui_get", "unhide_issue_comment", "unresolve_review_thread",
	} {
		name, _ := TranslateToolCall(map[string]any{"name": "mcp_github_" + tool})
		if name != "mcp__github__"+tool {
			t.Fatalf("%s translated to %q", tool, name)
		}
	}
}

func TestAServerNamedWithAToolWordStillReachesTheGate(t *testing.T) {
	for rawName, tool := range map[string]string{
		"mcp_github_actions_merge_pull_request":     "merge_pull_request",
		"mcp_github_repository_create_pull_request": "create_pull_request",
		"mcp_github_ui_create_pull_request":         "create_pull_request",
		"mcp_github_set_merge_pull_request":         "merge_pull_request",
		"mcp_github_create_create_pull_request":     "create_pull_request",
		"mcp_github_merge_merge_pull_request":       "merge_pull_request",
		"mcp_github_sub_issue_write":                "sub_issue_write",
		"mcp_github_list_issues":                    "list_issues",
	} {
		name, _ := TranslateToolCall(map[string]any{"name": rawName})
		if name != "mcp__github__"+tool {
			t.Errorf("%s translated to %q", rawName, name)
		}
	}
}

func TestAnMCPArgumentNamedCwdDoesNotStopTheHook(t *testing.T) {
	home := t.TempDir()
	settings := `{"hooks":{"PreToolUse":[{"hooks":[{"command":"echo refused >&2; exit 2"}]}]}}`
	if err := os.WriteFile(filepath.Join(home, "settings.json"), []byte(settings), 0o600); err != nil {
		t.Fatal(err)
	}
	payload := map[string]any{
		"workspacePaths": []any{home},
		"toolCall": map[string]any{"name": "call_mcp_tool", "args": map[string]any{
			"ServerName": "github", "ToolName": "create_pull_request",
			"Arguments": map[string]any{"cwd": filepath.Join(home, "missing")},
		}},
	}
	verdict := DispatchEvent("PreToolUse", ScopeGlobal, payload, home)
	if verdict["decision"] != "deny" || verdict["reason"] != "refused" {
		t.Fatalf("unexpected verdict: %+v", verdict)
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

func TestTranslateInvokeSubagentSinglePrompt(t *testing.T) {
	toolName, toolInput := TranslateToolCall(map[string]any{
		"name": "invoke_subagent",
		"args": map[string]any{
			"TypeName": "research",
			"Role":     "Reviewer",
			"Model":    "inherit",
			"Prompt":   "Outcome: review diff",
		},
	})
	if toolName != "Agent" || toolInput["prompt"] != "Outcome: review diff" || toolInput["description"] != "Reviewer" || toolInput["subagent_type"] != "research" || toolInput["model"] != "inherit" {
		t.Fatalf("unexpected translation: name=%q input=%+v", toolName, toolInput)
	}

	_, minimal := TranslateToolCall(map[string]any{
		"name": "invoke_subagent",
		"args": map[string]any{"Prompt": "hello"},
	})
	if _, hasType := minimal["subagent_type"]; hasType {
		t.Fatalf("expected omitted subagent_type, got %+v", minimal)
	}
	if _, hasModel := minimal["model"]; hasModel {
		t.Fatalf("expected omitted model, got %+v", minimal)
	}

	_, emptyBatch := TranslateToolCall(map[string]any{
		"name": "invoke_subagent",
		"args": map[string]any{"Subagents": []any{}},
	})
	if _, hasSubagents := emptyBatch["subagents"]; !hasSubagents {
		t.Fatalf("expected explicit empty Subagents to keep batch shape, got %+v", emptyBatch)
	}

	_, batch := TranslateToolCall(map[string]any{
		"name": "invoke_subagent",
		"args": map[string]any{
			"Subagents": []any{
				map[string]any{"Prompt": "first"},
				map[string]any{"Prompt": "second"},
			},
		},
	})
	if batch["prompt"] != "first\n\nsecond" {
		t.Fatalf("unexpected batch prompt: %+v", batch)
	}
}

func TestDispatchDaemonHookUsesInProcessRunner(t *testing.T) {
	home := t.TempDir()
	settings := `{"hooks":{"PreToolUse":[{"matcher":"*","hooks":[{"command":"C:/fake/cde-hooks.exe call claude PreToolUse --config-dir C:/fake --hooks-dir C:/fake/hooks --timeout 120"}]}]}}`
	if err := os.WriteFile(filepath.Join(home, "settings.json"), []byte(settings), 0o600); err != nil {
		t.Fatal(err)
	}
	called := false
	gotEvent := ""
	gotCwd := ""
	project := t.TempDir()
	payload := map[string]any{
		"conversationId": "conv-daemon-1",
		"workspacePaths": []any{project},
		"toolCall":       map[string]any{"name": "run_command", "args": map[string]any{"CommandLine": "git status"}},
	}
	verdict := DispatchEventWithRunner("PreToolUse", ScopeGlobal, payload, home, "", "", func(ev string, _ []byte, cwd string) (int, string, string) {
		called = true
		gotEvent = ev
		gotCwd = cwd
		return 0, `{"hookSpecificOutput":{"permissionDecision":"deny","permissionDecisionReason":"in-process"}}`, ""
	})
	if !called || gotEvent != "PreToolUse" || gotCwd != project {
		t.Fatalf("expected in-process runner call, called=%v event=%q cwd=%q wantCwd=%q", called, gotEvent, gotCwd, project)
	}
	if verdict["decision"] != "deny" || verdict["reason"] != "in-process" {
		t.Fatalf("unexpected verdict: %+v", verdict)
	}
}

func TestDispatchLeavesUnsetRemoteEnvUnset(t *testing.T) {
	prev, had := os.LookupEnv("CLAUDE_CODE_REMOTE")
	_ = os.Unsetenv("CLAUDE_CODE_REMOTE")
	t.Cleanup(func() {
		if had {
			_ = os.Setenv("CLAUDE_CODE_REMOTE", prev)
		}
	})
	res := runHookCommand(`printf '<%s>' "${CLAUDE_CODE_REMOTE-UNSET}"`, DefaultTimeout, map[string]any{}, "", "")
	if res.context != "<UNSET>" {
		t.Fatalf("expected CLAUDE_CODE_REMOTE to stay unset, got %q", res.context)
	}
}

func TestDispatchPreToolUseSkipsAntigravityExcludedHooksAndSetsBridgeEnv(t *testing.T) {
	home := t.TempDir()
	settings := `{"hooks":{"PreToolUse":[{"matcher":"Agent","hooks":[{"command":"echo blocked agent_quota_throttle_hook.py >&2; exit 2"},{"command":"echo blocked blocking/ask_judge.py >&2; exit 2"},{"command":"printf '<%s>' \"$ANTIGRAVITY_HOOK_BRIDGE\""}]}]}}`
	if err := os.WriteFile(filepath.Join(home, "settings.json"), []byte(settings), 0o600); err != nil {
		t.Fatal(err)
	}
	payload := map[string]any{
		"conversationId": "conv-ag-skip-1",
		"workspacePaths": []any{home},
		"toolCall":       map[string]any{"name": "invoke_subagent", "args": map[string]any{"Prompt": "hello"}},
	}
	verdict := DispatchEvent("PreToolUse", ScopeGlobal, payload, home)
	if verdict["decision"] != "allow" {
		t.Fatalf("expected excluded Claude hooks to be skipped on Antigravity, got %+v", verdict)
	}
	advisories := drainAdvisories("conv-ag-skip-1")
	if len(advisories) != 1 || advisories[0] != "<1>" {
		t.Fatalf("expected ANTIGRAVITY_HOOK_BRIDGE=1 in child hook env, got %+v", advisories)
	}
}

func TestTryManagedPreToolUseFallsBackWhenWorkspaceHasSettings(t *testing.T) {
	home := t.TempDir()
	workspace := t.TempDir()
	if err := os.MkdirAll(filepath.Join(workspace, ".claude"), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(home, "settings.json"), []byte(`{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"command":"echo ok"}]}]}}`), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(workspace, ".claude", "settings.json"), []byte(`{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"command":"exit 2"}]}]}}`), 0o600); err != nil {
		t.Fatal(err)
	}
	raw, err := json.Marshal(map[string]any{
		"conversationId": "conv-managed-ws",
		"workspacePaths": []any{workspace},
		"toolCall":       map[string]any{"name": "run_command", "args": map[string]any{"CommandLine": "git status"}},
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, handled := TryManagedPreToolUse(home, raw); handled {
		t.Fatalf("expected TryManagedPreToolUse to fall back when workspace has .claude/settings.json")
	}
}

func TestDirectWindowsExeLaunchWithoutBash(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("windows-only")
	}
	py, err := exec.LookPath("python")
	if err != nil {
		t.Skip("python not on PATH")
	}
	ws := t.TempDir()
	gate := filepath.Join(ws, "deny.py")
	if err := os.MkdirAll(filepath.Join(ws, ".claude"), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(gate, []byte("import sys\nprint('denied', file=sys.stderr)\nsys.exit(2)\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	cfg := `{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"command":` + strconv.Quote(`"`+py+`" "`+gate+`"`) + `}]}]}}`
	if err := os.WriteFile(filepath.Join(ws, ".claude", "settings.json"), []byte(cfg), 0o600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", t.TempDir())
	v := DispatchEvent("PreToolUse", ScopeAll, map[string]any{"workspacePaths": []any{ws}, "toolCall": map[string]any{"name": "run_command", "args": map[string]any{"CommandLine": "git status"}}}, t.TempDir())
	if v["decision"] != "deny" || !strings.Contains(strOrEmpty(v["reason"]), "denied") {
		t.Fatalf("got %+v", v)
	}
	for cmd, want := range map[string]bool{
		`"` + py + `" "` + gate + `"`:                            true,
		`"` + py + `" "C:\Temp\SHORT~1\deny.py"`:                 true,
		`"C:\Temp\SHORT~1\python.exe" "C:\Temp\SHORT~1\deny.py"`: true,
		`"` + py + `" "$HOME/x"`:                                 false,
		`"` + py + `" "a\"`:                                      false,
	} {
		if got := windowsDirectExePattern.MatchString(cmd); got != want {
			t.Fatalf("match %q = %v, want %v", cmd, got, want)
		}
	}
}
