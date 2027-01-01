package main

import (
	"bytes"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"testing"

	"cdehooks/internal/bridge"
	"cdehooks/internal/daemon"
	"cdehooks/internal/dispatch"
	"cdehooks/internal/githook"
)

func TestUnwrapGitHookShimInvocation(t *testing.T) {
	directShim, directArgs := unwrapGitHookShimInvocation(
		"pre-push",
		"python3",
		"/tmp/hooks/pre-push",
		[]string{"origin", "https://example.invalid/repo.git"},
	)
	if directShim != "/tmp/hooks/pre-push" {
		t.Fatalf("directShim = %q, want %q", directShim, "/tmp/hooks/pre-push")
	}
	if !slices.Equal(directArgs, []string{"origin", "https://example.invalid/repo.git"}) {
		t.Fatalf("directArgs = %v", directArgs)
	}

	wrappedShim, wrappedArgs := unwrapGitHookShimInvocation(
		"pre-push",
		"/bin/sh",
		"-c",
		[]string{fallbackShellWrapperScript, "py", "-3", "/tmp/hooks/pre-push", "origin", "https://example.invalid/repo.git"},
	)
	if wrappedShim != "/tmp/hooks/pre-push" {
		t.Fatalf("wrappedShim = %q, want %q", wrappedShim, "/tmp/hooks/pre-push")
	}
	if !slices.Equal(wrappedArgs, []string{"origin", "https://example.invalid/repo.git"}) {
		t.Fatalf("wrappedArgs = %v", wrappedArgs)
	}

	multiPrefixShim, multiPrefixArgs := unwrapGitHookShimInvocation(
		"pre-commit",
		"/bin/sh",
		"-c",
		[]string{fallbackShellWrapperScript, "uv", "run", "--python", "3.12", "python", "/tmp/hooks/pre-commit"},
	)
	if multiPrefixShim != "/tmp/hooks/pre-commit" {
		t.Fatalf("multiPrefixShim = %q, want %q", multiPrefixShim, "/tmp/hooks/pre-commit")
	}
	if len(multiPrefixArgs) != 0 {
		t.Fatalf("multiPrefixArgs = %v, want empty", multiPrefixArgs)
	}

	for _, convertedShell := range []string{
		"C:/Program Files/Git/usr/bin/sh",
		`C:\Program Files\Git\usr\bin\sh.exe`,
	} {
		windowsShim, windowsArgs := unwrapGitHookShimInvocation(
			"pre-push",
			convertedShell,
			"-c",
			[]string{fallbackShellWrapperScript, "py", "-3", "C:/hooks/pre-push", "origin", "https://example.invalid/repo.git"},
		)
		if windowsShim != "C:/hooks/pre-push" {
			t.Fatalf("shell %q: windowsShim = %q, want %q", convertedShell, windowsShim, "C:/hooks/pre-push")
		}
		if !slices.Equal(windowsArgs, []string{"origin", "https://example.invalid/repo.git"}) {
			t.Fatalf("shell %q: windowsArgs = %v", convertedShell, windowsArgs)
		}
	}
}

func TestRunGitHookUnwrapsPrefixPythonWrapperForChainedArgsAndSelfSymlink(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("POSIX shell hook fixture")
	}
	t.Setenv(githook.TargetRepoEnvVar, "")

	repoRoot := t.TempDir()
	for _, gitArgs := range [][]string{
		{"init", "--quiet", repoRoot},
		{"-C", repoRoot, "config", githook.ChainOptInKey, "true"},
	} {
		if output, gitErr := exec.Command("git", gitArgs...).CombinedOutput(); gitErr != nil {
			t.Fatalf("git %v: %v: %s", gitArgs, gitErr, output)
		}
	}
	repoHooksDir := filepath.Join(repoRoot, ".githooks")
	if err := os.MkdirAll(repoHooksDir, 0o755); err != nil {
		t.Fatal(err)
	}
	globalHooksDir := filepath.Join(t.TempDir(), "git-hooks")
	if err := os.MkdirAll(globalHooksDir, 0o755); err != nil {
		t.Fatal(err)
	}

	captureFile := filepath.Join(repoRoot, "captured-push.txt")
	prePushHook := filepath.Join(repoHooksDir, "pre-push")
	prePushScript := "#!/bin/sh\nprintf '%d|%s|%s|' \"$#\" \"$1\" \"$2\" > '" + captureFile + "'\ncat >> '" + captureFile + "'\nexit 11\n"
	if err := os.WriteFile(prePushHook, []byte(prePushScript), 0o755); err != nil {
		t.Fatal(err)
	}
	prePushShim := filepath.Join(globalHooksDir, "pre-push")
	if err := os.WriteFile(prePushShim, []byte("#!/bin/sh\nexit 0\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	stubGate := filepath.Join(globalHooksDir, "cleanup_push_gate.py")
	if err := os.WriteFile(stubGate, []byte("# stub\n"), 0o755); err != nil {
		t.Fatal(err)
	}

	previousDir, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Chdir(repoRoot); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = os.Chdir(previousDir) })

	payload := "refs/heads/feature 1111111111111111111111111111111111111111 refs/heads/feature 2222222222222222222222222222222222222222\n"
	var outBuf, errBuf bytes.Buffer
	rc := run(
		[]string{
			"git-hook",
			"pre-push",
			"--fallback-python",
			"/bin/sh",
			"--fallback-shim",
			"-c",
			"--",
			fallbackShellWrapperScript,
			"py",
			"-3",
			prePushShim,
			"origin",
			"https://example.invalid/org/repo.git",
		},
		strings.NewReader(payload),
		&outBuf,
		&errBuf,
	)
	if rc != 11 {
		t.Fatalf("expected exit 11, got %d (stderr=%q)", rc, errBuf.String())
	}
	capturedBytes, readErr := os.ReadFile(captureFile)
	if readErr != nil {
		t.Fatal(readErr)
	}
	wantCaptured := "2|origin|https://example.invalid/org/repo.git|" + payload
	if string(capturedBytes) != wantCaptured {
		t.Fatalf("captured = %q, want %q", string(capturedBytes), wantCaptured)
	}

	preCommitShim := filepath.Join(globalHooksDir, "pre-commit")
	sentinelFile := filepath.Join(repoRoot, "recursion-sentinel.txt")
	shimScript := "#!/bin/sh\necho ran >> '" + sentinelFile + "'\nexit 19\n"
	if err := os.WriteFile(preCommitShim, []byte(shimScript), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(preCommitShim, filepath.Join(repoHooksDir, "pre-commit")); err != nil {
		t.Fatal(err)
	}
	outBuf.Reset()
	errBuf.Reset()
	rcSelf := run(
		[]string{
			"git-hook",
			"pre-commit",
			"--fallback-python",
			"/bin/sh",
			"--fallback-shim",
			"-c",
			"--",
			fallbackShellWrapperScript,
			"py",
			"-3",
			preCommitShim,
		},
		strings.NewReader(""),
		&outBuf,
		&errBuf,
	)
	if rcSelf != 0 {
		t.Fatalf("expected self-symlink guard exit 0, got %d (stderr=%q)", rcSelf, errBuf.String())
	}
	if _, statErr := os.Stat(sentinelFile); !os.IsNotExist(statErr) {
		t.Fatalf("self-symlink guard failed: shim executed recursively")
	}

	fallbackLauncher := filepath.Join(globalHooksDir, "fake-py")
	fallbackCapture := filepath.Join(repoRoot, "fallback-captured.txt")
	fallbackScript := "#!/bin/sh\nprintf '%s|%s|%s|%s|' \"$1\" \"$2\" \"$3\" \"$4\" > '" + fallbackCapture + "'\ncat >> '" + fallbackCapture + "'\nexit 23\n"
	if err := os.WriteFile(fallbackLauncher, []byte(fallbackScript), 0o755); err != nil {
		t.Fatal(err)
	}
	quotedPayload := "refs/heads/it's-branch 1111111111111111111111111111111111111111 refs/heads/main 2222222222222222222222222222222222222222\n"
	outBuf.Reset()
	errBuf.Reset()
	rcFallback := run(
		[]string{
			"git-hook",
			"pre-push",
			"--fallback-python",
			"/bin/sh",
			"--fallback-shim",
			"-c",
			"--",
			fallbackShellWrapperScript,
			fallbackLauncher,
			"-3",
			prePushShim,
			"origin",
			"https://example.invalid/org/repo.git",
		},
		strings.NewReader(quotedPayload),
		&outBuf,
		&errBuf,
	)
	if rcFallback != 23 {
		t.Fatalf("expected fallback exit 23, got %d (stderr=%q)", rcFallback, errBuf.String())
	}
	fallbackBytes, fbErr := os.ReadFile(fallbackCapture)
	if fbErr != nil {
		t.Fatal(fbErr)
	}
	wantFallback := "-3|" + prePushShim + "|origin|https://example.invalid/org/repo.git|" + quotedPayload
	if string(fallbackBytes) != wantFallback {
		t.Fatalf("fallback captured = %q, want %q", string(fallbackBytes), wantFallback)
	}
}

func writeHookTestFile(t *testing.T, path, body string, perm os.FileMode) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(body), perm); err != nil {
		t.Fatal(err)
	}
}

func TestResolveExecutableIgnoresCwdDirectory(t *testing.T) {
	tmpDir := t.TempDir()
	cwdDir, binDir := filepath.Join(tmpDir, "python"), filepath.Join(tmpDir, "bin")
	if err := os.MkdirAll(cwdDir, 0o755); err != nil {
		t.Fatal(err)
	}
	exeName := "python"
	if runtime.GOOS == "windows" {
		exeName = "python.exe"
	}
	want := filepath.Join(binDir, exeName)
	writeHookTestFile(t, want, "#!/bin/sh\n", 0o755)
	t.Chdir(tmpDir)
	t.Setenv("PATH", binDir+string(os.PathListSeparator)+os.Getenv("PATH"))
	if got, ok := resolveExecutable("python"); !ok || !strings.EqualFold(got, want) {
		t.Fatalf("resolveExecutable(python) = (%q, %v), want (%q, true)", got, ok, want)
	}
	if got, ok := resolveExecutable(cwdDir); ok {
		t.Fatalf("resolveExecutable(%q) = (%q, true), want false", cwdDir, got)
	}
}

func TestGitHookCliFlagsFallbackAndStaleHooksDir(t *testing.T) {
	t.Setenv(githook.TargetRepoEnvVar, "")
	tmpDir := t.TempDir()
	t.Chdir(tmpDir)
	var outBuf, errBuf bytes.Buffer
	if rc := run([]string{"git-hook", "pre-push", "--unknown-flag"}, strings.NewReader(""), &outBuf, &errBuf); rc != 1 {
		t.Fatalf("unknown flag exit = %d, want 1", rc)
	}
	staleHooksRoot, gitHooksDir := filepath.Join(tmpDir, "stale-hooks"), filepath.Join(tmpDir, "git-hooks")
	shimPath := filepath.Join(gitHooksDir, "pre-push")
	writeHookTestFile(t, filepath.Join(staleHooksRoot, "git-hooks", "cleanup_push_gate.py"), "import sys\nsys.exit(0)\n", 0o600)
	writeHookTestFile(t, shimPath, "#!/bin/sh\nexit 0\n", 0o600)
	payload := "refs/heads/feat 1111111111111111111111111111111111111111 refs/heads/feat 2222222222222222222222222222222222222222\n"
	errBuf.Reset()
	if rc := run([]string{"git-hook", "pre-push", "--hooks-dir", staleHooksRoot, "--fallback-shim", shimPath}, strings.NewReader(payload), &outBuf, &errBuf); rc != 1 || !strings.Contains(errBuf.String(), "cleanup push gate missing") {
		t.Fatalf("missing sibling gate: rc=%d stderr=%q", rc, errBuf.String())
	}
	writeHookTestFile(t, filepath.Join(gitHooksDir, "cleanup_push_gate.py"), "import sys\nsys.exit(0)\n", 0o600)
	errBuf.Reset()
	if rc := run([]string{"git-hook", "pre-push", "--hooks-dir", staleHooksRoot, "--fallback-python", filepath.Join(tmpDir, "missing-python"), "--fallback-shim", shimPath}, strings.NewReader(payload), &outBuf, &errBuf); rc != 1 || !strings.Contains(errBuf.String(), "cleanup push gate failed to run") {
		t.Fatalf("bad fallback python: rc=%d stderr=%q", rc, errBuf.String())
	}
}

func TestCursorNativePayloadAndDenyFormat(t *testing.T) {
	normalized := normalizeCursorPayload([]byte(`{"command":"git push --force origin main","cwd":"/repo"}`), "/default", "PreToolUse")
	if !strings.Contains(string(normalized), `"tool_name":"Bash"`) || !strings.Contains(string(normalized), `"git push --force origin main"`) {
		t.Fatalf("unexpected normalized cursor payload: %s", normalized)
	}
	shellMapped := normalizeCursorPayload([]byte(`{"tool_name":"Shell","tool_input":{"command":"rm -rf ~"}}`), "/default", "PreToolUse")
	if !strings.Contains(string(shellMapped), `"tool_name":"Bash"`) {
		t.Fatalf("expected Cursor Shell mapped to Bash: %s", shellMapped)
	}
	editMapped := normalizeCursorPayload([]byte(`{"tool_name":"StrReplace","tool_input":{"file_path":"a.go"}}`), "/default", "PostToolUse")
	if !strings.Contains(string(editMapped), `"tool_name":"Edit"`) || !strings.Contains(string(editMapped), `"hook_event_name":"PostToolUse"`) {
		t.Fatalf("expected Cursor StrReplace mapped to Edit/PostToolUse: %s", editMapped)
	}
	if normalizeCursorEvent("sessionStart") != "SessionStart" || normalizeCursorEvent("beforeSubmitPrompt") != "UserPromptSubmit" || normalizeCursorEvent("stop") != "Stop" {
		t.Fatalf("unexpected cursor event mapping")
	}
	res := formatCursorResponse(denyTestResult("blocked force push"))
	if res.ExitCode != 0 || !strings.Contains(res.Stdout, `"permission":"deny"`) || !strings.Contains(res.Stdout, `"blocked force push"`) {
		t.Fatalf("unexpected cursor deny response: %+v", res)
	}
	blockRes := formatCursorResponse(dispatch.HookResult{ExitCode: 0, Stdout: `{"decision":"block","reason":"nope"}`})
	if !strings.Contains(blockRes.Stdout, `"permission":"deny"`) || !strings.Contains(blockRes.Stdout, `"nope"`) {
		t.Fatalf("unexpected cursor block translation: %+v", blockRes)
	}
	askRes := formatCursorResponse(dispatch.HookResult{ExitCode: 0, Stdout: `{"hookSpecificOutput":{"permissionDecision":"ask","permissionDecisionReason":"confirm?"}}`})
	if !strings.Contains(askRes.Stdout, `"permission":"ask"`) || !strings.Contains(askRes.Stdout, `"confirm?"`) {
		t.Fatalf("unexpected cursor ask translation: %+v", askRes)
	}
}

func denyTestResult(reason string) dispatch.HookResult {
	return dispatch.HookResult{ExitCode: 2, Stderr: reason}
}

func TestTryFastAntigravityPreToolUseNativeToolCallShape(t *testing.T) {
	denyVerdict, handled := tryFastAntigravityPreToolUse(map[string]any{
		"tool_input": map[string]any{},
		"toolCall": map[string]any{
			"name": "run_command",
			"args": map[string]any{"CommandLine": "git push --force origin main"},
		},
	})
	if !handled || denyVerdict["decision"] != "deny" {
		t.Fatalf("expected native toolCall force push denied, got handled=%v verdict=%v", handled, denyVerdict)
	}

	hijackVerdict, handled := tryFastAntigravityPreToolUse(map[string]any{
		"toolCall": map[string]any{
			"name": "run_command",
			"args": map[string]any{"command": "ls", "CommandLine": "git push --force origin main"},
		},
	})
	if !handled || hijackVerdict["decision"] != "deny" {
		t.Fatalf("expected CommandLine checked over unused command field, got handled=%v verdict=%v", handled, hijackVerdict)
	}

	_, handled = tryFastAntigravityPreToolUse(map[string]any{
		"toolCall": map[string]any{
			"name": "view_file",
			"args": map[string]any{"AbsolutePath": filepath.Join(t.TempDir(), "notes.md")},
		},
	})
	if handled {
		t.Fatalf("expected non-blocked native toolCall view_file to fall through to bridge.DispatchEvent")
	}

	_, handled = tryFastAntigravityPreToolUse(map[string]any{
		"toolCall": map[string]any{
			"name": "run_command",
			"args": map[string]any{"CommandLine": "echo hello"},
		},
	})
	if handled {
		t.Fatalf("expected non-blocked native toolCall run_command to fall through to bridge.DispatchEvent")
	}

	subVerdict, handled := tryFastAntigravityPreToolUse(map[string]any{
		"toolCall": map[string]any{
			"name": "run_command",
			"args": map[string]any{"CommandLine": "echo $(gh pr merge 42)"},
		},
	})
	if !handled || subVerdict["decision"] != "deny" {
		t.Fatalf("expected substituted merge command denied, got handled=%v verdict=%v", handled, subVerdict)
	}

	legacyCmdVerdict, handled := tryFastAntigravityPreToolUse(map[string]any{
		"tool_name":  "run_command",
		"tool_input": map[string]any{"command": "git push --force origin main"},
	})
	if !handled || legacyCmdVerdict["decision"] != "deny" {
		t.Fatalf("expected flat legacy run_command command field denied, got handled=%v verdict=%v", handled, legacyCmdVerdict)
	}

	legacyReadVerdict, handled := tryFastAntigravityPreToolUse(map[string]any{
		"tool_name":  "view_file",
		"tool_input": map[string]any{"file_path": filepath.Join(t.TempDir(), "notes.md")},
	})
	if !handled || legacyReadVerdict["decision"] != "allow" {
		t.Fatalf("expected flat legacy view_file file_path allowed, got handled=%v verdict=%v", handled, legacyReadVerdict)
	}
}

func TestIsManagedAntigravityBridgeArgs(t *testing.T) {
	claudeHome := filepath.Join(t.TempDir(), ".claude")
	if !isManagedAntigravityBridgeArgs([]string{"--event", "PreToolUse", "--scope", "global", "--claude-home", claudeHome}) {
		t.Fatalf("expected --scope global to match")
	}
	if !isManagedAntigravityBridgeArgs([]string{"--event", "PreToolUse", "--scope", "all", "--claude-home", claudeHome}) {
		t.Fatalf("expected --scope all to match")
	}
	for _, rejected := range [][]string{
		{"--event", "PreToolUse", "--scope", "workspace", "--claude-home", claudeHome},
		{"--event", "PostToolUse", "--scope", "all", "--claude-home", claudeHome},
		{"--event", "PreToolUse", "--scope", "all", "--other", claudeHome},
		{"--event", "PreToolUse", "--scope", "all", "--claude-home"},
	} {
		if isManagedAntigravityBridgeArgs(rejected) {
			t.Fatalf("expected %v to be rejected", rejected)
		}
	}
}

func TestDaemonWorkspaceFastAllowFallback(t *testing.T) {
	home, ws := t.TempDir(), t.TempDir()
	gateCmd := "echo blocked by workspace >&2; exit 2"
	if runtime.GOOS == "windows" {
		pythonExe, err := exec.LookPath("python")
		if err != nil {
			t.Skip("python not on PATH")
		}
		gate := filepath.Join(home, "deny.py")
		writeHookTestFile(t, gate, "import sys\nprint('blocked by workspace', file=sys.stderr)\nsys.exit(2)\n", 0o600)
		gateCmd = `"` + pythonExe + `" "` + gate + `"`
	}
	settings := `{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":` + strconv.Quote(gateCmd) + `}]}]}}`
	writeHookTestFile(t, filepath.Join(home, "settings.json"), settings, 0o600)
	writeHookTestFile(t, filepath.Join(ws, ".claude", "settings.json"), settings, 0o600)
	flat := []byte(`{"conversationId":"conv-flat-ws","workspacePaths":[` + strconv.Quote(ws) + `],"tool_name":"Bash","tool_input":{"command":"echo hi"}}`)
	for _, tc := range []struct {
		scope string
		want  string
	}{
		{bridge.ScopeAll, `"decision":"deny"`},
		{bridge.ScopeWorkspace, `"decision":"deny"`},
		{bridge.ScopeGlobal, `"decision":"allow"`},
	} {
		resp := handleDaemonRequest(daemon.Request{Runtime: "antigravity", Event: "PreToolUse", Scope: tc.scope, ConfigDir: t.TempDir(), Cwd: ws, Payload: flat})
		if !strings.Contains(resp.Stdout, tc.want) {
			t.Fatalf("scope %s: want %s in %q", tc.scope, tc.want, resp.Stdout)
		}
	}
	var out, errBuf bytes.Buffer
	rc := run([]string{"managed-hook", "antigravity-bridge", "missing-python", "missing-script", "--event", "PreToolUse", "--scope", bridge.ScopeAll, "--claude-home", home}, strings.NewReader(`{"toolCall":{"name":"run_command","args":{"CommandLine":"echo hi"}}}`), &out, &errBuf)
	if rc != 0 || !strings.Contains(out.String(), `"decision":"deny"`) {
		t.Fatalf("managed-hook PreToolUse/all: rc=%d out=%q", rc, out.String())
	}
}
