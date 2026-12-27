package githook

import (
	"bytes"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"
)

func TestFindProtectedBranchPushViolation(t *testing.T) {
	local, remote, violated := FindProtectedBranchPushViolation(
		"refs/heads/feat/x 1111111111111111111111111111111111111111 refs/heads/main 2222222222222222222222222222222222222222\n",
	)
	if !violated || local != "feat/x" || remote != "main" {
		t.Fatalf("expected violation feat/x -> main, got violated=%v local=%q remote=%q", violated, local, remote)
	}

	_, _, violated = FindProtectedBranchPushViolation(
		"refs/heads/main 1111111111111111111111111111111111111111 refs/heads/main 2222222222222222222222222222222222222222\n",
	)
	if violated {
		t.Fatalf("main -> main must not trigger violation")
	}

	_, _, violated = FindProtectedBranchPushViolation(
		"(delete) 0000000000000000000000000000000000000000 refs/heads/main 2222222222222222222222222222222222222222\n",
	)
	if violated {
		t.Fatalf("zero sha deletion must not trigger violation")
	}
}

func TestNormalizeRepositoryRemote(t *testing.T) {
	cases := map[string]string{
		"https://github.com/Example-Org/example-repo.git":  "example-org/example-repo",
		"git" + "@github.com:example-org/example-repo.git": "example-org/example-repo",
		"https://github.com/Org/Repo/":                     "org/repo",
		"":                                                 "",
	}
	for input, want := range cases {
		if got := NormalizeRepositoryRemote(input); got != want {
			t.Fatalf("NormalizeRepositoryRemote(%q) = %q, want %q", input, got, want)
		}
	}
}

func TestResolveGitDirsAndNativeMetadata(t *testing.T) {
	tmp := t.TempDir()
	dotGit := filepath.Join(tmp, ".git")
	if err := os.MkdirAll(filepath.Join(dotGit, "refs", "heads"), 0o755); err != nil {
		t.Fatal(err)
	}
	sha := strings.Repeat("a", 40)
	if err := os.WriteFile(filepath.Join(dotGit, "HEAD"), []byte("ref: refs/heads/main\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dotGit, "refs", "heads", "main"), []byte(sha+"\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	cfg := "[core]\n\trepositoryformatversion = 0\n[remote \"origin\"]\n\turl = https://github.com/Org/Demo.git\n"
	if err := os.WriteFile(filepath.Join(dotGit, "config"), []byte(cfg), 0o600); err != nil {
		t.Fatal(err)
	}

	root, gitDir, commonDir, ok := ResolveGitDirs(tmp)
	if !ok || root != tmp || gitDir != dotGit || commonDir != dotGit {
		t.Fatalf("ResolveGitDirs failed: ok=%v root=%q gitDir=%q commonDir=%q", ok, root, gitDir, commonDir)
	}
	if got := ReadOriginRemoteURL(commonDir); got != "https://github.com/Org/Demo.git" {
		t.Fatalf("ReadOriginRemoteURL = %q", got)
	}
	if got := ReadHeadCommit(gitDir, commonDir); got != sha {
		t.Fatalf("ReadHeadCommit = %q, want %q", got, sha)
	}

	t.Setenv(TargetRepoEnvVar, "")
	if IsTargetRepository(tmp) {
		t.Fatalf("empty env var must not match")
	}
	t.Setenv(TargetRepoEnvVar, "org/demo")
	if !IsTargetRepository(tmp) {
		t.Fatalf("matching target env var must match")
	}
}

func writeStubCleanupGate(t *testing.T, hooksDir string, exitCode int, stderrText string) {
	t.Helper()
	gitHooksDir := filepath.Join(hooksDir, "git-hooks")
	if err := os.MkdirAll(gitHooksDir, 0o755); err != nil {
		t.Fatal(err)
	}
	script := "import sys\n"
	if stderrText != "" {
		script += "sys.stderr.write(" + `"` + stderrText + `\n"` + ")\n"
	}
	script += "sys.exit(" + string(rune('0'+exitCode)) + ")\n"
	if err := os.WriteFile(filepath.Join(gitHooksDir, "cleanup_push_gate.py"), []byte(script), 0o600); err != nil {
		t.Fatal(err)
	}
}

func testPythonExe(t *testing.T) string {
	t.Helper()
	for _, candidate := range []string{"python3", "python"} {
		if path, err := exec.LookPath(candidate); err == nil {
			return path
		}
	}
	t.Skip("python interpreter unavailable")
	return ""
}

func TestPrePushAdvisoryOutput(t *testing.T) {
	t.Setenv(TargetRepoEnvVar, "")
	hooksDir := t.TempDir()
	writeStubCleanupGate(t, hooksDir, 0, "")
	var outBuf, errBuf bytes.Buffer
	rc := Run(
		"pre-push",
		t.TempDir(),
		hooksDir,
		testPythonExe(t),
		strings.NewReader("refs/heads/topic 1111111111111111111111111111111111111111 refs/heads/main 2222222222222222222222222222222222222222\n"),
		&outBuf,
		&errBuf,
	)
	if rc != 0 {
		t.Fatalf("expected exit 0, got %d (stderr=%q)", rc, errBuf.String())
	}
	want := "Advisory: push would send local branch 'topic' to protected remote branch 'main'. The native hook permits the push."
	if runtime.GOOS == "windows" {
		want += "\r\n"
	} else {
		want += "\n"
	}
	if errBuf.String() != want {
		t.Fatalf("stderr = %q, want %q", errBuf.String(), want)
	}
}

func TestPrePushBlocksWhenCleanupGateFailsOrIsMissing(t *testing.T) {
	t.Setenv(TargetRepoEnvVar, "")
	pythonExe := testPythonExe(t)
	payload := "refs/heads/feat/x 1111111111111111111111111111111111111111 refs/heads/feat/x 2222222222222222222222222222222222222222\n"

	hooksDir := t.TempDir()
	writeStubCleanupGate(t, hooksDir, 1, "cleanup-blocked")
	var outBuf, errBuf bytes.Buffer
	rc := Run("pre-push", t.TempDir(), hooksDir, pythonExe, strings.NewReader(payload), &outBuf, &errBuf)
	if rc != 1 {
		t.Fatalf("expected exit 1 when cleanup gate rejects, got %d", rc)
	}
	if !strings.Contains(errBuf.String(), "cleanup-blocked") {
		t.Fatalf("expected cleanup-blocked in stderr, got %q", errBuf.String())
	}

	var missingOut, missingErr bytes.Buffer
	rcMissing := Run("pre-push", t.TempDir(), t.TempDir(), pythonExe, strings.NewReader(payload), &missingOut, &missingErr)
	if rcMissing == 0 {
		t.Fatalf("expected non-zero exit when cleanup_push_gate.py is missing")
	}
	if !strings.Contains(missingErr.String(), "cleanup push gate missing") {
		t.Fatalf("expected missing-gate message in stderr, got %q", missingErr.String())
	}

	shimDir := filepath.Join(t.TempDir(), "custom-git-hooks")
	if err := os.MkdirAll(shimDir, 0o755); err != nil {
		t.Fatal(err)
	}
	shimGate := filepath.Join(shimDir, "cleanup_push_gate.py")
	if err := os.WriteFile(shimGate, []byte("import sys\nsys.stderr.write('shim-dir-gate\\n')\nsys.exit(3)\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	var shimOut, shimErr bytes.Buffer
	rcShim := RunWithArgs("pre-push", t.TempDir(), t.TempDir(), pythonExe, filepath.Join(shimDir, "pre-push"), nil, strings.NewReader(payload), &shimOut, &shimErr)
	if rcShim != 3 || !strings.Contains(shimErr.String(), "shim-dir-gate") {
		t.Fatalf("expected exit 3 from shim-dir gate, got rc=%d stderr=%q", rcShim, shimErr.String())
	}
}

func TestRunWithArgsChainsRepositoryHooksAndPropagatesExitCode(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("POSIX shell hook fixture")
	}
	t.Setenv(TargetRepoEnvVar, "")
	repoRoot := t.TempDir()
	initOptedInRepository(t, repoRoot)
	repoHooksDir := filepath.Join(repoRoot, ".githooks")
	if err := os.MkdirAll(repoHooksDir, 0o755); err != nil {
		t.Fatal(err)
	}
	preCommitHook := filepath.Join(repoHooksDir, "pre-commit")
	if err := os.WriteFile(preCommitHook, []byte("#!/bin/sh\necho blocked >&2\nexit 9\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	var outBuf, errBuf bytes.Buffer
	rc := RunWithArgs("pre-commit", repoRoot, t.TempDir(), "python", "", nil, strings.NewReader(""), &outBuf, &errBuf)
	if rc != 9 {
		t.Fatalf("expected exit 9, got %d", rc)
	}
	if !strings.Contains(errBuf.String(), "blocked") {
		t.Fatalf("stderr missing hook message: %q", errBuf.String())
	}

	rcSelf := RunWithArgs("pre-commit", repoRoot, t.TempDir(), "python", preCommitHook, nil, strings.NewReader(""), &outBuf, &errBuf)
	if rcSelf != 0 {
		t.Fatalf("expected recursion guard exit 0, got %d", rcSelf)
	}
}

func TestRunWithArgsForwardsPrePushArgsAndStdin(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("POSIX shell hook fixture")
	}
	t.Setenv(TargetRepoEnvVar, "")
	repoRoot := t.TempDir()
	initOptedInRepository(t, repoRoot)
	repoHooksDir := filepath.Join(repoRoot, ".githooks")
	if err := os.MkdirAll(repoHooksDir, 0o755); err != nil {
		t.Fatal(err)
	}
	captureFile := filepath.Join(repoRoot, "captured.txt")
	prePushHook := filepath.Join(repoHooksDir, "pre-push")
	script := "#!/bin/sh\nprintf '%s|%s|' \"$1\" \"$2\" > '" + captureFile + "'\ncat >> '" + captureFile + "'\nexit 13\n"
	if err := os.WriteFile(prePushHook, []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	payload := "refs/heads/topic 1111111111111111111111111111111111111111 refs/heads/main 2222222222222222222222222222222222222222\n"
	hooksDir := t.TempDir()
	writeStubCleanupGate(t, hooksDir, 0, "")
	var outBuf, errBuf bytes.Buffer
	rc := RunWithArgs(
		"pre-push",
		repoRoot,
		hooksDir,
		testPythonExe(t),
		"",
		[]string{"origin", "https://example.invalid/org/repo.git"},
		strings.NewReader(payload),
		&outBuf,
		&errBuf,
	)
	if rc != 13 {
		t.Fatalf("expected exit 13, got %d", rc)
	}
	if !strings.Contains(errBuf.String(), "local branch 'topic' to protected remote branch 'main'") {
		t.Fatalf("stderr missing protected branch advisory: %q", errBuf.String())
	}
	capturedBytes, readErr := os.ReadFile(captureFile)
	if readErr != nil {
		t.Fatal(readErr)
	}
	wantCaptured := "origin|https://example.invalid/org/repo.git|" + payload
	if string(capturedBytes) != wantCaptured {
		t.Fatalf("captured = %q, want %q", string(capturedBytes), wantCaptured)
	}
}

func initOptedInRepository(t *testing.T, repoRoot string) {
	t.Helper()
	for _, gitArgs := range [][]string{
		{"init", "--quiet", repoRoot},
		{"-C", repoRoot, "config", ChainOptInKey, "true"},
	} {
		if output, err := exec.Command("git", gitArgs...).CombinedOutput(); err != nil {
			t.Fatalf("git %v: %v: %s", gitArgs, err, output)
		}
	}
}

func TestRunWithArgsSkipsRepositoryHooksWithOnlyAGlobalOptIn(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("POSIX shell hook fixture")
	}
	t.Setenv(TargetRepoEnvVar, "")
	globalConfigPath := filepath.Join(t.TempDir(), "global-gitconfig")
	if err := os.WriteFile(globalConfigPath, []byte("[cde]\n\tchainRepoHooks = true\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	t.Setenv("GIT_CONFIG_GLOBAL", globalConfigPath)
	repoRoot := t.TempDir()
	if output, err := exec.Command("git", "init", "--quiet", repoRoot).CombinedOutput(); err != nil {
		t.Fatalf("git init: %v: %s", err, output)
	}
	repoHooksDir := filepath.Join(repoRoot, ".githooks")
	if err := os.MkdirAll(repoHooksDir, 0o755); err != nil {
		t.Fatal(err)
	}
	markerFile := filepath.Join(repoRoot, "untrusted-ran.txt")
	script := "#!/bin/sh\nprintf ran > '" + markerFile + "'\nexit 5\n"
	if err := os.WriteFile(filepath.Join(repoHooksDir, "pre-commit"), []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	var outBuf, errBuf bytes.Buffer
	rc := RunWithArgs("pre-commit", repoRoot, t.TempDir(), "python", "", nil, strings.NewReader(""), &outBuf, &errBuf)
	if rc != 0 {
		t.Fatalf("expected exit 0 without opt-in, got %d", rc)
	}
	if _, statErr := os.Stat(markerFile); !os.IsNotExist(statErr) {
		t.Fatalf("repository hook ran without opt-in")
	}
}

func TestRunWithArgsRunsAHookWithoutAShebangThroughSh(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("POSIX shell hook fixture")
	}
	t.Setenv(TargetRepoEnvVar, "")
	repoRoot := t.TempDir()
	initOptedInRepository(t, repoRoot)
	repoHooksDir := filepath.Join(repoRoot, ".githooks")
	if err := os.MkdirAll(repoHooksDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(repoHooksDir, "pre-commit"), []byte("echo plain-shell >&2\nexit 4\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	var outBuf, errBuf bytes.Buffer
	rc := RunWithArgs("pre-commit", repoRoot, t.TempDir(), "python", "", nil, strings.NewReader(""), &outBuf, &errBuf)
	if rc != 4 {
		t.Fatalf("expected exit 4, got %d (stderr=%q)", rc, errBuf.String())
	}
	if !strings.Contains(errBuf.String(), "plain-shell") {
		t.Fatalf("stderr missing hook output: %q", errBuf.String())
	}
}

func TestShebangHonoringShellCommandLetsShExecTheHook(t *testing.T) {
	got := shebangHonoringShellCommand([]string{".githooks/pre-commit", "a"})
	want := []string{"sh", "-c", `exec "$0" "$@"`, ".githooks/pre-commit", "a"}
	if strings.Join(got, "|") != strings.Join(want, "|") {
		t.Fatalf("got %q, want %q", got, want)
	}
	if runtime.GOOS == "windows" {
		return
	}
	hookPath := filepath.Join(t.TempDir(), "hook")
	if err := os.WriteFile(hookPath, []byte("#!/usr/bin/env python3\nimport sys\nsys.exit(7)\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	commandLine := shebangHonoringShellCommand([]string{hookPath})
	err := exec.Command(commandLine[0], commandLine[1:]...).Run()
	var exitError *exec.ExitError
	if !errors.As(err, &exitError) || exitError.ExitCode() != 7 {
		t.Fatalf("expected the python shebang to run and exit 7, got %v", err)
	}
}

func TestGitMetadataQueriesTimeOutAndFailOpen(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("POSIX shell stub")
	}
	previousTimeout := gitMetadataTimeout
	gitMetadataTimeout = 100 * time.Millisecond
	t.Cleanup(func() {
		gitMetadataTimeout = previousTimeout
	})

	repoRoot := t.TempDir()
	initOptedInRepository(t, repoRoot)

	stallBin := t.TempDir()
	stallGit := filepath.Join(stallBin, "git")
	if err := os.WriteFile(stallGit, []byte("#!/bin/sh\nexec sleep 30\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", stallBin+string(os.PathListSeparator)+os.Getenv("PATH"))

	topStart := time.Now()
	if got := repositoryTopLevel(repoRoot); got != "" {
		t.Fatalf("expected empty top-level on timeout, got %q", got)
	}
	if elapsed := time.Since(topStart); elapsed >= 2*time.Second {
		t.Fatalf("repositoryTopLevel took %v, expected prompt timeout", elapsed)
	}

	optInStart := time.Now()
	if repositoryOptedIntoHookChain(repoRoot) {
		t.Fatalf("expected false opt-in on timeout")
	}
	if elapsed := time.Since(optInStart); elapsed >= 2*time.Second {
		t.Fatalf("repositoryOptedIntoHookChain took %v, expected prompt timeout", elapsed)
	}

	var outBuf, errBuf bytes.Buffer
	chainStart := time.Now()
	if rc := chainRepositoryHook("pre-commit", repoRoot, "", nil, strings.NewReader(""), &outBuf, &errBuf); rc != 0 {
		t.Fatalf("expected chainRepositoryHook exit 0 on timeout, got %d (stderr=%q)", rc, errBuf.String())
	}
	if elapsed := time.Since(chainStart); elapsed >= 2*time.Second {
		t.Fatalf("chainRepositoryHook took %v, expected prompt timeout", elapsed)
	}
}

func TestRunWithArgsStopsOnChainStackEntry(t *testing.T) {
	t.Setenv(TargetRepoEnvVar, "")
	shimDir := t.TempDir()
	shimPath := filepath.Join(shimDir, "pre-push")
	if err := os.WriteFile(shimPath, []byte("#!/bin/sh\nexit 0\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	markerPath := filepath.Join(shimDir, "gate-ran.txt")
	gateScript := "open(" + `r"` + markerPath + `"` + ", 'w').write('ran')\nimport sys; sys.exit(9)\n"
	if err := os.WriteFile(filepath.Join(shimDir, "cleanup_push_gate.py"), []byte(gateScript), 0o600); err != nil {
		t.Fatal(err)
	}
	stackEntry := shimPath
	if runtime.GOOS == "windows" {
		stackEntry = strings.ReplaceAll(strings.ToUpper(shimPath), `\`, "/")
	}
	t.Setenv(ChainStackEnvVar, stackEntry)
	var outBuf, errBuf bytes.Buffer
	rc := RunWithArgs("pre-push", t.TempDir(), t.TempDir(), testPythonExe(t), shimPath, nil, strings.NewReader(""), &outBuf, &errBuf)
	if rc != 0 {
		t.Fatalf("expected exit 0 on re-entry, got %d (stderr=%q)", rc, errBuf.String())
	}
	if _, err := os.Stat(markerPath); !os.IsNotExist(err) {
		t.Fatalf("cleanup gate ran despite shim being on %s", ChainStackEnvVar)
	}
}

func TestCleanupPushGateTimesOutFailClosed(t *testing.T) {
	t.Setenv(TargetRepoEnvVar, "")
	previousTimeout := cleanupPushGateTimeout
	cleanupPushGateTimeout = 100 * time.Millisecond
	t.Cleanup(func() { cleanupPushGateTimeout = previousTimeout })

	hooksDir := t.TempDir()
	gitHooksDir := filepath.Join(hooksDir, "git-hooks")
	if err := os.MkdirAll(gitHooksDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(gitHooksDir, "cleanup_push_gate.py"), []byte("import time\ntime.sleep(10)\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	var outBuf, errBuf bytes.Buffer
	started := time.Now()
	rc := Run("pre-push", t.TempDir(), hooksDir, testPythonExe(t), strings.NewReader(""), &outBuf, &errBuf)
	if rc != 1 {
		t.Fatalf("expected exit 1 on timeout, got %d (stderr=%q)", rc, errBuf.String())
	}
	if elapsed := time.Since(started); elapsed >= 5*time.Second {
		t.Fatalf("cleanup push gate took %v, expected prompt timeout", elapsed)
	}
	if !strings.Contains(errBuf.String(), "timed out") {
		t.Fatalf("expected timeout message, got %q", errBuf.String())
	}
}
