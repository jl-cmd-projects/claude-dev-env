package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"runtime/debug"

	"cdehooks/internal/bridge"
	"cdehooks/internal/dispatch"
	"cdehooks/internal/githook"
	"cdehooks/internal/prune"
)

func main() {
	os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr))
}

func defaultConfigDir(isCodex bool) string {
	if !isCodex {
		if env := os.Getenv("CLAUDE_CONFIG_DIR"); env != "" {
			return env
		}
	} else {
		if env := os.Getenv("CODEX_HOME"); env != "" {
			return env
		}
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return ""
	}
	if isCodex {
		return filepath.Join(home, ".codex")
	}
	return filepath.Join(home, ".claude")
}

func resolvePython(preferred string) string {
	if preferred != "" {
		if _, err := os.Stat(preferred); err == nil {
			return preferred
		}
	}
	if runtime.GOOS == "windows" {
		home, _ := os.UserHomeDir()
		candidates := []string{
			filepath.Join(home, "AppData", "Local", "Python", "pythoncore-3.14-64", "python.exe"),
			`C:\Python313\python.exe`,
		}
		for _, c := range candidates {
			if _, err := os.Stat(c); err == nil {
				return c
			}
		}
		if p, err := exec.LookPath("python"); err == nil {
			return p
		}
	}
	if p, err := exec.LookPath("python3"); err == nil {
		return p
	}
	if p, err := exec.LookPath("python"); err == nil {
		return p
	}
	return "python3"
}

func resolvePython313() string {
	if runtime.GOOS == "windows" {
		if _, err := os.Stat(`C:\Python313\python.exe`); err == nil {
			return `C:\Python313\python.exe`
		}
	}
	return resolvePython("")
}

func resolveNode() string {
	if p, err := exec.LookPath("node"); err == nil {
		return p
	}
	return "node"
}

func run(args []string, stdin io.Reader, stdout io.Writer, stderr io.Writer) (exitCode int) {
	defer func() {
		if rec := recover(); rec != nil {
			fmt.Fprintf(stderr, "cde-hooks %v: panic: %v\n%s", args, rec, debug.Stack())
			exitCode = 1
		}
	}()
	if len(args) == 0 {
		fmt.Fprintln(stderr, "usage: cde-hooks <claude|codex|bridge|git-hook|prune-settings> ...")
		return 1
	}
	switch args[0] {
	case "claude", "codex":
		isCodex := args[0] == "codex"
		fs := flag.NewFlagSet(args[0], flag.ContinueOnError)
		fs.SetOutput(stderr)
		configDir := fs.String("config-dir", defaultConfigDir(isCodex), "")
		hooksDir := fs.String("hooks-dir", "", "")
		pythonExe := fs.String("python", "", "")
		if len(args) < 2 {
			fmt.Fprintf(stderr, "usage: cde-hooks %s <event> [--config-dir DIR]\n", args[0])
			return 1
		}
		event := args[1]
		if err := fs.Parse(args[2:]); err != nil {
			return 1
		}
		resolvedHooks := *hooksDir
		if resolvedHooks == "" {
			resolvedHooks = filepath.Join(*configDir, "hooks")
		}
		payload, err := io.ReadAll(stdin)
		if err != nil {
			return 0
		}
		runner := &dispatch.Runner{
			HooksDir:      resolvedHooks,
			ConfigDir:     *configDir,
			PythonExe:     *pythonExe,
			ResolvePython: func() string { return resolvePython(*pythonExe) },
			ResolvePy313:  resolvePython313,
			ResolveNode:   resolveNode,
			IsCodex:       isCodex,
		}
		res := runner.Dispatch(event, payload)
		return dispatch.WriteResult(res, stdout, stderr)

	case "git-hook":
		if len(args) < 2 {
			fmt.Fprintln(stderr, "usage: cde-hooks git-hook <pre-commit|pre-push|post-commit>")
			return 1
		}
		hookName := args[1]
		fs := flag.NewFlagSet("git-hook", flag.ContinueOnError)
		fs.SetOutput(stderr)
		configDir := fs.String("config-dir", defaultConfigDir(false), "")
		hooksDir := fs.String("hooks-dir", "", "")
		pythonExe := fs.String("python", "", "")
		if err := fs.Parse(args[2:]); err != nil {
			return 0
		}
		resolvedHooks := *hooksDir
		if resolvedHooks == "" {
			resolvedHooks = filepath.Join(*configDir, "hooks")
		}
		cwd, _ := os.Getwd()
		return githook.Run(hookName, cwd, resolvedHooks, resolvePython(*pythonExe), stdin, stdout, stderr)

	case "bridge":
		fs := flag.NewFlagSet("bridge", flag.ContinueOnError)
		fs.SetOutput(stderr)
		event := fs.String("event", "", "")
		scope := fs.String("scope", bridge.ScopeGlobal, "")
		claudeHome := fs.String("claude-home", defaultConfigDir(false), "")
		if err := fs.Parse(args[1:]); err != nil {
			return 1
		}
		raw, _ := io.ReadAll(stdin)
		var payload map[string]any
		_ = json.Unmarshal(raw, &payload)
		if payload == nil {
			payload = map[string]any{}
		}
		runner := &dispatch.Runner{
			HooksDir:      filepath.Join(*claudeHome, "hooks"),
			ConfigDir:     *claudeHome,
			ResolvePython: func() string { return resolvePython("") },
			ResolvePy313:  resolvePython313,
			ResolveNode:   resolveNode,
			IsCodex:       false,
		}
		verdict := bridge.DispatchEvent(*event, *scope, payload, *claudeHome, runner)
		encoded, _ := json.Marshal(verdict)
		_, _ = stdout.Write(append(encoded, '\n'))
		return 0

	case "prune-settings":
		fs := flag.NewFlagSet("prune-settings", flag.ContinueOnError)
		fs.SetOutput(stderr)
		settingsPath := fs.String("settings", filepath.Join(defaultConfigDir(false), "settings.json"), "")
		dryRun := fs.Bool("dry-run", false, "")
		if err := fs.Parse(args[1:]); err != nil {
			return 1
		}
		report, err := prune.PruneFile(*settingsPath, *dryRun)
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 1
		}
		encoded, _ := json.MarshalIndent(report, "", "  ")
		_, _ = stdout.Write(append(encoded, '\n'))
		return 0

	default:
		fmt.Fprintf(stderr, "cde-hooks: unknown subcommand %q\n", args[0])
		return 1
	}
}
