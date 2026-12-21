package main

import (
	"bytes"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"testing"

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
	if err := os.WriteFile(stubGate, []byte("#!/bin/sh\nexit 0\n"), 0o755); err != nil {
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
